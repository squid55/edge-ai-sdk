# Changelog

## Unreleased
- Arrow keys in the questions of `wisecon` and `wisecon make`: lists are moved through with Up/Down and confirmed with Enter (a number still works); text answers have line editing, earlier answers on Up, and Tab completes a file path. Before, a terminal printed `^[[A`. Scripts and pipes are unchanged
- The Imager, the camera page and the build record follow the look of the Wisecon camera web pages: a title bar with the mark, the title and the page links, one centred column, grey frames with blue section titles, plain buttons (`web/wisecam.css`). The Developer Guide site has the same look and shows the `wisecon` start screen under the install command. No function changed
- Developer Guide menu, wiki style: every page is listed in the menu on the left at every window width (a narrow window no longer hides the pages behind several levels), the front page has a table of all pages, and each page shows where it sits

## 0.7.0 (your own pre/post-processing library, model protection, timing report)
- `include/wisecon_prepost.h`, interface version 1: a model vendor writes `wpp_create`, `wpp_postprocess`, `wpp_destroy` (and `wpp_preprocess` if needed) in C and builds them into a shared library. Results are boxes; there is no model decryption hook
- The package carries two builds of it: `prepost.so` for the camera and `prepost.pc.so` for the PC. `wisecon make --prepost FILE --prepost-pc FILE` with `OPERATION=CUSTOM` in the settings file; `wsdk.pack` takes the same options
- Checked before anything is converted, with the fix in the message: PC build missing, camera build missing, a PC build passed as the camera build, a file that is not a shared library, functions not exported, another interface version
- The verdict and the simulator run `prepost.pc.so`
- Camera daemon: `prepost.so` runs in a helper process (`aid-prepost`), one per model, with the root user dropped, a memory limit, a system call filter (no sockets, no new processes, no exec, no signals, no file opened for writing) and a time budget per call. A library that hangs, crashes or over-reports stops its own model only
- `--protect` on `wisecon make` and `wsdk.pack`, and a box on the Imager page: the model is encrypted inside the package with a key made from the licence (ChaCha20, checked against RFC 8439 and OpenSSL). The simulator and the C daemon (`--license-key-file`, `AID_LICENSE_KEY`) open it in memory. Off by default: a camera without the licence key cannot open such a package
- Simulator: a package that holds code is refused unless its signature is checked (`--license-key`) or the simulator was started with `--allow-unsigned-code`
- Imager: fields for the two library files under Advanced
- `aid --once` exits with an error when its model does not start, instead of waiting
- Camera daemon: timing report. `aid --bench N` runs N frames and prints, per stage (frame, pre, infer, post, handoff, emit), the median, the 95th percentile and the worst case, with memory, missed frames, the library's use of its time budget and hints in words. Same report as JSON (`--bench-out`, `stats <id>`, `list`), readable by `tests/perf_gate.py`. Event lines carry `pre_ms` and `post_ms`. See `docs/PERFORMANCE.md`
- Camera daemon: the built-in decoder honours `MAX_OBJECTS`, as the simulator does
- `wisecon` with no arguments on a terminal opens a start screen with a menu; in a script it prints the help as before
- `docs/OPTIMIZATION.md` (guide page "Fast and Accurate on the Camera"): what to change for each stage, INT8 accuracy, a checklist before sending a package
- `examples/prepost_yolov8`: a complete YOLOv8 library to start from, with a Makefile for both builds. On the PC it gives the same boxes as the built-in decoder, on a float model and on an INT8 one
- Built-in YOLO decoder: among candidates with equal scores (common after INT8) the earlier one now wins, so the result is the same on every run. A verdict on an INT8 package can differ in the last digits from one made before
- `tests/test_prepost.py` 35, `tests/test_aid_prepost.py` 16, `tests/test_protect.py` 27, `tests/test_aid_bench.py` 21 checks

## 0.6.3 - 2026-12-21 (verify on the camera, Camera API page)
- `wisecon verify`: compares what a camera detected with the original model on this PC, over the same images, and gives PASS, WARN or FAIL by the package thresholds. Reads per-image JSON or the table a vendor sample prints. Checked against the PC baseline (100%, IoU 1.00) and against Novatek's published board output for their sample picture
- Guide: Camera API page (event stream, recent events, video, health, models, discovery) under Reference, written from real responses; `wisecon verify` in the command reference; requirement for `.pt` models on the Download page
- Memory card: with several versions of one slot on the card only the highest is installed, counted as numbers (10 is above 2)
- Unit 47

