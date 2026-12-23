# Windows Print Worker Design

QATrace keeps the authoritative print queue in PostgreSQL and delegates all
Windows Print Spooler calls to a worker running on a Windows print workstation.
The Django/Linux container never imports `pywin32`.

## Architecture

```text
Django operator UI/API
    -> PostgreSQL PrintJob / PrintEvent records
    -> authenticated QATrace Windows print worker
    -> Windows PDF rendering/printing tool and Print Spooler
    -> installed Windows printer
```

The Windows worker is a separate Python application with its own dependency
environment. It is not part of the Linux image.

## Schema

`PrintWorker` (`print_workers`) provides stable worker identity and credential
verification:

- `name`: unique public worker identifier, such as `print-station-01`.
- `token_hash`: Django password hash of a worker token; plaintext tokens are
  never stored.
- `is_active`: disables a worker without deleting historical claims.
- `last_seen_at`: updated on authenticated worker API calls.
- `created_at`: registration timestamp.

`PrintJob` gains coordination fields:

- `claimed_by`: protected FK to `PrintWorker`; preserving the field prevents a
  worker deletion from erasing job history.
- `claimed_at`: time the atomic claim succeeded.
- `claim_expires_at`: stale-claim detection time.
- `spooler_job_id`: Windows `JobId`, constrained to the unsigned 32-bit range.
- `submission_id`: unique, nullable operator-form idempotency key that prevents
  an accidental repeated POST from creating a second job.

`PrintEvent.worker_event_id` is a nullable, unique worker-supplied idempotency
key for event and outcome reporting.

A check constraint requires the three claim fields to be either all populated or
all empty. `ix_print_jobs_claim_expires` supports stale-claim reconciliation.

`PrintEvent` supports additional worker lifecycle events: `job_claimed`,
`document_rendered`, `submission_succeeded`, `submission_failed`,
`outcome_unknown`, and `spooler_status`.

## Authentication and authorization

Worker requests use:

- `X-QATrace-Worker: <worker-name>`
- `Authorization: Bearer <worker-token>`

Django looks up the named active `PrintWorker`, verifies `token_hash` with
Django's password hasher, and updates `last_seen_at`. Workers may access only
worker endpoints and only jobs they currently claim, except for the claim
endpoint itself.

Provision or rotate credentials with:

```sh
python app/manage.py createprintworker print-station-01
python app/manage.py createprintworker print-station-01 --rotate
```

The command generates a high-entropy token, stores only its hash, and displays
the plaintext token once in the administrator's terminal.

## API contract

### Claim a job

`POST /api/printing/worker/jobs/claim/`

```json
{
  "printer_names": ["QA PDF Printer 01"]
}
```

`printer_names` is the list of Windows printer names visible to this worker.
Inside a transaction, QATrace selects the oldest `queued` job for an active
configured `Printer` whose `name` is in that list, locks it with
`SELECT ... FOR UPDATE SKIP LOCKED`, assigns the authenticated worker, sets
`claimed_at` and `claim_expires_at`, and transitions it to `sending`.

Responses:

- `200 OK` with job payload
- `204 No Content` when no compatible job exists
- `401/403` for invalid worker credentials
- `400` for malformed requests

Job payload:

```json
{
  "id": 42,
  "document_name": "QATrace-PrintJob-42",
  "status": "sending",
  "copies": 1,
  "claim_expires_at": "2026-12-21T20:00:00Z",
  "printer": {"name": "QA PDF Printer 01"},
  "label": {
    "serial_number": "42340-0E330 D62160076",
    "metadata_version": 1,
    "metadata": {
      "line": "JF1",
      "shift": "1st",
      "operator_name": "operator1",
      "timestamp": 1784116800
    }
  }
}
```

### Report an append-only event

`POST /api/printing/worker/jobs/<id>/events/`

```json
{
  "event_id": "worker-generated-uuid",
  "event_type": "document_rendered",
  "message": "PDF generated",
  "details": {"path_sha256": "..."}
}
```

Events create `PrintEvent` rows only. They do not directly alter `PrintJob`
status.

### Report final submission outcome

`POST /api/printing/worker/jobs/<id>/outcome/`

