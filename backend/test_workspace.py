"""Exercise real HTTP forms, independent cookies and temporary SQLite storage."""

import os
import re
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend import access, register
from backend.api import app
from backend.records import MEMBERS

DESK = "/workspace/staff/desk"
PACKETS = "/workspace/staff/packets"


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(register, "DB", Path(folder) / "test.sqlite"))
        self.enterContext(
            patch.dict(
                os.environ,
                CLAIMIT_HOSPITAL_PASSWORD="local-h",
                CLAIMIT_PAYTM_PASSWORD="local-p",
                CLAIMIT_LLM="",
            )
        )
        self.patient = self.enterContext(TestClient(app))
        self.patient.post("/workspace/session")
        self.other = self.enterContext(TestClient(app))
        self.other.post("/workspace/session")
        self.hospital = self.staff("hospital", "local-h")
        self.paytm = self.staff("paytm", "local-p")

    def staff(self, role, password):
        client = self.enterContext(TestClient(app))
        res = client.post(
            "/workspace/staff/login", json={"role": role, "password": password}
        )
        self.assertEqual(res.status_code, 200)
        return client

    def state(self):
        return self.patient.post("/workspace/session").json()

    def issue(self, member=MEMBERS[0], amount=42500):
        response = self.hospital.post(
            DESK + "/create", data={"member": member, "amount": amount}
        )
        self.assertEqual(response.status_code, 200)
        return re.search(r"<code>([A-F0-9-]+)</code>", response.text)[1]

    def redeem(self, client, code):
        return client.post(
            "/patient/access",
            data={"revision": 0, "code": code},
            follow_redirects=False,
        )

    def turn(self, answer):
        res = self.patient.post(
            "/workspace/turn",
            json={"revision": self.state()["revision"], "answer": answer},
        )
        self.assertEqual(res.status_code, 200)
        return res.json()

    def upload(self):
        data = self.patient.get("/workspace/sample").content
        url = f"/workspace/document?revision={self.state()['revision']}"
        first = self.patient.post(url, content=data).json()
        self.assertEqual(first["stage"], "consent")
        self.assertEqual(first, self.patient.post(url, content=data).json())
        return data

    def packet(self, ref, client):
        inbox = client.get(PACKETS).json()
        return next(p for p in inbox["packets"] if p["id"] == ref)

    def act(self, ref, role, action="approve"):
        client = getattr(self, role)
        version = self.packet(ref, client)["version"]
        res = client.post(
            f"{DESK}/review/{ref}",
            data={"department": role, "version": version, "action": action},
            follow_redirects=False,
        )
        self.assertEqual(res.status_code, 303, res.text[:100])

    def test_stale_claim_code_form_preserves_invite_and_correct_amount(self):
        code = self.issue(amount=250000)
        self.turn("pending claim")
        self.assertIn("Case changed", self.redeem(self.patient, code).text)
        self.assertEqual(self.redeem(self.other, code).status_code, 303)
        self.assertIn("₹2,50,000", self.other.get("/patient/desk").text)

    def test_hospital_only_issues_codes_and_expiry_is_enforced(self):
        data = {"member": MEMBERS[1], "amount": 23456}
        self.assertEqual(
            self.patient.post(DESK + "/create", data=data).status_code, 401
        )
        self.assertEqual(self.paytm.post(DESK + "/create", data=data).status_code, 403)
        with patch("backend.access.time.time", return_value=1000):
            expired = access.issue(MEMBERS[0], 100)
        self.assertIn("expired", self.redeem(self.patient, expired).text)
        self.assertEqual(self.state()["stage"], "start")

    def test_one_time_code_can_be_claimed_only_once_even_concurrently(self):
        code = self.issue()
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(
                pool.map(lambda c: self.redeem(c, code), (self.patient, self.other))
            )
        self.assertEqual(sum(r.status_code == 303 for r in responses), 1)
        self.assertEqual(sum("already used" in r.text for r in responses), 1)

    def test_two_patients_get_different_files_and_only_share_after_consent(self):
        self.assertEqual(
            self.redeem(self.patient, self.issue().lower()).status_code, 303
        )
        self.assertEqual(
            self.redeem(self.other, self.issue(MEMBERS[1])).status_code, 303
        )
        a = self.patient.get("/patient/medical").content
        b = self.other.get("/patient/medical").content
        self.assertTrue(a.startswith(b"%PDF"))
        self.assertNotEqual(a, b)
        wrong = self.other.get("/workspace/sample").content
        self.assertEqual(
            self.patient.post("/workspace/document?revision=1", content=wrong).json()[
                "question"
            ],
            "mismatch",
        )
        self.assertEqual(self.patient.get("/patient/identity").status_code, 404)
        identity = self.upload()
        self.assertNotEqual(identity, wrong)
        self.assertEqual(self.turn("no")["question"], "paused")
        self.assertNotIn(MEMBERS[0], self.paytm.get(PACKETS).text)
        ref = self.turn("हाँ")["packet_id"]
        path = f"{PACKETS}/{ref}/files/"
        self.assertEqual(self.other.get(path + "identity").status_code, 401)
        for client in [self.hospital, self.paytm]:
            self.assertEqual(self.packet(ref, client)["patient"]["member"], MEMBERS[0])
            self.assertEqual(client.get(path + "identity").content, identity)
            self.assertEqual(client.get(path + "medical").content, a)
        self.act(ref, "hospital")
        self.assertEqual(self.patient.get("/patient/statement").status_code, 404)
        self.act(ref, "paytm")
        pdf = self.patient.get("/patient/statement").content
        self.assertTrue(pdf.startswith(b"%PDF"))
        self.assertEqual(pdf, self.paytm.get(path + "statement").content)
        self.assertEqual(self.other.get("/patient/statement").status_code, 404)
        self.assertEqual(self.state()["payout"], 42500)
        self.patient.post(
            "/workspace/reset", params={"revision": self.state()["revision"]}
        )
        self.assertEqual(self.state()["stage"], "start")
        self.assertEqual(self.paytm.get(path + "medical").content, a)

    def test_corrections_retain_history_and_block_early_or_stale_approval(self):
        self.turn("pending claim")
        self.upload()
        ref = self.turn("yes")["packet_id"]
        url = f"{PACKETS}/{ref}/review"
        self.assertEqual(self.paytm.post(url).status_code, 409)
        old = self.packet(ref, self.hospital)["version"]
        self.act(ref, "hospital", "identity_requested")
        self.assertFalse(self.state()["identity"])
        self.assertEqual(
            self.patient.post(
                "/workspace/reset", params={"revision": self.state()["revision"]}
            ).status_code,
            409,
        )
        self.upload()
        self.assertEqual(self.turn("yes")["packet_id"], ref)
        self.assertEqual(
            self.hospital.post(url, params={"version": old}).status_code, 409
        )
        self.assertEqual(self.hospital.post(url).status_code, 409)
        self.act(ref, "hospital", "consent_requested")
        self.assertEqual(self.state()["question"], "consent")
        self.turn("yes")
        self.act(ref, "hospital")
        self.act(ref, "paytm", "recheck")
        self.assertEqual(self.state()["approved"], 0)
        self.act(ref, "hospital")
        self.act(ref, "paytm")
        paid = self.state()
        self.assertEqual(paid["payout"], 80000)
        self.assertEqual(
            [item["kind"] for item in paid["history"]],
            [
                "attached",
                "received",
                "identity_requested",
                "attached",
                "resubmitted",
                "consent_requested",
                "resubmitted",
                "hospital",
                "recheck",
                "hospital",
                "paytm",
            ],
        )
        self.paytm.post(url)
        self.assertEqual(self.state(), paid)
