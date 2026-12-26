"""Run a real three-browser handoff against a disposable local database."""

import argparse
import os
import socket
import tempfile
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

from backend import register
from backend.api import app


@contextmanager
def server_url():
    with (
        tempfile.TemporaryDirectory() as temp,
        patch.object(register, "DB", Path(temp) / "journey.sqlite"),
        patch.dict(
            os.environ,
            CLAIMIT_HOSPITAL_PASSWORD="test-hospital",
            CLAIMIT_PAYTM_PASSWORD="test-paytm",
            CLAIMIT_LLM="",
        ),
        socket.socket() as sock,
    ):
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 15
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("Test server failed to start")
                time.sleep(0.05)
            yield f"http://127.0.0.1:{sock.getsockname()[1]}"
        finally:
            server.should_exit = True
            thread.join(timeout=10)


def click(page, name):
    page.get_by_role("button", name=name, exact=True).click()


def exercise(browser, url, screenshots=None):
    def capture(page, name):
        if screenshots:
            page.evaluate("document.fonts.ready")
            page.screenshot(path=screenshots / (name + ".png"), full_page=True)

    errors = []
    patient, hospital, paytm = (browser.new_page(base_url=url) for _ in range(3))
    for page in [patient, hospital, paytm]:
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.set_default_timeout(12000)
    expect.set_options(timeout=12000)
    for page, role in [(hospital, "hospital"), (paytm, "paytm")]:
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto("/departments")
        page.locator("#role").select_option(role)
        page.locator("#password").fill("test-" + role)
        click(page, "Sign in")
        expect(page.locator(".inbox")).to_be_visible()

    click(hospital, "Create claim")
    hospital.locator("#new-claim select").select_option("Maya Kapoor")
    hospital.locator("#new-claim input").fill("61470")
    click(hospital, "Generate patient code")
    code = hospital.locator(".issued code").inner_text()
    hospital.get_by_text("Back to inbox").click()
    patient.set_viewport_size({"width": 390, "height": 844})
    patient.goto("/")
    patient.locator(".shortcut-grid a").first.click()
    click(patient, "Enter claim code")
    patient.locator("input[name=code]").fill(code)
    click(patient, "Open claim")
    expect(patient.locator(".detail")).to_contain_text("Maya Kapoor")
    patient.locator("#identity-upload").set_input_files(
        "output/pdf/patient-identity-record.pdf"
    )
    expect(patient.locator(".cw-question")).to_contain_text("does not match")
    capture(patient, "mobile-mismatch")

    def share():
        click(patient, "Use sample ID")
        click(patient, "Yes, forward the demo packet")
        expect(patient.locator(".cw-question")).to_contain_text("hospital for approval")

    share()
    for page in [hospital, paytm]:
        page.locator(".queue-item").filter(has_text="Maya Kapoor").click()
    expect(
        paytm.get_by_role("button", name="Confirm simulated payout")
    ).to_be_disabled()
    click(hospital, "Request correction")
    hospital.locator("input[value=identity_requested]").check()
    capture(hospital, "hospital-correction")
    click(hospital, "Send to patient")
    expect(patient.locator(".return-note")).to_contain_text("fresh identity record")
    capture(patient, "mobile-correction")
    share()
    expect(hospital.locator("#case")).to_contain_text("resubmitted")
    click(hospital, "Approve and forward to Paytm")
    expect(paytm.locator("#case .badge")).to_have_text("Payout review")
    click(paytm, "Request correction")
    click(paytm, "Send to hospital")
    expect(hospital.locator("#case .badge")).to_have_text("Hospital review")
    capture(hospital, "hospital-recheck")
    click(hospital, "Approve and forward to Paytm")
    expect(paytm.locator("#case .badge")).to_have_text("Payout review")
    click(paytm, "Confirm simulated payout")
    expect(patient.locator(".sum")).to_contain_text("61,470")
    expect(patient.locator(".timeline")).to_contain_text("second hospital review")
    capture(patient, "mobile-settled")
    with patient.expect_download() as result:
        patient.get_by_text("Download summary").click()
    if not result.value.path().read_bytes().startswith(b"%PDF"):
        raise ValueError("Expected the completed claim summary")
    if errors:
        raise RuntimeError(errors)


def check_help(browser, url):
    page = browser.new_page(base_url=url, viewport={"width": 360, "height": 760})
    page.set_default_timeout(5000)
    search = page.locator("#help-query")
    page.goto("/help#privacy")
    privacy = page.locator("#privacy[open]")
    privacy.wait_for()
    search.fill("zzzzzz")
    page.locator('footer a[href="/help#privacy"]').click()
    privacy.wait_for()
    assert search.input_value() == ""
    page.goto("/help")
    search.fill("REJECTED sample")
    page.locator("#upload[open] a[href='/patient/documents']").wait_for()
    search.fill("zzzzzz")
    page.get_by_text("No results", exact=False).wait_for()
    search.fill("")
    page.locator("#claim[open]").wait_for()
    page.locator("#voice summary").click()
    page.locator(".language").click()
    page.locator("html[lang=hi] #voice[open]").wait_for()
    search.fill("कोड")
    page.locator("#code[open]").wait_for()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--screenshots",
        type=Path,
        help="Save the five correction walkthrough screenshots in this directory",
    )
    args = parser.parse_args()
    with server_url() as url, sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        try:
            check_help(browser, url)
            exercise(browser, url, args.screenshots)
            print(
                "Passed mobile intake, both live inboxes, corrections and PDF settlement."
            )
        finally:
            browser.close()
