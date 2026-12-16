# 0011. Testing strategy

* Status: Accepted
* Date: 2026-12-16

## Context
The original project had no tests, and the riskiest parts (reading tags, knowing what a
combination yields) are exactly where silent mistakes cost the user a recruitment permit.

## Decision
* **Pure logic is tested heavily and runs everywhere**: data builder, fingerprinting, solver,
  row building, config, hotkey parsing, overlay placement, and the scan/auto-scan orchestrator
  (with fake capture, reader and overlay).
* **Synthetic game tables** (`tests/conftest.py`) exercise the builder without a network, and
  deliberately reproduce a real upstream quirk (an operator name stored with quotes).
* **Structural game rules on the real bundled pool** (Top Operator tags only 6-star operators,
  Senior Operator only 5-star, no operator carries an undefined tag) are asserted so a bad data
  refresh fails CI, while facts that may legitimately change (for example which operators are
  robots) are not.
* **Screenshot corpus for detection**: real screenshots with expected tags live under
  `tests/fixtures/`, and a test reports accuracy per tag. Failed live scans can be saved
  (`save_failures`) to grow it.
* **Not covered on Linux CI**: the Tk window and Win32 calls; the Windows smoke test in CI and
  manual checks cover them.

## Consequences
* Refactors and data updates are safe to make quickly.
* Detection accuracy becomes a number that can be tracked, not an impression.

## Alternatives considered
* Mocking the whole of Win32/Tk: brittle tests that verify the mocks, not the behaviour.
