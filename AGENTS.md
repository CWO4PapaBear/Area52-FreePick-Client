## Development testing restart authorization — November 24, 2026



The owner is the sole Development user and authorizes Development-only worldserver restarts needed for requested testing, diagnostics, and repair work without a separate restart-permission question. Check active players immediately before executing and report whether anyone is online; the owner being online does not require an empty-realm wait or a countdown. Use graceful shutdown and preserve player data, existing fixes, preflight checks, and rollback. This supersedes earlier separate-restart-approval and empty-realm requirements for Development testing only. The current Mystic Altar diagnostic installation and Development worldserver restart are explicitly approved. Do not infer permission for unrelated activation, Cloud changes or restarts, database/login-server restarts, client installation, GitHub publication, launcher updates, or Discord announcements. Platform approval controls still apply.



# Client release promotion

Owner authorization update, October 16: after reporting all SHIFT tests passed, owner explicitly authorized distributing this exact tested DLL and existing tooltip UI correction through the launcher. This narrow release exception does not authorize future DLL releases or activation-package DLL integration. No companion addon is used.

Owner's subsequent October 16 request explicitly authorizes the prepared tooltip DLL and
companion addon installation into their local client for their testing, with backup and
hash readback. That narrow exception supersedes the earlier preparation-only restriction.
Tester distribution, publication and activation-package DLL integration remain excluded.

Extensions.dll preparation is separate from integration and deployment. Keep all future DLL
changes excluded from packages, feeds and installed clients until the newest owner-approved
DLL is retrieved, reconciled, qualified and separately authorized. The October 16 tooltip
tap-SHIFT request authorizes offline preparation only; it does not waive this restriction.

## Prepared deployments

Featured catalog workers and activation-package client releases share the Windows per-repository publication lock in `publish_client_release.py`. Preserve that lock around the complete baseline-check/upload/feed-verification sequence; checking the feed before acquiring it does not serialize writers. Workers must retain immutable pending jobs and publication receipts, advance their release baseline only after verified completion, and stop on unrelated feed drift. Curated catalog defaults remain separate from the last published release. Qualify initial seeded no-op startup, lost-response recovery without duplicate publication, unchanged cycles and competing publisher handles offline. Worker installation/enabling remains part of separately authorized activation; preparation and CheckOnly must never start it.

October30 publication reliability requirements: new activations/CheckOnly must pass `check_publication_templates` against current stable tools. Repackage stale, unactivated candidates; never rewrite completed/in-flight packages or bypass ResumePublish's immutable guards. Every production source/notes/feed commit now uses a durable commit-intent journal written before the ref update. Bounded read-only retries verify the authored commit and current head; a descendant is accepted only with proven ancestry and exact allowlisted bytes. Lost responses never trigger a blind second write. Preserve sanitized phase/head/path/hash diagnostics, and recover generated notes from the original immutable commit. Persistent ambiguity remains a blocker, not permission to declare success.

Run discovery for all `test_publication*.py`, deployment, client-release-staging and channel-contract suites, plus the Windows TLS suite on Windows. Include delayed readback, lost successful/unsuccessful responses, no duplicate writes, matching/conflicting descendants, exact journal reuse and outdated server/client publisher rejection. Existing TLS/upload-host, large-blob, bridge, live-feed and Discord receipt checks remain required. CheckOnly cannot guarantee future remote writes; publication-only recovery must remain safe. Details and historical failure distinctions are in the workspace AGENTS.md and docs/DEPLOYMENT-PACKAGES.md.

The stable Windows wrapper must prepare publication trust using `tools/deployment/publication_tls.ps1` before countdown, including CheckOnly and publication-only resume. Use Windows-validated hostname/server-auth chains, a temporary process-local CA bundle and WSL environment forwarding; never bypass certificate checks or change system trust. Fail on missing/invalid chains and restore environment/clean up on all outcomes. `stage_publication.py` includes the current helper in future hashed packages; preserve completed payloads. Verify changes with Windows `tests/test_publication_tls.py` and the existing publication/deployment tests.

Before declaring tester-client parity, reconcile the full launcher-managed inventory with the owner's approved installed client, including earlier approved changes omitted from publication. Verify the final manifest's file hashes against that inventory and the live feed. Preserve personal-data exclusions and separate authorization for experimental or restricted runtime/DLL changes; explicitly report remaining drift.

Routine comparison must reuse valid launcher hash-cache entries with matching root and full file stamps, rehash only changed/uncached files, and normalize Windows path casing. Recheck stamps before finalizing and publish only changed components. Do not perform a full client rehash/rebuild when valid cached evidence is available unless a full integrity check is requested or needed.

All tooltip and client-visible verification-label packages must prepare tester distribution through the launcher, including scoped assets, canonical manifest and channel promotion. On authorized publication, verify uploaded bytes with the real launcher and verify the live feed before declaring delivery complete. A local install, GitHub source push, Discord receipt or generic package publication status is insufficient. Build from the current public client baseline, preserve unrelated content and Certified labels, and report distribution as pending if authorization or required access is missing. This does not relax Extensions.dll restrictions or authorize publication during preparation.

Prepare future Area 52 activation packages for `tools/deployment/Activate-Area52.ps1` using
`docs/DEPLOYMENT-PACKAGES.md`. Include explicit artifact hashes, installed baselines and
tested rollback steps. Keep binaries, client archives, credentials and private backups
outside Git. Run the package with `-CheckOnly` before handing it to the owner. Preparing
a package does not authorize running its live activation. DLL changes remain excluded
until separately reviewed and approved.

Before every Area 52 channel promotion, run the following against the installed Bear Cave launcher source:

`python tools/verify_channel_promotion.py --launcher ../Bear-Cave-Launcher`

This uses the candidate local channel pointer but downloads the real remote manifest through the actual launcher validator. A nonzero exit blocks promotion: do not commit/push the channel pointer until corrected. Asset hash or fullclient.validate checks alone are insufficient.

The channel must target the release asset named `manifest.json`. Dated manifest names are backup/evidence assets only. Preserve the previous canonical manifest and assets before replacement. Keep the manifest digest synchronized with the downloaded canonical asset. Never loosen launcher URL or channel checks to accommodate an incorrectly published feed.

Run `python -m unittest discover -s tests -p test_channel_contract.py` before committing a channel change. After pushing, run the promotion verifier again with `--live`; report live-feed verification separately from local fixture validation. If a CDN still serves the previous pointer, report that rather than declaring the new feed verified.

Do not change launcher binaries when only client assets/feed changed. Preserve proprietary assets outside Git history, and keep personal files excluded.

- Publication TLS trust must include `uploads.github.com` as well as GitHub/API/raw/release-assets hosts. GitHub CLI reads and release uploads use different hosts: a successful read-only repository preflight does not prove upload-host trust. Build each chain with Windows hostname/TLS validation; never disable certificate checks. Keep an offline regression asserting upload-host inclusion. The October27 Cryomancer failure reproduced an unknown-authority error only for the omitted upload host.

- GitHub publication readback must handle Contents API encoding=none for files over 1 MiB: fetch the immutable Git blob by returned SHA, decode Base64, and validate Git blob identity plus byte size before comparing the payload. Never interpret absent inline content as an empty published file. The October 28 Epic ME source patch was uploaded correctly but failed inline-only verification. Existing immutable transactions use only the reviewed hash-pinned temporary-bridge repair; do not edit their payloads. Require large-file, corruption, missing-file and immutable-recovery offline tests.
