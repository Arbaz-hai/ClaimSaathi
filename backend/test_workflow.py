import hashlib
import unittest

from backend.workflow import SAMPLE, fresh, graph


class ClaimWorkflowTests(unittest.TestCase):
    def test_hindi_claim_waits_for_matching_document_and_permission(self):
        state = graph.invoke({**fresh(), "answer": "मेरा बीमा दावा लंबित है"})
        self.assertEqual(state["question"], "upload")
        state = graph.invoke({**state, "digest": "mismatch"})
        self.assertEqual(state["question"], "mismatch")
        state = graph.invoke({**state, "digest": hashlib.sha256(SAMPLE).hexdigest()})
        self.assertEqual(state["question"], "consent")
        state = graph.invoke({**state, "answer": "नहीं"})
        self.assertEqual(state["question"], "paused")
        self.assertEqual(state["payout"], 0)
        state = graph.invoke({**state, "answer": "हाँ"})
        self.assertEqual(state["stage"], "await_hospital")
        self.assertEqual(state["hospital_packet"]["claim"], "CL-2048")
        self.assertEqual(state["payout"], 0)

    def test_inconsistent_hospital_record_blocks_submission(self):
        state = graph.invoke({**fresh(), "answer": "pending insurance"})
        records = dict(state["record"]["records"])
        records["receipt"] = {**records["receipt"], "amount": 200}
        state["record"] = {**state["record"], "records": records}
        state = graph.invoke({**state, "digest": hashlib.sha256(SAMPLE).hexdigest()})
        self.assertEqual(state["stage"], "review")
        self.assertEqual(graph.invoke({**state, "answer": "yes"})["payout"], 0)

    def test_spoken_permission_after_upload(self):
        state = graph.invoke({**fresh(), "answer": "pending claim"})
        state = graph.invoke({**state, "digest": hashlib.sha256(SAMPLE).hexdigest()})
        for answer in ("Yes, please go ahead.", "हाँ, भेज दीजिए।"):
            self.assertEqual(
                graph.invoke({**state, "answer": answer})["stage"], "await_hospital"
            )
        for answer in ("yes, but wait", "don't send it", "अभी नहीं"):
            self.assertEqual(
                graph.invoke({**state, "answer": answer})["stage"], "consent"
            )
