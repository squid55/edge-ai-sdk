# Licence and Signing

## Why

A production camera only runs packages signed with a key it knows. This stops anyone on the network from pushing a model onto your cameras.

## What a licence is

A text file with one line, issued by Wisecon:

```
<customer_id> <sign_key>
```

Treat it like a password. Do not put it in a shared folder or a repository.

## Installing it

Any one of these. After the first, every package you build is signed.

```bash
mkdir -p ~/.wisecon && cp my-licence.txt ~/.wisecon/license.txt     # permanent
wisecon make ... --license my-licence.txt                            # this run only
```

In `wisecon make` you can also type the path at the licence question, and in `wisecon imager` use the "Choose licence file" button. Both save it to `~/.wisecon/license.txt`.

Check that it is used: stage 4 prints the customer id.

```
[4/4] Package          ✓  0.0s  signed, demo
```

## Without a licence

The build still works. Stage 4 says so:

```
[4/4] Package          ✓  0.0s  unsigned (test only)
```

This is a test-only package. The simulator and cameras in development mode run it. A production camera refuses it:

```
[1/2] Install          ✗  0.2s  package is not signed
This camera accepts signed packages only. Build again with a licence: --license FILE or ~/.wisecon/license.txt
```

The tool warns you before building if the camera you picked requires a signature and you have no licence.

## Common mistakes

| Symptom | Cause |
|---|---|
| `licence file format: expected "<customer_id> <sign_key>" on one line` | The file is not the one-line format, for example it has a header line. |
| Signed, but the camera says the signature is wrong | The licence belongs to a different customer than the camera. |
| A script builds unsigned although you have a licence | The script runs as another user. `~/.wisecon/license.txt` is per user. Pass `--license` or set `WSDK_LICENSE`. |
