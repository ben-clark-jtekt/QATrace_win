# QATrace Windows PDF Print Worker

This directory contains the standalone Windows-side worker. It is not installed
in the Linux Django image and has its own Python environment.

The worker claims queued jobs through the authenticated Django API, renders a
minimal ReportLab PDF, submits it through SumatraPDF, discovers the resulting
Windows spooler job with `win32print.EnumJobs`, and reports the outcome back to
QATrace.

## Prerequisites

- Windows machine with the required printers installed.
- Python 3.12 (`>=3.12,<3.13`). The Windows dependency set includes `tzdata`
  so `America/New_York` works without a system IANA timezone database.
- SumatraPDF installed locally.
- Network access to the QATrace application.
- A `PrintWorker` credential created by a QATrace administrator.

The printer names exposed by Windows must exactly match active `Printer.name`
records in QATrace. The worker never falls back to the Windows default printer.

The printed document is a 3x4 inch bordered label centered on letter paper:
`QUALITY TRACEABILITY` header, prominent exact serial number, DATE (Eastern
time), SHIFT, LINE, and OPERATOR rows, a Code 128 barcode and QR code encoding
the serial, and a `JTEKT - QATRACE` / `QATrace-PrintJob-<id>` footer.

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

A one-character name mismatch means the job is never claimed. Deactivating a
`Printer` stops new claims; removing it from Windows causes claim-time
`SpoolerError`s handled as pre-submission failures.

## Setup

From this `worker/` directory on the Windows workstation:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e .
```

Copy `config.example.toml` to `worker.toml` and set the local paths and QATrace
URL. The file must contain placeholders/local configuration only; do not store
the worker token in it.

Set the token in the environment before starting the worker:

```powershell
$env:QATRACE_WORKER_TOKEN = "<token-displayed-once-by-admin>"
```

To persist it for the workstation account instead of setting it every session
(applies to new sessions only):

```powershell
[Environment]::SetEnvironmentVariable('QATRACE_WORKER_TOKEN', '<token>', 'User')
```

An administrator provisions or rotates the token from the Django application:

```powershell
python app/manage.py createprintworker print-station-01
python app/manage.py createprintworker print-station-01 --rotate
```

Only the token hash is stored by QATrace. If the token is lost, rotate it —
it cannot be recovered.

## Manual startup and shutdown

```powershell
python -m qatrace_worker --config .\worker.toml
```

Run one polling cycle for diagnostics:

```powershell
python -m qatrace_worker --config .\worker.toml --once
```

Stop the manual worker with `Ctrl+C`. A lock file under `work_dir` prevents two
local worker processes from using the same state directory concurrently.

## Operational behavior

Each cycle:

1. On first cycle only, quarantines previous local state without reading it.
2. Enumerates local/connected Windows printers.
3. Claims the oldest compatible queued job through the API.
4. Validates the payload and renders `QATrace-PrintJob-<id>.pdf`.
5. Reports `document_rendered` with a deterministic worker event ID.
6. Checks the selected printer queue for the deterministic document identity.
7. Invokes SumatraPDF only when no matching job is already present.
8. Watches `EnumJobs` for the resulting Windows `JobId`.
9. Reports `submitted`, `failed`, or `outcome_unknown` using a deterministic
   outcome event ID.
10. Removes local PDF/state files only after QATrace accepts the outcome.

`submitted` means Windows accepted the document for spooling. It does not prove
physical printing completed. `outcome_unknown` requires operator review and is
never automatically retried.

## Recovery rules

Every new process session assumes previous local state is untrustworthy. Under
the worker lock, the first cycle moves the entire previous `work_dir/state/`
directory to `work_dir/quarantine/state-<unique-id>/` without parsing any files,
then creates an empty active state directory. Corrupt JSON and partial writes
are quarantined just like valid files. Quarantine is diagnostic only; the worker
never reads it as instructions. Retained PDFs are not opened or submitted on
startup. Protect the work directory with workstation account permissions and
apply your laboratory retention policy to diagnostic artifacts.

For every crash boundary (before rendering, after rendering, during SumatraPDF,
after spooler acceptance, or during API reporting), a fresh process:

- Does not resume rendering, submission, or reporting for the old job.
- Does not inspect the spooler for the old job.
- Does not reconstruct, clear, or expire the old claim.
- Does not mark the old job `failed` or `outcome_unknown` merely due to restart.
- Immediately polls for new eligible jobs, independently of previous claims.

The old server-side job can remain `sending` with an active or expired claim.
The worker association and history remain intact. Operator reconciliation using
independent evidence is required; expiration never returns the job to `queued`.

Within the same live process only, an unconfirmed outcome remains in memory.
Subsequent cycles retry exactly the same API payload and event ID without
resubmitting to Windows. A restart discards this in-memory retry and quarantines
the diagnostic state instead. If the API permanently rejects an outcome, stop
and investigate; a fresh process does not attempt that outcome again.

A quarantine filesystem/permission failure stops startup rather than risking
mixing sessions. Resolve the filesystem issue, then restart; no old state file
content needs to be repaired for normal startup.

## SumatraPDF identity check

`EnumJobs[].pDocument` matching was verified on a real paused local queue:
SumatraPDF reports the PDF's full source path, which ends in the deterministic
`QATrace-PrintJob-<id>.pdf` basename. This holds only for queues where the job
remains in the client's `EnumJobs` view — shared server-forwarded queues may
not expose the job locally (see `docs/windows-print-worker.md`).

When adding a new printer type or driver, re-verify with `--once` on a paused
or non-production queue before relying on `submitted` outcomes. If `pDocument`
differs, stop and correct the spooler adapter rather than weakening the match.

## Testing

Linux-compatible unit tests mock all Windows API boundaries:

```powershell
python -m pip install -e . pytest==8.3.4
pytest
```

These tests do not prove Windows integration. Real validation still requires a
Windows workstation, SumatraPDF, a test printer, and the identity check above.
