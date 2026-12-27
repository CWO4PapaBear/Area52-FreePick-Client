# Area 52 repair packages

Run from Windows PowerShell. WSL `dml-arch`, Docker, the existing Area 52 containers,
and the private Remote GM credentials must already be configured. The wrapper invokes
WSL as root; it does not put credentials in the package or command line. For client
packages, a background Windows job supplies a fresh, activation-specific process-state
probe throughout the run. Missing, stale or open-client results stop the package even
when WSL cannot execute Windows binaries. Run the wrapper from Windows PowerShell.

```powershell
powershell -ExecutionPolicy Bypass -File "PATH\tools\deployment\Activate-Area52.ps1" -Package "PATH\package.json" -CheckOnly
powershell -ExecutionPolicy Bypass -File "PATH\tools\deployment\Activate-Area52.ps1" -Package "PATH\package.json"
```

Keep the window open until COMPLETE. Check-only validates artifact hashes, installed
baselines, client closure when required, and GM connectivity. It does not announce,
stop, install, or publish. Hook preflight and Docker configuration validation also
run before the real countdown. Check-only runs each read-only hook
preflight with the package as its payload; it does not run backup/apply/verify/rollback
or publication. A restart-only script does not install
packages.

Before invoking the runner for a package with publication steps, the Windows wrapper
uses `publication_tls.ps1` to validate GitHub, GitHub API, raw-content and release-asset
TLS chains through Windows. It supplies their CA certificates to Python through a
temporary `SSL_CERT_FILE`, forwarded unchanged through WSL. Hostname and certificate
checks remain enabled; no system trust store is modified. Missing or invalid chains
stop before countdown. The bundle is removed and previous environment restored even
on failure. This also applies to `-CheckOnly` and `-ResumePublish`. Future packages
hash the helper through `stage_publication.py`; completed payloads remain immutable.

## Normal activation

### Engineering Verification before gameplay testing

Once every included item and recursive dependency passes its agreed engineering
Verification processes, packaging and an explicitly authorized activation may proceed.
Gameplay testing and tester certification follow activation. An unavailable gameplay
stage, including a full runner marked INCOMPLETE solely for missing gameplay
prerequisites, does not block an otherwise completed engineering Verification gate.
Report that unavailable scope accurately. Source/style, compilation, unit, applicable
deterministic harness, startup, persistence and combined-build checks still have to pass,
as do package integrity, client distribution, rollback and preflight checks. Actual
engineering or preflight failures remain blockers. Use existing activation authorization
without asking the owner again.

### Development Server packages

Packages declaring `target: "development"` and `publication_scope: "development_only"`
use the same stable PowerShell entry point. They route to `development_activation.py`
before the legacy tester realm is inspected or its deployment directory is opened.
Only `area52-gm-pilot-worldserver` may be replaced. The pilot database and authserver,
original local realm, and cloud realm are not restarted. Publication is rejected.
Optional `client_replacements` are restricted to the owner's Area 52 patch-D.MPQ,
patch-E.MPQ and TesterCertification.lua, require the stable Windows client-closure probe, and receive hash guards,
private backups, readback and rollback. DLL/runtime changes remain excluded.

CheckOnly validates the running binary, deterministically ordered container mounts,
configuration, status catalog, scoped SQL baseline and package hashes without creating
a transaction. Execution requires all Development characters logged out. It retains
the previous container and private backups, applies the scoped SQL and status catalog,
and starts the candidate. Startup failure restores the recorded SQL, status and prior
container. Interrupted transactions require review; there is no automatic replay.

Local client installation does not distribute client tooltip archives to testers.
Keep those assets for the separately qualified combined tester launcher release.

### Local client test packages

Packages with `mode: "client_test"` and `publication_scope: "local_test_only"` use the
same `Activate-Area52.ps1 -Package ...` command and `-CheckOnly` preflight. They require
the client closed, retain current server/configuration baseline checks, and execute
only the hashed client installation hooks with backup, readback and rollback. They do
not announce, shut down/restart the server, change compose configuration, or publish.
Validation rejects server binaries/replacements, publication steps and recovery hooks
in this mode. `-ResumePublish` does not apply. A completed transaction is a no-op.

