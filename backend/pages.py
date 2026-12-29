"""Server-rendered patient workspace and authenticated staff actions."""

import hashlib
import os
from datetime import datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import access, register, staff
from .records import (
    CASE,
    IST,
    LEGACY_SAMPLE,
    MEMBERS,
    identity_for,
    medical_for,
    rupees,
)

HERE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=HERE / "templates")
templates.env.filters["inr"] = rupees
templates.env.filters["ist"] = lambda value: (
    datetime.fromisoformat(value).astimezone(IST).strftime("%d %b %Y, %I:%M:%S %p IST")
)
DESK = "/workspace/staff/desk"
Language = Literal["en", "hi"]
EVENTS = {
    "attached": ("Patient attached the identity record", "पहचान रिकॉर्ड जोड़ा गया"),
    "received": (
        "Patient shared the claim with both desks",
        "दावा दोनों विभागों को भेजा गया",
    ),
    "identity_requested": (
        "Hospital requested a fresh identity record",
        "अस्पताल ने नया पहचान रिकॉर्ड माँगा",
    ),
    "consent_requested": (
        "Hospital requested renewed consent",
        "अस्पताल ने दोबारा अनुमति माँगी",
    ),
    "resubmitted": ("Patient resubmitted the claim", "दावा दोबारा भेजा गया"),
    "hospital": (
        "Hospital approved and forwarded to Paytm",
        "अस्पताल ने स्वीकृत करके पेटीएम को भेजा",
    ),
    "recheck": (
        "Paytm requested a second hospital review",
        "पेटीएम ने अस्पताल से दोबारा जाँच का अनुरोध किया",
    ),
    "paytm": ("Paytm confirmed the simulated payout", "पेटीएम ने डेमो भुगतान की पुष्टि की"),
}
STAGES = {
    "start": ("Pending", "लंबित"),
    "upload": ("ID needed", "पहचान चाहिए"),
    "consent": ("Consent needed", "अनुमति चाहिए"),
    "review": ("Check records", "रिकॉर्ड जाँचें"),
    "await_hospital": ("Hospital review", "अस्पताल समीक्षा"),
    "await_paytm": ("Payout review", "भुगतान समीक्षा"),
    "complete": ("Settled", "भुगतान पूरा"),
}
templates.env.globals.update(events=EVENTS, stages=STAGES, desk=DESK)


ERRORS_HI = {
    "Incorrect department password.": "विभाग का पासवर्ड गलत है।",
    "Packet unavailable. Showing your current queue.": "फ़ाइल उपलब्ध नहीं है। वर्तमान सूची देखें।",
    "This packet has already changed.": "फ़ाइल बदल गई है। दोबारा जाँचें।",
    "This packet is waiting for a different reviewer.": "फ़ाइल दूसरे समीक्षक के पास है।",
    "This record changed. Review the latest version before continuing.": "रिकॉर्ड बदल गया। पहले नया रिकॉर्ड जाँचें।",
    "Your active department changed. Review the signed-in account.": "विभाग बदल गया। अपना खाता जाँचें।",
    "Review the corrected packet version before approval.": "मंज़ूरी से पहले संशोधित फ़ाइल जाँचें।",
    "This department cannot request that correction.": "यह विभाग यह सुधार नहीं माँग सकता।",
    "Corrections require an active patient session.": "सुधार के लिए मरीज़ का सत्र चालू होना चाहिए।",
    "Sign in to a department account.": "विभाग के खाते से लॉग इन करें।",
    "Select a demo patient and an amount from ₹100 to ₹5,00,000.": "डेमो मरीज़ और ₹100 से ₹5,00,000 तक की राशि चुनें।",
    "Case changed. Refresh to continue.": "दावा बदल गया है। पेज फिर खोलें।",
    "Refresh to open a sample session.": "नमूना खोलने के लिए पेज फिर खोलें।",
    "This action does not apply to this step.": "इस चरण में यह विकल्प उपलब्ध नहीं है।",
    "Your packet is waiting for department review.": "फ़ाइल विभाग की समीक्षा के लिए लंबित है।",
}


