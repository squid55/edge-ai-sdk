# Working Without a Camera

`wisecon daemon` is the camera's software running on your PC. It answers discovery, accepts packages, runs them and serves the same pages and API. Use it to try the whole path before a camera arrives.

## Start it

```bash
wisecon daemon --source ./images --port 8080 --autostart
```

`--source` is the video the pretend camera sees:

| Value | Behaviour |
|---|---|
| A folder of `.jpg` | Loops through the images, 10 per second |
| A video file | Plays it in a loop |
| `rtsp://…` | Reads a real camera's stream |

Use images that contain what your model detects, otherwise the live view shows no boxes and looks broken.

Leave it running and use another terminal for `wisecon make`.

## See it

Open `http://localhost:8080` in a browser. Live shows the video with boxes; Models lists what is installed.

## Pretending to be a production camera

```bash
wisecon daemon --source ./images --port 8081 --license-key <sign_key>
```

This one refuses unsigned packages, which lets you test your licence.

## Differences from a real camera

| | Simulator | Camera |
|---|---|---|
| Speed | Your PC's CPU. Not a prediction of camera speed | AI processor |
| INT8 | Runs, but is not faster than FP32 | Much faster than FP32 |
| Accepts target | `pc` only | Its own processor only |
| Signature | Optional unless `--license-key` | Required |

A package built for `pc` will not install on a camera, and the other way round. Build again with the camera selected.

## Stopping it

Ctrl-C in its terminal. Installed models are kept in `~/.wisecon/installed` and come back with `--autostart`.
