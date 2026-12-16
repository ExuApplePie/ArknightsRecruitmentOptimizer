# 0002. Solve recruitment locally instead of driving a website

* Status: Accepted
* Date: 2026-12-16

## Context
The original tool read the tags, then used Playwright to click the same tags on
`akgcc.github.io/recruit` and left the answer on that page. The recruitment logic therefore
belonged to a site the project does not control. The code already records that earlier
choices (GamePress, Aceship) stopped being maintained, and any change to the site's button
text or layout breaks the tool. It also needs a full browser, which is most of the
executable's size and start-up time, and the answer cannot appear in a game overlay.

The author's reservation: the website is attractive because the maintainers keep it current
when the game changes which tags give which operators.

## Decision
Compute combinations inside the app from the game's own data tables (see 0003, 0004) and show
the result in an overlay. Keep the website available as an *optional cross-check*
(`--verify-with-site`, behind the `verify` extra), so the maintained site remains a second
opinion without being a dependency.

The author's concern is handled by detecting change rather than by depending on someone else:
the data carries a fingerprint, a scheduled job compares it with upstream and opens a pull
request when it differs, and the app warns at start-up when its data is stale (0004).

## Consequences
* No browser, no network at run time; faster and smaller; works offline.
* The project now owns the rules, so it owns their correctness. Mitigated by unit tests on
  structural game rules (0003) and the optional site cross-check.
* Playwright becomes an optional extra used only for verification.

## Alternatives considered
* Keep driving the website: least work, but keeps every weakness above.
* Scrape the website's data file: still depends on its undocumented layout and hosting.
* Bundle the website's code: licence and maintenance burden for no gain over using the source
  tables directly.
