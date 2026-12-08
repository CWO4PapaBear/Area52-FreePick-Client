# Combined Cloud client release

Delivered with area52-combined-cloud-release-20261207. Three managed components change: patch-D, patch-E and the approved free-unlearning Extensions.dll. The other 507 components retain their public hashes. Cloud vanity/Character Creation catalog members were preserved over stale local copies.

The DLL's shared unlearning-cost calculation returns zero only when CONFIG_AREA52_FREE_RESETS is enabled; absent/false values preserve the previous calculation and all other eligibility checks. The minimal source patch applies to the reviewed AscCARules.cpp transcription, not an assertion that an upstream DLL can use the same binary offsets. Hash-pinned native verification covered 432 cost cases, 48 preview cases and two shield-conflict cases; reverse patch restores the exact baseline. Existing preview and database-link corrections remain intact.

Baseline DLL: 0abb7cb9e3f12fbd468bd8d3603998d8b6b6d6129c8c2faa14588fae557e02bc
Delivered DLL: 72e714af4ddbbb7f25637b4286f9a03e759ace15e96f9f0213fc0652446713df

spell-changes.json records only the changed decoded Spell.dbc fields. Preserve labels from future public revisions during regeneration. Binary archives remain release assets.

The Cloud runner now guards the single worldserver configuration replacement with backup/readback and rollback. UTF-8 SQL and additional narrowly listed migration tables support the combined release. The integrated DLL gate pins this release identity and both hashes. Offline activation/recovery and publication regression suites passed; live feed, actual launcher delivery, catalog adoption and Discord receipt were verified.
