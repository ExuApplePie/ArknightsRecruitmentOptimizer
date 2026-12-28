# 0001. Record architecture decisions

* Status: Accepted
* Date: 2026-12-16

## Context
The project was a single-author script collection where the reasons behind choices (why OCR,
why a website, why these crop percentages) lived only in the author's head. This overhaul makes
many structural choices at once, and some depend on facts about the game that will change.

## Decision
Keep a short decision record in `docs/adr/` for every significant choice, using this
structure: context, decision, consequences, alternatives considered. Records are append-only.

## Consequences
* A future contributor (or the author in a year) can see why something is the way it is, and
  whether the reason still holds before changing it.
* Small cost: each notable decision needs a few paragraphs when it is made.

## Alternatives considered
* Comments only: they describe what the code does, not what was rejected and why.
* A wiki: drifts away from the code and is not reviewed with it.
