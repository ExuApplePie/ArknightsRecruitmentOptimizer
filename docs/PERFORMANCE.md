# Scan latency: key press to result

**Target:** the result is computed within 0.1 s of pressing the scan hotkey.

**Verdict:** met for the calculation (capture + read + solve): about 59 ms typical and about
73 ms in the worst run measured. Drawing the result adds about 8 ms typically, but with a tail
(see [what is not guaranteed](#what-is-not-guaranteed)). The "Scanning…" acknowledgement is
drawn before the screen is even captured.

Everything below was measured on the author's PC (Windows 11, 16 logical cores, 2560x1440
display) using [`scripts/benchmark_scan.py`](../scripts/benchmark_scan.py), which anyone can rerun.

## Where the time goes

Stages in order, in milliseconds. "Read" and "draw" are 60 runs over the four 1440p test
screenshots; capture is 9 grabs of a 2560x1440 region taken earlier the same day (the benchmark's
capture stage could not run later, see the note below the table).

| Stage | median | p95 | worst |
|---|---:|---:|---:|
| Capture the game window (`mss`) | 29.5 | n/a | 36.8 |
| Find the tag grid (inside "read") | 4.2 | 4.9 | 11.2 |
| Read 5 buttons: OCR + template check | 29.6 | 34.0 | 35.3 |
| Solve and build rows | 0.3 | 0.5 | 0.6 |
| **Calculation total** (capture + read + solve) | **≈ 59** | | **≈ 73** |
| Draw the result card (Tk) | 8.2 | 31.7 | 38.1 |
| One-off start-up (load OCR engine, warm up) | 72 to 148 | | |

The calculation worst case is the sum of the worst individual stages, which is an upper bound
for the sample rather than an observed run. Capture was measured separately because the screen
was unavailable to the benchmark when the final numbers were taken (`BitBlt` failed, most likely
a locked display); rerun `python scripts/benchmark_scan.py` on an unlocked desktop to get it in
the same table.

## Why it was slow, and what changed

Before this change a scan took about 1.75 s. The cause was OCR, not image processing:

* Tesseract was started as a **separate process for every tag button**. A process start costs
  about **1.13 s** (median of 5, max 1.20 s) on this machine **even for a blank image**.
* So with that design the best possible scan is bounded below by the process floor:
  `T >= 1.13 s` (the five buttons ran in parallel, hence 1.75 s rather than 5.6 s). This is
  the formal reason the old design **cannot** meet 0.1 s, however well it is tuned: the floor
  alone is more than ten times the budget.

The fix loads `libtesseract` into the app once (`vision/tesseract_api.py`, through its C API):

* engine start-up is about 44 ms, paid once (and again, hidden, in a warm-up call);
* reading a button is about 4 ms, so all five take about 18 ms.

That removes the process floor, and the measured total above follows.

## What is not guaranteed

Windows is not a real-time operating system, so no program can *prove* a hard upper bound on a
single run: the scheduler, antivirus, garbage collection or another program can delay any step.
The honest statement is the measured distribution above, not a guarantee.

* **Drawing has a tail.** Building the overlay for a long list (for example Top Operator alone
  lists about 30 names) took up to 38 ms in the benchmark. Adding that worst case on top of the
  worst calculation gives about 111 ms, so in a rare slow run the *drawn* result can land
  slightly over 0.1 s even though the *calculation* finished in time.
* **Unsure reads are slower on purpose.** If the first read is unreliable the app waits 0.25 s
  and looks again (up to twice) because the drifting dust particles are different in the next
  frame. That path takes about 0.3 to 0.6 s but only runs when a read failed.
* **A missing in-process engine is slow.** If only the `pytesseract` command-line wrapper is
  available the old per-process cost returns (about 1.7 s per scan, logged as a warning). If
  Tesseract is missing entirely, only the 13 tags with a template image can be read, quickly.
* **Capture dominates what is left.** About half the calculation is copying the whole window
  from the screen. Capturing only the tag panel would roughly halve it but needs the grid finder
  to work on a partial frame; not done.

## How feedback appears

`RecruitApp.scan()` draws a "Scanning…" card **before** it touches the screen, and the overlay's
update loop runs every 8 ms (it was 40 ms), so the acknowledgement appears within about 10 to
20 ms of the key press. A log line records the real figure for every scan, for example
`Scan took 61 ms (capture 30, read and solve 31)`, so slow scans show up in your own logs.

## Watch mode cost

Watch mode does not read the screen on a timer. Each check captures only the strip of the window
that holds the tag buttons (about 7 ms against 20 to 30 ms for the whole window), shrinks it to
192 x 48 grey blocks (0.4 ms) and compares it with the previous one. The full read (about 50 ms)
runs only when the strip changed and then stopped moving for about 0.1 s, so a new screen is
answered roughly 0.1 s after the animation ends plus the normal calculation time. While a recruitment
screen is up it checks four times a second; while none is up it checks about six times a second,
so a reopened screen is noticed within 0.15 s, and because something moving may be that screen
fading in, it tries a read about every 0.25 s during the movement instead of waiting for it to
stop (a failed try costs one capture and about 3 ms). Every 5 s it re-reads as a safety net.

Idle polling with nothing on screen (about 6 checks a second) measured 2.1% of one core over 12 s
(capture and comparison only). An earlier run at four checks a second, with a lot of desktop
activity causing reads, measured 5.4%.

Measured here, 12 s of checking at 1440p with ordinary desktop activity on screen: 98 checks,
CPU 5.4% of one core, slowest check 20 ms. A completely still screen costs less than that. The
12 reads in that run came from the desktop itself changing, not from the loop.

## Regression tests

* `test_reading_a_frame_fits_the_latency_budget` fails if reading a frame takes 100 ms or more
  (median of 7). Real value is about 30 ms; the limit is loose enough for slow CI machines yet
  fails by a wide margin if the per-process design returns.
* `test_solving_and_building_rows_is_negligible` keeps solve + rows under 20 ms.
* `test_scanning_acknowledgement_is_drawn_before_the_screen_is_captured` pins the order of
  "Scanning…" and capture.

Capture and Tk drawing are measured only by the benchmark script, not by tests, because they
depend on the machine and on having a desktop.
