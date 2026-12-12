"""Fictional reimbursement cases. Only the interviewer produces speech."""

import hashlib
import logging
import os
import re
from typing import TypedDict

from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph
from openai import OpenAIError

from .records import CASE, LEGACY_SAMPLE, SAMPLE, identity_for

QUESTIONS = {
    "help": (
        "Can you choose Use sample ID to attach the fictional record?",
        "क्या आप नमूना आईडी जोड़ें बटन दबा सकते हैं?",
    ),
    "paused": (
        "Your packet is on hold. Would you like to send it when you are ready?",
        "आपकी फ़ाइल रोक दी गई है। जब आप तैयार हों, क्या आप इसे भेजना चाहेंगे?",
    ),
    "review": (
        "Some hospital records disagree. Can you ask the hospital desk to review the sample packet?",
        "अस्पताल के रिकॉर्ड मेल नहीं खाते। क्या आप अस्पताल से फ़ाइल की जाँच करवा सकते हैं?",
    ),
    "start": (
        "Which health insurance claim can I help you with?",
        "आप किस स्वास्थ्य बीमा दावे के बारे में पूछना चाहते हैं?",
    ),
    "upload": (
        "Your identity document is missing. Can you attach the sample ID for this claim?",
        "आपका पहचान दस्तावेज़ नहीं मिला। क्या आप इस दावे की नमूना आईडी संलग्न कर सकते हैं?",
    ),
    "mismatch": (
        "This file does not match the sample on record. Can you attach the matching sample ID?",
        "यह फ़ाइल रिकॉर्ड से मेल नहीं खाती। क्या आप सही नमूना आईडी संलग्न कर सकते हैं?",
    ),
    "consent": (
        "Your documents match. May I share your packet with the demo hospital and Paytm payout department for review?",
        "आपके दस्तावेज़ मेल खाते हैं। क्या मैं समीक्षा के लिए फ़ाइल डेमो अस्पताल और पेटीएम भुगतान विभाग को भेज दूँ?",
    ),
}


class State(TypedDict, total=False):
    packet_id: str
    attached: str
    identity_kind: str
    stage: str
    question: str
    steps: list[str]
    identity: bool
    verified: list[str]
    digest: str
    answer: str
    record: dict
    hospital_packet: dict
    approved: int
    payout: int


def fresh():
    return {
        "stage": "start",
        "question": "start",
        "steps": [],
        "identity": False,
        "approved": 0,
        "payout": 0,
    }


def retrieve(s):
    return {
        "record": s.get("record", CASE),
        "steps": ["retrieve"],
        "stage": "upload",
        "answer": "",
    }


def documents(s):
    case = s["record"]
    match = s.get("identity", False)
    if s.get("digest"):
        samples = (
            (identity_for(case),) if case.get("issued") else (SAMPLE, LEGACY_SAMPLE)
        )
        match = s["digest"] in {hashlib.sha256(data).hexdigest() for data in samples}
    verified = []
    for kind, record in case["records"].items():
        linked = (record["claim"], record["member"], record["hospital"]) == (
            case["id"],
            case["member"],
            case["hospital"],
        )
        amount_matches = (
            kind not in {"bill", "receipt"} or record["amount"] == case["bill"]
        )
        if linked and amount_matches:
            verified.append(kind)
    return {"identity": match, "verified": verified, "steps": ["retrieve", "documents"]}


def policy(s):
    available = set(s["verified"])
    if s["identity"]:
        available.add("identity")
    if set(s["record"]["hospital_policy"]["required"]) - available - {"identity"}:
        return {
            "stage": "review",
            "question": "review",
            "steps": [*s["steps"], "policy"],
        }
    complete = available.issuperset(s["record"]["hospital_policy"]["required"])
    question = "consent" if complete else ("mismatch" if s.get("digest") else "upload")
    return {
        "stage": "consent" if complete else "upload",
        "question": question,
        "steps": [*s["steps"], "policy"],
    }


