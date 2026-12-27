Development to Cloud candidate, December 11, 2026

Includes the activated account wallet Currency UI, Gold label, Mystic Enchant bulk removal and slot rearrangement, and build confirmation changes. Archive preparation preserves the four current Cloud catalog members and all 509 unchanged launcher components. No DLL or public channel change is committed here.

Current Cloud patch-E: 85a226b19292a72c7b979e738db499d0cd9092c9c8667bbabed7d8c1fbf4ad82
Candidate patch-E: c08cfd415ca1e9e837f44d2ef70686e76cc22285989909db358a05109b4dbacf

Deployment tooling blocks pre-wallet rollback after wallet use. Catalog upgrade preflight checks the existing pinned inputs as the worker user in the current worldserver namespace; activation remains separate. Stable CheckOnly passed. Existing PRs 4, 7 and 8 remain open pending full supersession review.
