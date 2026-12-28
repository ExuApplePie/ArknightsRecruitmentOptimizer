# Test suite: what is covered, why, and what is not

331 test cases in 12 files (`pytest` counts each parametrised value as a case). Run them with

```
pip install -e ".[dev,ocr]"
pytest && ruff check . && mypy
```

Tests that need the in-process Tesseract engine or Tesseract itself **skip** (they do not fail)
when it is not installed, so a plain CI runner still passes; on a machine with Tesseract every
case runs. Everything runs offline: game data is a small synthetic copy (`tests/conftest.py`).

## Coverage matrix

Measured on 2026-12-23 on Windows with Tesseract installed: 302 passed, none skipped, 79% overall
(line and branch coverage, including `scripts/`). `test_windows.py` was added after that
measurement, so the rows it touches say "not re-measured".

✅ tested · 🟡 partly tested · ❌ no automated test · – does not apply. "Real data" means real
screenshots, the bundled pool or a real Tesseract install.

| Area | Coverage | Normal use | Errors and edge cases | Real data |
|---|---:|:-:|:-:|:-:|
| Solver (`solver.py`) | 97% | ✅ | ✅ | ✅ |
| Overlay text rows (`rows.py`) | 100% | ✅ | ✅ | ❌ |
| Settings (`config.py`) | 97% | ✅ | ✅ | – |
| Pool building and validation (`build_pool.py`, `pool.py`, `validate.py`) | 100% | ✅ | ✅ | ✅ |
| Finding the tag buttons (`vision/grid.py`) | 95% | ✅ | 🟡 selected tags are simulated | ✅ |
| Reading tags (`vision/classify.py`, `vision/reader.py`) | 91–95% | ✅ | ✅ | 🟡 13 of 29 tags |
| Tesseract engine (`vision/tesseract_api.py`) | 88% | ✅ | 🟡 | ✅ |
| Sample collection (`vision/samples.py`) | 100% | ✅ | ✅ | ✅ |
| Scan cycle and watch loop (`app.py`) | 97% | ✅ | ✅ | ❌ fakes only |
| Change detector (`watch.py`) | 98% | ✅ | ✅ | 🟡 |
| Command line (`cli.py`) | 95% | ✅ | ✅ | 🟡 |
| `scan IMAGE` (`runtime.py`) | 46% (whole file) | ✅ | ✅ | ✅ |
| Hotkey parsing, overlay placement (`hotkeys.py`, `geometry.py`) | 80–95% | ✅ | ✅ | – |
| Live startup (`run_live` in `runtime.py`) | not re-measured | 🟡 hotkey wiring | ❌ | ❌ fakes only |
| Hotkey registration and presses (`hotkeys.py`) | not re-measured | ✅ posted message | 🟡 unknown id only | 🟡 no real key press |
| Overlay drawing (`overlay/tk_overlay.py`) | 25%* | ❌ by hand | ❌ | ❌ |
| Overlay window styles (`winapi.py`) | not re-measured | 🟡 click-through flags | ❌ | ✅ real window |
| Window search and cursor (`winapi.py`) | not re-measured | ❌ by hand | ❌ | ❌ |
| Screen capture (`capture.py`) | not re-measured | 🟡 colour order, size | 🟡 no window | ❌ fake pixels |

\* Only definitions that run on import; no behaviour is tested. "By hand" means the maintainer
checks the live app against the game instead.

To measure again (`pip install coverage` first; it is not in the `dev` extra):

```
coverage run --branch --source=src/arknights_recruit,scripts,packaging -m pytest
coverage report -m
```

A covered line is not proof that a test would notice a bug in it. When a test guards something
important, break the code on purpose and check that the test fails.

## How the suite is organised

| File | Cases | What it protects |
|---|---:|---|
| `test_vision.py` | 101 | Finding and reading the tag buttons; OCR and latency |
| `test_config.py` | 32 | Settings file, validation, and editing settings from the command line |
| `test_untrusted_data.py` | 37 | Treating downloaded game data as hostile |
| `test_rows_and_app.py` | 31 | The scan cycle: reading, retrying, solving, what the overlay is told |
| `test_watch.py` | 26 | Watch mode: the change detector and the loop around the mouse cursor |
| `test_hotkeys_geometry.py` | 23 | Hotkey parsing and overlay placement maths |
| `test_build_pool.py` | 16 | Turning game tables into the recruitment pool |
| `test_solver.py` | 19 | Which operators a tag combination can produce |
| `test_cli.py` | 25 | The command line as a user runs it |
| `test_images_and_workflows.py` | 5 | Images on non-ASCII paths, and the data-refresh workflow's file guard |
| `test_packaging.py` | 9 | Bundling Tesseract into the exe, and `doctor` |
| `test_windows.py` | 7 | Hotkey messages, capture colours, click-through, hotkey wiring (Windows only) |