## 0.6.2 - 2026-12-21 (two-output head for camera converters)
- Head split: the last Concat of a YOLO export is removed so the model ends in two outputs, boxes (1, 4, N) and scores (1, nc, N). Camera converters quantise each output with one scale, and Novatek's own converted models are built this way. Always on for camera targets; `--split-head` tries it on `pc`
- Decoders take either form, in the simulator and in the C camera daemon (`AID_MOCK_SPLIT=1` makes the mock backend emit the split layout)
- Checked on the PC: the split FP32 model matches the original box for box (100%, IoU 1.00), and the INT8 verdict is the same as the joined model
- Camera targets: the stage says which toolchain converted, the verdict says it can only be verified on that camera, the package holds no local path, and a package for another camera is refused in plain words
- Unit 43, smoke 5b

## 0.6.1 - 2026-12-20 (boxes at any width)
- A path longer than the box is cut inside it, and a narrow terminal no longer cuts the title: the box stays a closed rectangle from 40 columns up, with wide characters too
- A coloured note keeps its colour on wrapped lines
- "Run again with the same settings" quotes paths with spaces and keeps `--version`, `--no-eval` and `--out`
- Guide: boxes wider than the page are wrapped the way the tool wraps them at 78 columns
- docs: quoted messages match the tool
- Unit 33

## 0.6.0 - 2026-12-20 (English only)
- Every message of the tool is English: terminal, Imager page, camera page, record page, errors and verdicts. The Korean/English switch on the camera page is gone
- The result and failure boxes are closed rectangles, and long lines wrap inside them
- All documentation is English: guide, docs/, this changelog
- An empty labels.txt is refused instead of silently falling back to the names in the model
- The result box no longer repeats a note that the verdict line already gives
- Scenario runner uses the service as designed (--server), 46 cases; smoke, unit 23, Imager 32, camera page 27

## 0.5.8 - 2026-12-20 (settings fit the model)
- Without `--cfg`, the settings follow the model input size: models such as 640×640 that differ from the default (640×384) pass as they are (terminal and Imager)
- Automatic settings leave out the per-class thresholds (`C000_TH`), so COCO values do not leak into other models
- For inputs taller than 16:9, it reports the padding ratio and a recommended `imgsz`
- When `--cfg` is given, the strict check stays, and the mismatch message adds "leave out --cfg and it will fit"
- Unit 23

## 0.5.7 - 2026-12-20 (.pt accepted directly)
- `wisecon make` and Imager accept an Ultralytics `.pt` as it is: it is exported to ONNX on this PC, then the same 4 stages run (`--model` is another name for `--onnx`)
- Class names are read from the model, so `labels.txt` is optional. A warning is shown if the given `labels.txt` differs from the names in the model in order
- The export finds a Python with Ultralytics (the training environment) and runs it as a separate process. `WSDK_PT_PYTHON` can set it. If none is found, it shows Why and Fix
- The hosted service does not accept `.pt` and says why
- Guide: column and box alignment in the terminal examples (Korean and box characters in fixed cells)
- Unit 20, smoke 4f

## 0.5.6 - 2026-12-20 (developer site, install script)
- Developer site (Home, Download, Developer Guide 14 pages, Reference): `guide/` → GitHub Pages
- One-line install `curl -fsSL …/install.sh | sh`: downloads the single executable from the release, checks SHA-256, then installs to `~/.local/bin/wisecon`
- Tag `v*` → the release workflow builds, checks and publishes the executable, then downloads it again with the install script to confirm
- `wisecon docs`: opens the developer guide. The guide address is at the end of the help text
- Missing files and folders show a Why and Fix box, name and slot rules use the same check at every entry point, the simulator install folder is `~/.wisecon/installed`

