"""Department logins and the shared register of submitted demo packets."""

import hashlib
import json
import os
import secrets
import time
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import register
from .records import CASE, LEGACY_SAMPLE, identity_for, medical_for, statement_for
from .workflow import insurer, payout

router = APIRouter(prefix="/workspace/staff")


class Login(BaseModel):
    role: Literal["hospital", "paytm"]
    password: str = Field(max_length=256)


def token_hash(request):
    return hashlib.sha256(request.cookies.get("claim_staff", "").encode()).hexdigest()


def role_of(request):
    with register.connection() as db:
        row = db.execute(
            "SELECT role FROM staff_logins WHERE token=? AND expires>?",
            (token_hash(request), time.time()),
        ).fetchone()
    if not row:
        raise HTTPException(401, "Sign in to a department account.")
    return row[0]


@router.post("/login")
def login(body: Login, request: Request, response: Response):
    default = {"hospital": "HospitalDemo2048", "paytm": "PaytmDemo2048"}[body.role]
    password = os.getenv(f"CLAIMIT_{body.role.upper()}_PASSWORD", default)
    if not secrets.compare_digest(body.password.encode(), password.encode()):
        raise HTTPException(401, "Incorrect department password.")
    token = secrets.token_urlsafe(32)
    with register.connection() as db:
        db.execute(
            "DELETE FROM staff_logins WHERE token=? OR expires<=?",
            (token_hash(request), time.time()),
        )
        db.execute(
            "INSERT INTO staff_logins VALUES(?,?,?)",
            (
                hashlib.sha256(token.encode()).hexdigest(),
                body.role,
                int(time.time()) + 28800,
            ),
        )
    response.set_cookie(
        "claim_staff",
        token,
        httponly=True,
        samesite="strict",
        max_age=28800,
        path="/workspace/staff",
    )
    return {"role": body.role}


@router.post("/logout")
def logout(request: Request, response: Response):
    with register.connection() as db:
        db.execute("DELETE FROM staff_logins WHERE token=?", (token_hash(request),))
    response.delete_cookie("claim_staff", path="/workspace/staff")
    return {"signed_out": True}


def version_of(db, role):
    latest = db.execute("SELECT coalesce(max(seq),0) FROM packet_events").fetchone()[0]
    return f"{role}-{latest}"


@router.get("/progress")
def progress(request: Request):
    role = role_of(request)
    with register.connection() as db:
        return {"version": version_of(db, role)}


@router.get("/packets")
def packets(request: Request, response: Response):
    role = role_of(request)
    response.headers["Cache-Control"] = "private, no-store"
    with register.connection() as db:
        db.execute("BEGIN")
        version = version_of(db, role)
        rows = db.execute(register.PACKETS + " ORDER BY e.seq DESC").fetchall()
    notices = []
    cases = []
    for row in rows:
        queue = register.queue_state(row)
        info = dict(row)
        record = info.pop("record")
        case = json.loads(record) if record else CASE
        info["patient"] = {k: case[k] for k in ("id", "member", "hospital", "bill")}
        cases.append({**info, "queue": queue})
        if queue == "complete" or (queue == "paytm" and role == "hospital"):
            continue
        message = {
            "patient": "Waiting for the patient’s correction",
            "hospital": "New packet for hospital approval"
            if role == "hospital"
            else "Awaiting hospital approval",
            "paytm": "Hospital approved · ready for payout review",
        }[queue]
        if row["event"] == "resubmitted" and role == "hospital":
            message = "Patient resubmitted · review the updated packet"
        if row["event"] == "recheck":
            message = "Payout desk requested another hospital review"
        cases[-1]["message"] = message
        notices.append(
            {
                "packet": row["id"],
                "message": message,
                "time": row["updated"],
                "actionable": role == queue,
            }
        )
    return {
        "role": role,
        "version": version,
        "notifications": notices,
        # Older clients expect a single patient summary for the latest packet.
        "patient": cases[0]["patient"] if cases else None,
        "packets": cases,
    }


