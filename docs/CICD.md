# CI/CD recommendation

It splits into two tracks. **Everything that works on a PC runs on every PR**, and **what needs a board runs nightly on an in-house runner**. For deployment, one tag produces the image and the release, and cameras get a staged rollout through OTA channels.

## 1. Repository and branches
- One repository (this repo). `main` is protected, a PR is required, and CI must be green to merge.
- The version lives in one place, `VERSION`. Tag `vX.Y.Z` = VERSION (the release job compares them).
- The vendor SDK is not put in the repo. It is used only through a path on the in-house runner (`$NVT_SDK`) and the Docker image `nvt-sdk`.

## 2. Every PR (GitHub-hosted, 5 to 8 min): `.github/workflows/ci.yml`
| Step | What it catches |
|---|---|
| Spec tests (`tests/test_pkg.py`) | Package build, verification, signing, compatibility refusal, cfg parser, YOLO decode |
| C daemon mock build + 1 run | Whether the daemon skeleton is broken, the output JSON format |
| Full customer flow (`tests/smoke.sh`) | Compile (key, quantisation, report) → signature verification → install refused/allowed → events → C daemon. **It fails if the box match in the quantisation report is < 0.9**, which catches toolchain regressions |
| Docker image build | Whether the compile service always builds |

## 3. Nightly on the board (self-hosted, in-house PC): `.github/workflows/board.yml`
- This PC is the runner. Labels `board, nt98566` (when an EN683 board is attached, add a runner with the `en683` label). Already in place: the `nvt-sdk` container, the NFS share, TFTP.
- Order: `make NVT=1` in the SDK container → wpk for the chip from the compile service → copy over NFS and restart → **the same smoke through the same API as the PC sim** → performance gate (fails at +20% latency or −2%p box match against the baseline JSON) → result artifact.
- The baseline file `tests/baselines/<target>.json` is uploaded by a person (so that only intended changes move the baseline).

## 4. Deployment
| Target | Method |
|---|---|
| Compile service | Tag → `ghcr.io/.../compile:X.Y.Z` → `docker compose pull && up -d` on the in-house server. Rollback = `up` with the previous tag |
| Camera daemon | Included in the firmware OTA. 3 channels: `dev` (bench board) → `pilot` (5 to 10 customer units, 1 week) → `stable`. If the health `errors` and the feedback inbox are quiet, move to the next channel |
| Model package | The customer uploads it directly (now) → in the product stage the service pushes to a camera group, and the camera keeps `.prev` for instant rollback |

## 5. Link with feedback
- Writing `status: fixed-in: X.Y.Z` on a report in the inbox (`/feedback`) lets release note generation collect it (`generate_release_notes` + labels).
- A case reproduced from a report is added to `tests/fixtures/` as images and expected boxes → a structure in which the regression tests grow.

## 6. What we do not do
- Board tests on every PR (slow, and one board to compete for). Nightly plus manual trigger is enough.
- Baking vendor toolchain binaries into the CI image (licence). They are mounted from a runner host path.
- Model training in CI (the customer's part).

## In the repo now / to be made
In place: `ci.yml`, `board.yml`, `tests/smoke.sh`, Dockerfile, VERSION.
To be made: `tests/test_pkg.py` (spec unit tests), `tests/fixtures/` (sample package directory, ONNX), `tests/board_smoke.sh`, `tests/perf_gate.py`, `tests/baselines/nt98566.json` (after the first board measurement).
