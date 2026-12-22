# Browser, wisecon imager

![The Wisecon Edge AI Imager page in a browser: choose the model, choose the camera, press Make package](img/wisecon-imager.png)

The same work as `wisecon make`, on one page in your browser. Nothing is uploaded to the internet: the page is served by a small program on your own PC.

```bash
wisecon imager --calib ./site-photos
```

Your browser opens `http://127.0.0.1:8095`.

## The three steps on the page

1. **Model.** Choose the model file, `.pt` or `.onnx`, type a name and a slot number. `labels.txt` is optional: left empty, the names stored in the model are used.
2. **Camera.** The page lists cameras it found. Picking one sets the target for you. Below it is the licence status and a button to choose a licence file.
3. **Make.** Press the button.

A checklist ticks through the four stages. When it finishes you get a card with the verdict, the file name, and three buttons: open the folder, send to a camera, copy to a memory card.

## Things worth knowing

| Question | Answer |
|---|---|
| Where is the file? | In `~/WiseconEdgeAI`, or the folder given with `--out`. |
| Where do site photos go? | The folder is given when starting: `--calib DIR`. The page shows how many it found. Without it the build is FP32. The verdict uses 20 of them unless you also give `--eval DIR`. |
| Can a colleague open the page from another PC? | No. It listens on this PC only, on purpose. |
| The browser did not open | Open `http://127.0.0.1:8095` yourself, or start with `--no-browser` on a machine without a desktop. |
| `Address already in use` | Another imager is running. Close it, or use `--port 8096`. |

## Getting a repeatable command

Under the result, open "These settings as a command or response file". It shows the `wisecon make` command equal to what you just did, with a copy button, and offers a response file to download. Use either in a script. See [Scripts and CI](automation.md).

## When something fails

The failed stage is marked in the checklist and the card says what, why and how to fix. The link "Save support bundle" downloads a zip to send to support. It contains the job record and your tool versions. It does not contain your model.
