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
**Ctrl+Alt+R**. Hotkeys can be changed in the config file.

Optional: install [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki) so tags that have not
been seen in a screenshot yet can still be read. Without it those tags are reported as unreadable.

## Hotkeys (defaults)

| Keys | Action |
|------|--------|
| Ctrl+Alt+R | Scan the recruit screen and show the overlay |
| Ctrl+Alt+H | Show or hide the overlay |
| Ctrl+Alt+Q | Quit |

Set `[detection] auto_scan = true` to scan on its own whenever the recruit screen appears.

## Command line

```
ark-recruit                          # live overlay (default)
ark-recruit scan screenshot.png      # read a screenshot and print combinations
ark-recruit solve Healing Defender   # no screenshot needed; --minutes, --all
ark-recruit data check               # is the bundled operator data still current? (exit 3 = changed)
ark-recruit data build               # rebuild it from the upstream game data
ark-recruit config init              # write a commented default config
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
