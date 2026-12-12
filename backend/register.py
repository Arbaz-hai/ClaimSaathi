"""Shared case history and transaction boundaries for the two review desks."""

import json
import os
import secrets
import sqlite3
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

DB = Path(os.getenv("CLAIMIT_DB", "data/workspace.sqlite"))


@contextmanager
def connection():
    with closing(sqlite3.connect(DB, timeout=10)) as db, db:
        db.row_factory = sqlite3.Row
        yield db


def now():
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def initialize():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with connection() as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, revision INTEGER, state TEXT);
        CREATE TABLE IF NOT EXISTS staff_logins(token TEXT PRIMARY KEY, role TEXT, expires INTEGER);
        CREATE TABLE IF NOT EXISTS shared_packets(
            id TEXT PRIMARY KEY, received TEXT NOT NULL, attached TEXT, identity_kind TEXT NOT NULL,
            hospital TEXT, paytm TEXT);
        CREATE TABLE IF NOT EXISTS invites (
            digest TEXT PRIMARY KEY, record TEXT NOT NULL, expires INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS packet_records (
            packet TEXT PRIMARY KEY REFERENCES shared_packets(id), record TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS settlements (
            packet TEXT PRIMARY KEY REFERENCES shared_packets(id), amount INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS packet_events(
            seq INTEGER PRIMARY KEY, packet TEXT NOT NULL, kind TEXT NOT NULL, stamp TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS history_by_packet ON packet_events(packet,seq);
        CREATE INDEX IF NOT EXISTS sessions_by_packet ON sessions(json_extract(state,'$.packet_id'));
        """)
        db.execute("BEGIN IMMEDIATE")
        db.execute(
            "INSERT OR IGNORE INTO shared_packets VALUES (?,?,?,?,NULL,NULL)",
            ("EXAMPLE-2048", "2026-12-08T05:45:00Z", "2026-12-08T05:40:00Z", "pdf"),
        )
        # Migrate existing demo packets once, retaining the original timestamps.
        previous = db.execute("""SELECT * FROM shared_packets p WHERE NOT EXISTS
                     (SELECT 1 FROM packet_events WHERE packet=p.id)""").fetchall()
        for row in previous:
            for kind in ("attached", "received", "hospital", "paytm"):
                if row[kind]:
                    log(db, row["id"], kind, row[kind])


def log(db, packet, kind, stamp):
    db.execute(
        "INSERT INTO packet_events(packet,kind,stamp) VALUES(?,?,?)",
        (packet, kind, stamp),
    )


def history(packet):
    with connection() as db:
        return [
            dict(row)
            for row in db.execute(
                "SELECT kind,stamp FROM packet_events WHERE packet=? ORDER BY seq",
                (packet,),
            )
        ]


def share(db, state):
    stamp = now()
    attached = state.get("attached")
    identity = state.get("identity_kind", "text")
    if state.get("packet_id"):
        packet = state["packet_id"]
        previous = db.execute(
            "SELECT attached FROM shared_packets WHERE id=?", (packet,)
        ).fetchone()
        if not previous:
            raise ValueError("Missing packet for resubmission")
        db.execute(
            "UPDATE shared_packets SET attached=?,identity_kind=? WHERE id=?",
            (attached, identity, packet),
        )
        if attached and attached != previous["attached"]:
            log(db, packet, "attached", attached)
        log(db, packet, "resubmitted", stamp)
    else:
        packet = secrets.token_hex(6)
        db.execute(
            "INSERT INTO shared_packets VALUES(?,?,?,?,NULL,NULL)",
            (packet, stamp, attached, identity),
        )
        db.execute(
            "INSERT INTO packet_records VALUES(?,?)",
            (packet, json.dumps(state["record"])),
        )
        if attached:
            log(db, packet, "attached", attached)
        log(db, packet, "received", stamp)
    return packet


PACKETS = """
SELECT p.*, r.record, e.seq AS version, e.kind AS event, e.stamp AS updated,
EXISTS(SELECT 1 FROM sessions s WHERE json_extract(s.state,'$.packet_id')=p.id
       AND json_extract(s.state,'$.stage')!='complete') AS active
FROM shared_packets p JOIN packet_events e
ON e.seq=(SELECT max(seq) FROM packet_events WHERE packet=p.id)
LEFT JOIN packet_records r ON r.packet=p.id
"""


def queue_state(row):
    if row["paytm"]:
        return "complete"
    if row["event"] in ("identity_requested", "consent_requested"):
        return "patient"
    if row["hospital"]:
        return "paytm"
    return "hospital"
