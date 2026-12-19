#!/bin/sh
# Wisecon Edge AI SDK installer.
#   curl -fsSL https://squid55.github.io/edge-ai-sdk/install.sh | sh
# Options (environment):
#   WISECON_VERSION=v0.5.6        install that release instead of the latest
#   WISECON_INSTALL_DIR=/opt/bin  install there instead of ~/.local/bin
set -eu

main() {
    repo="squid55/edge-ai-sdk"
    guide="https://squid55.github.io/edge-ai-sdk/"
    asset="wisecon-linux-x86_64"
    dir="${WISECON_INSTALL_DIR:-$HOME/.local/bin}"
    if [ -n "${WISECON_DOWNLOAD_BASE:-}" ]; then base="$WISECON_DOWNLOAD_BASE"
    elif [ -n "${WISECON_VERSION:-}" ]; then base="https://github.com/$repo/releases/download/$WISECON_VERSION"
    else base="https://github.com/$repo/releases/latest/download"; fi

    say() { printf '%s\n' "$*"; }
    die() { printf 'install failed: %s\n' "$*" >&2; exit 1; }

    os=$(uname -s); arch=$(uname -m)
    if [ "$os" != "Linux" ] || [ "$arch" != "x86_64" ]; then
        die "the ready-made program is for 64-bit Linux (x86_64); this is $os $arch.
Install from source instead:  $guide""download/#from-source"
    fi
    libc=$(getconf GNU_LIBC_VERSION 2>/dev/null | awk '{print $2}')
    if [ -z "$libc" ] || [ "$(printf '%s\n2.35\n' "$libc" | sort -V | head -n1)" != "2.35" ]; then
        die "this system's C library (${libc:-not glibc}) is older than 2.35 (Ubuntu 22.04).
Install from source instead:  $guide""download/#from-source"
    fi

    if command -v curl >/dev/null 2>&1; then get() { curl -fL --progress-bar -o "$2" "$1"; }
    elif command -v wget >/dev/null 2>&1; then get() { wget -q --show-progress -O "$2" "$1"; }
    else die "curl or wget is needed"; fi
    command -v sha256sum >/dev/null 2>&1 || die "sha256sum is needed"

    tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
    say "Downloading $asset (about 300 MB) ..."
    get "$base/$asset" "$tmp/$asset" || die "download failed: $base/$asset"
    get "$base/$asset.sha256" "$tmp/$asset.sha256" 2>/dev/null || die "download failed: $base/$asset.sha256"
    (cd "$tmp" && sha256sum -c "$asset.sha256" >/dev/null 2>&1) || die "checksum does not match; the download is damaged. Run the command again."

    mkdir -p "$dir"
    chmod +x "$tmp/$asset"
    mv "$tmp/$asset" "$dir/wisecon"
    ver=$("$dir/wisecon" --version 2>/dev/null) || die "the program does not start on this system"

    say ""
    say "Installed $ver  ->  $dir/wisecon"
    case ":$PATH:" in
        *":$dir:"*) ;;
        *) say ""
           say "$dir is not on your PATH. Add it:"
           say "  echo 'export PATH=\"$dir:\$PATH\"' >> ~/.bashrc && . ~/.bashrc" ;;
    esac
    say ""
    say "Next:"
    say "  wisecon make       build a camera package from your model"
    say "  wisecon imager     the same in a browser"
    say "  wisecon docs       open the Developer Guide"
    say ""
    say "Guide: $guide"
}

main "$@"
