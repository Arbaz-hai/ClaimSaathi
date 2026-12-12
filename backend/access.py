"""Single-use access to a hospital-created fictional record."""

import hashlib
import json
import secrets
import time

from fastapi import HTTPException

from . import records, register
from .workflow import fresh, graph


def digest(code):
    normalized = code.strip().replace("-", "").replace(" ", "").upper()
    return hashlib.sha256(normalized.encode()).hexdigest()


def issue(member, amount):
    record = records.create(member, amount)
    code = "-".join(secrets.token_hex(2).upper() for _ in range(3))
    now = int(time.time())
    with register.connection() as db:
        db.execute("DELETE FROM invites WHERE expires<=?", (now,))
        db.execute(
            "INSERT INTO invites VALUES(?,?,?)",
            (digest(code), json.dumps(record), now + 86400),
        )
    return code


def preview(code):
    with register.connection() as db:
        row = db.execute(
            "SELECT record FROM invites WHERE digest=? AND expires>?",
            (digest(code), time.time()),
        ).fetchone()
    return json.loads(row["record"]) if row else None


def redeem(session, revision, code):
    # Never consume an invite on a stale tab or overwrite an in-progress case.
    with register.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT state FROM sessions WHERE id=? AND revision=?", (session, revision)
        ).fetchone()
        if not row:
            raise HTTPException(409, "Case changed. Refresh to continue.")
        state = json.loads(row["state"])
        if not can_open(state):
            raise HTTPException(409, "Finish the open claim before starting another.")
        key = digest(code)
        invite = db.execute(
            "SELECT record FROM invites WHERE digest=? AND expires>?",
            (key, time.time()),
        ).fetchone()
        if not invite:
            return False
        updated = graph.invoke(
            {
                **fresh(),
                "record": json.loads(invite["record"]),
                "answer": "pending claim",
            }
        )
        updated.pop("answer", None)
        db.execute(
            "UPDATE sessions SET state=?, revision=revision+1 WHERE id=?",
            (json.dumps(updated), session),
        )
        db.execute("DELETE FROM invites WHERE digest=?", (key,))
        return True


def can_open(state):
    return state["stage"] in ("start", "complete") or (
        not state.get("packet_id")
        and not state.get("identity")
        and not state.get("record", {}).get("issued")
    )
