import hashlib
import io
import json
import os
import secrets
from contextlib import asynccontextmanager
from threading import Lock
from typing import Literal

from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from . import access, register, staff
from .pages import install
from .records import CASE, LEGACY_SAMPLE, identity_for
from .workflow import QUESTIONS, fresh, graph


@asynccontextmanager
async def lifespan(app):
    register.initialize()
    yield


app = FastAPI(title="ClaimIT workspace", lifespan=lifespan)
app.include_router(staff.router)


@app.middleware("http")
async def local_security(request, call_next):
    if (
        request.method == "POST"
        and request.headers.get("sec-fetch-site") == "cross-site"
    ):
        return Response("Cross-site request blocked", status_code=403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "same-origin"
    response.headers["X-Frame-Options"] = "SAMEORIGIN"
    if not request.url.path.startswith(("/static/", "/audio/")):
        response.headers["Cache-Control"] = "private, no-store"
    return response


def read(request):
    sid = request.cookies.get("claim_workspace", "")
    with register.connection() as db:
        row = db.execute(
            "SELECT revision,state FROM sessions WHERE id=?", (sid,)
        ).fetchone()
    if not row:
        raise HTTPException(401, "Refresh to open a sample session.")
    state = json.loads(row[1])
    if state["steps"]:
        state.setdefault("record", CASE)
    return sid, row[0], state


def view(state, revision):
    public = {k: v for k, v in state.items() if k not in ("record", "hospital_packet")}
    return {
        **public,
        "can_open": access.can_open(state),
        "history": register.history(state["packet_id"])
        if state.get("packet_id")
        else [],
        "revision": revision,
        "questions": QUESTIONS.get(state["question"]),
        "case": {k: state["record"][k] for k in ("id", "member", "hospital", "bill")}
        if state["steps"]
        else None,
    }


@app.post("/workspace/session")
def session(request: Request, response: Response):
    try:
        _, revision, state = read(request)
    except HTTPException:
        sid, revision, state = secrets.token_urlsafe(32), 0, fresh()
        with register.connection() as db:
            db.execute(
                "INSERT INTO sessions VALUES(?,?,?)", (sid, revision, json.dumps(state))
            )
        response.set_cookie(
            "claim_workspace",
            sid,
            httponly=True,
            samesite="lax",
            path="/",
            max_age=7 * 86400,
        )
    response.headers["Cache-Control"] = "no-store"
    return view(state, revision)


def change(request, version, event):
    sid, revision, state = read(request)
    if (
        event
        and "digest" in event
        and state["stage"] == "consent"
        and state.get("identity")
    ):
        accepted = (
            identity_for(state["record"])
            if state.get("identity_kind") == "pdf"
            else LEGACY_SAMPLE
        )
        if (
            version in (revision, revision - 1)
            and event["digest"] == hashlib.sha256(accepted).hexdigest()
        ):
            return view(state, revision)
    if revision != version:
        raise HTTPException(409, "Case changed. Refresh to continue.")
    if state["stage"] in ("await_hospital", "await_paytm"):
        raise HTTPException(409, "Your packet is waiting for department review.")
    if event is None:
        if (state.get("packet_id") or state.get("record", {}).get("issued")) and state[
            "stage"
        ] != "complete":
            raise HTTPException(
                409, "An open review must be completed before restarting."
            )
        updated = fresh()
    else:
        if state["stage"] == "complete" or (
            "digest" in event and state["stage"] != "upload"
        ):
            raise HTTPException(409, "This action does not apply to this step.")
        updated = graph.invoke({**state, **event})
        for key in ("answer", "digest"):
            updated.pop(key, None)
    with register.connection() as db:
        if event is not None:
            if "digest" in event and updated["identity"]:
                updated["attached"] = register.now()
                updated["identity_kind"] = (
                    "pdf"
                    if event["digest"]
                    == hashlib.sha256(identity_for(updated["record"])).hexdigest()
                    else "text"
                )
            if updated["stage"] == "await_hospital":
                updated["packet_id"] = register.share(db, updated)
        cursor = db.execute(
            "UPDATE sessions SET state=?, revision=revision+1 WHERE id=? AND revision=?",
            (json.dumps(updated), sid, revision),
        )
        if not cursor.rowcount:
            raise HTTPException(409, "Case changed. Refresh to continue.")
    return view(updated, revision + 1)


@app.get("/workspace/progress")
def progress(request: Request):
    _, revision, _ = read(request)
    return {"revision": revision}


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
def sample(request: Request):
    state = read(request)[2] if request.cookies.get("claim_workspace") else {}
    return Response(
        identity_for(state.get("record", CASE)),
        media_type="application/pdf",
        headers={
            "Content-Disposition": "attachment; filename=patient-identity-record.pdf"
        },
    )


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
            _model = WhisperModel(
                os.getenv("CLAIMIT_WHISPER_MODEL", "base"),
                device="cpu",
                compute_type="int8",
            )
    segments, _ = _model.transcribe(
        io.BytesIO(data),
        language=language,
        vad_filter=True,
        initial_prompt="नमस्ते। स्वास्थ्य बीमा क्लेम, अस्पताल, दस्तावेज़।"
        if language == "hi"
        else None,
    )
    return " ".join(segment.text.strip() for segment in segments).strip()


@app.post("/workspace/voice")
async def voice(request: Request, language: Literal["hi", "en"]):
    read(request)
    data = await bounded(request, 4 * 1024 * 1024)
    try:
        result = await run_in_threadpool(transcribe, data, language)
    except Exception as exc:
        raise HTTPException(
            503,
            "Whisper could not process this recording. Check the local model and try again.",
        ) from exc
    if not result:
        raise HTTPException(422, "No speech detected. Please record again.")
    return {"transcript": result}


install(app, session, change, read)

if os.getenv("RENDER"):
    from .google_login import install_google_login
    install_google_login(app)
    app.state.hosted = True
