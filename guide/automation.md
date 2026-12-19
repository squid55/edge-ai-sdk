# Scripts and CI

Everything the questions do can be done with flags, so a build can run unattended.

## The repeat line

Every interactive run ends by printing its own command:

```
같은 설정으로 다시: wisecon make --onnx hardhat.onnx --labels labels.txt --name HardHat --index 20 --calib calib --install http://192.168.1.20:8080
```

Paste that into a script. That is the whole method.

## Response files

For settings you want to keep in a file and review:

```bash
wisecon make ... --export-response-file hardhat.ini      # write
wisecon make --response-file hardhat.ini                 # replay
```

```ini
[model]
onnx = hardhat.onnx
labels = labels.txt
name = HardHat
index = 20
[camera]
target = pc
quantize = 1
calib = calib
[after]
install = http://192.168.1.20:8080
```

A flag on the command line overrides the file. Paths are relative to where you run the command, not to the file.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Package built, and installed if asked |
| 1 | Built, but the camera could not be reached |
| 2 | Could not build: a file is missing or the model failed a check |
| 3 | Built, but verdict FAIL, or the camera refused it |

```bash
wisecon make --response-file hardhat.ini || { echo "build failed"; exit 1; }
```

WARN exits with 0. To treat WARN as failure, check the job record.

## Keeping evidence

```bash
wisecon make ... --export-logs ./artifacts
```

writes `support-<id>.zip` with the job record and tool versions, on success and on failure. The model is not inside. Attach it to the CI run.

## Without a terminal

In CI there is nobody to answer questions, so `--onnx`, `--labels`, `--name` and `--index` are required. Without them:

```
wisecon make: error: --onnx, --labels, --name, --index are required (or run in a terminal for prompts)
```

`--install auto` depends on discovery, which often does not cross CI networks. Give the camera address.
