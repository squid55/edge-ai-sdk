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

In `wisecon make` you can also type the path at the licence question, and in `wisecon imager` use the "라이선스 파일 선택" button. Both save it to `~/.wisecon/license.txt`.

Check that it is used: stage 4 prints the customer id.

```
[4/4] 패키지           ✓  0.0s  서명 demo
```

## Without a licence

The build still works. Stage 4 says so:

```
[4/4] 패키지           ✓  0.0s  서명 없음 (시험용)
```

This is a test-only package. The simulator and cameras in development mode run it. A production camera refuses it:

```
[1/2] 카메라 설치      ✗  0.2s  package is not signed
이 카메라는 서명된 패키지만 받습니다. 라이선스 파일로 다시 만드세요: --license <파일> 또는 ~/.wisecon/license.txt
```

The tool warns you before building if the camera you picked requires a signature and you have no licence.

## Common mistakes

| Symptom | Cause |
|---|---|
| `라이선스 파일 형식: <고객ID> <서명키>` | The file is not the one-line format, for example it has a header line. |
| Signed, but the camera says the signature is wrong | The licence belongs to a different customer than the camera. |
| A script builds unsigned although you have a licence | The script runs as another user. `~/.wisecon/license.txt` is per user. Pass `--license` or set `WSDK_LICENSE`. |