Local test completion does not establish tester delivery or in-game acceptance. Keep
the public launcher release unchanged until separately approved; its repair/update
operation may restore the currently published client files. Client installation
rollback requires the original backup and exact installed candidate hash; conflicting
files or an open client stop rollback for review.

The runner locks deployment, copies verified assets into a private transaction directory,
saves configuration and file backups, announces a three-minute graceful shutdown,
applies changes, starts worldserver, checks readiness and its binary hash, and executes
the package's verification and publication steps. Authserver and the database remain
running. Installed file/configuration drift stops activation. The same completed
package will not restart the server twice.

Transactions and backups live in WSL under
`/home/dml/games/ascension-freepick-test/private/deployments/PACKAGE-ID`.
Never publish that directory: configuration and database backups may contain private data.

Failed server activation attempts restore files, configuration and completed/partially
applied hooks, then restart the previous server. A rollback failure stops for operator
review. A publication failure leaves the checked server online and records
`publish_failed`; it does not attempt to undo a potentially partially distributed client
release. Do not delete state files or blindly retry incomplete transactions. Review and
repair the specific failed step, then reconcile state. Loss of the terminal, PC power,
or WSL can interrupt activation; the next invocation detects the incomplete transaction
and requires review rather than guessing how far it got.

## Package format (schema 1)

Each package is a directory with `package.json` and all its artifacts. Distribute locally
as a complete directory. Game binaries and client archives stay outside Git. Only run
trusted, reviewed packages: hashes establish integrity, not authorship. Hooks execute code
with administrator access.

Required fields:

- `schema`: `1`.
- `id`: unique lowercase letters/digits/hyphens, 3–80 characters.
- `announcement`: repair description added after the three-minute restart notice.
- `requires_client_closed`: true for every package modifying the local client.
- `extensions_dll`: `"excluded"`. DLL updates are held and rejected by this version.
- `expected_binary_sha256`: hash of the currently running `/proc/1/exe` in worldserver.
- `expected_compose_sha256`: hash of the currently installed private `compose.realm.json`.
- `artifacts`: list of `{ "path": "relative/file", "sha256": "..." }`.
- `binary`: optional relative artifact path for a replacement worldserver.
- `replacements`: list of `{ "artifact": "relative/file", "target": "/absolute/private/path", "before_sha256": "..." }`.
  Use null baseline for a file that must not already exist. Parent directory must exist.
  Direct replacements are limited to the server private tree, excluding deployment history
  and compose itself. Use hooks for database/client operations.
- `hooks`: ordered list of objects with `name`, `preflight`, `backup`, `apply`, `verify`, `rollback`.
- `publish`: ordered list of post-readiness release steps, empty when no release is required.

Each hook phase or publish step is
`{ "script": "hooks/change.py", "args": ["apply"], "timeout": 300 }`.
The script must be a listed SHA-256 artifact. Steps run in WSL Python with the private
payload directory as working directory. Environment variables `AREA52_PACKAGE_DIR`
and `AREA52_TRANSACTION_DIR` identify the immutable copied payload and backup directory.
Timeout must be 1–1800 seconds. Avoid secrets in arguments, stdout, or errors.

## Requirements for future package authors

Prepare every future deployment using this format. Rebase baselines on the currently
installed server/configuration, include all required assets, and perform repair-specific
builds and tests before packaging. Supply tested hook implementations when needed; the
runner does not infer migrations or publication commands from staging directories.

- Preflight must validate all dependencies, permissions, credentials, effective data,
  and required platform tools without changing game/server/release state.
- Backup must finish successfully before apply. Database backups must cover every
  touched object and preserve character/account data. Keep them private.
- Apply runs only after worldserver stops. Make operations idempotent where possible.
- Rollback must tolerate partial apply, restore the exact previous state, and fail loudly
  if unable to do so. A failed backup must not have modified live state.
- Verify checks the effective repair after startup. Returning zero means success.
- Local client hooks must recheck Ascension is closed immediately before writing, verify
  installed hashes, back up files, and restore on failure.
- Publication hooks must preserve previous manifests and immutable assets, validate with
  the real launcher before pushing a channel pointer, and verify the live feed afterward.
  Keep source pushes, asset uploads and channel promotion explicit. Include all Python
  dependencies or validate them before countdown. Release steps must be safely retryable
  by an operator after review; the runner deliberately does not auto-retry them.
