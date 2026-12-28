# Arknights Recruitment Optimizer

Reads the tags on the Arknights recruitment screen and shows, in a transparent overlay, which tag
combinations are worth taking: guaranteed 4★ or better, and 1★-only combinations such as Robot.
It works with the official PC client on Windows, and everything is computed locally from the
game's own data.

## Install

Download `ark-recruit.exe` from the [latest release](../../releases/latest) and run it. Nothing
else needs installing, because the text reader (Tesseract) is built into the file. The exe is not
code-signed, so Windows may warn about it: choose More info, then Run anyway. The release notes
list the SHA-256 hash so you can check your download.

To run from source instead, see [Building from source](#building-from-source).

## Use

Run the game in borderless fullscreen or a window. The window title must be `Arknights`; if yours
differs, change `[window] title_regex` in the settings file.

Start `ark-recruit.exe`, open a recruitment slot and press Ctrl+Alt+R. The overlay shows the best
combinations for the tags on screen, grouped by rarity, and a "Saw:" row with the tags it read.

| Keys | Action |
|------|--------|
| Ctrl+Alt+R | Scan the recruitment screen once |
| Ctrl+Alt+W | Start or stop watch mode |
| Ctrl+Alt+H | Show or hide the overlay |
| Ctrl+Alt+Q | Quit |

Watch mode reads every recruitment screen by itself. Press Ctrl+Alt+W once, then hire, skip the
bag animation and open the next slot, and the new tags are read as soon as the screen appears. If
the mouse covers a tag, the overlay asks you to move it. Press Ctrl+Alt+W again to stop.

### Changing the hotkeys and settings

The settings file is created on first run at `%APPDATA%\ark-recruit\config.toml`. This works the
same for the exe and a source install:

```powershell
ark-recruit config set hotkeys.scan ctrl+shift+s
ark-recruit config open
ark-recruit config path
```

`config set` changes one setting and keeps the comments, `config open` opens the whole file, and
`config path` prints where it is. Restart the app afterwards. Keys are written like `ctrl+alt+r`,
`win+1` or `ctrl+shift+f5`; a bad or clashing combination is refused and the file is left
unchanged. When using the exe, write `ark-recruit.exe` instead of `ark-recruit`.

To hide the 1★ rows, run `ark-recruit config set solver.robot_one_star false`. The other settings
are described in [How it works](docs/HOW_IT_WORKS.md#what-the-overlay-shows).

### Command line

```powershell
ark-recruit                          # live overlay (default)
ark-recruit run --recordable         # overlay shows up in screen recordings; keep it off the tags
ark-recruit scan screenshot.png      # read a screenshot and print combinations
ark-recruit solve Healing Defender   # no screenshot needed; --minutes, --all
ark-recruit doctor                   # check settings, hotkeys and that fast OCR is active
ark-recruit config init              # write a commented default config
ark-recruit data check               # is the bundled operator data still current?
ark-recruit data build               # rebuild it from the upstream game data
```

## Building from source

You need Windows, Python 3.11 or newer, and [Tesseract](https://github.com/UB-Mannheim/tesseract/wiki)
(the default install folder is found automatically, or set `[detection] tesseract_dir`). Without
Tesseract only the tags that have an image template can be read, and `ark-recruit doctor` tells
you which case you are in.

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

Build your own `ark-recruit.exe`, the way the release workflow does:

```powershell
pip install -e ".[dev]"
python scripts/collect_tesseract.py build/tesseract "C:\Program Files\Tesseract-OCR"
pyinstaller --clean --onefile --name ark-recruit --collect-data arknights_recruit `
  --add-data "build/tesseract;tesseract" packaging/entry.py
dist\ark-recruit.exe doctor
```

The exe appears in `dist\`. Builds are not byte-identical across machines, so a self-built exe
will have a different hash from the release; the release hash is for checking the download.

How the commands differ:

| | Installed with pip | Built exe |
|---|---|---|
| Start | `ark-recruit` or `python -m arknights_recruit` | `dist\ark-recruit.exe`, or double-click |
| Subcommands | `ark-recruit doctor` | `ark-recruit.exe doctor` |
| Needs Python | yes | no |
| Needs Tesseract installed | yes | no, it is inside the exe |
| On your PATH | only with the venv active | no, use the full path |
| Update | `git pull`, then `pip install .` | rebuild, or download a new release |
| Settings | `%APPDATA%\ark-recruit\config.toml` | the same file |

If you skip `collect_tesseract.py` and `--add-data`, the exe still builds but has no bundled
Tesseract; it then looks for an installed one, and `doctor` says so.

## More

- [How it works](docs/HOW_IT_WORKS.md): what the overlay shows, how tags are read, watch mode,
  privacy, experimental features, game data updates and releases.
- [Performance](docs/PERFORMANCE.md) and [testing](docs/TESTING.md).
- [Design decisions](docs/adr). Development and running the tests are covered in How it works.