def permission(answer):
    # Match the whole utterance so a qualified or negative reply never submits.
    value = " ".join(re.sub(r"[.,!?।]+", " ", answer.casefold()).split())
    english = r"(?:(?:yes|yeah|yep|okay|ok)(?: please)?(?: (?:go ahead|proceed|send it|share it|submit it|forward it))?|(?:please )?(?:go ahead|proceed|send it|share it|submit it|forward it))(?: please)?"
    hindi = r"(?:(?:जी )?(?:हाँ|हां|haan)(?: जी)?(?: (?:आगे बढ़ें|भेज दो|भेज दें|भेज दीजिए))?|(?:कृपया )?(?:आगे बढ़ें|भेज दो|भेज दें|भेज दीजिए))"
    return bool(re.fullmatch(english, value) or re.fullmatch(hindi, value))


def interview(s):
    answer = s.get("answer", "").casefold().strip(" .!?।")
    if s["stage"] == "consent" and answer in {
        "no",
        "no thanks",
        "later",
        "नहीं",
        "अभी नहीं",
    }:
        return {"question": "paused"}
    if s["stage"] == "upload" and answer:
        return {"question": "help"}
    if s["stage"] == "consent" and answer:
        return {"question": "consent"}
    return {"question": s["question"]}


def submit_packet(s):
    case = s["record"]
    packet = {
        "claim": case["id"],
        "hospital": case["hospital"],
        "documents": [*s["verified"], "identity"],
        "requested": case["bill"],
    }
    return {"hospital_packet": packet, "stage": "await_hospital", "question": ""}


def insurer(s):
    case = s["record"]
    amount = min(
        s["hospital_packet"]["requested"], case["receipt"], case["policy_limit"]
    )
    return {
        "approved": amount,
        "stage": "await_paytm",
        "steps": [*s["steps"], "hospital", "insurer"],
    }


def payout(s):
    rules = s["record"]["payout_policy"]
    if (rules["require_hospital_packet"] and not s.get("hospital_packet")) or (
        rules["require_insurer_approval"] and not s["approved"]
    ):
        raise ValueError("Incomplete payout packet")
    return {
        "stage": "complete",
        "question": "",
        "payout": s["approved"],
        "steps": [*s["steps"], "payout"],
    }


def route(s):
    if s["stage"] == "start":
        text = s.get("answer", "").casefold()
        if any(
            word in text
            for word in (
                "claim",
                "insurance",
                "pending",
                "reimburse",
                "payment",
                "documents",
                "status",
                "दाव",
                "क्लेम",
                "बीमा",
                "पेंडिंग",
                "भुगतान",
                "दस्तावेज",
                "2048",
            )
        ):
            return "retrieve"
        if os.getenv("CLAIMIT_LLM") and os.getenv("OPENAI_API_KEY"):
            try:
                model = ChatOpenAI(
                    model=os.environ["CLAIMIT_LLM"],
                    timeout=8,
                    max_retries=0,
                    temperature=0,
                )
                result = model.invoke(
                    [
                        (
                            "system",
                            "Classify the user's text. Return CLAIM for a health claim inquiry, otherwise OTHER.",
                        ),
                        ("human", text),
                    ]
                )
                if result.content.strip().upper() == "CLAIM":
                    return "retrieve"
            except (OpenAIError, ValueError, TypeError, AttributeError, TimeoutError):
                logging.getLogger(__name__).warning("Intake classification unavailable")
    if s["stage"] == "upload" and s.get("digest"):
        return "documents"
    if s["stage"] == "consent" and permission(s.get("answer", "")):
        return "submit_packet"
    return "interview"


builder = StateGraph(State)
for node in (retrieve, documents, policy, interview, submit_packet):
    builder.add_node(node.__name__, node)
builder.add_conditional_edges(
    START,
    route,
    {n: n for n in ("retrieve", "documents", "submit_packet", "interview")},
)
for source, target in [(retrieve, documents), (documents, policy), (policy, interview)]:
    builder.add_edge(source.__name__, target.__name__)
builder.add_edge("interview", END)
builder.add_edge("submit_packet", END)
graph = builder.compile()
