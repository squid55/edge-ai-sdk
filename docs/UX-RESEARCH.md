# User experience (UX) research

2026-12-19. Purpose: decide what to refer to in order to build an admin page and compile service where "the user feels no inconvenience".
The research had three strands: ① camera and NVR admin UI examples, ② UX of model compile and deployment services, ③ principles, design systems and field conditions.
Among the sources, IPVM and the UniFi help were blocked (403) and could not be included. "Unverified" means only a search summary was seen.

## 1. What to learn from camera and NVR admin UIs

| Product | Patterns to follow | User complaints |
|---|---|---|
| **Axis** (AXIS OS, Object Analytics) | Scenario cards + wizard (choose type → draw zone → choose objects). Objects are people/vehicles (car, bus, truck, bicycle). Include-zone polygon (up to 10 points) + 5 exclude zones. Live overlay colour = class (people red, vehicles blue). **"Test alarm" button** to check the integration without a person walking past the camera. Fixed top menu: Status / Video / Audio / Recordings / Apps / System / Maintenance & troubleshoot / Analytics. Expert escape hatch "Plain config". One place to download the server report. **No sensitivity slider or confidence number is exposed** | The menu is long, about 100 items in 25 groups. The overlay is burnt into recordings. Rollback is not documented |
| **UniFi Protect** | Smart detection zones (object types and sensitivity set per zone). With no zone, the whole frame is the default. Person/vehicle/animal chips on event thumbnails. One-step "Support File" download from the console. A warning to download before a restart because logs disappear after a few days | False detections from leaves, headlights and insects → the advice to lower zone sensitivity is found only in third-party blogs. Cloud account dependence does not suit field equipment |
| **Frigate** (open source, well-reviewed UI) | 3-way toggle on the Review screen: Alerts (crimson)/Detections (orange)/Motion (yellow) + unreviewed count. Thumbnail cards + vertical timeline, preview on hover. Filters for camera, date, label, zone and reviewed state. Mask and zone editor on top of live (named, can be switched on and off). **Debug view**: motion boxes (red) and detection regions (green) = a preview of "what the AI sees" | Motion mask vs object mask is hard to tell apart. Zones shift if the substream resolution does not match. Because of the YAML legacy, some features exist only in the documentation |
| **Synology SS** | Web, desktop and VisualStation share one model. Browser limits (36 channels per layout) are stated | An update regression broke Reolink streams and **rollback was impossible** (installing the previous version was refused). Licence of $50 per camera |
| **Reolink** | Reviewed as "very simple, so easy to use". Person/vehicle/pet toggles + sensitivity + zones | Some settings missing from the mobile app exist only on the web. False detections from birds and insects |
| **Hikvision/Dahua** | Official move from the IE plug-in to "no plug-in" HTML5. "Configuration check" page | Plug-in install required, white screen in Chrome, an old PC with IE needed for configuration. Self-signed certificate warnings |

**How AI settings are shown to non-experts**: scenarios, zones and object types are all there is, and **confidence numbers are hidden** (Axis). Only Frigate exposes scores, in the Debug view. No product makes a sensitivity preview a first-class feature → a place for us to differentiate.

**Status and diagnostics**: one place with a "download a report to send to support" button (Axis server report, UniFi Support File) + a warning that logs are volatile.

**Embedded web constraints (from the sources)**: no plug-ins, minimal external libraries (the reason Axis dropped its old UI), browser limits stated, guidance needed for self-signed HTTPS, overlay only at one stream resolution.

