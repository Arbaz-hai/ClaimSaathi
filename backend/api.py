import hashlib
import io
import json
import os
import secrets
import sqlite3
from contextlib import closing
from pathlib import Path
from threading import Lock
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from .workflow import CASE, QUESTIONS, SAMPLE, LEGACY_SAMPLE, fresh, graph

from . import staff

app = FastAPI(title="ClaimIT workspace")
app.include_router(staff.router)
DB = Path(os.getenv("CLAIMIT_DB", "data/workspace.sqlite"))
DB.parent.mkdir(parents=True, exist_ok=True)
with closing(sqlite3.connect(DB)) as db:
    db.execute("CREATE TABLE IF NOT EXISTS sessions (id TEXT PRIMARY KEY, revision INTEGER, state TEXT)")

def read(request):
    sid = request.cookies.get("claim_workspace", "")
    with closing(sqlite3.connect(DB)) as db:
        row = db.execute("SELECT revision,state FROM sessions WHERE id=?", (sid,)).fetchone()
    if not row:
        raise HTTPException(401, "Refresh to open a sample session.")
    state = json.loads(row[1])
    if state["steps"]:
        state.setdefault("record", CASE)
    return sid, row[0], state

def view(state, revision):
    public = {k: v for k, v in state.items() if k not in ("record", "hospital_packet")}
    return {**public, "revision": revision, "questions": QUESTIONS.get(state["question"]),
            "case": {k: state["record"][k] for k in ("id","member","hospital","bill")} if state["steps"] else None}

@app.post("/workspace/session")
def session(request: Request, response: Response):
    try:
        _, revision, state = read(request)
    except HTTPException:
        sid, revision, state = secrets.token_urlsafe(32), 0, fresh()
        with closing(sqlite3.connect(DB)) as db, db:
            db.execute("INSERT INTO sessions VALUES(?,?,?)", (sid, revision, json.dumps(state)))
        response.set_cookie("claim_workspace", sid, httponly=True, samesite="strict", path="/")
    response.headers["Cache-Control"] = "no-store"
    return view(state, revision)

def change(request, version, event):
    sid, revision, state = read(request)
    if event and "digest" in event and state["stage"] == "consent" and state.get("identity"):
        accepted = SAMPLE if state.get("identity_kind") == "pdf" else LEGACY_SAMPLE
        if version in (revision, revision - 1) and event["digest"] == hashlib.sha256(accepted).hexdigest():
            return view(state, revision)
    if revision != version:
        raise HTTPException(409, "Case changed. Refresh to continue.")
    if state["stage"] in ("await_hospital", "await_paytm"):
        raise HTTPException(409, "Your packet is waiting for department review.")
    if event is None:
        updated = fresh()
    else:
        if state["stage"] == "complete" or ("digest" in event and state["stage"] != "upload"):
            raise HTTPException(409, "This action does not apply to this step.")
        updated = graph.invoke({**state, **event})
        for key in ("answer","digest"):
            updated.pop(key, None)
    with closing(sqlite3.connect(DB)) as db, db:
        if event is not None:
            for key in ("attached", "identity_kind"):
                if key in state:
                    updated[key] = state[key]
            if "digest" in event and updated["identity"]:
                updated["attached"] = staff.now()
                updated["identity_kind"] = "pdf" if event["digest"] == hashlib.sha256(SAMPLE).hexdigest() else "text"
            if updated["stage"] == "await_hospital":
                updated["packet_id"] = staff.share(db, updated)
        cursor = db.execute("UPDATE sessions SET state=?, revision=revision+1 WHERE id=? AND revision=?",
                            (json.dumps(updated), sid, revision))
        if not cursor.rowcount:
            raise HTTPException(409, "Case changed. Refresh to continue.")
    return view(updated, revision+1)

class Turn(BaseModel):
    revision: int
    answer: str = Field(min_length=1, max_length=1000)

@app.post("/workspace/turn")
def turn(request: Request, body: Turn):
    return change(request, body.revision, {"answer": body.answer})

@app.post("/workspace/reset")
def reset(request: Request, revision: int):
    return change(request, revision, None)

@app.get("/workspace/sample")
def sample():
    return Response(SAMPLE, media_type="application/pdf", headers={"Content-Disposition": "attachment; filename=patient-identity-record.pdf"})

async def bounded(request, limit):
    data = bytearray()
    async for part in request.stream():
        if len(data) + len(part) > limit:
            raise HTTPException(413, "File exceeds the size limit.")
        data.extend(part)
    if not data:
        raise HTTPException(400, "Empty file.")
    return bytes(data)

@app.post("/workspace/document")
async def document(request: Request, revision: int):
    read(request)
    digest = hashlib.sha256(await bounded(request, 65536)).hexdigest()
    return await run_in_threadpool(change, request, revision, {"digest": digest})

_model = None
_model_lock = Lock()

def transcribe(data, language):
    global _model
    from faster_whisper import WhisperModel
    with _model_lock:
        if _model is None:
            _model = WhisperModel(os.getenv("CLAIMIT_WHISPER_MODEL", "base"), device="cpu", compute_type="int8")
    segments, _ = _model.transcribe(io.BytesIO(data), language=language, vad_filter=True,
                                    initial_prompt="नमस्ते। स्वास्थ्य बीमा क्लेम, अस्पताल, दस्तावेज़।" if language == "hi" else None)
    return " ".join(segment.text.strip() for segment in segments).strip()

@app.post("/workspace/voice")
async def voice(request: Request, language: Literal["hi", "en"]):
    read(request)
    data = await bounded(request, 4*1024*1024)
    try:
        result = await run_in_threadpool(transcribe, data, language)
    except Exception as exc:
        raise HTTPException(503, "Whisper could not process this recording. Check the local model and try again.") from exc
    if not result:
        raise HTTPException(422, "No speech detected. Please record again.")
    return {"transcript": result}

from .pages import install
install(app, session, change)
