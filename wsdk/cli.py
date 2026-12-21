"""`wisecon` command: one entry point, SDK-Manager style.

    wisecon make [...]        model -> camera package (asks step by step when run bare)
    wisecon imager [...]      the one-page browser tool
    wisecon cameras           cameras on this network
    wisecon daemon [...]      camera side (PC simulator)
    wisecon serve [...]       compile service (for the hosted path)
    wisecon pack [...]        package files you already have
    wisecon verify [...]      compare what a camera detected with the original model
    wisecon docs              open the Developer Guide
    wisecon --version
"""
import sys

SUBS = {'make': 'wsdk.compile', 'imager': 'wsdk.imager', 'cameras': 'wsdk.discover', 'daemon': 'wsdk.daemon', 'serve': 'wsdk.compile_server', 'pack': 'wsdk.pack', 'verify': 'wsdk.verify'}


GUIDE_URL = 'https://squid55.github.io/edge-ai-sdk/'


def main(argv=None):
    import importlib
    from . import __version__
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ('-h', '--help'):
        print(__doc__.strip()); print('\nDeveloper Guide: ' + GUIDE_URL); return 0
    if argv[0] in ('-V', '--version'):
        print('wisecon ' + __version__); return 0
    sub = argv[0]
    if sub == 'docs':
        import webbrowser
        print(GUIDE_URL)
        try: webbrowser.open(GUIDE_URL)
        except Exception: pass   # no desktop: the address is printed
        return 0
    if sub not in SUBS:
        print(f"wisecon: unknown command '{sub}'. Commands: {' '.join(SUBS)} docs", file=sys.stderr); return 2
    sys.argv = ['wisecon ' + sub] + argv[1:]
    if sub == 'cameras':
        from .discover import find
        cams = find()
        if not cams:
            print('No camera answered in this network'); return 1
        for c in cams:
            print(f"{c['url']:28} {c.get('host','')[:24]:24} v{c.get('version')} {c.get('target')} models {c.get('models')} running {c.get('running')}")
        return 0
    return importlib.import_module(SUBS[sub]).main() or 0


if __name__ == '__main__':
    sys.exit(main())
