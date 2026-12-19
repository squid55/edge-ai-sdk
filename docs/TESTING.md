# Function checks

Checks run in three layers. All run in `make test` (PC) and in CI. The board uses `board.yml`.

| Layer | File | What |
|---|---|---|
| Spec | `tests/test_pkg.py` | Package name, hash, signature, compatibility refusal, cfg parser, YOLO decode, NMS, letterbox (13) |
| Flow | `tests/smoke.sh` | Compile (key, INT8, report ≥0.9) → signature verification → install refused/allowed → events → C daemon |
| Screen | `tests/ui/checks.js` + `tests/ui/cdp.py` | **Presses every control of the admin page through its real handler and checks the API state** (57) |

## Running the screen checks
```
python -m wsdk.daemon --source data/eval --port 8080 --autostart --report-url http://localhost:8090 &
python tests/ui/cdp.py http://localhost:8080 out/003_ObjectDetectionQ_2_640x384.wpk
```
It starts headless Chrome through the DevTools protocol and runs `checks.js` inside the page. A file upload puts a File object into a real `<input type=file>` and fires a change event, and a zone sends pointerdown to the canvas. Every check uses the `/api/*` response, not the on-screen text.

## Check items (core screens, 2026-12-19)
The core screens are only **the two pages Live and Models + the Report a problem button**. The Status, Events and Maintenance tabs, and zones, types, test mode and the wizard are kept in `web/index.full.html`, and each is brought back once a need is confirmed in the field. The whole API remains.

| Screen | Control | How it is checked |
|---|---|---|
| Common | 2 tabs, aria-current, status chip (word), EN/KO switch, action banner (only when present) | DOM + `lang` |
| Live | Stream start/release, snapshot, running model legend | Stream URL, `/snapshot.jpg` |
| Models | Wrong file name refused, real .wpk upload, previous version kept and still running on reinstall, statistics tiles, status word, frame processing | `/api/models` |
| Models | Stop / start / delete confirmation dialog and cancel | `state` |
| Report | Header button → dialog, empty content refused, save and forward, report .zip link | `/api/feedback`, `/api/report.zip` |

## Imager screen (`tests/ui/imager.js`, 32 items)
Target list and calibration guidance → make refused with no file or a wrong name → make with a real model (progress display, "Package created", verdict, file path, 3 tiles, record link) → send to camera (install and run) → card list → a broken model gives an error card (what/why/fix) and hides the next step.

## Installed copy (`pip install .` → `wisecon`)
CI: outside the checkout (/tmp), `wisecon --version`, package creation with `wisecon make`, `wisecon cameras` finds the daemon, `/api/info` of `wisecon imager`. Wheel artifact. The single executable is manual, after `make exe`.

## Terminal (`wsdk.compile`)
smoke 4d: local compile → camera install → first-frame check, `.ini` export and re-run, support bundle, `--list-cameras`. CI: local compile in argument mode → file exists. Local: interactive mode with `printf answers…| python -m wsdk.compile -i`, the re-run command with `--response-file --print-command`.

## What a person still has to do
- 3 installers: time from opening the box to the first detection (the wizard measures it), SEQ.
- Live and zone drawing on a real tablet (touch, sunlight).
- The same screens on the board (`board_smoke.sh` covers the API, and the screens are covered by running these checks with `DP_HOST`).