### 15 patterns by frequency
1. Drawing include and exclude polygons on top of live (Axis, UniFi, Frigate, Reolink)
2. Class colour overlay + on/off toggle (Axis, Frigate)
3. Class selector with plain names, not model labels (Axis, UniFi, Reolink)
4. Thumbnail event list + class chips + reviewed/unreviewed (Frigate, UniFi)
5. Sensitivity per zone or scenario (UniFi, Reolink)
6. **Test alarm button** (Axis)
7. One place to download a support report + log volatility warning (Axis, UniFi)
8. Expert Debug/Raw view behind a toggle (Frigate, Axis)
9. First-setup wizard (Axis, Reolink)
10. Plug-in-free HTML5 live (Hanwha, Hikvision, Axis)
11. Named masks and zones (Frigate)
12. Camera, date, label and zone filters (Frigate)
13. A fixed "maintenance and troubleshooting" section (Axis)
14. Expert escape hatches (Plain config, YAML) kept apart from the main flow (Axis, Frigate)
15. Browser and stream resolution limits shown where they are visible (Synology, Frigate, Axis)

## 2. What to learn from model compile and deployment services

| Product | What to learn | What to avoid |
|---|---|---|
| **Qualcomm AI Hub** | Upload → Compile → **Profile on a real device** → Download. Each job has a short ID and URL (`aihub.qualcomm.com/jobs/jgl3yqr2g`), a status label ("Results Ready"), device and time. Compile, profile and inference are separate jobs, so a failure is isolated by stage. States (provisioning/running/success/failed) are explicit, and the server fails a stalled job | The job page is rendered with JS, so the detailed layout has to be checked by signing up |
| **Google Coral compiler** | The result summary sentence is clear: "On-chip memory 4.21 MiB / 6.91 MiB, Off-chip 0 B" (0 means everything fits). `--show_operations` maps each operator to "Edge TPU / CPU". **The runtime version mismatch error is a model example**: "Package requires runtime version (12), newer than this runtime (10)" + a version mapping table | On failure, it is at the level of "email support". Accuracy is not reported. No stored job record, so no comparison or link |
| **Hailo DFC** | parse → optimize (quantisation) → compile (HEF) → evaluate. SNR chart per layer, values below 10 dB marked | **A case where accuracy collapsed even though SNR was good** (MobileNetV3) → layer metrics are only diagnostics, and **a task-level float vs INT8 comparison must be the headline**. Error interpretation lives in the community forum |
| **Edge Impulse** | Model testing page (confusion matrix) + **Live classification** (instant test in the browser with a connected device or phone). The threshold is a named control + help + **a recommended value derived from the model**. Deployment shows RAM/ROM/latency per target, **compared side by side with a float32/int8 toggle** | |
| **Roboflow** | "View Evaluation" for each version (confusion matrix + clusters of well and badly predicted images). Model address `project/version`. The Inference server picks an image that suits the hardware automatically | |
| **Axis model conversion** | Conversion path per SoC on one page (ARTPEC-8/9 → INT8 tflite, CV25/75 → .bin). Device benchmark with `larod-client` | No hosted compile service, no documentation for unsupported-operator diagnostics or accuracy checks → **a point where our service is clearly better** |
| **NVIDIA TAO/DeepStream** | | Export is tied to the TensorRT and DeepStream versions. Without a calibration cache it **silently downgrades to FP16**. Errors are raw TensorRT text ("Unsupported operation _BatchTilePlugin_TRT") |
| **Apple Core ML/Xcode** | Performance report from a real device: load and prediction time + execution unit per layer (filled check = runs, empty check = supported but not chosen, diamond = unsupported) | No reason given for "supports ANE but runs on GPU/CPU" → **always explain the reason for a fallback** |