def decide(packet, role, action, version):
    """Only the current owner can move a packet. All related writes commit together."""
    with register.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(register.PACKETS + " WHERE p.id=?", (packet,)).fetchone()
        if not row:
            raise HTTPException(404, "Unknown packet.")
        if action == "approve" and row[role]:
            return {"reviewed": True}
        if (
            version is None
            and db.execute(
                "SELECT 1 FROM packet_events WHERE packet=? AND kind IN ('resubmitted','recheck')",
                (packet,),
            ).fetchone()
        ):
            raise HTTPException(
                409, "Review the corrected packet version before approval."
            )
        if version is not None and row["version"] != version:
            raise HTTPException(
                409, "This record changed. Review the latest version before continuing."
            )
        if register.queue_state(row) != role:
            raise HTTPException(409, "This packet is waiting for a different reviewer.")
        owner = db.execute(
            "SELECT id,state FROM sessions WHERE json_extract(state,'$.packet_id')=?",
            (packet,),
        ).fetchone()
        state = json.loads(owner["state"]) if owner else None
        stamp = register.now()
        if state and state["stage"] != "complete" and state["stage"] != "await_" + role:
            raise HTTPException(409, "This packet has already changed.")
        if action == "approve":
            event = role
            if state and state["stage"] != "complete":
                state.update(insurer(state) if role == "hospital" else payout(state))
            if role == "hospital":
                db.execute(
                    "UPDATE shared_packets SET hospital=? WHERE id=?", (stamp, packet)
                )
            else:
                db.execute(
                    "INSERT INTO settlements VALUES(?,?)",
                    (packet, state["payout"] if state else CASE["bill"]),
                )
                db.execute(
                    "UPDATE shared_packets SET paytm=? WHERE id=?", (stamp, packet)
                )
        else:
            if not row["active"]:
                raise HTTPException(
                    409, "Corrections require an active patient session."
                )
            if role == "hospital" and action in (
                "identity_requested",
                "consent_requested",
            ):
                event = action
                state.pop("hospital_packet", None)
                if action == "identity_requested":
                    state.update(stage="upload", question="upload", identity=False)
                    state.pop("attached", None)
                    state.pop("identity_kind", None)
                else:
                    state.update(stage="consent", question="consent")
            elif role == "paytm" and action == "recheck":
                event = action
                db.execute(
                    "UPDATE shared_packets SET hospital=NULL WHERE id=?", (packet,)
                )
                state.update(
                    stage="await_hospital",
                    approved=0,
                    steps=["retrieve", "documents", "policy"],
                )
            else:
                raise HTTPException(
                    403, "This department cannot request that correction."
                )
        if owner:
            db.execute(
                "UPDATE sessions SET state=?,revision=revision+1 WHERE id=?",
                (json.dumps(state), owner["id"]),
            )
        register.log(db, packet, event, stamp)
        return {"reviewed": action == "approve"}


@router.post("/packets/{packet}/review")
def review(packet: str, request: Request, version: int | None = None):
    return decide(packet, role_of(request), "approve", version)


def statement(packet):
    with register.connection() as db:
        row = db.execute(
            """SELECT p.hospital,p.paytm,r.record,s.amount FROM shared_packets p
            LEFT JOIN packet_records r ON r.packet=p.id
            LEFT JOIN settlements s ON s.packet=p.id
            WHERE p.id=? AND p.paytm IS NOT NULL AND p.hospital IS NOT NULL""",
            (packet,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "No completed packet.")
    case = json.loads(row["record"]) if row["record"] else CASE
    # Pre-migration settlements were all for the fixed CL-2048 example.
    amount = row["amount"] if row["amount"] is not None else CASE["bill"]
    data = statement_for(case, packet, row["hospital"], row["paytm"], amount)
    return Response(
        data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="ClaimIT-{packet}-summary.pdf"'
        },
    )


@router.get("/packets/{packet}/files/{kind}")
def file(
    packet: str, kind: Literal["medical", "identity", "statement"], request: Request
):
    role_of(request)
    if kind == "statement":
        return statement(packet)
    with register.connection() as db:
        row = db.execute(
            "SELECT identity_kind,record FROM shared_packets p LEFT JOIN packet_records r ON r.packet=p.id WHERE p.id=?",
            (packet,),
        ).fetchone()
    if not row:
        raise HTTPException(404, "Unknown packet.")
    case = json.loads(row["record"]) if row["record"] else CASE
    mime = "application/pdf"
    if kind == "medical":
        name = "patient-claim-file.pdf"
        data = medical_for(case)
    elif row[0] == "text":
        name, data, mime = "sample-identity.txt", LEGACY_SAMPLE, "text/plain"
    else:
        name, data = "patient-identity-record.pdf", identity_for(case)
    return Response(
        data,
        media_type=mime,
        headers={
            "Content-Disposition": f'inline; filename="{name}"',
            "Cache-Control": "private, no-store",
        },
    )
