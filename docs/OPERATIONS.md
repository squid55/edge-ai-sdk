# Operations: deployment · maintenance · feedback

Three loops that matter as much as the code. Each has an endpoint in the code (tables below), and each has a fixed cycle that people run.

## 1. Deployment

| What | How | Endpoint |
|---|---|---|
| Daemon version | One place, `VERSION`. Included in the camera firmware OTA. Shown at the top of the admin page and in `/api/health` | `wsdk.__version__` |
| Package compatibility | Install is refused if `manifest.format` (wpk/1), `target` or `backend` do not match. When the spec changes, the format number goes up and the daemon reads the previous number for 1 more generation | `pkg.verify` |
| Model replacement | Upload with the same id → the previous one is kept as `<id>.prev`, and if it was running the new one starts at once. Automatic restore if verification fails | `Engine.install` |
| Rollback | One `POST /api/models/<id>/rollback`. No restart | `Engine.rollback` |
| Compile service | Docker image tag = VERSION. `deploy/docker-compose.yml`. Customer keys are in `data/keys.txt` (outside the image) | `deploy/` |
| Release procedure | `make test` passes → CHANGELOG entry → bump VERSION → tag → image build → 1 pilot camera for 24 hours → all | `CHANGELOG.md` |

## 2. Maintenance

| What | How | Endpoint |
|---|---|---|
| Is it alive | `GET /api/health`: version, uptime, time since the last frame, status and latency per model, error count, `ok` | Top strip of the admin page (every 5 seconds) |
| What happened | `GET /api/diag`: health + 100 recent errors + 50 recent events + settings. For a customer enquiry we take this one JSON | `Engine.diag` |
| Numbers to watch | `infer_ms` per model (investigate at 1.5 times the baseline), `frame_age_s` (over 2 seconds means a video path problem), rising `errors`, install failure rate | health |
| Logs | Daemon stdout (`[aid] ERROR …`) → camera syslog. Service `[compile]`, `[feedback]` → docker logs | |
| Cycle | Daily: skim the health dashboard (during the pilot). Weekly: 30-minute feedback triage meeting. Monthly: root cause of the top 3 errors | |

## 3. Feedback loop

```
User ─[Report a problem button]─▶ camera feedback/<ts>/ (comment, category, diag, snapshot)
                                  │ when --report-url is set
                                  ▼
                      compile service /feedback inbox (feedback/inbox/*.json, status=new)
                                  │ weekly
                                  ▼
             Triage: detection / performance / install / usability / other
             → Reproducible? (mostly yes, since the snapshot, model and recent events come along)
             → Fix → "report <ts> applied" in CHANGELOG → next release → notify the reporter (contact)
```

- The report button must be **done in one press**. We do not ask the user to find logs. That is why diag and the snapshot are attached automatically.
- If the service is missing or disconnected, the report stays on the camera (`forwarded:false`). It can be retrieved later from `/api/feedback`.
- The triage list is `GET /feedback`. For a handled report, change `status` in the JSON to `done` and note it in CHANGELOG.
- The priority for improvement is **the number of reports of the same kind × the number of cameras**. What repeats quietly on ten units comes before one person's large inconvenience.

## 4. Missing now (product stage)

- Automatically collected metrics (opt-in): model load count, failure rate and latency distribution sent to the service once a day. Trends are visible even without reports.
- Showing the report handling status in the admin page (received → being fixed → version applied).
- A dashboard for running many cameras (a page that gathers health).
