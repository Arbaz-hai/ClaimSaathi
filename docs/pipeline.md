# How a claim moves through ClaimIT

[Project overview](../README.md) · [State transitions](#state-transitions) · [Reviewer handoff](#reviewer-handoff) · [Corrections](#corrections-and-resubmission) · [Storage](#storage-and-consistency) · [API](#http-reference) · [Verification](#reproduce-the-evidence)

A patient wants to know why a reimbursement is pending. This guide traces two fictional cases from the first question to the settlement PDF.

| Case | Entry | What the walkthrough demonstrates |
| --- | --- | --- |
| Ananya Rao · ₹80,000 | Built-in example `CL-2048` | Missing ID, permission to share, hospital approval and payout confirmation |
| Maya Kapoor · ₹61,470 | Hospital-issued code | Incorrect file, resubmission, another hospital review and final settlement |

A **claim reference** identifies the case. A **packet ID** identifies a particular submission shared with both reviewers. Several browser sessions can try `CL-2048`, so use the packet ID to find the exact submission in a busy inbox.

![Claim pipeline with decisions and exception paths](images/claim-pipeline.svg)

## Intake and language

1. **Resume a browser session.** The server reads the HTTP-only `claim_workspace` cookie and looks up a revision and JSON state in SQLite. A new session starts with zero approved and zero paid.
2. **Choose a case.** A pending-claim question retrieves the built-in example. Alternatively, a hospital reviewer selects a fictional patient and amount. The server creates a case reference, records and a single-use code. The patient enters that code on the claim desk. The claim reference alone grants no access.
3. **Record or type.** The browser limits microphone capture to 30 seconds. The voice endpoint accepts up to 4 MiB, runs faster-whisper locally on CPU with INT8 computation and voice activity detection, and returns editable text. Recording alone never submits a turn.
4. **Send the answer.** The browser posts the reviewed answer with the current revision. English and Hindi select the displayed question and speech language. Playback uses browser speech synthesis with bundled Hindi audio if a Hindi voice is unavailable.
5. **Classify the opening question.** A small set of English and Hindi terms handles common questions. With both model settings enabled, LangChain can send an unfamiliar initial phrase to the configured model for a `CLAIM` or `OTHER` classification. Without a positive match the interviewer stays at intake.

Only the opening classification can call the optional chat model. The patient chooses what to submit. The reviewer actions and amount calculation use server-side rules.

[Browser recording](../backend/static/voice.js) · [Voice endpoint](../backend/api.py) · [Access codes](../backend/access.py) · [Hindi prompts](../public/audio/hi)

## LangGraph execution

Each patient turn invokes the compiled [state graph](../backend/workflow.py). A question ends that invocation. SQLite holds the state while the app waits for the next user action. The two reviewers work through [staff routes](../backend/staff.py) outside the graph.

```mermaid
flowchart TD
    A["Patient turn and current revision"] --> B{"Route by stage and input"}
    B -->|Claim inquiry| C["retrieve"]
    B -->|ID fingerprint| D["documents"]
    B -->|Other answer| F["interview"]
    C --> D
    D --> E["policy"]
    E --> F
    F --> G["Save next question and wait"]
    B -->|Explicit consent| H["submit_packet"]
    H --> I["Store packet and update both inboxes"]
    I --> J["Wait for hospital action"]
```

| Node | Inputs and decision | Output |
| --- | --- | --- |
| `retrieve` | Use the redeemed case or the built-in fixture. Clear the opening answer so it cannot count as consent. | Current record and retrieval step |
| `documents` | Compare record references, names, hospital and amounts. Compare an ID digest only when supplied. | Verified record names and identity match |
| `policy` | Compare verified records with the case’s required list. Distinguish missing identity from inconsistent hospital records. | Upload, manual review or consent |
| `interview` | Select one question. A negative response keeps sharing on hold. An unrelated response cannot grant consent. | A question code such as `mismatch`, `paused` or `consent` |
| `submit_packet` | Build a packet only when the current stage is consent and the full reply matches an accepted affirmative phrase. | Claim reference, hospital, document names and requested amount |

### What the document check proves

The [fictional H-2 policy](../backend/case.json) requires the bill, receipt, discharge summary and identity record. The first three are structured case data. The demo compares those fields and serves matching PDF views. It does not extract medical facts from an arbitrary PDF.

| Evidence | Check | If it fails |
| --- | --- | --- |
| Bill | Claim, member, hospital and amount match the case | Block sharing and ask for record review |
| Receipt | Same identifiers and billed amount | Block sharing and ask for record review |
| Discharge | Same claim, member and hospital | Block sharing and ask for record review |
| Identity | SHA-256 digest matches this case's sample, up to 64 KiB | Keep the patient at upload and ask for the correct file |

The built-in example also accepts its legacy text fixture. A hospital-created case accepts only its generated ID. The document check demonstrates exact sample matching. It cannot establish the authenticity of a real identity card, diagnose fraud or validate a clinical record. Staff receive the known fixture or a regenerated PDF. The upload bytes and voice recordings are not stored in the claim tables.

## State transitions

```mermaid
stateDiagram-v2
    [*] --> start
    start --> upload : Example or redeemed code
    start --> review : Inconsistent records
    upload --> review : Hospital record mismatch
    upload --> upload : Wrong ID
    upload --> consent : Matching ID
    consent --> consent : Pause or unclear answer
    consent --> await_hospital : Share or resubmit
    await_hospital --> upload : Fresh ID requested
    await_hospital --> consent : Renew consent
    await_hospital --> await_paytm : Hospital approves
    await_paytm --> await_hospital : Recheck
    await_paytm --> complete : Payout confirmed
    complete --> start : Restart example
```

| Stored stage | Who can advance it | Visible behavior |
| --- | --- | --- |
| `start` | Patient | Ask about the example or enter a one-time code. |
| `upload` | Patient | Attach a sample directly or choose the downloaded file. A mismatch stays here. |
| `review` | Case maintainer | Inconsistent hospital data blocks submission. The demo has no in-app editor for the source records. |
| `consent` | Patient | A clear yes shares the packet. A refusal pauses sharing. A qualified answer asks again. |
| `await_hospital` | Hospital | Review files, request a fresh ID, request permission again or approve. |
| `await_paytm` | Payout desk | Confirm the simulated amount or send the case back to the hospital. |
| `complete` | Patient can start another example | All three desks can download the summary. The completed packet stays in staff history. |

Examples of accepted replies include “Yes, please go ahead” and “हाँ, भेज दीजिए।” The phrase “yes, but wait” remains at consent. The [consent tests](../backend/test_workflow.py) cover both languages.

## Reviewer handoff

```mermaid
sequenceDiagram
    participant P as Patient
    participant A as FastAPI
    participant S as SQLite
    participant H as Hospital
    participant Y as Payout desk
    P->>A: Share verified packet with revision
    A->>S: Save snapshot, events and patient revision
    H->>A: Poll staff progress
    A-->>H: New packet ready for review
    Y->>A: Poll staff progress
    A-->>Y: Packet visible, approval pending
    H->>A: Approve with packet version
    A->>S: Save approval and new patient stage
    Y->>A: Read current packet version
    alt Payout requests recheck
        Y->>A: Request second hospital review
        A->>S: Clear current approval and log recheck
        H->>A: Review and approve again
        A->>S: Record new hospital decision
    end
    Y->>A: Confirm current approved packet
    A->>S: Store amount and closing event together
    P->>A: Poll patient revision
    A-->>P: Settled status and PDF link
```

### Visibility and permission

| Action | Patient | Hospital | Payout desk |
| --- | --- | --- | --- |
| Create a code | — | Yes | — |
| Redeem a code and attach an ID | Own session | — | — |
| Share the packet | Explicit consent | — | — |
| View shared files | Own case | All shared demo packets | All shared demo packets |
| Request a new ID or new consent | — | During hospital review | — |
| Approve the hospital packet | — | During hospital review | — |
| Request another hospital review | — | — | During payout review |
| Confirm the simulated settlement | — | — | After current hospital approval |

The two department accounts are shared demo roles. A staff login issues a separate cookie scoped to `/workspace/staff` for eight hours. Switching roles invalidates the previous login for that browser profile. Seeded packet `EXAMPLE-2048` has no active patient session, so reviewers can inspect and approve it but cannot request patient corrections.

### Amount calculation

The hospital approval invokes the Python insurer rule. The sample P-4 payout policy requires both a hospital packet and a positive approved amount. The payout desk cannot override that amount.

```text
requested amount      INR    80,000
receipt amount        INR    80,000
policy limit          INR  5,00,000
approved amount       min(requested, receipt, limit) = INR 80,000
before confirmation   INR         0 paid
after confirmation    INR    80,000 simulated
```

The [settlement PDF](settlement-example.pdf) includes the packet ID and both decision times. No external payment or insurance request runs.

## Corrections and resubmission

The original packet ID survives every correction. The reviewer sees the latest state and the earlier event history together.

| Request | What changes | What unlocks the next step |
| --- | --- | --- |
| Hospital requests fresh ID | Clear the current identity match and attachment state. Return to upload. | Patient attaches the matching sample and agrees to share again. |
| Hospital requests consent | Keep the matching ID and return to consent. | Patient gives a new affirmative answer. |
| Payout desk requests recheck | Clear the current hospital approval and reset the approved amount to zero. | Hospital approves the new version. Payout review then resumes. |

![Hospital reviewer selecting a fresh identity request](images/hospital-correction.png)

The mobile test uses Maya Kapoor’s ₹61,470 bill. First it uploads the built-in case's ID and checks that the app flags the mismatch. It then shares the correct sample, handles the hospital's request, resubmits, and exercises the payout recheck.

| Wrong file | Hospital requests an update | Same packet after both reviews |
| --- | --- | --- |
| <img src="images/mobile-mismatch.png" width="245" alt="The uploaded identity record does not match Maya’s case"> | <img src="images/mobile-correction.png" width="245" alt="Hospital request for a fresh identity record"> | <img src="images/mobile-settled.png" width="245" alt="Maya’s complete history and simulated settlement of ₹61,470"> |

The event log for this run reads from left to right. A separate denied upload appears in the patient UI before sharing and does not create a staff event.

```text
attached → received → identity_requested → attached → resubmitted
         → hospital → recheck → hospital → paytm
```

## Storage and consistency

[SQLite schema and queries](../backend/register.py) · [Patient updates](../backend/api.py) · [Staff transactions](../backend/staff.py)

| Table | Purpose |
| --- | --- |
| `sessions` | Patient session ID, current revision and serialized workflow state |
| `invites` | Hashed code, fictional case JSON and expiry. Successful redemption consumes the row. |
| `staff_logins` | Hashed login token, role and expiration |
| `shared_packets` | Packet ID, attachment type and timestamps for receipt, hospital approval and payout |
| `packet_records` | Snapshot of the structured case used to serve the same files after the patient restarts |
| `packet_events` | Ordered events with a sequence, packet ID, event kind and timestamp |
| `settlements` | One confirmed amount per packet ID |

### What prevents conflicting decisions?

- **Two patients try one code.** Redemption opens an immediate transaction and checks the session revision, current stage and expiry before updating the session and deleting the code. Only the first successful transaction can consume it.
- **A patient submits an old form.** An update must match both session ID and revision. A failed update rolls the packet write back. A repeated identical upload immediately after acceptance can return the existing consent state.
- **A reviewer leaves an old tab open.** Review forms include the acting department and the latest packet event sequence. A changed role, stale version or incorrect queue stops a new decision. The compatibility JSON approval route requires a version after resubmission or recheck.
- **A reviewer double-clicks.** A repeated approval already recorded for that role returns success without a second settlement. The settlement table also uses packet ID as its primary key.
- **The service restarts.** Startup creates missing tables and reconstructs earlier events for legacy packets without history. Event order uses sequence numbers. Screens display local India Standard Time.

### How notifications work

The [browser update script](../backend/static/updates.js) checks visible staff desks and waiting patient pages every 2.5 seconds. Patient pages compare a revision. Staff compare the signed-in role and latest event sequence. The inbox derives its actionable items from the current packet state.

A changed version refreshes the selected case. Search focus and open dialogs defer the refresh so an update cannot interrupt the reviewer. Hidden tabs check again when visible. Network failures show a reconnecting indicator. Notifications appear in the app only.

## HTTP reference

[Page handlers](../backend/pages.py) · [Patient API](../backend/api.py) · [Department API](../backend/staff.py)

These routes use cookies. Keep one cookie jar per browser profile. HTML forms redirect after a successful action and may render an error in the page. The JSON routes return HTTP errors directly.

| Method and path | Purpose |
| --- | --- |
| `POST /workspace/session` | Create or resume a patient session and read the latest revision. |
| `POST /workspace/voice?language=hi` | Send raw audio bytes. Returns text for review. Use `en` for English. |
| `POST /workspace/turn` | Submit JSON with `revision` and `answer`. |
| `GET /workspace/sample` | Download the active case’s sample ID. |
| `POST /workspace/document?revision=N` | Send the exact sample bytes with the current revision. |
| `POST /patient/access` | Submit the one-time code, revision and language as a form. |
| `GET /workspace/progress` | Read the patient revision. |
| `POST /workspace/staff/login` | Submit JSON with role and password for a demo department. |
| `POST /workspace/staff/desk/create` | Hospital-only form to issue a code for a fictional patient and amount. |
| `GET /workspace/staff/packets` | Read the signed-in role, packet list, queue states, versions and notifications. |
| `GET /workspace/staff/progress` | Read the staff role and latest event sequence as a version string. |
| `POST /workspace/staff/desk/review/{packet}` | Submit department, version and an approval or correction action as a form. |
| `POST /workspace/staff/packets/{packet}/review?version=N` | Approve as the authenticated reviewer. |
| `GET /workspace/staff/packets/{packet}/files/{kind}` | Fetch `medical`, `identity` or the completed `statement`. |
| `GET /patient/statement` | Download a summary only after the current patient case has settled. |

### Trace a new patient session

With the [local server running](../README.md#run-locally), run this Python example from the development environment. It stops before consent and creates no staff packet.

```python
import httpx

with httpx.Client(base_url="http://127.0.0.1:8000") as client:
    initial = client.post("/workspace/session").raise_for_status().json()
    question = client.post(
        "/workspace/turn",
        json={"revision": initial["revision"], "answer": "My claim is pending"},
    ).raise_for_status().json()
    assert question["stage"] == "upload"
    sample = client.get("/workspace/sample").raise_for_status().content
    result = client.post(
        "/workspace/document",
        params={"revision": question["revision"]},
        content=sample,
    ).raise_for_status().json()
    assert result["stage"] == "consent"
    print(result["case"]["id"], result["stage"], result["payout"])
```

Expected output is `CL-2048 consent 0`. A mismatch is a valid workflow response with a follow-up question. An early payout is a conflict and returns HTTP 409.

## Reproduce the evidence

Run [the test commands](../README.md#run-the-checks) with a temporary database. To inspect a failure, compare the patient revision, current packet version, next reviewer and ordered event history.

| Evidence | Reproduction |
| --- | --- |
| Hindi and English consent, inconsistent records | [Graph tests](../backend/test_workflow.py) |
| Expired and reused codes, isolated case files, stale decisions and repeated confirmation | [HTTP tests](../backend/test_workspace.py) |
| Three browser sessions, two live inboxes, incorrect upload, correction, recheck and PDF | [Playwright walkthrough](../scripts/check_journey.py) |

The tests exercise fictional cases and local policies. Real deployments would need individual identities, case-level access controls, recovery for lost sessions, retention and audit controls, secure document verification and authorized provider integrations. No production readiness or real-world fraud-detection accuracy is claimed.