```json
{
  "event_id": "worker-generated-uuid",
  "outcome": "submitted",
  "spooler_job_id": 1234,
  "message": "Accepted by Windows spooler",
  "details": {"document_name": "QATrace-PrintJob-42"}
}
```

Allowed outcomes are `submitted`, `failed`, and `outcome_unknown`. Only the
claiming worker may report an outcome while the job is `sending`. `submitted`
requires a valid `spooler_job_id`. Successful spooler acceptance sets
`submitted`, never `printed` or physically confirmed. `outcome_unknown`
requires operator review and does not permit automatic retry.

Worker-supplied `event_id` values are stored in `PrintEvent.worker_event_id`
and are unique. Repeating the same event ID with the same payload is an
idempotent success. Repeating it with a different payload returns `409` and
records a reconciliation-required `spooler_status` event. An outcome reported
for a job that is no longer `sending` is likewise rejected and recorded as a
conflict for investigation.

## PDF generation and spooler submission

The POC establishes ReportLab for PDF construction and SumatraPDF plus
`win32print` for Windows-side printing/status inspection. Production code should
separate these boundaries:

- PDF builder: converts the job payload into a temporary PDF.
- Windows spooler adapter: enumerates printers/jobs, invokes the PDF printing
  tool, decodes statuses, and closes handles reliably.
- QATrace API client: claims jobs and reports events/outcomes.

The default PDF is the POC label layout from `print_test_sumatra.py`: a
3x4 inch bordered label centered on letter paper with a `QUALITY TRACEABILITY`
header, the exact serial number as the prominent field, DATE (Eastern time),
SHIFT, LINE, and OPERATOR rows, a Code 128 barcode and a QR code encoding the
serial, and a `JTEKT - QATRACE` / document-identity footer. QATrace labels have
no part-number field, so the serial occupies the POC's prominent position.
The layout module must be independently replaceable.

The Sumatra POC invokes `-print-settings noscale`. The worker currently adds a
copy-count setting:

```text
SumatraPDF.exe -print-to <printer> -print-settings noscale,copies=<n> -silent -exit-when-done <pdf>
```

Copy-count behavior is not validated merely by constructing these arguments;
it still requires an observed Windows queue/driver test.

The implementation in `worker/` reuses these POC boundaries:

- `WindowsSpooler` wraps `EnumPrinters`, `OpenPrinter`, `EnumJobs`, and
  `ClosePrinter`.
- `build_label_pdf()` uses ReportLab for the 3x4 inch POC label layout,
  including Code 128 and QR rendering of the exact serial number.
- `submit_pdf()` constructs the SumatraPDF command, including `copies=<n>`.
- `PrintWorker` owns claim, rendering, submission, reporting, cleanup, and
  clean-state session startup.
- `QATraceApiClient` implements only the authenticated Phase B endpoints.
- `WorkStateStore` writes diagnostic JSON for current work. On fresh startup,
  the old state directory is quarantined without reading its contents. It is
  never used to reconstruct previous claims or resume printing.
- `WorkerLock` prevents two local worker processes from sharing the same state
  directory.

The worker writes the PDF under a deterministic basename derived from the
canonical job ID, for example `QATrace-PrintJob-42.pdf`. It reconciles against
`EnumJobs` by `pDocument`/basename because the Sumatra CLI does not return a
`JobId` directly. `win32print.EnumJobs` supplies `JobId` and status flags after
the job is observed in the queue.

The implemented matcher accepts exactly `QATrace-PrintJob-<id>` or
`QATrace-PrintJob-<id>.pdf`, including an observed full path ending in that
basename. Phase C.1 established on a real local queue that SumatraPDF writes
the PDF's full source path as `pDocument` (see validation status below), which
the basename-path rule matches. Other drivers/queues that produce a different
`pDocument` require an adapter correction rather than weakening the match.

## Idempotency and recovery

- `PrintJob.id` is the canonical operation ID.
- The deterministic document identity is `QATrace-PrintJob-<id>` (with the same
  value used for the PDF basename where Sumatra controls the spooler document
  name).
- During normal processing of a newly claimed job, the worker checks the target
  queue for its deterministic identity before submitting. A match suppresses
  duplicate submission and supplies the existing `JobId`.