- Discord posting is not automatic. Include it only in an explicitly authorized package,
  with duplicate-post protection and the test-team role mention.
- Keep normal packages small and independent. Do not include unrelated staging work.

The current Durotar area-lookup package has only a binary and matching source replacement;
it needs no client closure, database migration, client asset upload, or DLL change. Its integrated source, notes and Discord publication is described below.

## Validation scope

`python3 -m unittest discover -s tests -p test_deployment.py` tests package rejection,
successful activation, startup rollback, and publication-failure isolation with mocked
services. Live check-only validates the current package without restarting. A full
real deployment is not claimed until the owner runs it and readiness checks complete.

## Integrated publication and recovery

For fresh transactions, the runner compares staged publication files with current stable
templates before countdown. Repackage an obsolete unactivated candidate using a new
reviewed package; do not patch an in-flight transaction. Completed transactions and
publication-only recovery retain their original immutable payload contract.

Source, notes and feed commits retain separate `*-commit-intent.json` journals before
the ref update. Verification retries reads only (five attempts, delays0/1/2/4/8seconds).
Each read verifies immutable file bytes and the current ref. A newer descendant is
accepted only if ancestry and the same allowlisted bytes are verified; conflicting
changes still stop. Lost responses never cause a second write. Persistent failures
retain commit IDs, phase and file hashes without response bodies or secrets. Notes
recovery reuses the original generated commit rather than generating different progress
content. Journals are private transaction evidence, not source artifacts.

Run all `test_publication*.py` suites, not a single filename, plus deployment,
client-release-staging and channel-contract tests. Run Windows TLS tests on Windows.
These checks cover stale reads, lost responses, branch advancement/conflicts, journal
reuse, current-template staging and previous TLS/blob/bridge/Discord regressions.
Read-only preflight does not guarantee a future network write; safe reconciliation is
still required after server readiness.

For future unpublished packages, use the current stable runner and stage the current
templates with `python tools/deployment/stage_publication.py <new-package>/package.json`
from this checkout. First prepare reviewed package-specific `publication/config.json`,
`notes.md`, `snapshot.py`, source artifacts and any snapshot dependencies. The helper
copies the current publication tools, shared progress renderer and Bear Cave icon, hashes publication files, and registers
preflight/publish steps. It refuses existing publication hooks; never use it to modify
an activated or in-flight package. Do not copy old immutable package hooks. The snapshot
generator and configuration still require scope/date/provenance review for each release.
The shared renderer loads its adjacent `CertificationIcon.tga` and fails if it is missing.
Do not use the old snapshot renderer's optional workspace-relative icon lookup.

Run both deployment and publication unittest suites in WSL before the exact stable
PowerShell `-CheckOnly`. The current sender accepts Discord trimming surrounding embed
description whitespace while preserving exact message content and meaningful description
text checks. Image hash verification and saved-ID/no-resend safeguards remain mandatory.

Prepared packages may declare `publication_preflight`, a list of hashed Python steps with
read-only behavior, alongside `publish`. Both activation preflight and `-CheckOnly` run
these checks before countdown. The XP Hotspot package includes source and notes publication
plus a serialized GitHub Actions Discord delivery; it has no client upload/feed step.

After `server_ready` or `publish_failed`, use the same PowerShell entry point and package
with `-ResumePublish`. This verifies the original manifest, payload, installed source,
compose and running binary, then runs the receipt-aware publication hook only. It never
restarts or installs. Add `-CheckOnly` for read-only recovery validation. A complete
transaction is a no-op. Do not modify an in-flight package to bypass these checks.

Publication hooks run from the Windows-backed runner directory so Windows GitHub CLI
can launch through WSL. For a private Linux payload, the runner copies the immutable
payload and publication state to a temporary Windows-accessible directory, then copies
publication receipts back in a finally block, including after hook failures. This also
lets the Windows renderer read its inputs. The original manifest/payload and server are
unchanged. Temporary bridge files must never be staged or published as source.