def install(app, session, change, read):
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    app.mount(
        "/audio", StaticFiles(directory=HERE.parent / "public/audio"), name="audio"
    )

    def patient_page(request, lang, error=None, section="patient"):
        headers = Response()
        state = session(request, headers)
        if lang is None:
            lang = "hi" if request.cookies.get("claim_language") == "hi" else "en"
        latest = state["history"][-1]["kind"] if state["history"] else ""
        page = templates.TemplateResponse(
            request,
            section + ".html",
            {
                "claim": state,
                "limit": CASE["policy_limit"],
                "member": state["case"] or CASE,
                "lang": lang,
                "t": lambda en, hi: hi if lang == "hi" else en,
                "section": section,
                "error": ERRORS_HI.get(error, error) if lang == "hi" else error,
                "latest": latest,
                "listen": request.query_params.get("listen") == "1",
                "provider": bool(
                    os.getenv("CLAIMIT_LLM") and os.getenv("OPENAI_API_KEY")
                ),
            },
        )
        if "set-cookie" in headers.headers:
            page.headers.append("set-cookie", headers.headers["set-cookie"])
        if lang != request.cookies.get("claim_language"):
            page.set_cookie("claim_language", lang, samesite="lax", max_age=31536000)
        return page

    @app.get("/")
    def home(request: Request, lang: Language | None = None):
        return patient_page(request, lang, section="home")

    @app.get("/patient/desk")
    def patient(request: Request, lang: Language | None = None):
        return patient_page(request, lang)

    @app.get("/patient/documents")
    def documents(request: Request, lang: Language | None = None):
        return patient_page(request, lang, section="documents")

    @app.get("/help")
    def help_page(request: Request, lang: Language | None = None):
        return patient_page(request, lang, section="help")

    @app.get("/patient/identity")
    def identity(request: Request):
        _, _, state = read(request)
        if not state["identity"]:
            raise HTTPException(404, "No identity record attached")
        if state.get("identity_kind") == "text":
            return Response(LEGACY_SAMPLE, media_type="text/plain")
        return Response(identity_for(state["record"]), media_type="application/pdf")

    @app.get("/patient/statement")
    def statement(request: Request):
        _, _, state = read(request)
        if state["stage"] != "complete" or not state.get("packet_id"):
            raise HTTPException(404, "No completed packet.")
        return staff.statement(state["packet_id"])

    @app.get("/patient/medical")
    def medical(request: Request):
        _, _, state = read(request)
        return Response(
            medical_for(state.get("record", CASE)), media_type="application/pdf"
        )

    @app.post("/patient/access")
    def open_claim(
        request: Request,
        revision: int = Form(),
        code: str = Form(max_length=32),
        lang: Annotated[Language, Form()] = "en",
    ):
        try:
            sid, _, _ = read(request)
            if not access.redeem(sid, revision, code):
                return patient_page(
                    request,
                    lang,
                    "This code is incorrect, expired or already used."
                    if lang == "en"
                    else "यह कोड गलत है, पुराना है या पहले इस्तेमाल हो चुका है।",
                )
        except HTTPException as exc:
            return patient_page(request, lang, exc.detail)
        return RedirectResponse(f"/patient/desk?lang={lang}&listen=1", status_code=303)

    @app.post("/patient/{action}")
    def submit(
        request: Request,
        action: Literal["turn", "document", "sample", "reset"],
        revision: int = Form(),
        lang: Annotated[Language, Form()] = "en",
        answer: str = Form("", max_length=1000),
        document: Annotated[UploadFile | None, File()] = None,
    ):
        try:
            if action in ("sample", "document"):
                data = (
                    identity_for(read(request)[2].get("record", CASE))
                    if action == "sample"
                    else document.file.read(65537)
                    if document
                    else b""
                )
                if not 0 < len(data) <= 65536:
                    raise HTTPException(
                        400,
                        "Choose a sample file up to 64 KB."
                        if lang == "en"
                        else "64 KB तक की नमूना फ़ाइल चुनें।",
                    )
                event = {"digest": hashlib.sha256(data).hexdigest()}
            elif action == "turn":
                if not answer.strip():
                    raise HTTPException(
                        400, "Enter an answer." if lang == "en" else "अपना जवाब लिखें।"
                    )
                event = {"answer": answer.strip()}
            else:
                event = None
            change(request, revision, event)
        except HTTPException as exc:
            return patient_page(request, lang, exc.detail)
        return RedirectResponse(f"/patient/desk?lang={lang}&listen=1", status_code=303)

    @app.get("/departments")
    def departments():
        return RedirectResponse(DESK, status_code=303)

    def staff_page(request, selected="", error=None, role="hospital"):
        try:
            workspace = staff.packets(request, Response())
        except HTTPException as exc:
            if exc.status_code != 401:
                raise
            workspace = None
        rows = workspace["packets"] if workspace else []
        default = next(
            (row for row in rows if row["queue"] == workspace["role"]),
            rows[0] if rows else None,
        )
        packet = next((p for p in rows if p["id"] == selected), default)
        if selected and workspace and not any(p["id"] == selected for p in rows):
            error = "Packet unavailable. Showing your current queue."
        demo = {
            r: not os.getenv(f"CLAIMIT_{r.upper()}_PASSWORD")
            for r in ("hospital", "paytm")
        }
        lang = request.query_params.get("lang", request.cookies.get("claim_language"))
        lang = "hi" if lang == "hi" else "en"
        page = templates.TemplateResponse(
            request,
            "staff.html",
            {
                "register": workspace,
                "packet": packet,
                "error": ERRORS_HI.get(error, error) if lang == "hi" else error,
                "role": role,
                "demo": demo,
                "members": MEMBERS,
                "limit": CASE["policy_limit"],
                "history": register.history(packet["id"]) if packet else [],
                "section": "staff",
                "lang": lang,
                "t": lambda en, hi: hi if lang == "hi" else en,
            },
        )

        if lang != request.cookies.get("claim_language"):
            page.set_cookie("claim_language", lang, samesite="lax", max_age=31536000)
        return page

    @app.get(DESK)
    def desk(
        request: Request,
        packet: str = "",
        role: Literal["hospital", "paytm"] = "hospital",
    ):
        return staff_page(request, packet, role=role)

    @app.post(DESK + "/login")
    def login(
        request: Request,
        role: Literal["hospital", "paytm"] = Form(),
        password: str = Form(max_length=256),
    ):
        result = RedirectResponse(DESK, status_code=303)
        try:
            staff.login(staff.Login(role=role, password=password), request, result)
        except HTTPException as exc:
            return staff_page(request, error=exc.detail, role=role)
        return result

    @app.post(DESK + "/logout")
    def logout(request: Request, role: Literal["hospital", "paytm"] = "hospital"):
        result = RedirectResponse(
            DESK + "?" + urlencode({"role": role}), status_code=303
        )
        staff.logout(request, result)
        return result

    @app.post(DESK + "/create")
    def create(request: Request, member: str = Form(), amount: int = Form()):
        if staff.role_of(request) != "hospital":
            raise HTTPException(403, "Only the hospital can issue a claim code.")
        try:
            code = access.issue(member, amount)
        except ValueError as exc:
            return staff_page(request, error=str(exc))
        result = RedirectResponse(DESK + "/issued", status_code=303)
        result.set_cookie(
            "claim_invite",
            code,
            path=DESK + "/issued",
            httponly=True,
            samesite="strict",
            max_age=120,
        )
        return result

    @app.get(DESK + "/issued")
    def issued(request: Request):
        code = request.cookies.get("claim_invite", "")
        if (
            staff.role_of(request) != "hospital"
            or not code
            or not (case := access.preview(code))
        ):
            return RedirectResponse(DESK, status_code=303)
        lang = "hi" if request.cookies.get("claim_language") == "hi" else "en"
        result = templates.TemplateResponse(
            request,
            "issued.html",
            {
                "register": True,
                "section": "staff",
                "lang": lang,
                "t": lambda en, hi: hi if lang == "hi" else en,
                "case": case,
                "code": code,
            },
        )
        result.delete_cookie("claim_invite", path=DESK + "/issued")
        return result

    @app.post(DESK + "/review/{packet}")
    def review(
        request: Request,
        packet: str,
        department: Literal["hospital", "paytm"] = Form(),
        action: Literal[
            "approve", "identity_requested", "consent_requested", "recheck"
        ] = Form("approve"),
        version: int = Form(),
    ):
        try:
            if staff.role_of(request) != department:
                raise HTTPException(
                    409, "Your active department changed. Review the signed-in account."
                )
            staff.decide(packet, department, action, version)
        except HTTPException as exc:
            return staff_page(request, packet, exc.detail)
        return RedirectResponse(
            DESK + "?" + urlencode({"packet": packet}), status_code=303
        )
