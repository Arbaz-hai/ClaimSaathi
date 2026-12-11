# ClaimSaathi · ClaimIT

ClaimIT helps a patient answer “Why is my health insurance claim pending?” in English or Hindi. In the included case, Ananya Rao has an ₹80,000 hospital bill and one missing identity document. The voice assistant asks for the document, checks it against the sample on record, and asks permission to forward the packet. The hospital and payout desks then take turns acting on the same case.

![Patient desk showing the missing identity document and current agent activity](docs/images/patient-desk.png)

## Run the demo

Use Python 3.11. From the repository root, run the commands for your platform.

**Windows PowerShell**

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python run.py
```

**macOS or Linux**

```sh
python3.11 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python run.py
```

One Python process serves the interface, JSON endpoints, audio, and documents on port 8000. The typed walkthrough runs without credentials or a model download. For voice input, allow microphone access. The first transcription downloads the multilingual Whisper model unless a local model directory is configured.

| Desk | Entry point | Local demo sign-in |
| --- | --- | --- |
| Patient | [Open patient desk](http://127.0.0.1:8000/patient/desk) | A browser cookie resumes the case |
| Hospital administration | [Open department sign-in](http://127.0.0.1:8000/departments) | Select Hospital administration and enter `HospitalDemo2048` |
| Paytm payout department | [Open department sign-in](http://127.0.0.1:8000/departments) | Select Paytm payout department and enter `PaytmDemo2048` |

These links open the server on your own machine. Use separate browser profiles to watch both department accounts at once, or sign out before switching departments. People, policies, identity records and payouts in this walkthrough are fictional.

## Walk through claim CL-2048

![Six-step pipeline from intake and document checks through hospital approval to payout confirmation](docs/images/claim-pipeline.svg)

1. **Ask about the claim.** Select the example prompt or record “My health insurance claim is pending.” For Hindi, select हिन्दी and say “मेरा स्वास्थ्य बीमा दावा लंबित है।” Review the transcript and send it.
2. **Resolve the missing document.** The bill, payment receipt and discharge summary are already on file. Choose **Get sample ID**, then select that downloaded PDF in the upload field. Selecting the hospital bill instead produces a correction question.
3. **Give permission to share.** Choose **Yes, forward the demo packet** or send an affirmative answer. Each department receives an in-app notification with the same packet ID. The patient sees that hospital approval is pending.
4. **Review at the hospital.** Open the new packet from the notification and inspect the PDFs. Choose **Approve and forward to Paytm**. This records the hospital timestamp and calculates the simulated insurer-approved amount.
5. **Confirm at the payout desk.** Open the notification marked **ready for payout review** and choose **Confirm simulated payout**. The patient desk displays the settlement when it next checks for updates.

**Hospital inbox.** The selected packet links to the same identity record and clinical documents the payout reviewer receives.

![Hospital administrator reviewing the submitted packet and its notification](docs/images/hospital-inbox.png)

**Payout desk.** The hospital timestamp establishes when the packet became eligible for payout confirmation. Department history uses India Standard Time.

![Payout desk after hospital approval, with the handoff notification and packet history](docs/images/payout-review.png)

## Architecture

![Architecture diagram showing the three browser desks, FastAPI, Whisper, claim workflow, and storage](docs/images/architecture.svg)

| Component | Responsibility | Implementation |
| --- | --- | --- |
| Browser desks | Server-rendered HTML forms for intake, upload, sign-in and review. A small script records microphone audio. Open staff desks and waiting patients poll for updates every 2.5 seconds. | [Pages](backend/pages.py), [templates](backend/templates), [browser scripts](backend/static) |
| Patient API | Creates cookie-scoped sessions, transcribes audio, runs the graph for each patient turn and checks the submitted revision before persisting a change. | [Patient endpoints](backend/api.py) |
| LangGraph | Routes intake to case retrieval, record comparison, policy checks and the interviewer. Explicit consent creates the hospital packet and pauses the patient flow for staff action. | [Workflow](backend/workflow.py) |
| Department service | Authenticates the selected department, builds its inbox from persisted packet state, serves protected packet files and enforces review order. Hospital and payout actions update the patient session and packet together in a SQLite transaction. | [Department endpoints](backend/staff.py) |
| Case and evidence | A JSON fixture defines the patient, required records, bill and policy limit. Bundled PDFs provide the documents shown in the walkthrough. | [Case fixture](backend/case.json), [sample documents](output/pdf) |

### Voice, document review and model boundaries

Whisper runs locally on CPU through `faster-whisper`. A recording lasts up to 30 seconds. The API accepts up to 4 MiB of audio and returns an editable transcript. Browser speech synthesis reads questions aloud, with bundled Hindi question audio for devices without a Hindi voice. The typed interface reaches the same workflow as speech.

The document agent compares the case ID, patient, hospital and amounts across the seeded records. For an identity upload it compares file bytes by SHA-256 against the known sample PDF or the earlier sample text format. This demonstrates record matching for the fixture. It cannot establish the authenticity of an arbitrary patient document.

Most turns and all monetary decisions use Python rules. An optional LangChain chat model can classify an unfamiliar intake phrase. When enabled, that text is sent to the configured OpenAI model. The hospital and payout actions still require their respective department accounts.

## Verified result

The screenshots above and below came from one browser walkthrough using three separate sessions and an isolated database. The fixture had an ₹80,000 bill, an ₹80,000 receipt and a ₹5,00,000 policy limit. The simulated insurer approved the lowest of those amounts.

| Check | Observed result |
| --- | --- |
| Patient shared the packet | Both desks received a notification. Patient payout was ₹0. |
| Payout desk attempted confirmation before hospital approval | The control was disabled and the backend returned HTTP 409. |
| Hospital approved the packet | The patient saw the Paytm review status. The payout desk received an actionable notification. |
| Paytm confirmed | The patient saw the completed ₹80,000 simulated payout. |
| Paytm repeated the same confirmation | The patient revision stayed unchanged. |

![Patient result showing the completed claim, shared packet reference and ₹80,000 simulated payout](docs/images/settled-claim.png)

## Configuration and storage

Set environment variables in the shell that starts Python. Restart the server to apply changes.

| Variable | Default or behavior |
| --- | --- |
| `CLAIMIT_DB` | SQLite path, defaults to `data/workspace.sqlite`. The database stores patient sessions, packet timestamps and staff login sessions. |
| `CLAIMIT_WHISPER_MODEL` | Defaults to `base`. Use a local faster-whisper model directory for offline transcription. |
| `CLAIMIT_LLM` and `OPENAI_API_KEY` | Set both to enable optional intake classification. |
| `CLAIMIT_HOSPITAL_PASSWORD`, `CLAIMIT_PAYTM_PASSWORD` | Override the local demo passwords. Staff sessions expire after eight hours. |

The bundled PDFs are ready to use. To regenerate them, install `reportlab` in the virtual environment and run `python scripts/generate_patient_records.py` from the repository root. Session databases and environment secrets belong in the local workspace.

## Verification and troubleshooting

Run the workflow regression tests from the activated virtual environment:

```sh
python -m unittest backend.test_workflow
```

| Symptom | What to check |
| --- | --- |
| The assistant asks for identity again | Upload the file from **Get sample ID**. After the acceptance message, send consent to move the case forward. |
| No actionable payout notification | Check that the patient shared the packet, then use the hospital account to approve that packet ID. |
| The microphone produces no transcript | Allow microphone access on localhost, speak, stop recording, and check that the Python process can load the Whisper model. Typed answers are available while diagnosing audio. |
| The department shown in another tab changed | Department tabs in a browser profile share the staff login cookie. Use separate profiles for simultaneous reviewers. |

For the earlier Next.js and Sarvam prototype, its architecture and its original demo instructions are preserved in the [previous version’s README](https://github.com/Arbaz-hai/ClaimSaathi/blob/eeb3831/README.md).
