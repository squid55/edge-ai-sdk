# Design taken from NVIDIA SDK Manager (2026-12-19)

Sources: `~/nvidia/research/01-sdkmanager-flash-flow.md` (a study of the local install, logs and official documents), `HANDOFF.md`. This table maps the "7 things to take straight into the design" of that report onto our tool (model → camera package).

| # | SDK Manager | Our tool | Status |
|---|---|---|---|
| 1 | Does not reimplement the flash logic, delegates to one line, the BSP `nvsdkmanager_flash.sh` | The vendor toolchain is called through the `WSDK_TC_<TARGET>` command template, logs go to `jobs/<id>.log` | Structure in place, Novatek toolchain not yet received |
| 2 | The three sections of the response file `.ini` map 1:1 to the GUI dialogs and CLI flags. The CLI **prints the final command line** | `[model] [camera] [after]` `.ini`. Terminal `--export-response-file`/`--response-file`, Imager "Download response file" and "Copy command line". The terminal prints one "Run again:" line | Done |
| 3 | Device detection in 2 steps: USB VID/PID → module confirmed by EEPROM. The hwdata JSON builds the menu | LAN auto-discovery (UDP) → the target is chosen automatically from the `target` the camera reports, with a warning on mismatch. The target menu lives in one place, `toolchains.TARGET_INFO` | Done |
| 4 | Component = one script, pty execution, progress from stage strings, a log per component | Pipeline progress hook → 4-stage spinner in the terminal, checklist in Imager. Vendor toolchain stdout/stderr kept | Done |
| 5 | After flashing, installs over SSH to 192.168.55.1, "waiting for target boot-up" | After install, it is Done only when **the first frame is confirmed as processed** (`frames>0` within 20 seconds). If not, it advises checking the video input | Done |
| 6 | Manifests (sdkml1→2→3) decide the download and install commands | Not applicable (nothing to download). A toolchain version manifest comes when there is a Novatek toolchain | On hold |
| 7 | Windows uses WSL2 + usbipd | Imager and the terminal are Python + browser, so they are native on Windows. Only the card list branches by OS | Applies |

Also taken: `--list-connected` → `--list-cameras` / `python -m wsdk.discover`; `--export-logs` → support bundle zip (job record + environment + toolchain logs, **model excluded**), in both the terminal `--export-logs DIR` and the Imager link; the fact that "Export Debug Logs" in the STEP 04 summary is also on the failure screen.

Not taken: Electron (we use a local Python server + browser), DevZone login (replaced by the licence file), sqlite state DB (`~/.wisecon/last.json` and `jobs/` are enough).
