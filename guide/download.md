# Download

## Install

```bash
curl -fsSL https://squid55.github.io/edge-ai-sdk/install.sh | sh
```

This downloads one program, checks it against its published checksum, and puts it at `~/.local/bin/wisecon`. Nothing else is installed and no administrator rights are needed.

```
Downloading wisecon-linux-x86_64 (about 120 MB) ...
Installed wisecon 0.7.0  ->  /home/you/.local/bin/wisecon

Next:
  wisecon make       build a camera package from your model
  wisecon imager     the same in a browser
  wisecon docs       open the Developer Guide
```

Then continue with the [Quick Start](quick-start.md).

!!! tip "Read it first"
    The script is short. Open [install.sh](install.sh) in a browser before running it if you prefer.

## Requirements

| | |
|---|---|
| System | 64-bit Linux, x86_64, Ubuntu 22.04 or newer (glibc 2.35+) |
| Disk | About 150 MB |
| Network | Only for the download. Building packages works offline |
| For `.pt` models | A Python on this PC with Ultralytics, normally the one you train with. `.onnx` models need nothing extra. See [Preparing Your Model](prepare-model.md) |
| Camera | Not needed to start. See [Working Without a Camera](simulator.md) |

On anything else, install [from source](#from-source).

## Options

```bash
# a specific version
curl -fsSL https://squid55.github.io/edge-ai-sdk/install.sh | WISECON_VERSION=v0.6.0 sh

# another folder
curl -fsSL https://squid55.github.io/edge-ai-sdk/install.sh | WISECON_INSTALL_DIR=/opt/wisecon/bin sh
```

## Manual download

The same file the script fetches, from the [releases page](https://github.com/squid55/edge-ai-sdk/releases/latest):

```bash
wget https://github.com/squid55/edge-ai-sdk/releases/latest/download/wisecon-linux-x86_64
wget https://github.com/squid55/edge-ai-sdk/releases/latest/download/wisecon-linux-x86_64.sha256
sha256sum -c wisecon-linux-x86_64.sha256
chmod +x wisecon-linux-x86_64 && mv wisecon-linux-x86_64 ~/.local/bin/wisecon
```

Use this on a PC without internet: download on another machine and carry the two files over.

## From source

For other systems, or to read and change the code. Needs Python 3.9 or newer.

```bash
git clone https://github.com/squid55/edge-ai-sdk.git
cd edge-ai-sdk
pip install .
```

## Update

Run the install command again. It replaces the program and keeps your settings in `~/.wisecon`.

## Uninstall

```bash
rm ~/.local/bin/wisecon
rm -rf ~/.wisecon          # settings, licence, job records
```

## If it does not work

| What you see | What to do |
|---|---|
| `wisecon: command not found` | `~/.local/bin` is not on your `PATH`. The installer prints the line to add. |
| `checksum does not match` | The download was cut short. Run the command again. |
| `C library … is older than 2.35` | The system is older than Ubuntu 22.04. Install [from source](#from-source). |
| The first start takes a few seconds | Normal. The program unpacks itself each time it starts. |
| `wisecon` runs something else | Another command or shell function has the same name. Check with `type wisecon`. |

More in [Troubleshooting](troubleshooting.md).
