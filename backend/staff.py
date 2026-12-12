"""Department logins and the shared register of submitted demo packets."""
import hashlib
import json
import os
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .workflow import CASE, SAMPLE, LEGACY_SAMPLE, PDF_DIR, insurer, payout

router = APIRouter(prefix="/workspace/staff")
DB = Path(os.getenv("CLAIMIT_DB", "data/workspace.sqlite"))
DB.parent.mkdir(parents=True, exist_ok=True)
with closing(sqlite3.connect(DB)) as db, db:
    db.executescript("""
        CREATE TABLE IF NOT EXISTS staff_logins(token TEXT PRIMARY KEY, role TEXT, expires INTEGER);
        CREATE TABLE IF NOT EXISTS shared_packets(
            id TEXT PRIMARY KEY, received TEXT NOT NULL, attached TEXT, identity_kind TEXT NOT NULL,
            hospital TEXT, paytm TEXT);
    """)
    db.execute("INSERT OR IGNORE INTO shared_packets VALUES (?,?,?,?,NULL,NULL)",
               ("EXAMPLE-2048", "2026-12-08T05:45:00Z", "2026-12-08T05:40:00Z", "pdf"))

def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def share(db, state):
    packet = secrets.token_hex(6)
    db.execute("INSERT INTO shared_packets VALUES (?,?,?,?,NULL,NULL)",
               (packet, now(), state.get("attached"), state.get("identity_kind","text")))
    return packet

class Login(BaseModel):
    role: Literal["hospital", "paytm"]
    password: str = Field(max_length=256)

def token_hash(request):
    return hashlib.sha256(request.cookies.get("claim_staff", "").encode()).hexdigest()

def role_of(request):
    with closing(sqlite3.connect(DB)) as db:
        row = db.execute("SELECT role FROM staff_logins WHERE token=? AND expires>?",
                         (token_hash(request), time.time())).fetchone()
    if not row:
        raise HTTPException(401, "Sign in to a department account.")
    return row[0]

@router.post("/login")
def login(body: Login, request: Request, response: Response):
    default = {"hospital":"HospitalDemo2048", "paytm":"PaytmDemo2048"}[body.role]
    password = os.getenv(f"CLAIMIT_{body.role.upper()}_PASSWORD", default)
    if not secrets.compare_digest(body.password.encode(), password.encode()):
        raise HTTPException(401, "Incorrect department password.")
    token = secrets.token_urlsafe(32)
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("DELETE FROM staff_logins WHERE token=? OR expires<=?", (token_hash(request),time.time()))
        db.execute("INSERT INTO staff_logins VALUES(?,?,?)",
                   (hashlib.sha256(token.encode()).hexdigest(), body.role, int(time.time())+28800))
    response.set_cookie("claim_staff", token, httponly=True, samesite="strict", max_age=28800, path="/workspace/staff")
    return {"role": body.role}

@router.post("/logout")
def logout(request: Request, response: Response):
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("DELETE FROM staff_logins WHERE token=?", (token_hash(request),))
    response.delete_cookie("claim_staff",path="/workspace/staff")
    return {"signed_out": True}

@router.get("/packets")
def packets(request: Request, response: Response):
    role = role_of(request)
    response.headers["Cache-Control"]="private, no-store"
    with closing(sqlite3.connect(DB)) as db:
        db.row_factory=sqlite3.Row
        rows = db.execute("SELECT * FROM shared_packets ORDER BY received DESC, id").fetchall()
    notifications = []
    for row in rows:
        if role == "hospital" and not row["hospital"]:
            message, stamp = "New packet for hospital approval", row["received"]
        elif role == "paytm" and not row["paytm"]:
            if row["hospital"]:
                message, stamp = "Hospital approved · ready for payout review", row["hospital"]
            else:
                message, stamp = "Packet received · awaiting hospital approval", row["received"]
        else:
            continue
        notifications.append({"packet":row["id"], "message":message, "time":stamp})
    notifications.sort(key=lambda item:item["time"], reverse=True)
    version = hashlib.sha256(repr((role,[tuple(row) for row in rows])).encode()).hexdigest()
    return {"role": role, "version":version, "notifications":notifications, "patient": {k: CASE[k] for k in ("id","member","hospital","bill")},
            "packets":[dict(row) for row in rows]}

@router.post("/packets/{packet}/review")
def review(packet: str, request: Request):
    role = role_of(request)
    with closing(sqlite3.connect(DB)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT hospital,paytm FROM shared_packets WHERE id=?", (packet,)).fetchone()
        if not row:
            raise HTTPException(404, "Unknown packet.")
        if role=="paytm" and not row[0]:
            raise HTTPException(409, "The hospital must review the packet first.")
        if row[0 if role=="hospital" else 1]:
            return {"reviewed": True}
        owner = db.execute("SELECT id,state FROM sessions WHERE json_extract(state,'$.packet_id')=?", (packet,)).fetchone()
        if owner:
            state = json.loads(owner[1])
            # Previously settled demo claims retain their recorded outcome.
            if state["stage"] != "complete":
                expected = "await_hospital" if role=="hospital" else "await_paytm"
                if state["stage"] != expected:
                    raise HTTPException(409, "The packet is not ready for this review.")
                state.update(insurer(state) if role=="hospital" else payout(state))
                db.execute("UPDATE sessions SET state=?, revision=revision+1 WHERE id=?",
                           (json.dumps(state),owner[0]))
        if role=="hospital":
            db.execute("UPDATE shared_packets SET hospital=COALESCE(hospital,?) WHERE id=?", (now(),packet))
        else:
            db.execute("UPDATE shared_packets SET paytm=COALESCE(paytm,?) WHERE id=?", (now(),packet))
    return {"reviewed": True}

@router.get("/packets/{packet}/files/{kind}")
def file(packet: str, kind: Literal["medical","identity"], request: Request):
    role_of(request)
    with closing(sqlite3.connect(DB)) as db:
        row = db.execute("SELECT identity_kind FROM shared_packets WHERE id=?", (packet,)).fetchone()
    if not row:
        raise HTTPException(404, "Unknown packet.")
    mime = "application/pdf"
    if kind=="medical":
        name="patient-claim-file.pdf"
        data=(PDF_DIR/name).read_bytes()
    elif row[0]=="text":
        name, data, mime="sample-identity.txt", LEGACY_SAMPLE, "text/plain"
    else:
        name, data="patient-identity-record.pdf", SAMPLE
    return Response(data, media_type=mime, headers={"Content-Disposition":f'inline; filename="{name}"',
                                                     "Cache-Control":"private, no-store"})
