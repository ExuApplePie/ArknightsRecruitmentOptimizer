# 0013. Treat upstream data as untrusted

* Status: Accepted
* Date: 2026-12-16

## Context
The recruitment data comes from a community repository, and a weekly automation turns changes
in it into a pull request. Whoever controls that repository (or a compromised account) controls
the input. Nothing from it is ever executed, but its text is shown in the overlay and console,
and is copied into a PR description, and its numbers drive the advice the user acts on.

## Decision
Defence in depth, each layer independent:

1. **Fetch limits** (`build_pool.fetch_json`): https only; one allowed host
   (`raw.githubusercontent.com`); redirects to any other host are refused; 64 MiB cap (the real
   file is about 20 MiB); strict UTF-8; JSON `NaN`/`Infinity` rejected; deeply nested input
   rejected; the top level must be an object. The data is parsed as JSON only, never loaded
   with anything that can run code.
2. **Injection-focused validation** (`validate.py`): names and tags may contain anything a real
   name could (any script, accents, apostrophes, quotes, digits), so a game update never needs a
   code change. Refused: control, format (bidi, zero-width), surrogate, private-use and
   unassigned characters, line breaks and odd spaces, and the characters meaningful to Markdown,
   HTML, shells and templates (`` < > [ ] { } ` \ $ | ; & * # % ^ = ~ @ ``). Ids must match a
   fixed pattern and be unique; rarities 1-6; every operator tag must be in the pool's tag
   list; counts and time windows must be plausible, with wide margins.
3. **Validate again on load.** The same checks run when the bundled or a user-supplied pool file
   is read, so a hand-edited or tampered file is refused too.
4. **Change size is reported, not blocked.** A refresh that adds or removes many operators
   (more than 25) or tags gets a note in the console and PR text. Detecting game updates stays
   fully automatic.
5. **Workflow hygiene.** Read-only token by default, write access only on the refresh job; no
   upstream text is interpolated into shell commands; the job fails if anything other than
   `recruit_pool.json` changed; a human reviews and merges every refresh.

## Consequences
* A hostile or broken feed fails the weekly job loudly instead of producing a PR.
* Game updates, including new operators and tags with ordinary names, flow through with no
  code change. Only data containing characters that could act on a reader is stopped.
* The data is still only as trustworthy as the person who merges the PR; the checks make that
  review small and focused, they do not replace it.

## Not done
* The upstream ref is the moving `master` branch, not a pinned commit. The fingerprint and human
  review cover this; pinning would need extra bookkeeping on every refresh.
* GitHub Actions used by the workflows are referenced by version tag, not commit SHA.
* A PR opened with the default `GITHUB_TOKEN` does not trigger CI on itself; run CI by pushing
  an empty commit or using a PAT/GitHub App token if that matters.
