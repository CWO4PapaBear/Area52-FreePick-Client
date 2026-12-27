# Exorcistâ€™s Slash prerequisite tooltips

Delivered in `area52-exorcist-cloud-release-20261206`. Server repair: [PR #131](https://github.com/CWO4PapaBear/azerothcore-wotlk-coa/pull/131).

The authored Lua patch adds independently colored Heroic Strike, level 30, and Art of War talent-point prerequisites to spell and enchant-item tooltips. It does not change enchant equipping eligibility. The eleven descriptions use the approved concise text and retain the public verification/certification labels. In the Area 52 234-field Spell.dbc layout, only description field 170 changes; numeric fields remain identical. Future regeneration must preserve the then-current labels.

Apply the patch to extracted public GameTooltip.lua normalized to LF. Offline replay reproduced the delivered Lua exactly. Lua 5.1 syntax and 224 prerequisite combinations passed, as did archive member and DBC numeric-field comparisons. No DLL or launcher-binary change is included. The binary archives remain release assets rather than source files.

Baseline patch-E: `9e044a9e4d4948944c125d469198898f1731027c3cf59b9d13c57385627749e4`.
Delivered patch-E: `66db42b028502475afc5729a8bb5509bf82b16fbd9cd113a9323bc954fed4cf4`.
Manifest: `89ca5a4601452494d7ee8f1276ff0693346bfd3cc70661fe869ac7f106a187b8`.
Feed commit: `2d42dfbe43386d7732b05bd20c01059f7eda6442`.

All 509 other managed components were retained. Unrelated local Development archive drift was excluded. The live feed and uploaded patch bytes were verified with the actual launcher.