- Uncertain submissions are never automatically resubmitted.
- Fresh startup quarantines all previous active state without consuming it,
  including corrupt or partial files. No old PDF is resumed, no old job is looked
  up in the spooler, and no old outcome is reported.
- Previous server jobs remain unchanged, including worker association, claim
  timestamps, and history. Active and expired claims both require explicit
  operator reconciliation. A fresh session can poll for new jobs immediately.
- Within the same live process only, unconfirmed outcome reporting is retried
  from memory with the identical payload/event ID, never by reprinting. That
  retry state is discarded on process exit.
- A job disappearing from `EnumJobs` is inconclusive; it may have finished, been
  deleted, or moved outside the visible queue window.

## Operator workflow and cancellation

Authenticated operators use `/print-jobs/new/` to search labels, select an
existing label and active `Printer`, choose up to 10 copies, review the label
metadata, and queue the job. `PrintJob.submission_id` is a unique server-side
form token that makes accidental repeated POSTs idempotent.

`/print-jobs/` provides status, printer, serial-number, and requested-date
filters with pagination. `/print-jobs/<id>/` shows claim, spooler, error,
requesting-user, reprint, and chronological `PrintEvent` details.

Cancellation is deliberately asymmetric:

- `queued` jobs transition to `cancelled` and append `job_cancelled`.
- `sending` jobs remain `sending`; cancellation records a
  reconciliation-required `spooler_status` event because the worker may already
  have reached Windows.
- Terminal or unknown-outcome jobs are not cancelled by this control.

Reprinting is always explicit. The reprint button creates a new `queued` job
for the same label and printer, sets `reprint_of`, and preserves the original
job and history. It never clears uncertainty automatically.

## Lifecycle

```text
queued -> sending -> submitted
                  -> failed
                  -> outcome_unknown
                  -> cancelled
```

Append-only `PrintEvent` rows preserve the detailed history. A `submitted`
status means Windows accepted a document for spooling; it is not proof of
physical print completion.

## Operational requirements

- Windows workstation with the printers installed under names matching active
  `Printer.name` records.
- Python environment for the worker.
- `pywin32`, ReportLab, an HTTP client library, and SumatraPDF installed only on
  the worker host.
- Worker token provisioned securely and rotated by recreating the worker token;
  only its hash is stored.
- Network access from the Windows host to the QATrace application.

## Connecting a new printer

There is no direct network link between Django and the printer. The physical
printer attaches to the Windows workstation; QATrace only matches its name.

1. Install the printer on the Windows workstation (driver and port as normal;
   a shared queue via `Add-Printer -ConnectionName '\\server\share'`).
2. Record the exact name from `Get-Printer` — shared queues appear as
   `\\server\share`; local printers appear under their local name.
3. Register a `Printer` record in QATrace (Django Admin or shell) whose `name`
   is that exact string. `host`/`port` are descriptive metadata only; the
   worker never uses them.
4. Ensure the workstation's `PrintWorker` credential exists
   (`createprintworker`) and `worker.toml` is configured.
5. Queue jobs at `/print-jobs/new/`; the running worker advertises its
   `EnumPrinters` names and claims only jobs whose `Printer.name` matches.

A one-character name mismatch means the job is never claimed. Shared
server-forwarded queues cannot be reliably paused from the workstation and may
leave the local `EnumJobs` view before the worker observes them (see the
shared-queue limitation below).

## Phase C.1 validation status

Test environment: Windows 11 Enterprise, version `10.0.26200`, build `26200`;
SumatraPDF `3.6.1`; submissions ran under a disposable Python 3.14 environment
with `pywin32` 311. The worker package is now installed and starts correctly
on the supported Python 3.12 runtime (`worker\.venv`). Endpoint controls
(BeyondTrust/Avecto privilege management and Cynet EDR) are installed on this
host and may influence driver-path behavior.

### Positive evidence — local, paused queue

Three real submissions were made through the full worker pipeline (claim → PDF
→ SumatraPDF → `EnumJobs` → outcome report) against the local queue
`RICOH IM C3500 [5838798DA9A2]` (Microsoft IPP Class Driver, WSD port) while
paused:

- SumatraPDF exited `0` for every submission.
- Each job was observed in `EnumJobs` with `Status = 0` and remained visible
  while paused.
