"""Google Identity Services account linking for the hosted workspace."""
import hmac
import os
import secrets

from fastapi import Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from google.auth.transport.requests import Request as GoogleRequest
from google.oauth2.id_token import verify_oauth2_token
from itsdangerous import BadSignature, URLSafeTimedSerializer
from starlette.concurrency import run_in_threadpool


def install_google_login(app):
    client_id = os.environ["GOOGLE_CLIENT_ID"]
    sessions = URLSafeTimedSerializer(secrets.token_urlsafe(48), salt="claimsaathi")
    cookie = "__Host-claim-account"

    @app.middleware("http")
    async def optional_account(request: Request, call_next):
        if request.method == "GET" and request.url.path == "/portfolio/privacy":
            return HTMLResponse("""<!doctype html><html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1">
            <title>Privacy | Arbaz Portfolio Apps</title><main style="max-width:42rem;margin:4rem auto;padding:1rem;font:1rem/1.6 system-ui">
            <h1>Arbaz Portfolio Apps privacy notice</h1><p>This notice covers Argus AI, Design Management Library and ClaimSaathi.
            These apps use Google Identity Services to verify your Google account. The server receives your Google ID token,
            verifies it and uses the account identifier to issue a secure session cookie for up to eight hours.</p>
            <p>The apps run on Render. Requests pass through its hosting infrastructure. Project features may store activity
            such as research runs or fictional claim steps in the application database. Use the supplied fictional records
            in ClaimSaathi and keep personal medical and identity information out of the workspace.</p>
            <p>For privacy questions or deletion requests, contact <a href="mailto:arbazsince2004@gmail.com">Arbaz</a>.</p></main></html>""")
        if request.url.path == "/healthz":
            return PlainTextResponse("OK")
        if request.url.path == "/auth/google" and request.method == "POST":
            form = await request.form()
            csrf = request.cookies.get("g_csrf_token", "")
            if not csrf or not hmac.compare_digest(csrf.encode(), str(form.get("g_csrf_token", "")).encode()):
                return PlainTextResponse("Please sign in again.", status_code=403)
            try:
                claims = await run_in_threadpool(verify_oauth2_token, str(form.get("credential", "")), GoogleRequest(), client_id)
            except ValueError:
                return PlainTextResponse("Google sign-in failed.", status_code=401)
            response = RedirectResponse("/", status_code=303)
            response.set_cookie(cookie, sessions.dumps(claims["sub"]), secure=True, httponly=True, samesite="lax", max_age=28800)
            return response
        if request.url.path == "/account/logout" and request.method == "POST":
            if request.headers.get("sec-fetch-site", "same-origin") != "same-origin":
                return PlainTextResponse("Invalid origin", status_code=403)
            response = RedirectResponse("/", status_code=303)
            response.delete_cookie(cookie, secure=True, httponly=True)
            return response
        if request.url.path == "/account" and request.method == "GET":
            from .pages import templates

            try:
                sessions.loads(request.cookies.get(cookie, ""), max_age=28800)
                connected = True
            except BadSignature:
                connected = False
            lang = request.query_params.get("lang", request.cookies.get("claim_language"))
            lang = "hi" if lang == "hi" else "en"
            page = templates.TemplateResponse(
                request,
                "account.html",
                {
                    "lang": lang,
                    "t": lambda en, hi: hi if lang == "hi" else en,
                    "section": "account",
                    "connected": connected,
                    "client_id": client_id,
                    "login_uri": os.environ["RENDER_EXTERNAL_URL"] + "/auth/google",
                },
                headers={"Cache-Control": "no-store"},
            )
            page.set_cookie("claim_language", lang, samesite="lax", max_age=31536000)
            return page
        return await call_next(request)