Three kinds of evidence are used, in this order of preference: **real screenshots** (for what
the screen really looks like), **the bundled real pool** (for game rules that must stay true after
a data refresh), and **small synthetic data** (so each rule is tested in isolation and fast).

## `test_vision.py`: reading the screen (101)

Real screenshots live in `tests/fixtures/` with their labels in `manifest.json`: four different
tag sets at 1080p and at 1440p, plus the recruitment menu (a screen that must *not* be read).

* **`test_grid_finds_five_tag_buttons` (8, one per screenshot).** The five tag buttons are found
  by shape, and exactly one slot is empty. Everything else depends on this.
* **`test_grid_accepts_tag_row_spacing_and_rejects_wider_spacing`.** Drawn buttons at tag spacing
  are found; the same buttons about three heights apart (the time selector's arrows) are not.
* **`test_loose_template_match_counts_only_without_ocr` (2).** A merely good image match is
  ignored when OCR is available and used when it is not.
* **`test_menu_screen_is_not_the_recruit_screen` (2).** The menu screen must report "not the
  recruitment screen" rather than invent tags; this is what stops false overlays.
* **`test_grid_layout_is_resolution_independent`.** Button boxes agree between 1080p and 1440p
  once divided by screen height, so one detector serves every resolution.
* **`test_reads_bundled_screens_exactly` (8).** Template matching alone reads every screenshot
  correctly. Guards the backup reader.
* **`test_templates_transfer_across_resolutions` (2).** Templates learned at 1440p read 1080p
  and the other way round, so a resolution change does not need new data.
* **`test_unknown_tag_is_reported_unreadable_not_guessed`.** A tag with no template must come
  back as `?` with zero confidence, never as the nearest wrong tag (this was a real bug).
* **`test_bundled_templates_cover_the_seen_tags`.** Every tag in the labelled screenshots has a
  template.
* **`test_reader_reports_tags_in_the_fixed_vocabulary_spelling`.** Reads come back with ASCII
  hyphens (`Fast-Redeploy`) as the pool spells them. Before this, an en dash made the solver
  find nothing for dashed tags.
* **`test_fixed_vocabulary_matches_the_pool`.** Every tag in the hand-kept `ALL_TAGS` list exists
  in the pool, so the reader can never return a tag the solver rejects.
* **`test_every_pool_tag_can_be_read`.** The reverse: a data refresh that adds a tag fails until the
  tag is added to `ALL_TAGS`.
* **`test_lookalike_tags_are_not_flagged_unsure` (8).** Medic/Melee and Sniper/Starter, which
  look alike, must clear the confidence threshold when read correctly (they used to be flagged
  "unsure" every time).
* **`test_ocr_alone_reads_1440p_screens` (4).** OCR snapped to `ALL_TAGS`, with no templates at
  all, reads every 1440p screenshot with confidence of at least 0.6. This is the main reader.
* **`test_ocr_with_templates_reads_every_bundled_screen` (8).** The production combination reads
  all screenshots. It includes the one 1080p `AoE` button that OCR alone misreads (a speck) and a
  template rescues.
* **`test_ocr_snaps_noisy_text_to_the_vocabulary`.** Stray marks around OCR text (`- Sniper`),
  case, en dashes, empty text and gibberish are handled.
* **Latency (2).** Reading a frame stays under 100 ms and solving under 20 ms. See
  `docs/PERFORMANCE.md` for why.
* **Finding Tesseract (3).** The library plus language data are both required; a configured
  folder is searched first; and with no engine and no `pytesseract` the reader degrades to
  "unavailable" instead of crashing. Matters for a packaged exe that cannot assume an install.

* **Selected tags (28).** A clicked tag turns blue. One selected tag is still read, and one to
  three never produce a wrong answer. The blue is painted onto real screenshots, not captured.
* **Imperfect text (4).** Near misses (`Specialis`) snap to the right tag without being called
  certain; text between two tags (`Supporte`) scores too low to be trusted.
* **OCR against templates (6).** Which reader wins when they agree, disagree or see nothing.
* **Fallbacks (6).** Command-line Tesseract, a library that will not load, `TESSERACT_DIR`, a
  template file that is missing or saved again, a failed sample save, and a tiny picture.

Sample collection (3 tests, in `test_vision.py`): a picture is saved only when the reader is sure
of the tag and the tag has no template, no more than three per tag and size, the cap survives a
restart, and a reader without a collector writes nothing. The reader test removes the Guard and
Sniper templates because every tag in the fixtures already has one.

## `test_rows_and_app.py`: the scan cycle (31)

Uses fake sources, readers and overlays, so the whole cycle runs without a game or a display.

* **Rows (7).** Too many rows get a "+N more combinations" note; operators are grouped by
  rarity, highest first; every operator is shown by default (no "+N more"), while an explicit
  limit still shortens a list; robot rows state their time limit; 5★ and 6★ rows have highlight
  styling (`HIGHLIGHT_BACKGROUND`/`BADGES`); the "Saw: …" line marks doubtful tags with `?`.
* **Refusals (4).** Missing game window, wrong screen, low confidence and "not five tags" each
  show a clear message and never a guess. Behind this is the project's rule to fail loudly.
* **Errors (1).** A scan that raises replaces the "Scanning…" card, is logged and releases the
  lock.
* **`test_scan_shows_highlights`, `test_scan_with_nothing_worth_showing`.** The normal and the
  empty outcome, each followed by the "Saw" line.
* **`test_scanning_acknowledgement_is_drawn_before_the_screen_is_captured`.** The "Scanning…"
  card is shown before `grab()`, so the key press is acknowledged at once.
* **Retry (1).** An unsure read is repeated on a fresh frame and the best reading of each button
  is kept (dust drifts, so it rarely ruins the same button twice); no failure screenshot is saved
  when the retry succeeds.
* **Cursor (2).** The cursor over a tag gives "Mouse is covering a tag" and saves nothing; an
  unsure read with the cursor elsewhere gives the generic message and *is* saved.
* **Auto-scan (6, now the single-shot path of watch mode).** Shows once per new screen, redraws when tags change, hides when the screen
  goes away, stays quiet on unsure reads, shows the same tags again after leaving, and skips when
  a manual scan holds the lock.
* **Saved failures (1).** An unreadable scan writes a PNG and a text file for later study.
* **Other (2).** Toggle/shutdown reach the overlay; `Elemental` is in the fixed list.

## `test_config.py`: settings (32)

* **Defaults and overrides (3).** The shipped default file parses to the defaults, so the two
  cannot drift apart.
* **`test_invalid_settings_are_rejected` (12).** Bad corner, opacity, rows, minutes, stars, log
  level, types, a duplicate hotkey and a malformed hotkey are refused with a `ConfigError`,
  not a crash later.
* **Warnings (2).** Unknown keys are ignored with a warning (typos stay visible); single-key
  hotkeys warn because they fire while typing.
* **Files (2).** An explicit missing file is an error; a real file is read.
* **Editing from the command line (9).** `config set hotkeys.scan ctrl+shift+s` is how a user of
  the packaged `.exe` changes keys. Covered: other settings and comments survive; a trailing
  comment is kept; numbers and booleans are written as TOML; missing keys and sections are added;
  four kinds of invalid result are refused; and the command leaves the file unchanged when the
  new value is bad.

## `test_untrusted_data.py`: hostile upstream data (37)

The operator data is downloaded from a third party, so it is validated as untrusted
(ADR 0013).

* **Names (15 + 1).** Bidirectional-text overrides, terminal escapes, markdown fence escapes,
  HTML, links, shell metacharacters, over-long names, zero-width and non-breaking spaces and the
  empty name are all rejected; real names with accents or apostrophes pass.
* **Structure (4).** Bad ids, out-of-range rarity, foreign tags, duplicate ids and an implausible
  number of operators are rejected; a tampered pool file is refused at load.
* **Churn (1).** A large change is reported but not blocked (informational by design).
* **Bundled data (1).** The shipped pool passes its own validation.
* **Redirects (6).** A redirect to another host, or down to plain HTTP, is refused, and the
  downloader is really built with that guard.
* **Numbers and files (4).** Implausible tag counts, times, rarity windows and special tags are
  rejected; many changed tags are reported; a broken pool file is a clear error.
* **Downloads (5).** Only HTTPS GitHub-raw URLs are fetched; `NaN`, non-objects, invalid
  UTF-8, deeply nested and over-size bodies are rejected.

## `test_build_pool.py`: game tables to pool (16)

Synthetic game tables (`conftest.py`) exercise each rule separately: recruitment text parsing;
names with literal quotes; skipping unobtainable operators and tokens; same name at two rarities
resolved by star; tags derived from profession, position and listed tags; rarity windows and
special tags converted to stars; unresolvable operators, unknown professions and tags the game
never defined all fail loudly; the content fingerprint is stable and changes when tags or rarity
windows change; missing fields and odd values are refused; the pool round-trips through JSON; an unknown schema is rejected; and the real
bundled pool satisfies the structural game rules (all Top Operators are 6★, and so on).

## `test_solver.py`: recruitment rules (19)

A combination guaranteeing exactly 4★ is highlighted and one that can give 3★ is not. All tags must match; Top Operator guarantees 6★ only at the maximum time; Senior Operator
guarantees 5★; 6★ never appear without Top Operator; duration limits the rarity window (and an
out-of-range time is rejected); tags that narrow the result are kept and redundant ones dropped;
highlights show guaranteed 4★+ and robot 1★ and can hide robots; unknown tags do not crash; and
`test_real_pool_known_combinations` pins well-known community results against the real pool, so
a bad data refresh is noticed. Four tests cover 1★-only combinations: Elemental alone is shown
without the Robot tag, the setting hides them, Melee (which also gives higher rarities) is not
treated as 1★-only, and the real pool is checked, so that the known minimal combinations
(Elemental, Crowd-Control + Melee/Vanguard, Nuker + Specialist, Sniper + Support) are pinned
and a data refresh that changes them is noticed. `test_rows_and_app.py` adds one test that the
row says "1★ only".

## `test_watch.py`: watch mode (26)

* **Change detector (10).** A dust-sized change is ignored while a real change is not; the first
  look reads at once; an unchanged screen is never re-read; a changed screen waits until it stops
  moving; an endlessly animated one is read after 1.5 s anyway; two reads are never closer than
  0.15 s; an unsure read is retried only three times; a blocked read is looked at again after
  1 s; a read skipped because a manual scan was running is repeated; leaving the recruitment
  screen and coming back rescans; a screen fading in is tried before it stops moving, but only
  while nothing is up; the idle check interval stays at or below 0.15 s; hovering the mouse over a tag after an answer
  is up keeps that answer; `robot_one_star` (on by default) shows or hides every 1★ row end to end.
* **When things go wrong (5).** The game window closing and reopening shows the tags again; a
  window that vanishes mid-check is harmless; a source without the cheap strip is polled; an error
  in one check does not end the loop; the real watch thread reads the screen by itself.
* **Real screenshots (1).** The signature of an identical strip is identical.
* **Loop behaviour.** The mouse over a tag shows "Mouse is covering a tag" once (no flicker)
  and keeps looking; moving the mouse produces the answer with no key press; a new screen is
  shown once and nothing is redrawn or re-captured while it is unchanged; leaving keeps the last answer up;
  the same tags after a round trip are shown again; the hotkey starts and stops the loop.

The thresholds were chosen from measurements on the saved real scans (dust and a still cursor
move at most 0.5% of the signature blocks, a different set of tags at least 0.7%). That margin
is thin, which is why a false alarm only costs a re-read and a missed change is caught by the
5-second heartbeat. Not tested: the live capture of the strip and the hotkey (Windows only).

## `test_packaging.py`: the bundled Tesseract and `doctor` (9)

These skip when Tesseract is not installed (and the collector tests also need `pefile`).

* **`test_closure_is_the_root_dll_plus_only_what_it_needs`.** The DLL walk includes the library
  and its real dependencies but not unrelated graphics libraries, so the bundle stays small.
* **`test_collected_files_alone_can_read_text`.** The collected folder, on its own, starts the
  engine and reads rendered text. A missing DLL would fail here and in the build, not on a
  player's PC.
* **`test_bundle_reads_text_from_a_non_ascii_folder`.** The same bundle works from a folder named
  with non-English characters, as under some Windows user names.
* **`test_bundle_is_much_smaller_than_the_full_install`.** Under half the size of the install
  (about 30 MB of 69 MB), which is why bundling is acceptable.
* **`test_collect_fails_loudly_when_language_data_is_missing`.** No silent half-bundle.
* **`test_engine_prefers_the_bundled_folder_inside_an_executable`.** Inside a PyInstaller exe the
  bundled folder is searched before any installed copy.
* **`test_doctor_passes_with_the_fast_engine`, `test_doctor_exits_nonzero_when_ocr_is_missing`.**
  `doctor` is the CI smoke test's check, so it must succeed with the engine and exit 1 without.

## `test_windows.py`: the Windows layers (7)

Skipped on other systems. A posted `WM_HOTKEY` message runs only the matching callback; captured
pixels stay in blue-green-red order and a missing window gives nothing; a real window gets the
click-through, no-focus styles; and `run_live` wires each of the four hotkeys to its own action.
Not covered: a physical key press, a real screen grab, and whether a click actually reaches the
game.

## `test_hotkeys_geometry.py` (23) and `test_cli.py` (25)

Hotkey parsing (modifiers, function keys, punctuation, word names), the single-key flag, eight
malformed hotkeys; overlay corner placement, clamping when the window is bigger than the area,
and an unknown corner. CLI: solving, sloppy names, unknown tag, more than five tags, `--all`,
dropping redundant tags, `config init` being repeatable, and a bad config being reported rather
than raised; `--minutes`; `config path` and `config open` (the editor is faked); `scan IMAGE` on a
real screenshot, the menu and a missing file, and its refusal of an unsure read; and `data check` and `data build` with a faked
download, including exit code 3, which the weekly refresh workflow depends on.

## Known gaps

Ordered roughly by how likely they are to matter.

1. **The Windows layers are only partly tested** (`test_windows.py`). Real screen capture, a real
   key press, window search, the cursor position and the overlay's drawing are still checked by
   hand. The `network` pytest marker is declared but no test uses it. The overlay *drawing* was
   checked by rendering it to an image by hand, not by a test.
2. **Only 8 real screenshots, 4 distinct tag sets.** Live play produced 37 more saved scans
   (analysed by hand: 36 read correctly; the other was the cursor on a button) but they are not
   in the test fixtures because they show the player's account name and are large. The dust
   particles, which caused most real failures, are in the fixtures only incidentally.
3. **Over half the tags have never been read from a test image.** Image templates exist for 13
   of the 29 tags. The other 16 (`Top Operator`, `Senior Operator`, `Robot`, `Vanguard`,
   `Caster`, `Support`, `DPS`, `Survival`, `Debuff`, `Shift`, `Crowd-Control`, `Summon`,
   `Elemental`, `Nuker`, `Defense`, `Slow`) appear in no test image, so reading them depends on
   OCR alone. `Nuker`, `Defense` and `Slow` were read correctly in live scans (15 of 15), but
   those scans are not in the suite. Short tags such as `DPS` are the likeliest to be misread
   (the 3-letter `AoE` already was once). **This is the best next addition: screenshots that
   contain them, added to `tests/fixtures/manifest.json`.**
4. **Cursor detection is tested with made-up rectangles.** The size of the cursor sprite
   (about 8.5% of the screen height) was estimated from one screenshot. There is no test with a
   real frame where the cursor overlaps a button, and a cursor over the empty slot or elsewhere
   is not covered.
5. **Narrow range of displays.** Only 1080p and 1440p at 16:9, borderless, English client.
   Windowed mode with a title bar, ultrawide, 4:3 and emulator sizes, other languages and the
   light-button theme mentioned in ADR 0012 are untested.
6. **Timing tests depend on the machine.** The 100 ms budget is loose on purpose. Capture and
   Tk drawing are measured only by `scripts/benchmark_scan.py`, which needs a desktop and was
   unable to measure capture in the last run (see `docs/PERFORMANCE.md`).
7. **Retry behaviour is tested for merging, not for timing or real dust.** The 0.25 s wait and
   the limit of two retries are not asserted, and nothing proves a retried frame actually has
   different dust.
8. **First-run and packaging paths.** Creating the settings file on first run (`run_live`) is
   run by a test but not checked. The bundled-Tesseract exe is checked
   by the build's smoke test (`doctor`, `scan`, `config set`, run with the runner's own Tesseract
   uninstalled) rather than by pytest, and that workflow has so far been exercised only by a
   local build, not on GitHub's runners. The exe does not run the live overlay in that test.
9. **No cross-check against an independent source.** The `verify` extra (Playwright, comparing
   with the akgcc recruitment site) is declared but nothing uses it. Solver correctness rests on
   the synthetic tables and a handful of known combinations.
10. **Concurrency is lightly covered.** Only "auto-scan skips while a manual scan holds the
    lock"; no test for two hotkey presses in quick succession.
11. **CI and data-refresh workflows are not tested**, only the code they call.
12. **Two or more selected tags hide the recruitment screen.** The grid needs four dark buttons,
    and a selected tag is blue, so with two selected a scan says "Recruitment screen not found".
    Seen with simulated blue only: confirm it with a real screenshot, then add that to the
    fixtures. Watch mode keeps the answer that is already up.