Source publication uses exact packaged artifacts and a feature branch. Notes/workflow
publication preserves unrelated repository files. The GitHub workflow reserves a durable
send receipt and Pacific daily slot before POST, saves the returned ID before readback,
and checks Discord-hosted PNG bytes even when Discord represents the upload in an embed.
Unknown send outcomes stop for operator reconciliation; never rerun a POST blindly.
Recover an ID from the saved workflow artifact/message link into the existing receipt,
then rerun the workflow to read/verify that message only. Failed readback with a saved ID
is safe to retry. A successful receipt skips delivery. Publication-only resume polls
already-dispatched runs and never redispatches an ambiguous request.

Only the first daily post includes Making Progress, graphic-only. Manual or older-script
posts must be reflected in `docs/publication/daily/YYYY-MM-DD.json` before integrated
publication that day. The package includes the reviewed October 15 historical record.
A stale first-post snapshot fails closed; refresh/requalify publication evidence rather
than publishing an old date. Credentials remain in Windows GitHub CLI and the repository
`DISCORD_PATCH_NOTES_WEBHOOK` secret. No publication has occurred merely by preparing hooks.

### Independent realm host keepalive

Install the Windows startup task once using elevated PowerShell and tools/deployment/Install-Area52Keepalive.ps1 under the Windows account that owns dml-arch. The limited-privilege S4U task holds a WSL session open independently of the catalog listener. For planned WSL shutdown or disk compaction, stop this task along with the realm using the normal maintenance procedure and start it again when returning the realm to service.

Packages that suspend the Featured Catalog must stage tools/deployment/CatalogTask.ps1 as hooks/Task.ps1 beside hooks/task-before.xml. Execute the hook in the established private transaction bridge directly beneath the deployment tools directory so the disable phase can verify the running Windows task and guest process immediately before disabling the catalog. Keep completed transaction payloads immutable.

### Integrated local and Cloud client delivery

`target: client_release` uses the same `Activate-Area52.ps1 -Package ...` entry point.
It is client-only: a reversible Development `client_test` child, the current hash-pinned
client publisher, and a Cloud catalog baseline handoff. It does not invoke either
worldserver runner, change a DLL, or stop the independent Windows keepalive. The
Cloud-owned catalog container is the only service suspended by this flow; the legacy
Windows catalog-task hook is not used for that container.

`-CheckOnly` verifies local baselines, publication access/baselines/capacity and the
actual Cloud worker user's pinned-input, notification and read-only database access.
It does not upload candidate files, create a remote transaction or stop services.
Execution installs the local client, uploads and hashes the inactive candidate,
checks it as the worker user, suspends the catalog, publishes and verifies tester
delivery, adopts the pins, and resumes the catalog. Releases pin manifest URLs;
capacity exhaustion fails before publication rather than silently changing those pins.

Receipts and immutable payloads are retained under
`tools/deployment/client-release-transactions/<id>`. After a publication/handoff
failure, use the same entry point with `-ResumePublish` (or add `-CheckOnly` for a
read-only recovery preflight). Completed local installation is skipped. Uncertain
uploads use the publisher's readback/reconciliation rules; partial catalog adoption
accepts only the exact old/new hashes. A failed or uncertain publication leaves the
catalog stopped rather than resuming an obsolete publisher. Remote baseline backups
are retained under `/srv/area52-staging/repairs/<id>`. Do not restore old catalog pins
over a newly published feed. Source preparation does not authorize execution.
# Making Progress: Archetype Builds (December 1, 2026)

Future tester progress graphics include an **Archetype Builds** row. Its Total is the
number of builds exposed by the Character Creation archetype catalog. Its VERIFIED
column counts current, nonarchived Featured builds in Build Architect. Its CERTIFIED
column counts those Featured builds for which every assigned ability, talent and
Mystic Enchant is engineering Verified and both ground and flying mounts are assigned.
Resolve assigned spell ranks to engineering catalog entries; unknown mappings or
missing/incompatible mount assignments do not qualify. Count each build once.

These are owner-requested display metrics, not writes to tester certification records.
The qualified subset remains included in the Featured count. Preserve the existing
mutually exclusive engineering/tester columns for individual abilities, talents and
enchants, and explain the different build rule in the graphic footer. Use
`tools/deployment/archetype_progress.py` and retain a private per-build qualification
audit. Verify catalog/status provenance and freshness before announcement. Discord
delivery follows verified launcher delivery and catalog handoff, with durable intent
and message/image receipts to prevent duplicate posts during recovery.

