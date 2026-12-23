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
  "outcome": "submitted",
  "spooler_job_id": 1234,
  "message": "Accepted by Windows spooler",
  "details": {"document_name": "QATrace-PrintJob-42"}
}
```

Allowed outcomes are `submitted`, `failed`, and `outcome_unknown`. Only the
claiming worker may report an outcome while the job is `sending`. Successful
spooler acceptance sets `submitted`, never `printed` or physically confirmed.
`outcome_unknown` requires operator review and does not permit automatic retry.

## PDF generation and spooler submission

The POC establishes ReportLab for PDF construction and SumatraPDF plus
`win32print` for Windows-side printing/status inspection. Production code should
separate these boundaries:

- PDF builder: converts the job payload into a temporary PDF.
- Windows spooler adapter: enumerates printers/jobs, invokes the PDF printing
  tool, decodes statuses, and closes handles reliably.
- QATrace API client: claims jobs and reports events/outcomes.

A minimal initial PDF can render the serial number, line, shift, operator name,
and Eastern timestamp using ReportLab. The layout module must be independently
replaceable.

The Sumatra POC invokes:

```text
SumatraPDF.exe -print-to <printer> -print-settings noscale,copies=<n> -silent -exit-when-done <pdf>
```

The worker writes the PDF under a deterministic basename derived from the
canonical job ID, for example `QATrace-PrintJob-42.pdf`. It reconciles against
`EnumJobs` by `pDocument`/basename because the Sumatra CLI does not return a
`JobId` directly. `win32print.EnumJobs` supplies `JobId` and status flags after
the job is observed in the queue.

## Idempotency and recovery

- `PrintJob.id` is the canonical operation ID.
- The deterministic document identity is `QATrace-PrintJob-<id>` (with the same
  value used for the PDF basename where Sumatra controls the spooler document
  name).
- Before submitting after an uncertain failure, the worker enumerates the target
  printer queue and searches for that deterministic document identity.
- If found, it reports the existing `JobId` and does not submit another copy.
- If not found and the worker cannot prove the process never reached Windows,
  it reports `outcome_unknown`.
- Expired claims are stale, not automatically retryable: an operator or explicit
  worker recovery action must reconcile queue/spooler state first.
- A job disappearing from `EnumJobs` is inconclusive; it may have finished, been
  deleted, or moved outside the visible queue window.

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
