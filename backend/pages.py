from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import staff

HERE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=HERE / "templates")
IST = timezone(timedelta(hours=5, minutes=30))
templates.env.filters["ist"] = lambda value: datetime.fromisoformat(value).astimezone(IST).strftime("%d %b %Y, %I:%M:%S %p IST")
DESK = "/workspace/staff/desk"
NODES = [
    ("retrieve", "Case retrieval", "दावा रिकॉर्ड"), ("documents", "Document review", "दस्तावेज़ जाँच"),
    ("policy", "Policy checks", "पॉलिसी जाँच"), ("hospital", "Hospital desk", "अस्पताल डेस्क"),
    ("insurer", "Insurer decision", "बीमा निर्णय"), ("payout", "Payout team", "भुगतान टीम"),
]

def install(app, session, change):
    import hashlib
    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
    app.mount("/audio", StaticFiles(directory=HERE.parent / "public/audio"), name="audio")

    def patient_page(request, lang, error=None):
        headers = Response()
        state = session(request, headers)
        page = templates.TemplateResponse(request, "patient.html", {
            "claim":state, "lang":lang, "t":lambda en, hi: hi if lang=="hi" else en,
            "nodes":NODES, "error":error, "listen":request.query_params.get("listen")=="1",
        }, headers={"Cache-Control":"private, no-store"})
        if "set-cookie" in headers.headers:
            page.headers.append("set-cookie", headers.headers["set-cookie"])
        return page

    @app.get("/")
    def home(request:Request, lang:Literal["en","hi"]="en"):
        # Older patient bookmarks include a language or a post-submit parameter.
        if request.query_params:
            return RedirectResponse(f"/patient/desk?lang={lang}", status_code=303)
        return templates.TemplateResponse(request,"home.html", {})

    @app.get("/patient/desk")
    def patient(request: Request, lang: Literal["en","hi"]="en"):
        return patient_page(request, lang)

    @app.post("/patient/{action}")
    def submit(request: Request, action: Literal["turn","document","reset"],
               revision:int=Form(), lang:Literal["en","hi"]=Form("en"),
               answer:str=Form("", max_length=1000), document:UploadFile|None=File(None)):
        try:
            if action=="document":
                data = document.file.read(65537) if document else b""
                if not 0 < len(data) <= 65536:
                    raise HTTPException(400, "Choose a sample file up to 64 KB.")
                event = {"digest":hashlib.sha256(data).hexdigest()}
            elif action=="turn":
                if not answer.strip():
                    raise HTTPException(400, "Enter an answer.")
                event = {"answer":answer.strip()}
            else:
                event = None
            change(request, revision, event)
        except HTTPException as exc:
            return patient_page(request, lang, exc.detail)
        return RedirectResponse(f"/patient/desk?lang={lang}&listen=1", status_code=303)

    @app.get("/departments")
    def departments():
        return RedirectResponse(DESK, status_code=303)

    def staff_page(request, selected="", error=None):
        try:
            register = staff.packets(request, Response())
        except HTTPException as exc:
            if exc.status_code != 401:
                raise
            register = None
        rows = register["packets"] if register else []
        packet = next((p for p in rows if p["id"]==selected), rows[0] if rows else None)
        return templates.TemplateResponse(request, "staff.html", {"register":register,"packet":packet,"error":error},
                                          headers={"Cache-Control":"private, no-store"})

    @app.get(DESK)
    def desk(request:Request, packet:str=""):
        return staff_page(request, packet)

    @app.post(DESK+"/login")
    def login(request:Request, role:Literal["hospital","paytm"]=Form(), password:str=Form(max_length=256)):
        result=RedirectResponse(DESK, status_code=303)
        try:
            staff.login(staff.Login(role=role,password=password), request, result)
        except HTTPException as exc:
            return staff_page(request, error=exc.detail)
        return result

    @app.post(DESK+"/logout")
    def logout(request:Request):
        result=RedirectResponse(DESK,status_code=303)
        staff.logout(request,result)
        return result

    @app.post(DESK+"/review/{packet}")
    def review(request:Request,packet:str, department:Literal["hospital","paytm"]=Form()):
        try:
            if staff.role_of(request) != department:
                raise HTTPException(409,"The active department changed. Check the account before reviewing.")
            staff.review(packet,request)
        except HTTPException as exc:
            return staff_page(request, packet, exc.detail)
        return RedirectResponse(f"{DESK}?packet={packet}",status_code=303)