### 12 compile + deployment UX patterns (in order)
1. **An immutable job page for every compile + a short ID and URL** (status badge, model name and version, target, compiler version, time, summary). Linked from support emails and from the camera admin page.
2. **Verdict banner first**: PASS / WARN / FAIL + one sentence of reason. Below it, "N/M operators on the NPU, K on the CPU".
3. **The float vs INT8 accuracy difference on the user's data** above latency. Per output (class, box).
4. Device latency (median and p95, run count and conditions) and memory (used/available, Coral style) + one sentence on what it means.
5. A **reason column** in the operator table ("this SoC does not support dilation") + a suggestion. Collapsed, CPU fallbacks first.
6. Per-layer quantisation table (SNR/error, the worst few highlighted), collapsed, CSV download. 10 dB is only a hint.
7. Failure messages use a fixed format: what (operator, input name, node) / why / how / document link. User side vs our side is distinguished. The **preflight check before the queue** (opset, input shape, dynamic dimensions) fails within a few seconds. A fallback is never silent.
8. **Test before you trust, in two places**: on the web, upload an image or short clip and see float/INT8 boxes side by side; on the camera, "test mode" before switching on. The threshold has a name, help and a recommended default.
9. Package contract: model + manifest (name, version, SoC, compiler version, input, labels, thresholds, calibration hash) + report. A mismatch refusal message **states both versions** (Coral style).
10. Versions and rollback: `name:version`, several installed and one active per slot, previous version kept, one rollback button, who installed it and when.
11. Credentials: a token page (shown only once, name, revoke, last used) + a copy-and-paste curl next to the token. The CLI and the web share the same job ID. `wait`/`status` exit non-zero on failure.
12. The documentation is "5 steps + a sample": token → sample ONNX curl → job URL → download → camera install. **A deliberately broken sample** is also provided so that the error and its fix can be seen in advance. A version compatibility table.

Anti-patterns: silent precision or CPU downgrade, toolchain version lock, layer metrics without accuracy, "email support", no reason for "supported but unused", error interpretation in a forum, text reports that are not stored, manual conversion and benchmarking.

## 3. Principles, design systems and field conditions

**Applying the heuristics (Nielsen, Shneiderman)**
- Status is not colour alone but **a word + an icon**. Each live panel shows "Updated 12:04:31 (8 seconds ago)", turning orange when stale. A disconnected device shows "Last reply 10 minutes ago", not "OK".
- Error prevention: inline validation, Apply disabled until the input is valid and changed, a diff of the changes before applying.
- Undo: a network change is **"restored if not confirmed within 60 seconds"** (the monitor resolution change pattern). Settings export before a firmware update. For what can be undone, Undo in place of a confirmation dialog.
- Destructive actions: the button states the target and the result ("Erase SD card (all recordings)"). Typed confirmation only for factory reset and format. Red is used only here.
- Progressive disclosure: basic (live, network, time, status) / advanced (codec, ISP, NPU). What an installer uses on the first day is not hidden.
- One unified save bar ("N unsaved changes"), terms identical to the manual and the API, units and ranges next to inputs.

**What to take from industrial HMI (ISA-101, ISA-18.2)**: **grey in normal times, colour only for abnormal states**. A table where the normal 95% is green is noise. Sorted by severity + a summary at the top ("3 offline, 1 degraded, 24 normal"). A sparkline + the normal range next to a value. Every alert must have an **operator action**, flapping gets hysteresis and debounce, no more than 3 severity levels, and the "Action needed" list is separate from the event log. What not to take: the dark control room look, the assumption of 24-hour staffing.

**Design systems (condition: served directly from the camera, so single file, no CDN, no build)**

| Candidate | Fit | Notes |
|---|---|---|
| **Pico.css** | **First choice for the camera page** | Classless semantic CSS, `prefers-color-scheme`/`data-theme` dark, 10 to 15 kB gzip (needs measuring), plain tables. Badges and alignment done by hand (about 100 lines). MIT |
| Open Props | Token layer | CSS variables only. MIT |
| Web Awesome | For an operations dashboard | Web components (badge, dialog, tabs), can be self-hosted but heavy for a camera. Needs self-hosted Font Awesome |
| Shoelace | Not recommended for new work | Succeeded by Web Awesome (sunset) |
| Tabler | For dashboards | Bootstrap based, good tables, status dots and dark mode, heavy for a camera |
| Carbon / Fluent 2 / Primer | Pattern reference only | Need a build and runtime. Carbon = data-dense tables and dark mode, Primer = status labels and empty state patterns |

