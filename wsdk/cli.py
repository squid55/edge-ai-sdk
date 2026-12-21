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

ART = """
  ██╗    ██╗██╗███████╗███████╗ ██████╗ ██████╗ ███╗   ██╗
  ██║    ██║██║██╔════╝██╔════╝██╔════╝██╔═══██╗████╗  ██║
  ██║ █╗ ██║██║███████╗█████╗  ██║     ██║   ██║██╔██╗ ██║
  ██║███╗██║██║╚════██║██╔══╝  ██║     ██║   ██║██║╚██╗██║
  ╚███╔███╔╝██║███████║███████╗╚██████╗╚██████╔╝██║ ╚████║
   ╚══╝╚══╝ ╚═╝╚══════╝╚══════╝ ╚═════╝ ╚═════╝ ╚═╝  ╚═══╝
"""
SHADES = (51, 45, 39, 33, 27, 63)      # one colour per row: cyan down to violet
BANNER_FOR = ('make', 'imager', 'daemon', 'serve')      # the commands a person sits in front of


def banner(version, sub=None):
    """The start-up screen. Goes to stderr and only to a terminal, so piped output and scripts never see it.
    WISECON_NO_BANNER=1 turns it off."""
    import os
    if not sys.stderr.isatty() or os.environ.get('WISECON_NO_BANNER'):
        return
    colour = not os.environ.get('NO_COLOR')
    dim, bold, off = ('\033[2m', '\033[1m', '\033[0m') if colour else ('', '', '')
    rows = ART.strip('\n').split('\n'); width = max(map(len, rows))
    art = '\n'.join((f'\033[38;5;{SHADES[i]}m' if colour else '') + r for i, r in enumerate(rows)) + off
    title = f'  {bold}Edge AI SDK{off} {version}' + (f'  ·  {sub}' if sub else '')
    rule = '  ' + dim + '─' * (width - 2) + off
    try:
        sys.stderr.write(f'\n{art}\n{rule}\n{title}\n  {dim}your model on a Wisecon camera  ·  {GUIDE_URL}{off}\n\n')
    except UnicodeEncodeError:      # a terminal that cannot show block characters
        sys.stderr.write(f'\n  WISECON Edge AI SDK {version}\n  {GUIDE_URL}\n\n')


MENU = (('make', 'Make a camera package from your model (asks step by step)'),
        ('imager', 'The same in a browser page'),
        ('cameras', 'Find cameras on this network'),
        ('docs', 'Open the Developer Guide'))


def menu(version):
    """The start screen of bare `wisecon` on a terminal. Returns the chosen command, or None to leave."""
    from . import term
    banner(version)
    i = term.select('What do you want to do?', [f'{what}  (wisecon {name})' for name, what in MENU], 0, quit_key=True)
    if i is not None or term.interactive():      # chosen with the arrow keys, or left with q
        return MENU[i][0] if i is not None else None
    for i, (name, what) in enumerate(MENU, 1):
        print(f'  {i}  {what}  (wisecon {name})')
    print('  q  Quit\n\n  All commands: wisecon --help\n')
    while True:
        try:
            v = term.read_line('Choose [1]: ').strip().lower() or '1'
        except (EOFError, KeyboardInterrupt):
            print(); return None
        if v in ('q', 'quit', 'exit'):
            return None
        if v.isdigit() and 1 <= int(v) <= len(MENU):
            return MENU[int(v) - 1][0]
        if v in dict(MENU):
            return v
        print(f'  1 to {len(MENU)}, or q')


def main(argv=None):
    import importlib
    from . import __version__
    argv = list(sys.argv[1:] if argv is None else argv)
    shown = False
    if not argv and sys.stdin.isatty() and sys.stdout.isatty():      # a person typed `wisecon`: open the app
        sub = menu(__version__)
        if sub is None:
            return 0
        argv = [sub]; shown = True; print()
    if not argv or argv[0] in ('-h', '--help'):
        banner(__version__)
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
    if sub in BANNER_FOR and not shown and not {'-h', '--help'} & set(argv[1:]):
        banner(__version__, sub)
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