## 0.5.5 - 2026-12-19 (terminal tool polish)
- The interactive flow has 4 sections (model → camera → options → after making). Picking a camera sets the target device automatically, with fewer questions
- Find cameras spinner, default choices shown by number, INT8 is Y/n, the calibration image count is shown (warning below 50)
- With no verification images, **the verdict uses 20 calibration images**, so packages without a verdict are now rare
- One summary line → 4 stages → result box (path with `~`, MB, verdict, precision, signature) → install [1/2] and [2/2] → "Done · Live · Record" → the "Run again with the same settings:" command comes last
- Stage labels aligned (East Asian width), verdict and warning wording unified in short Korean, environment variable names hidden in the target list

## 0.5.4 - 2026-12-19 (SDK Manager style polish 4/4: distribution bundle)
- `pyproject.toml`, package name `wisecon-edge`, commands `wisecon make|imager|cameras|daemon|serve|pack`, `--version`
- Web files and the default cfg moved into the package (`wsdk/web`, `wsdk/defaults`), so an installed copy works outside the checkout
- `make exe`: PyInstaller single executable (`dist/wisecon`), with make, install, first-frame check and imager all confirmed
- The printed command line and the response file header show `wisecon make` or `python -m wsdk.compile`, depending on how it is installed
- CI: after `pip install .`, the `wisecon` command creates a package, wheel artifact
- Job record location: `jobs/` in a checkout, `~/.wisecon/jobs` for an installed copy or executable (fixes a bug that wrote to the PyInstaller temporary folder)

## 0.5.3 - 2026-12-19 (SDK Manager style polish 3/4: licence step)
- Default licence file `~/.wisecon/license.txt` (`<customer ID> <signing key>`, 0600). The terminal and Imager use the same loader (`wsdk.support.load_license`)
- Imager step 2 has "Choose licence file" (upload → save, format errors rejected at once). The first result tile shows the signing key ID or "test only"
- The interactive terminal asks about the licence. If the camera requires a signature (`requires_signature`, added to the discovery reply) and there is no licence, it warns in advance, and when install is refused it shows one line on how to fix it
- The terminal shows a camera 4xx reply (`{"error":…}`) as a message, not as a connection failure
- smoke 4e: a signed package installs and verifies on a signature-required camera, an unsigned one is refused with guidance. Imager checks 32

## 0.5.2 - 2026-12-19 (SDK Manager style polish 2/4: summary step, reproducibility, ~/nvidia research applied)
- Imager: stage checklist (check/convert/verify/package, failed stage marked), "Copy command", response file (.ini) download, support bundle (zip, model excluded; also on the failure screen)
- Camera first: picking a LAN camera in Imager step 2 or the terminal questions sets the target device, with a warning if it differs
- After install, it is Done only when **the first frame is confirmed as processed** (terminal `[2/2] First frames`, Imager message)
- Terminal: `--export-response-file`, `.ini` `--response-file`, `--export-logs DIR`, `--list-cameras`
- The target list lives in one place, `toolchains.TARGET_INFO`. Vendor toolchain stdout/stderr is kept in `jobs/<id>.log`
- `docs/DESIGN-FROM-SDKMANAGER.md`: mapping table for the 7 principles of the research report

## 0.5.1 - 2026-12-19 (SDK Manager style polish 1/4: camera auto-discovery)
- `wsdk/discover.py`: finds cameras on the same network with a UDP 18080 broadcast (standard library only). The daemon replies (`--no-discovery` turns it off), and duplicate loopback/LAN replies from one camera are merged into the LAN address
- Terminal: in "send to camera and run", pick a found camera by number, `--install auto`
- Imager: the send box has a camera list and a search-again button, typing the address is the fallback
- smoke 4c (discovery), imager.js 17

## 0.5.0 - 2026-12-19 (one click: Package created)
- `python -m wsdk.compile`: the default is **local compile on the PC** (the model does not leave). Run without arguments, it asks in turn like SDK Manager `--cli`, shows the command it ran (`~/.wisecon/last.json`, unattended re-run with `--response-file`), and shows 4-stage progress and a result box. `--install`/`--sd` deliver straight away
- `python -m wsdk.imager`: one screen in the style of Raspberry Pi Imager (model → camera → make → "Package created" → open folder/send to camera/copy to card). Local server on 127.0.0.1, signing with `--license`
- Daemon `--sd DIR`: memory card watch install. It installs and runs a `.wpk` on the card once, and writes the result to `<name>.result.txt` and `wisecon-results.log`. A refusal also shows in the on-screen banner
- Compile pipeline progress hook, terminal and Imager checks in CI, `tests/ui/imager.js` (16), smoke 4b (card)