None of them provide a Korean font or i18n → a JSON string table + `lang` by hand.

**Accessibility and the field**: body text contrast 4.5:1 (target 7:1 for sunlight), **light theme by default** (dark washes out in sunlight), 16 px or larger and no thin weights. Touch targets 44 px with 8 px spacing. `:focus-visible` ring, Esc to close. No reliance on red/green → blue/orange/grey (Okabe-Ito) + icon + word. Test on tablets at both 1280×800 and 800×1280, 1 column below 900 px, `inputmode` on IP inputs, the save bar fixed at the bottom.

**Korean + English**: English is 20 to 30% longer → no fixed-width buttons, test with the longer language. `word-break: keep-all` + `overflow-wrap: anywhere` (MAC, URL). Times use `Intl.DateTimeFormat`, logs use ISO with the time zone stated, **a "clock not set" warning** (a common cause of camera faults). Tables use `tabular-nums`. Fonts are **system fonts by default** (Malgun Gothic, Apple SD Gothic Neo, Noto Sans CJK KR, system-ui). A full Korean font is several MB and does not suit camera flash; if really needed, only a Pretendard subset in 1 weight.

**Microcopy (Material, GOV.UK)**: error = what / why / how ("Could not save the IP. The gateway is outside the subnet. Change it to 192.168.1.x"). Empty state = reason + one action. Confirmation = verb + target + result ("Restart camera. Live stops for about 40 seconds"). Success = result + when it applies ("Saved. Applies after restart"). Long task = stage, progress, "Do not turn off the power", expected time. Sentence case, active voice, the same word for the same thing.

**Inconvenience as numbers**: SUS (10 questions, average 68, 8 to 12 people per round, with installers at every release), SEQ (one 7-point question right after the task, baseline about 5.5), **time to first detection** (power → live → first object) as the headline onboarding metric, errors per task. In the product: one-click report + automatic attachments (version, model, uptime, 200 log lines, network, settings with secrets removed) + **showing the attachments and letting the user turn them off**, smile/frown rating, report ID shown, no automatic sending without the internet.

## 4. Assessment of the current page (10-item checklist)

| # | Item | Now | Action |
|---|---|---|---|
| 1 | Status is icon + word, normal is grey | ✗ Green/red dots only | Add words, normal in grey |
| 2 | Update time and delay warning on each live panel | ✗ | Orange "n seconds ago" when SSE drops |
| 3 | Network change confirm-timeout | Not applicable (no network settings yet) | When settings are added |
| 4 | Target and result on destructive buttons | △ "Delete" only | "Delete 002 ObjectDetection (also removes the previous version)" |
| 5 | Inline validation, unsaved bar | Not applicable | When threshold editing is added |
| 6 | Contrast 4.5:1, focus ring | ✗ Dark theme by default, grey text | Light theme by default, dark follows the OS setting |
| 7 | Touch 44 px, 1 column on tablets | ✗ Small buttons, fixed 2 columns | |
| 8 | Both Korean and English, keep-all, time zone | ✗ Korean hard-coded | String table |
| 9 | Error, empty state and success wording as what/why/do, first detection without documentation | ✗ No empty state, alert on upload failure | |
| 10 | One-click report + attachment check, SUS/SEQ | △ Report exists, attachments not shown | Attachment checkboxes, one SEQ question after reporting |

Of 10 items: 0 pass, 2 partial, 2 not applicable. It is a page for checking functions, not a product.

## 4b. v2 reassessment (0.3.0)

