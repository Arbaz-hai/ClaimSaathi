<div align="center">

# ClaimSaathi · ClaimIT

**A bilingual health insurance claim assistant with two human review steps**

[Try it locally](#run-locally) · [Product tour](#product-tour) · [Pipeline](docs/pipeline.md) · [Architecture](#architecture) · [Test results](#verified-results)

</div>

![ClaimIT home screen with English and Hindi voice and text intake](docs/images/home.png)

> “My health insurance claim is pending.”<br>
> “मेरा स्वास्थ्य बीमा दावा लंबित है।”

Ananya's ₹80,000 claim is waiting for one identity record. ClaimIT shows her which documents are already on file, asks for the missing one and waits for permission to share. She can then follow the hospital review, see who needs to act and download a dated summary after the payout desk confirms.

**Local simulation.** All patients, policies and payments are fictional. Use the supplied samples only. This independent project has no live connection to Paytm, a hospital, an insurer or an identity service.

## Product tour

### One question at a time

Choose **Start speaking** or **Type instead**. Whisper transcribes speech locally. The patient can edit the transcript before sending it. English and Hindi use the same claim state, so switching languages keeps the current step.

![Patient desk showing the missing ID, three existing documents and the four stages of review](docs/images/patient-desk.png)

<details>
<summary><strong>See the mobile home screen and Hindi patient desk</strong></summary>

| Mobile home | Hindi patient desk |
| --- | --- |
| <img width="310" src="docs/images/mobile.png" alt="Voice and text entry on a phone"> | <img width="310" src="docs/images/hindi.png" alt="ClaimIT in Hindi with the suggested claim question"> |

</details>

### Two reviewers, one packet

After consent, both desks see the same packet ID and documents. The hospital can request a correction or approve and forward. The payout desk can confirm only after hospital approval. Open either screenshot for the full view.

| Hospital inbox | Payout review |
| --- | --- |
| [![Hospital reviewer with the shared documents and approval controls](docs/images/hospital-inbox.png)](docs/images/hospital-inbox.png) | [![Paytm reviewer with the approval timestamp and confirmation control](docs/images/payout-review.png)](docs/images/payout-review.png) |
| Find a case by name or reference, inspect the PDFs and approve or request an update. | Check the hospital decision, request another review or confirm the simulated settlement. |

### When a claim needs correction

Maya's ₹61,470 walkthrough shows what happens after an incorrect upload. Her hospital requests a fresh ID. After she resubmits, the payout desk asks the hospital for a second review. The original packet ID stays in the timeline.

[![Hospital inbox for Maya Kapoor showing a second review request, earlier approval and resubmission](docs/images/hospital-recheck.png)](docs/images/hospital-recheck.png)

[See the correction request](docs/images/hospital-correction.png) · [Patient response](docs/images/mobile-correction.png) · [Final mobile timeline](docs/images/mobile-settled.png)

## Claim pipeline

![From bilingual intake to document checks, consent, hospital approval, payout review and the final PDF, including correction paths](docs/images/claim-pipeline.svg)

The patient workflow runs through LangGraph. Python rules check the case records and the sample ID. Staff actions resume the case through authenticated FastAPI routes. The optional language model can classify unfamiliar opening questions. The hospital and payout decisions stay with the two human reviewers.

**[Read the full pipeline guide →](docs/pipeline.md)**

Follow a claim through the graph, state transitions, policy rules, database writes, notifications, API calls and recovery paths.

## Architecture

![Three browser desks share a FastAPI service with voice processing, LangGraph, review transactions, SQLite and PDF generation](docs/images/architecture.svg)

| Component | Responsibility |
| --- | --- |
| [FastAPI and Jinja](backend/pages.py) | Render the patient and staff desks. Handle form submissions and downloads. |
| [Voice and patient API](backend/api.py) | Transcribe audio with faster-whisper on CPU, maintain the patient session and reject stale updates. |
| [Claim workflow](backend/workflow.py) | Route patient answers, check records, ask follow-up questions and calculate the simulated approved amount. |
| [Access codes](backend/access.py) | Issue temporary codes for fictional cases and redeem each code once. |
| [Staff review](backend/staff.py) | Authenticate roles, choose the next reviewer and apply approvals or corrections. |
| [SQLite register](backend/register.py) | Store packet snapshots, settlement amounts and ordered events. |
| [Case documents](backend/records.py) | Generate case-specific identity, discharge, billing, receipt and settlement PDFs with ReportLab. |

## Run locally

Use **Python 3.11** from the repository root. The typed walkthrough needs no API key or model download. Voice intake downloads the multilingual Whisper model on first use unless a local model directory is configured.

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

Open [ClaimIT on localhost](http://127.0.0.1:8000/). The same Python process serves all three desks.

| Workspace | Local demo access |
| --- | --- |
| [Patient](http://127.0.0.1:8000/patient/desk) | Open the example or enter a code issued by the hospital. |
| [Hospital administration](http://127.0.0.1:8000/departments) | Select **Hospital administration** and enter `HospitalDemo2048`. |
| [Paytm payout department](http://127.0.0.1:8000/departments) | Select **Paytm payout department** and enter `PaytmDemo2048`. |

Keep this server on localhost. The two demo role passwords give access to every shared sample packet on the instance. Use separate browser profiles to see both staff roles at once, or use **Switch to Paytm** and **Switch to hospital** in one browser.

### Reproduce the ₹80,000 example

1. In **My claim**, select the suggested question or record a question and send the reviewed transcript.
2. Choose **Use sample ID**. To test file upload, choose **Get sample ID** and upload the downloaded PDF instead.
3. Choose **Yes, forward the demo packet**. Note the packet ID. Both departments receive an in-app notification.
4. As the hospital, select that packet and choose **Approve and forward to Paytm**.
5. As Paytm, open the same packet and choose **Confirm simulated payout**. Return to **My claim** and download the summary.

### Create another case

1. At the hospital desk, select **Create claim**. Choose a fictional patient and a bill from ₹100 to ₹5,00,000.
2. Select **Generate patient code** and copy it before leaving. It works once within 24 hours.
3. In **My claim**, select **Enter claim code**. Use a separate browser profile if a case is already in progress.
4. Attach the new case’s sample ID and share it. Try **Request correction** at either review desk to follow the [return paths](docs/pipeline.md#corrections-and-resubmission).

A browser profile holds one current patient case. The cookie lasts seven days. A redeemed code cannot restore a lost session. Shared packets remain available to staff after the patient restarts the example.

## Verified results

![Completed example showing a simulated settlement of ₹80,000, the four finished steps and timestamps](docs/images/settled-claim.png)

[Download the sample settlement PDF](docs/settlement-example.pdf) · [Inspect the medical file](output/pdf/patient-claim-file.pdf) · [Inspect the fictional ID](output/pdf/patient-identity-record.pdf)

| Scenario | Observed result |
| --- | --- |
| ₹80,000 example | Both inboxes updated. Early payout returned HTTP 409. Hospital approval unlocked confirmation. A repeated confirmation left the patient revision unchanged. |
| ₹61,470 mobile walkthrough | A mismatched ID triggered a retry. A fresh ID, renewed sharing and a second hospital review led to one settlement and a downloadable PDF. |
| Two patients and one-time codes | Different cases received different files. Only one of two simultaneous redemption attempts succeeded. |
| Voice samples | The English example transcribed correctly. The Hindi sample reached the right step with some incorrect words. Review the transcript before sending. |

### Run the checks

Activate the virtual environment first. The browser check starts its own local server and temporary SQLite database. It exercises a mobile patient and two staff sessions in Chromium.

```sh
python -m pip install -r requirements-dev.txt
python -m unittest discover -v
python -m playwright install chromium
python -m scripts.check_journey --screenshots .tools/walkthrough
```

[Workflow tests](backend/test_workflow.py) · [HTTP and persistence tests](backend/test_workspace.py) · [Browser walkthrough](scripts/check_journey.py)

<details>
<summary><strong>Configuration, privacy and troubleshooting</strong></summary>

Set the variables in the shell that starts Python. [The example configuration](.env.example) lists the available options.

| Variable | Behavior |
| --- | --- |
| `CLAIMIT_DB` | Defaults to `data/workspace.sqlite`. Use a different path for a clean demo. |
| `CLAIMIT_WHISPER_MODEL` | Defaults to `base`. A local faster-whisper model directory supports offline transcription. |
| `CLAIMIT_LLM` and `OPENAI_API_KEY` | Setting both allows unfamiliar intake text to be sent to the configured OpenAI model through LangChain. |
| `CLAIMIT_HOSPITAL_PASSWORD` and `CLAIMIT_PAYTM_PASSWORD` | Override the local role passwords. Staff sessions expire after eight hours. |

- **Repeated ID prompt** — use the exact sample offered by the active case. Editing or scanning it changes its fingerprint.
- **No actionable payout** — match the packet ID and check that the hospital approved the latest version. Close open dialogs and leave the search field to let updates refresh.
- **No voice transcript** — allow microphone access on localhost, check the model download and use typed input while diagnosing audio.
- **Unexpected department change** — tabs share the staff session within a single browser profile.

The bundled PDFs can be regenerated with `python scripts/generate_patient_records.py`. Startup adds missing SQLite tables and reconstructs history from older packet timestamps. Keep local databases and credentials out of version control.

</details>

---

[Artwork notes](docs/artwork.md) · [Font licences](backend/static/fonts) · [Icon licence](backend/static/lucide-license.txt) · [Earlier Next.js prototype](https://github.com/Arbaz-hai/ClaimSaathi/blob/eeb3831/README.md)
