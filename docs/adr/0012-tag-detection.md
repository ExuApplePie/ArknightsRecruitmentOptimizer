# 0012. Tag detection: find the buttons by shape, read them by template

* Status: Accepted
* Date: 2026-12-16

## Context
The first version cropped a hand-configured screen region and ran Tesseract over it. That broke
whenever the window moved or changed size, and Tesseract misread short tags such as "AoE" and
hyphenated ones. The official PC client changes the problem: the window is resizable or
fullscreen, and the interface scales with window height, so any fixed pixel region is wrong
at some resolution.

Screenshots provided by the user (borderless fullscreen, 1080p and 1440p, default theme) show
that in units of window height the recruit screen is identical at both sizes: five tag buttons in
a 3 + 2 lattice plus one empty slot, each about 3.1 times wider than tall.

## Decision
Detection has two stages, neither of which uses a configured screen position.

1. **Find the buttons (`vision/grid.py`).** Work on a copy scaled to 540 px high. Threshold the
   dark button fill, keep blobs of button size and aspect ratio, then look for the 3 x 2 lattice
   by its *ratios*: column pitch about 1.2 button widths, row pitch about 1.5 button heights.
   The time-selector chevron buttons are the same size and colour but sit about three heights
   apart, so the row-pitch test rejects them. Four supporting buttons are enough, so a button
   hidden by a particle effect does not lose the screen. No lattice means "not the recruit
   screen", which is how the overlay knows to hide itself.
2. **Read each button (`vision/classify.py`).** Cut the crop to its text, scale to a fixed height,
   remove dust specks, and correlate against stored template images. The score reported is the
   margin over the runner-up, so a confusable pair gives a low confidence instead of a wrong
   answer. Tags with no template fall back to Tesseract snapped to the pool's tag vocabulary, if
   Tesseract is installed. Otherwise the tag is returned as `?` with confidence 0 and the app
   refuses to solve rather than guess.

Templates are built from labelled screenshots by `scripts/build_templates.py` and shipped in the
package (`data/tag_templates.npz`, 22 KB). Adding a screenshot and its labels to
`tests/fixtures/manifest.json` teaches the reader a new tag or theme.

## Evidence
* Grid: 8/8 recruit screenshots yield five buttons; both main-menu screenshots yield none.
* Reading: 40/40 buttons correct. Templates learned at 1440p read all 1080p screens, and the
  reverse, so the normalisation really is resolution independent.
* Tesseract constrained to the vocabulary also scored 40/40 on these crops, which is why it is
  kept as the fallback for tags we have no screenshot of.
* Rendering the tag names in free fonts to make synthetic templates scored at most 26/40: the
  game uses a condensed face none of the available fonts match. Rejected.

## Known limits
* Only 13 of the 29 tags have templates, because only those appear in the screenshots. The rest
  rely on Tesseract until screenshots containing them are added.
* The appearance of a *selected* tag (expected to be blue) is not covered by any screenshot.
  The grid code tolerates a blue button, but this is untested against real data.
* The user's interface theme can change the panel. Button colour is the one assumption this
  design makes; a theme with light buttons would need a new grid threshold.
* Windowed mode adds a title bar and borders, which are handled by capturing the client area,
  but no windowed screenshot has been tried.

## Consequences
* No coordinates to configure, and the same code serves every resolution.
* Detection takes about 10 ms per frame.
* Accuracy is measurable in CI on real images.

## Alternatives considered
* Fixed crop + Tesseract (original): fragile for the reasons above.
* Tesseract on the whole frame: slow and noisy on the animated background.
* Learned detector (YOLO etc.): heavy for a five-button layout that is geometrically regular.
* Synthetic font templates: measured and rejected (see Evidence).


## Update: OCR is the main reader, templates are a second opinion

Live play showed template matching was the weak link. The game draws drifting dust particles
over the panel, and templates exist for only some tags, so a speck or an unseen tag produced a
confident wrong answer (for example Nuker read as Sniper). Across 37 real scans, Tesseract
snapped to the fixed `ALL_TAGS` vocabulary (`vision/tags.py`, carried over from `main`) read
36 exactly; the other was the mouse cursor covering a button.

* Each button is read by Tesseract, then snapped to the nearest tag in `ALL_TAGS`. Only that
  list can be returned, in the pool's spelling.
* Tesseract is loaded into the process through its C API (`vision/tesseract_api.py`). Starting
  the command-line program per button costs about 1.1 s each, which made 0.1 s impossible; the
  in-process engine reads all five buttons in about 18 ms. The command-line wrapper remains as a
  slow fallback. See `docs/PERFORMANCE.md`.
* The release executable bundles Tesseract. `scripts/collect_tesseract.py` follows the import
  table of `libtesseract-5.dll` and copies only the DLLs it needs plus `eng.traineddata`
  (35 files, about 30 MB, against 69 MB for the full install), then loads that folder alone
  and reads text from it so a missing DLL fails the build. The shared action
  `.github/actions/build-exe` builds with `--add-data`, uninstalls the runner's own Tesseract
  and smoke-tests `doctor` and `scan` so the test only passes if the bundled copy works.
  `ark-recruit doctor` exits 1 when fast OCR is not active.
* A template counts only as a near-exact (>= 0.93) second opinion when OCR is available.
* An unreliable scan is retried on fresh frames (dust moves) and the best reading of each
  button is kept. If the cursor covers a button the overlay says to move the mouse instead.
* The overlay lists what was seen, marking doubtful tags with `?`.