## 0.4.1 - 2026-12-19 (dogfooding: one round of train → compile → install, plus 43 simulated situations)
- Compile refuses: label count ≠ model class count, empty labels, name rule (letters and digits, 32 characters), index 0 to 999
- Device: refuses a file name ≠ package content. **Index = slot**: a new version or a different name at the same index replaces the old one and keeps it in `_prev/<index>/`, and rollback restores it with its original id. On restart, a model that was stopped stays stopped (`desired.json`)
- `tests/scenarios/` scenario runner and asset generator, `docs/DOGFOOD-2026-12-19.md`
- **Bug**: quantising an opset 12 model to INT8 produced a package that would not load, and the service passed it as a success (DequantizeLinear `axis` starts at opset 13). Now opset < 13 uses per-tensor quantisation, the quantised result is opened, and on failure it falls back to FP32 with a WARN. The silent FP32 output when there were no calibration images is now a WARN too
- Load check at daemon install: a model that does not open is refused at the install step (the error used to appear only after pressing Start)
- `python -m wsdk.compile` client: name rule, key, verdict, job URL and device install in one line. Fixed the README curl that saved the error body as a .wpk
- `eval` defaults to 1 (a package without a verdict used to be the default), `X-Job-Url` is an absolute URL
- `~/novatek-npu/data/calib` was empty → 120 COCO sample images

## 0.4.0 - 2026-12-19
- The admin page keeps only the core: **Live, Models, Report a problem**. A model card has status, 3 statistics, start/stop and delete. The action banner shows only when there is a problem
- The Status, Events and Maintenance tabs, detection types, zones, test mode, test alarm, advanced settings and the first-setup wizard are kept in `web/index.full.html` (the API stays). Each returns once a need is confirmed
- The iOS-like theme (theme-ios) stays

## 0.3.0 - 2026-12-19
- First-setup wizard in 5 steps (start and device check → choose/upload model → detection types → detection zone → test mode check and test alarm → switch to live operation). The time to first detection is measured and recorded in `/api/setup` and in feedback (`onboarding`). It opens automatically before setup and can be reopened from the Status tab
- Admin page v2 (applies the decisions in docs/UX-RESEARCH.md): Pico.css single file, 5 menus (Status, Live, Models, Events, Maintenance), Korean/English switch, light theme by default, 44px touch targets
- Status tab: status is a word plus an icon, not a colour (normal is grey), update time, and each item in the "Action needed" list has an action sentence
- Model → scenario card: choose detection types, draw the detection zone (canvas polygon), test mode, test alarm, advanced (minimum score, compile, report, job link)
- Delete and rollback use a confirmation dialog that states the target and the result
- Events tab: thumbnail + class chip + zone + filter (300 in memory)
- Maintenance tab: support report .zip in one step, version and rollback table, recent errors, report form (check or uncheck attachments, one SEQ question after reporting)
- Daemon API: `settings`, `test-alarm`, `/api/events`, `/api/report.zip`, overlay parameters `scores/zones/names`, event `zone` and `test`
- Compile service: job ID and URL with a job page (verdict banner → accuracy → speed → operator placement table), preflight check, fixed-format errors (what/why/how/doc)
- Fix: the kept `.prev` directory was loaded as a model

## 0.2.0 - 2026-12-19
- Operations loop: `/api/health`, `/api/diag`, keeping the previous version at install with `rollback`, error log
- Feedback: admin page "Report a problem" → kept in camera `feedback/` → service `/feedback` inbox
- The admin page shows compile information, signature and the quantisation report
- INT8 quantisation limited to Conv/MatMul (quantising the YOLO output tensor made the scores 0)

## 0.1.0 - 2026-12-19
- First prototype: `.wpk` spec, compile service (onnx toolchain, API key, signing, evaluation report), PC daemon, C daemon skeleton, documents
