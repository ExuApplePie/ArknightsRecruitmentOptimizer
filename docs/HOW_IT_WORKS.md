# How it works

The README covers installing and using the app. This file explains what it does behind the
scenes, the optional and experimental features, and how the project is maintained.

## What the overlay shows

Combinations that guarantee 4★ or better, plus 1★-only combinations: those whose every possible
operator is a 1★ robot, such as Elemental, Robot, or Crowd-Control with Melee. 1★ operators can
only be recruited at short durations, so these rows say "set 3:50:00 or less".

Operators are grouped by rarity, rows that guarantee a 5★ or 6★ are tinted and badged, and a
"Saw:" row lists the tags the reader found, with doubtful ones marked `?`.

Settings (in `%APPDATA%\ark-recruit\config.toml`, edit with `ark-recruit config open`):

| Setting | Default | Meaning |
|---|---|---|
| `[solver] robot_one_star` | `true` | Show 1★-only combinations. `false` hides every 1★ row. |
| `[solver] min_guaranteed_stars` | `4` | Lowest guaranteed rarity worth showing. |
| `[detection] auto_scan` | `false` | Start in watch mode when the program starts. |
| `[detection] auto_scan_interval_seconds` | `0.25` | How often watch mode looks at the screen. |
| `[detection] save_failures` | `true` | Keep a screenshot of an unreadable scan (see Privacy). |
| `[detection] min_confidence` | `0.6` | How sure the reader must be before a result is trusted. |
| `[detection] tesseract_dir` | empty | Folder with Tesseract, only if it is installed somewhere unusual. |

## Reading the screen

1. The game window is captured (about 30 ms at 1440p).
2. The tag buttons are found by their layout, with no fixed screen coordinates, so any resolution
   and window size works (about 5 ms).
3. Each button is read by Tesseract running inside the app, and the text is snapped to the fixed
   list of tags in `vision/tags.py`. Image templates act as a second opinion for the tags that
   have one.
4. An unsure read is repeated on fresh frames, keeping the best reading of each button, because
   the drifting dust particles rarely ruin the same button twice.
5. If the mouse cursor covers a tag, the card says so instead of guessing.

Timings and the reasoning behind them are in [PERFORMANCE.md](PERFORMANCE.md). The test suite and
its known gaps are in [TESTING.md](TESTING.md).

## Watch mode

Ctrl+Alt+W starts a loop that rescans by itself whenever the recruitment screen appears or its
tags change. The last answer stays up when you leave the screen. If the mouse covers a tag it
shows "Move the mouse" and keeps looking, and if an answer is already showing, hovering over a
tag leaves it alone.

It is cheap because it does not read the screen on a timer. Each check captures only a thin
strip of the window around the tag buttons, shrinks it to a small grey picture and compares it
with the previous one. The full read runs only when the strip changed and then stopped moving.
While a recruitment screen is up it checks four times a second, and while none is up about six
times a second so a reopened screen is noticed quickly. Idle cost is a few percent of one core.

## Privacy

Screenshots are processed in memory and not written to disk, with three exceptions:

- A manual scan that finds the recruitment screen but cannot read it reliably saves the full
  screenshot and a text file to `%APPDATA%\ark-recruit\failures\`. It may show your account
  name. Turn it off with `ark-recruit config set detection.save_failures false`.
- If the bundled in-process OCR is unavailable and the command-line fallback is used, the button
  crop is passed to Tesseract through a short-lived temporary file, deleted afterwards.
  `ark-recruit doctor` shows which backend is active.
- With the experimental `collect_tag_samples` setting on (off by default), pictures of single tag
  buttons are saved, in watch mode too (see below).

Watch mode never saves full screenshots.

## Collecting pictures of new tags (experimental)

Image templates exist for only some tags. Set `[detection] collect_tag_samples = true` and every
tag the reader is sure about that has no template is saved as a small picture of just that
button, three per tag and size, in `%APPDATA%\ark-recruit\tag_samples\<Tag>\`. Only the button is
saved, not the screen. To turn the pictures into templates:

```powershell
python scripts/build_templates.py --samples "$env:APPDATA\ark-recruit\tag_samples"
```

Look through the pictures first and delete any with dust or the cursor in them, because the
folder name is the label. Off by default.

## Keeping up with game updates

Operator and tag data comes from the community-maintained
[ArknightsAssets/ArknightsGamedata](https://github.com/ArknightsAssets/ArknightsGamedata) (English
server). The package ships a small snapshot with a content fingerprint. A weekly GitHub Action runs
`ark-recruit data check` and, if the upstream recruitment data changed, opens a pull request with
the new snapshot. Merging it and bumping the version publishes a release automatically.

The repository setting Actions → General → Allow GitHub Actions to create and approve pull
requests must be enabled once for that to work. Upstream data is treated as untrusted; see
[ADR 0013](adr/0013-treat-upstream-data-as-untrusted.md).

## Releases

Bumping `version` in `pyproject.toml` and merging to `main` makes the release workflow tag the
commit, run the tests, build the Windows executable and publish a GitHub release with the
SHA-256 of the exe in the notes. The exe is not code-signed.

## Development

```powershell
pip install -e ".[dev]"
pytest
ruff check .
mypy
```

The overlay, Windows capture and hotkey code only run on Windows. Everything else, including
detection against real screenshots, is tested on Linux and Windows in CI.

## Design decisions

The decisions and their reasons are recorded in [adr](adr). Start with
[0012 tag detection](adr/0012-tag-detection.md) for how the reader works and why.
