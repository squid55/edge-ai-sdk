# Putting It on a Camera

The package is a file. There are three ways to get it onto a camera, and they all end in the same install on the camera side.

| Path | Use it when |
|---|---|
| [Network](#network) | Your PC and the camera are on the same network. The usual case. |
| [Camera web page](#camera-web-page) | Someone else installs it, or the PC that built it is elsewhere. |
| [Memory card](#memory-card) | The camera has no network, or you install many cameras on site. |

## Network

During `wisecon make`, choose the camera when asked. Or name it:

```bash
wisecon make ... --install auto                          # the camera found on the network
wisecon make ... --install http://192.168.1.20:8080      # this camera
```

With `auto` and more than one camera, the tool uses the first and prints all of them. Name the camera to be sure.

The tool uploads the file, starts the model, and then waits up to 20 seconds for the camera to report processed frames. Only then does it say `Done`.

## Camera web page

Open the camera's address in a browser, go to the Models tab, and choose the `.wpk` file. The model appears in the list as running.

Do not rename the file first. The camera compares the name with the contents and answers:

```
{"error": "file name must be NNN_Name_V_WxH.wpk"}
```

## Memory card

```bash
wisecon make ... --sd /media/CARD
```

or copy the `.wpk` to the top folder of the card yourself. Put the card in the camera. The camera installs every `.wpk` it finds, once, and writes the outcome next to it:

```
020_HardHat_1_640x384.result.txt
```

```
OK
installed and running as 020_HardHat_1_640x384
2026-12-20T10:31:07
```

The first line is `OK` or `FAIL`. On `FAIL` the second line is the reason. The same file is installed only once, so leaving the card in does no harm. A rebuilt file with the same name is seen as new and installed. Every card also gets `wisecon-results.log`, one line per file.

If the card holds several versions for one slot, for example `020_HardHat_2_...` and `020_HardHat_10_...`, only the highest version is installed. The others get a `FAIL` result file that names the newer one.

## What the camera does on install

1. Checks the checksums of every file in the package, and the signature if the camera requires one.
2. Checks that the file name matches the contents.
3. Moves the model currently in that slot aside.
4. Opens the new model once. If it cannot be opened, the install is refused and the previous model is put back.
5. Starts it.

So a bad package never replaces a working model.

## Slots

The first number in the file name is the slot.

| You send | Slot 20 held | Result |
|---|---|---|
| `020_HardHat_1_…` | nothing | Installed in slot 20 |
| `020_HardHat_2_…` | `020_HardHat_1_…` | Replaced. Version 1 kept for rollback |
| `020_Vest_1_…` | `020_HardHat_2_…` | Replaced, even though the name differs. The slot decides |
| `021_Vest_1_…` | | Installed beside it. Both run |

!!! warning "Same slot means replace"
    Reusing a slot number for a different model is the commonest way to lose a running model by accident. Use `wisecon cameras` and the camera's Models tab to see which slots are taken.

## Going back

Each slot keeps one previous version. In the camera's Models tab press Rollback, or:

```bash
curl -X POST http://192.168.1.20:8080/api/models/020_HardHat_2_640x384/rollback
```

## After a reboot

The camera remembers which models were running and starts those again. A model you stopped stays stopped.
