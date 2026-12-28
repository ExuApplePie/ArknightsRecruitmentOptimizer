# 0003. Recruitment rules model and its assumptions

* Status: Accepted
* Date: 2026-12-16

## Context
To replace the website the project must reproduce how the game decides which operators a set
of tags can give. The game's own table (`gacha_table.json`) provides the duration-to-rarity
table and the rule text; operator tags come from `character_table.json`.

## Decision
The solver implements exactly these rules:

1. A combination of up to three tags yields every recruitable operator that carries **all** of
   those tags (intersection, not union).
2. The chosen duration limits which star ratings can appear, taken from `recruitRarityTable`
   (for example at 9:00:00 only 3★-5★).
3. "Top Operator" and "Senior Operator" are tags derived from rarity (6★ and 5★). Their
   special unlock (`specialTagRarityTable`) applies **only at the maximum duration**, matching
   the game's own wording ("...and the recruitment time is set to 9 hours...").
4. A combination whose operators equal those of a smaller subset is dropped as redundant.
5. Overlay highlights are combinations that guarantee a configurable minimum rarity
   (default 4★), plus Robot combinations that can give 1★ operators, with the longest
   duration at which 1★ can still appear.

**Assumptions to verify:** rules 1 and 3 are the community-standard behaviour and match the
game's text, but are inferred rather than read from code. They are covered by unit tests
(`tests/test_solver.py`) and can be cross-checked against the website (0002).

## Consequences
* Results are deterministic and explainable (the overlay can say why a row appears).
* Below the maximum duration "Top Operator" produces nothing, so the app evaluates at the
  configured duration (default 9:00:00) rather than guessing.

## Alternatives considered
* Union semantics (any selected tag): contradicts how every established calculator and the
  game's guarantee wording behave.
* Probability weighting per operator: the game does not publish weights; presenting guesses
  as numbers would mislead.
