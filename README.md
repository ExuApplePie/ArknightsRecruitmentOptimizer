# Arknights Recruitment Optimizer

Reads the tags on the Arknights recruitment screen and shows, in a transparent overlay, which tag
combinations are worth taking: guaranteed 4★ or better, and Robot for a 1★ operator. It works
from the official **PC client** on Windows. Everything is computed locally from the game's own data, so no
website is involved.

## Install

Download `ark-recruit.exe` from the [latest release](../../releases/latest), or from source:

```
pip install .
ark-recruit
```

Run the game in **borderless fullscreen** or a window. The window title must be `Arknights`
(change `[window] title_regex` if yours differs). Open the recruitment screen and press
**Ctrl+Alt+R**. A "Scanning…" card appears at once and the result follows in well under a
tenth of a second ([measurements](docs/PERFORMANCE.md)). The overlay also lists the tags it saw.

Tesseract is the main tag reader, loaded into the app, which is what makes scans fast. The
downloaded `.exe` **already contains it** (about 30 MB of the file), so there is nothing to
install. If you run from source, install
[Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) (the default location is found
automatically, or set `[detection] tesseract_dir`). Without it only the tags that have an image
template can be read. `ark-recruit doctor` tells you which case you are in.

### Changing the hotkeys

Works the same for the downloaded `.exe` and for a source install. The settings file is created
on first run in `%APPDATA%\ark-recruit\config.toml`.

```
ark-recruit config set hotkeys.scan ctrl+shift+s     # change one key (validated, comments kept)
ark-recruit config open                              # or edit the whole file in your editor
ark-recruit config path                              # where the file is
```

Restart the app afterwards. Keys are written as `ctrl+alt+r`, `win+1`, `ctrl+shift+f5` and so
on; a bad or clashing combination is refused and the file is left unchanged.

## Hotkeys (defaults)

| Keys | Action |
|------|--------|
| Ctrl+Alt+R | Scan the recruit screen and show the overlay |
| Ctrl+Alt+W | Start or stop **watch mode** (see below) |
| Ctrl+Alt+H | Show or hide the overlay |
| Ctrl+Alt+Q | Quit |

### Watch mode

Press Ctrl+Alt+W once and the helper stays in a loop: every time the recruitment screen appears
(after you hire, skip the bag animation and open the next slot) or its tags change, it reads the
tags and shows the result by itself. The last answer stays up when you leave the screen, so it
never looks like the program quit. Press Ctrl+Alt+W again to stop, and Ctrl+Alt+Q to quit (every
card lists the keys). If the mouse covers a tag it
says "Move the mouse" and carries on looking, so the answer appears as soon as you move it; no
key press is needed.

It is light: while nothing changes it only looks at a thin strip of the window a few times a second
(a few percent of one core, see docs/PERFORMANCE.md) and reads the full screen only when that strip
changes. Set `[detection] auto_scan = true` to start in watch mode when the program starts, and
`auto_scan_interval_seconds` to change how often it looks.

### Collecting pictures of new tags (experimental)

Image templates exist for only some tags. Set `[detection] collect_tag_samples = true` and every
tag the reader is sure about that has no template is saved as a small picture of just that
button, three per tag and size, in `%APPDATA%\ark-recruit\tag_samples\<Tag>\`. Only the button
is saved, not the screen. To turn them into templates run
`python scripts/build_templates.py --samples <that folder>`, then check the result. Off by default.

### What the overlay shows

Combinations that guarantee 4★ or better, plus **1★-only** combinations (those whose every
possible operator is a 1★ robot, such as Elemental, Robot, or Crowd-Control with Melee) with the
longest recruitment time that still allows 1★: 3:50:00 or less. `[solver] robot_one_star` is on by default; set it to `false` to hide every 1★ row.
The "Move the mouse" card only appears when a screen has no answer yet; hovering over a tag
while an answer is showing leaves the answer alone.

## Building from source

You need Windows, Python 3.11 or newer, and [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki)
(for fast reading; the default install folder is found automatically).

Run it without building anything:

```powershell
git clone https://github.com/ExuApplePie/ArknightsRecruitmentOptimizer.git
cd ArknightsRecruitmentOptimizer
python -m venv .venv
.venv\Scripts\activate
pip install .
ark-recruit doctor
ark-recruit
```

Build your own `ark-recruit.exe` (this is what the release workflow does):

```powershell
pip install -e ".[dev]"
python scripts/collect_tesseract.py build/tesseract "C:\Program Files\Tesseract-OCR"
pyinstaller --clean --onefile --name ark-recruit --collect-data arknights_recruit `
  --add-data "build/tesseract;tesseract" packaging/entry.py
dist\ark-recruit.exe doctor
```

The exe appears in `dist\`. To check it matches a release, compare
`(Get-FileHash dist\ark-recruit.exe).Hash` with the release's SHA-256: builds are not guaranteed to
be byte-identical across machines, so a different hash from a self-build is normal; the release
hash is for verifying the *download*.

How the commands differ:

| | Installed with pip | Built exe |
|---|---|---|
| Start | `ark-recruit` (or `python -m arknights_recruit`) | `dist\ark-recruit.exe`, or double-click |
| Any subcommand | `ark-recruit doctor`, `ark-recruit config set ...` | `ark-recruit.exe doctor`, `ark-recruit.exe config set ...` |
| Needs Python | yes | no |
| Needs Tesseract installed | yes (or `tesseract_dir` set) | no, it is inside the exe |
| `ark-recruit` on your PATH | only if the venv is active or Scripts is on PATH | no: use the full path or add the folder to PATH |
| Update | `git pull`, then `pip install .` again | rebuild, or download a new release |
| Settings | `%APPDATA%\ark-recruit\config.toml`, the same file for both | same |

If you skip `collect_tesseract.py` and `--add-data`, the exe still builds but has no bundled OCR;
it then looks for an installed Tesseract like a source install does, and `doctor` says so.

## Command line

```
ark-recruit                          # live overlay (default)
ark-recruit scan screenshot.png      # read a screenshot and print combinations
ark-recruit solve Healing Defender   # no screenshot needed; --minutes, --all
ark-recruit data check               # is the bundled operator data still current? (exit 3 = changed)
ark-recruit data build               # rebuild it from the upstream game data
ark-recruit doctor                   # check settings, hotkeys and that fast OCR is active
ark-recruit config init              # write a commented default config
ark-recruit config set hotkeys.scan ctrl+shift+s   # change a setting; also: config open, config path
```

## Keeping up with game updates

Operator and tag data comes from the community-maintained
[ArknightsAssets/ArknightsGamedata](https://github.com/ArknightsAssets/ArknightsGamedata) (English
server). The package ships a small snapshot with a content fingerprint. A weekly GitHub Action runs
`data check` and, if the upstream recruitment data changed, opens a pull request with the new
snapshot. Merging it and bumping the version publishes a release automatically.

The repository setting *Actions → General → Allow GitHub Actions to create and approve pull
requests* must be enabled once for that to work.

## Design

Decisions and their reasons are in [`docs/adr`](docs/adr). Development:

```
pip install -e ".[dev]"
pytest && ruff check . && mypy
```

The overlay, Windows capture and hotkey code can only run on Windows; everything else, including
detection against real screenshots, is tested on Linux and Windows in CI.
