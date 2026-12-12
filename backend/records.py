"""Fictional case fixtures. A case never needs a real name or an uploaded ID."""

import copy
import io
import json
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

CASE = json.loads(Path(__file__).with_name("case.json").read_text(encoding="utf-8-sig"))
PDF_DIR = Path(__file__).resolve().parents[1] / "output" / "pdf"
SAMPLE = (PDF_DIR / "patient-identity-record.pdf").read_bytes()
LEGACY_SAMPLE = (
    f"CLAIMIT FICTIONAL IDENTITY RECORD\nClaim: {CASE['id']}\n"
    f"Member: {CASE['member']}\nReference: {CASE['identity_reference']}\n"
).encode()
MEMBERS = ("Rohan Mehta", "Isha Sen", "Aarav Nair", "Maya Kapoor")
IST = timezone(timedelta(hours=5, minutes=30))


def rupees(amount):
    """Group whole rupees with three digits at the end and pairs above that."""
    digits = str(amount)
    groups = [digits[-3:]]
    remaining = digits[:-3]
    while remaining:
        groups.append(remaining[-2:])
        remaining = remaining[:-2]
    return ",".join(reversed(groups))


def create(member, amount):
    if member not in MEMBERS or not 100 <= amount <= CASE["policy_limit"]:
        raise ValueError("Select a demo patient and an amount from ₹100 to ₹5,00,000.")
    ref = secrets.token_hex(5).upper()
    record = copy.deepcopy(CASE)
    record.update(
        id="CL-" + ref,
        member=member,
        bill=amount,
        receipt=amount,
        issued=datetime.now(IST).isoformat(timespec="seconds"),
        identity_reference="SAMPLE-ID-" + ref,
    )
    for item in record["records"].values():
        item.update(claim=record["id"], member=member)
        if "amount" in item:
            item["amount"] = amount
    return record


def identity_for(case):
    return render(case, True) if case.get("issued") else SAMPLE


def medical_for(case):
    if not case.get("issued"):
        return (PDF_DIR / "patient-claim-file.pdf").read_bytes()
    return render(case, False)


def date(value):
    return value.strftime("%d %b %Y, %I:%M %p IST")


def render(case, identity):
    issued = datetime.fromisoformat(case["issued"])
    amount = case["bill"]
    room, services = amount * 30 // 100, amount * 50 // 100

    def money(n):
        return f"INR {rupees(n)}"

    if identity:
        sheets = [
            (
                "Registration record",
                [
                    ("Sample identity reference", case["identity_reference"]),
                    ("Record type", "Fictional hospital registration"),
                    ("Registered at", date(issued - timedelta(days=2))),
                    ("Scope", "Single demo claim only"),
                ],
            )
        ]
    else:
        sheets = [
            (
                "Discharge summary",
                [
                    ("Admitted", date(issued - timedelta(days=2))),
                    ("Discharged", date(issued)),
                    ("Care setting", "Inpatient observation"),
                    ("Length of stay", "Two nights"),
                    ("Disposition", "Discharged home"),
                ],
            ),
            (
                "Itemised hospital bill",
                [
                    ("Room and nursing", money(room)),
                    ("Hospital services", money(services)),
                    ("Diagnostics", money(amount - room - services)),
                    ("Total billed", money(amount)),
                ],
            ),
            (
                "Payment receipt",
                [
                    ("Receipt reference", "DEMO-" + case["id"]),
                    ("Payment type", "Simulated patient payment"),
                    ("Amount received", money(amount)),
                    ("Balance due", money(0)),
                ],
            ),
        ]

    return pages(case, issued, sheets)


def statement_for(case, packet, hospital, paytm, payout):
    approval = datetime.fromisoformat(hospital).astimezone(IST)
    closed = datetime.fromisoformat(paytm).astimezone(IST)
    rows = [
        ("Packet reference", packet.upper()),
        ("Amount claimed", f"INR {rupees(case['bill'])}"),
        ("Hospital approved", approval.strftime("%d %b %Y, %I:%M:%S %p IST")),
        ("Payout desk confirmed", closed.strftime("%d %b %Y, %I:%M:%S %p IST")),
        ("Simulated payout", f"INR {rupees(payout)}"),
        ("Transfer status", "Demo only. No money transferred."),
    ]
    return pages(case, closed, [("Settlement summary", rows)])


def pages(case, issued, sheets):
    # Stable metadata makes a second download byte-identical for fingerprint checks.
    out = io.BytesIO()
    pdf = Canvas(out, pagesize=A4, invariant=1)
    pdf.setTitle("ClaimIT sample | " + case["id"])
    pdf.setAuthor("ClaimIT simulation")
    ink, green, muted = "#153C35", "#006B52", "#526964"

    def label(x, y, text, size=11, color=ink, bold=False, right=False):
        pdf.setFillColor(color)
        pdf.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        (pdf.drawRightString if right else pdf.drawString)(x, y, text)

    for i, (title, rows) in enumerate(sheets, 1):
        pdf.setFillColor(green)
        pdf.rect(0, 831, 596, 12, fill=1, stroke=0)
        label(48, 775, case["hospital"], 16, green, True)
        label(547, 777, "FICTIONAL  /  SAMPLE", 10, "#A8481F", True, True)
        label(48, 695, title, 28, ink, True)
        label(48, 665, "Issued " + date(issued), 11, muted)
        pdf.setFillColor("#E6F3EB")
        pdf.roundRect(48, 535, 499, 90, 10, fill=1, stroke=0)
        for x, key, name in [(67, "member", "PATIENT"), (313, "id", "CLAIM REFERENCE")]:
            label(x, 592, name, 9, green, True)
            label(x, 565, case[key], 14, ink, True)
        for j, (key, value) in enumerate(rows):
            y = 480 - 48 * j
            label(48, y, key, 12, muted)
            label(547, y, value, 12, ink, True, True)
            pdf.setStrokeColor("#DAE4E1")
            pdf.line(48, y - 17, 547, y - 17)
        label(48, 147, "Training document", 12, green, True)
        label(
            48,
            125,
            "All details are fictional. Invalid for identification, medical care or reimbursement.",
            11,
            muted,
        )
        label(48, 58, "ClaimIT   /   " + case["id"], 10, green, True)
        label(547, 58, f"{i}  /  {len(sheets)}", 10, muted, right=True)
        pdf.showPage()
    pdf.save()
    return out.getvalue()