- Observed `pDocument` is the **full source file path**
  (`C:\...\work\<run>\pdf\QATrace-PrintJob-<id>.pdf`), which matches the
  adapter's deterministic basename-path rule; it is not the bare document
  name.
- Windows `JobId` was captured for each job (5, 6, 7) and reported to QATrace,
  which recorded `submitted` with `spooler_job_id` set.
- Exact printer-name matching worked, including a name containing brackets.

This verifies deterministic reconciliation **for queues where the job remains
in the client's `EnumJobs` view after submission**. It does not generalize to
queues where the job leaves that view immediately.

### Limitation — shared print-server queues

A live one-copy submission to `\\svpie-printsrv\Main Office New` (PCL6 Driver
for Universal Print, shared server queue) exited SumatraPDF `0`, but the
document was **never observed** in the local `EnumJobs` view — the job was
forwarded to the print server before the worker's post-submission inspection.
Physical delivery was later confirmed by the operator, but the worker could
not establish that independently.

Consequently QATrace recorded `outcome_unknown`, which is the correct result:
SumatraPDF exit code `0` is not equivalent to confirmed spooler acceptance or
physical delivery, and a missing queue entry does not prove non-submission.
On shared queues, `outcome_unknown` may be common. Jobs must never be retried
automatically on this outcome — duplicate-print prevention takes priority
over automatic recovery.

### Microsoft Print to PDF — unsuitable for verification

The `PORTPROMPT:` port raises an interactive "Save Print Output As" dialog
when the job reaches the port. SumatraPDF's first test submission hung waiting
on that dialog (recorded `outcome_unknown`, no retry); a later diagnostic GDI
print confirmed the dialog path completes when a user responds. Jobs to this
queue do not provide a stable observable `EnumJobs` record and should not be
used for deterministic-identity validation.

### Copy-count status

- Verified: `copies=1` and `copies=2` are correctly passed as
  `-print-settings noscale,copies=<n>`; Sumatra exits `0`.
- Unverified: the spool job for `copies=2` reported `pDevMode.Copies = 1` on
  the IPP class driver. Whether the requested copy count is honored must be
  confirmed by physical output on each driver/queue type. Do not claim
  reliable multi-copy behavior until tested per driver.

### Operator implications

`outcome_unknown` means the worker cannot prove what happened after the
submission may have reached Windows. Before reprinting, an operator should
check the physical output and the queue/server-side job list; a successful
SumatraPDF exit code alone does not confirm delivery. Reprints are explicit
operator actions that preserve the original history.

### Possible future improvement

Poll `EnumJobs` **during** and immediately after the SumatraPDF process, not
only after exit, to widen the observation window on shared queues. Recorded
as a potential investigation only — it must first be established whether this
materially improves observability before any implementation.

### Crash recovery

Clean-state restart tests simulate prior claim/render/submission/report
stages, including corrupt and partial local files; they do not claim live
Windows crash validation. Quarantined files never drive outcomes or
submission. Previous server-side claims require operator reconciliation
independently of startup.

### Verification still outstanding

The following remain unperformed because they require live hardware, a
supported runtime, or conditions mocks cannot reproduce:

- Live crash/interruption tests during a real SumatraPDF invocation on
  Windows (currently covered by clean-state restart tests only).
- Physical copy-count confirmation (`copies=2` output) on each real driver.
- Whether `EnumJobs` polling during submission materially improves
  observability on shared server queues.
- A full claim-to-submit worker run on the supported Python 3.12 runtime; the
  worker now starts and reaches the API on Python 3.12 (`worker\.venv`), but
  end-to-end submission evidence on 3.12 is still pending.
- Behavior of a `queued` job that disappears from `EnumJobs` mid-observation
  on a real queue.

### Automated validation

33 worker tests passed on Linux/Python 3.12 and on Windows/Python 3.14
(mocked spooler tests); 79 Django tests passed against PostgreSQL. The
Windows run is supplemental, not proof of supported Python 3.12 integration.
Linux worker installation and `pip check` passed; requests emitted a
dependency compatibility warning and ReportLab emitted a deprecation warning.
Windows dependencies now include `tzdata` for the IANA Eastern timezone.
