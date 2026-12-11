"""Regenerate the fictional attachments with reportlab from the repo root."""
import json
from pathlib import Path
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]
CASE = json.loads((ROOT / "backend/case.json").read_text("utf-8-sig"))
OUT = ROOT / "output/pdf"
OUT.mkdir(parents=True, exist_ok=True)
ink, green, muted = "#16382f", "#226448", "#536960"
width, height = A4

def line(c, y, text, size=11, bold=False, color=ink, x=46):
    c.setFillColor(HexColor(color))
    c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
    c.drawString(x, y, text)

def header(c, title, ref, issued, page):
    c.setFillColor(HexColor(ink))
    c.rect(0, height-100, width, 100, fill=1, stroke=0)
    line(c, 800, CASE["hospital"].upper(), 12, True, "#d2edd9")
    line(c, 760, title, 26, True, "#ffffff")
    line(c, 712, f"{ref}   |   Issued {issued} IST", 10, True, muted)
    line(c, 665, "PATIENT", 9, True, green)
    line(c, 641, CASE["member"], 19, True)
    line(c, 617, f"Patient FIC-0172   /   Claim {CASE['id']}   /   Ward 3B")
    c.setStrokeColor(HexColor("#cbdacf"))
    c.line(46, 596, width-46, 596)
    c.line(46, 69, width-46, 69)
    line(c, 46, "FICTIONAL PATIENT RECORD  /  FOR CLAIMIT DEMONSTRATION ONLY", 9, True, green)
    line(c, 46, page, 9, color=muted, x=500)

def rows(c, items, start=553):
    y=start
    for label,value in items:
        line(c, y, label, 10, True, muted)
        line(c, y, value, 11, x=210)
        y-=34
    return y

def make(name,title):
    c=Canvas(str(OUT/name), pagesize=A4, invariant=1)
    c.setTitle(title)
    c.setAuthor("ClaimIT fictional records desk")
    return c

c=make("patient-claim-file.pdf","CL-2048 | Patient claim file")
header(c,"Discharge summary","DS-2048","08 Dec 2026, 10:30","1 / 3")
y=rows(c,[("Admission","06 Dec 2026, 09:15 IST"),("Discharge","08 Dec 2026, 10:00 IST"),("Service","General surgery"),("Reason for admission","Acute appendicitis"),("Procedure","Laparoscopic appendectomy, 06 Dec 2026"),("Disposition","Discharged home in stable condition")])
line(c,y-14,"Clinical course",14,True)
line(c,y-40,"The sample chart records an uncomplicated postoperative recovery.")
line(c,y-60,"Oral intake and independent mobility were documented before discharge.")
line(c,y-103,"Recorded by",10,True,muted)
line(c,y-124,"Lotus ward records desk  /  encounter FIC-0172")
c.showPage()
header(c,"Itemised hospital bill","INV-2048","08 Dec 2026, 09:20","2 / 3")
y=rows(c,[("Billing period","06 Dec 2026 to 08 Dec 2026"),("Currency","Indian rupees (INR)")])
items=[("Room and nursing",13500),("Operating theatre",18000),("Surgical fees",32000),("Anaesthesia",6500),("Pharmacy and supplies",4000),("Diagnostics",6000)]
assert sum(n for _,n in items)==CASE["bill"]
for label,amount in items:
    line(c,y,label)
    c.drawRightString(width-48,y,f"{amount:,.2f}")
    c.line(46,y-10,width-46,y-10)
    y-=34
line(c,y-6,"Invoice total",14,True)
c.drawRightString(width-48,y-6,f"INR {CASE['bill']:,.2f}")
c.showPage()
header(c,"Payment receipt","RCP-2048","08 Dec 2026, 09:48","3 / 3")
rows(c,[("Received from",CASE["member"]),("Invoice reference","INV-2048"),("Payment recorded","08 Dec 2026, 09:45 IST"),("Method","Card payment (simulated)"),("Hospital ledger reference","FIC-TXN-2048"),("Amount received",f"INR {CASE['receipt']:,.2f}"),("Invoice balance","INR 0.00"),("Recorded by","Lotus billing desk")])
c.save()
c=make("patient-identity-record.pdf","CL-2048 | Patient identity record")
header(c,"Patient identity record","PID-2048","06 Dec 2026, 09:10","1 / 1")
rows(c,[("Record type","Hospital registration extract"),("Registered name",CASE["member"]),("Registration time","06 Dec 2026, 09:05 IST"),("Local identity reference",CASE["identity_reference"]),("Linked claim",CASE["id"]),("Prepared by","Lotus admissions desk")])
line(c,295,"Registration note",14,True)
line(c,268,"This sample links a fictional patient registration to the claim file.")
line(c,246,"Present this page when the demo asks for the missing identity record.")
c.save()