| # | Item | v2 |
|---|---|---|
| 1 | Status icon + word, normal grey | ✓ |
| 2 | Update time and delay warning | ✓ ("Updated n seconds ago" at the top, orange after 15 seconds) |
| 3 | Network change confirm-timeout | Not applicable |
| 4 | Target and result on destructive buttons | ✓ Confirmation dialog |
| 5 | Inline validation, unsaved bar | △ Settings save at once (no unsaved state), upload file name validated in advance |
| 6 | Contrast, focus ring | ✓ Pico defaults (light theme, focus ring) |
| 7 | 44 px, 1 column on tablets | ✓ (checked at 800px portrait) |
| 8 | Korean/English, keep-all, time zone | ✓ String table, clock status shown |
| 9 | Error, empty state and success wording | ✓ what/why/do, empty state wording, fixed-format compile errors |
| 10 | One-click report + attachment check, SEQ | ✓ |

First-setup wizard added (0.3.0): 5 steps, time to first detection measured automatically (7 seconds in the headless test). Remaining: the "reviewed" state for events, installer measurement (⑥).

## 5. Decisions and next steps

**Decisions**
- Camera page: **Pico.css + our own CSS variables**, system Korean fonts, light theme by default. Single HTML, 0 external requests.
- Information structure (Axis-style fixed menu, few items): **Status · Live · Models · Events · Maintenance**.
- AI settings in scenario language (choose object types, draw zones, test mode). Confidence numbers go behind "Advanced".
- Compile service: job page (ID, URL, verdict banner, accuracy difference → latency → operator table → layer table), preflight check, fixed-format errors.
- Measurement: time to first detection, one SEQ question (after reporting), SUS at every release.

**Next steps (in order)**
1. Admin page v2 skeleton: 5 menus, Pico, status words and update time, 44 px, Korean/English string table. (CC 1 to 2 hours)
2. Model card → scenario card: object type checkboxes (people, vehicles, …), zone drawing (canvas polygon), **test mode** (overlay only, no events published), Test alarm.
3. Events tab: thumbnail + class chip + filter.
4. Maintenance tab: version, rollback, report download and reporting (attachment check) in one place.
5. Compile service job page + preflight check + error format.
6. Measure the time "from opening the box to the first detection" with 3 installers + SEQ.

## Sources
Axis: https://help.axis.com/axis-os-web-interface-help · https://help.axis.com/en-us/axis-object-analytics · https://developer.axis.com/computer-vision/on-device/dlpu-model-conversion/
UniFi: https://blog.ui.com/article/introducing-unifi-protect-6-2 · Frigate: https://docs.frigate.video/usage/review · https://docs.frigate.video/configuration/masks
Synology: https://www.synology.com/en-eu/dsm/7.4/software_spec/surveillance_station · Hikvision: https://supportusa.hikvision.com/support/solutions/articles/17000107875
Qualcomm: https://workbench.aihub.qualcomm.com/docs/hub/compile_examples.html · Coral: https://coral.ai/docs/edgetpu/compiler/ · Hailo: https://community.hailo.ai/t/accuracy-loss-after-hailo-compilation-step/18722
Edge Impulse: https://docs.edgeimpulse.com/studio/projects/model-testing · https://docs.edgeimpulse.com/docs/edge-impulse-studio/eon-tuner · Roboflow: https://docs.roboflow.com/models/evaluate/evaluate-trained-models
NVIDIA: https://forums.developer.nvidia.com/t/198422 · Apple: https://developer.apple.com/videos/play/wwdc2022-10027
Nielsen: https://www.nngroup.com/articles/ten-usability-heuristics/ · ISA-101: https://www.isa.org/web/acom/article/the-high-performance-hmi · https://control.com/technical-articles/going-gray/
WCAG 2.2: https://www.w3.org/TR/WCAG22/ · Pico: https://picocss.com · Pretendard: https://github.com/orioncactus/pretendard
Material writing: https://m3.material.io/foundations/content-design/style-guide · GOV.UK: https://design-system.service.gov.uk/components/error-message/
SUS/SEQ: https://measuringu.com/sus/ · https://measuringu.com/seq10/
