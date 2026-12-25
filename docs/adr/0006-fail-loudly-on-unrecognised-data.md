# 0006. Fail loudly on unrecognised data

* Status: Accepted
* Date: 2026-12-16

## Context
The earlier reader coped with problems by silently dropping them: a tag that failed OCR was
skipped, `difflib` coerced garbage to the nearest tag at a 0.5 cutoff, and a bare `except`
turned any window problem into "Emulator not open". Wrong advice that looks right is worse
than no advice when someone spends a recruitment permit on it.

## Decision
* The pool builder stops with a list of every operator or tag it could not resolve (it caught
  a real mismatch on its first run: one name is stored with literal quotes upstream).
* The app refuses to show results unless it read exactly five tags with confidence above a
  threshold, and says so on the overlay instead of guessing.
* Problems are logged with context to a rotating log file.

## Consequences
* More visible "could not read" messages early on; each one is also a prompt to improve
  detection, and failed screenshots can be saved for the test corpus.
* Build failures after a game update are noisy by design; they signal the builder needs a
  small update, not that data is silently wrong.

## Alternatives considered
* Best-effort matching with a warning: easy to ignore, and still produces a plausible wrong
  answer.
