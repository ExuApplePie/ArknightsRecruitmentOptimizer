# 0010. CI/CD and release automation

* Status: Accepted
* Date: 2026-12-16

## Context
Building meant running `create_executable.bat` by hand, so releases depended on one machine.
The author also wanted releases created automatically and the recruitment data kept current
(0004).

## Decision
Three GitHub Actions workflows:
1. **CI** (`ci.yml`) on every push and pull request: tests on Linux and Windows for the oldest
   and newest supported Python, `ruff` lint and format check, `mypy`, and a Windows job that
   builds the executable with PyInstaller and smoke-tests it (`solve "Top Operator" Defender`
   must print Hoshiguma), then uploads it as an artifact.
2. **Release** (`release.yml`): driven by the version in `pyproject.toml`. When a merge to
   `main` changes the version and no tag `v<version>` exists, it re-runs tests, builds the
   executable, creates the tag and publishes a GitHub Release with generated notes, the
   executable, a checksum file, and the bundled data fingerprint. Merges that do not change the
   version do nothing.
3. **Data refresh** (`data-refresh.yml`): weekly, runs `ark-recruit data check`. On drift (exit
   code 3) it rebuilds the pool and opens a pull request for review; any other failure fails
   the run visibly.

## Consequences
* Cutting a release is "bump the version, merge".
* Data changes are always reviewed by a human before they ship; they do not release themselves.
* The repository setting "Allow GitHub Actions to create and approve pull requests" must be
  enabled once for the data workflow.
* Version bumps are manual; conventional-commit tooling (release-please) could automate them
  later if wanted.

## Alternatives considered
* Tag-push releases: needs a manual tag step, which is the thing to avoid.
* Release on every merge: noisy and breaks version meaning.
* Auto-merging data refresh: would ship unreviewed rule changes.
