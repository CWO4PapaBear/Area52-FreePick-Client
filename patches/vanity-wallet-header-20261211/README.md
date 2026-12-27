# Vanity currency header

Follow-up to the deployed shared-wallet client. Apply VanityStore.patch after patches/development-cloud-20261211/ui.patch. Restores the original decorative counter surrounds, moves the two counters to the left after the collection emblem, loads the Bazaar Token and Rune of Descension icons, and left-aligns each balance three pixels after its icon. Late item-cache updates refresh the icons. Wallet reset retains the original non-wallet header and click behavior.

The complete Development candidate passed Lua 5.1 header tests, full-file syntax checks, unchanged non-header comparison, archive readback preserving 92 other members, exact rollback and later-drift rejection, and stable PowerShell CheckOnly. The standalone test_header.py exercises header.lua using lupa.lua51. No server, wallet accounting, DLL, public channel or launcher executable change is included.

This commit publishes source only. It does not upload launcher assets, promote a feed, install client files or publish patch notes.
