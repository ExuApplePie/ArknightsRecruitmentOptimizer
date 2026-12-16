# 0004. Game data source, slim pool and drift detection

* Status: Accepted
* Date: 2026-12-16

## Context
Operators, tags and the rarity table change with game updates. The author did not know where
to get machine-readable data and was worried about updates silently changing results.

Findings from research on 2026-12-16:
* The widely cited `Kengxxiao/ArknightsGameData` stopped updating the global (YoStar)
  servers in October 2023; only the Chinese server data continues there.
* `ArknightsAssets/ArknightsGamedata` publishes automated dumps per server; its `en` folder
  holds `gacha_table.json` (tags, recruit rules, the full recruitable operator list) and
  `character_table.json` (rarity, class, position and recruitment tags per operator).
* The character table is about 20 MB; everything the solver needs fits in about 26 KB.
* The game defines 31 tags, 29 of which appear on recruitable operators. The old hard-coded
  list had 28 and lacked `Elemental`.

## Decision
1. Treat the two tables above (English server) as the single upstream source.
2. `build_pool.py` distils them into `recruit_pool.json`, committed in the repository and
   bundled with the app.
3. The pool carries a **fingerprint**: a SHA-256 over the tags, rarity table, special tags
   and every operator's tags/rarity, excluding build metadata. Rebuilding from unchanged data
   gives the same fingerprint.
4. `ark-recruit data check` rebuilds from upstream and exits 3 if the fingerprint differs.
   A weekly GitHub Action runs it and, on drift, opens a pull request with the rebuilt file
   for human review (0010).
5. The tag list used for screen reading comes from the pool, not from a constant.

## Consequences
* "Tag combinations haven't changed" becomes a checkable fact, with a review gate before any
  change ships.
* The project depends on one community repository; if it disappears the build step fails
  loudly (0006) and the bundled pool keeps working.
* New recruitable operators appear after a reviewed data PR, not instantly at game update.

## Alternatives considered
* Download the large tables at run time: slow, needs network, no review step.
* Extract data from the game client ourselves: heavy, fragile and legally murkier.
* Chinese-server repository: wrong server for English tags and a different operator set.
