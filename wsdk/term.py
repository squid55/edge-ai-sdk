"""Terminal input for the questions the tools ask: arrow keys work.

Two things, both standard library only:
  line editing   input() with readline: Left/Right move, Up/Down recall earlier answers, Tab completes a file
                 path. Without it a terminal prints the keys as ^[[A.
  select()       a list moved through with Up/Down (or j/k, or a number) and confirmed with Enter.
Both step aside when the input is not a terminal (a script, a pipe, CI): the callers then read plain lines.
"""
import glob
import os
import re
import sys

_ESC = re.compile(r'(\x1b\[[0-9;]*m)')
_readline = None


def interactive():
    return sys.stdin.isatty() and sys.stdout.isatty() and os.environ.get('TERM', '') not in ('', 'dumb')


def line_editing():
    """Turn on line editing for input(). Safe to call more than once; does nothing where readline is missing."""
    global _readline
    if _readline is not None or not sys.stdin.isatty():
        return _readline is not None
    try:
        import readline
    except ImportError:         # Windows, or a Python built without it
        _readline = False; return False

    def complete(text, state):      # Tab: file and folder names
        hits = [p + ('/' if os.path.isdir(p) else '') for p in glob.glob(os.path.expanduser(text) + '*')]
        return hits[state] if state < len(hits) else None
    readline.set_completer(complete); readline.set_completer_delims(' \t\n')
    readline.parse_and_bind('bind ^I rl_complete' if 'libedit' in (readline.__doc__ or '') else 'tab: complete')
    _readline = readline; return True


def read_line(prompt):
    """input() with line editing. Colour codes in the prompt are marked so the cursor stays in the right column."""
    if line_editing():
        prompt = _ESC.sub('\001\\1\002', prompt)
    return input(prompt)


def _key(fd):
    """One key press: 'up', 'down', 'enter', 'esc', or the character."""
    b = os.read(fd, 1)
    if b in (b'\r', b'\n'): return 'enter'
    if b == b'\x03': raise KeyboardInterrupt
    if b == b'\x04': raise EOFError
    if b != b'\x1b': return b.decode(errors='ignore')
    import select as _select
    seq = b''
    while _select.select([fd], [], [], 0.03)[0]:        # the rest of an escape sequence arrives at once
        seq += os.read(fd, 1)
        if seq[-1:].isalpha() or seq[-1:] == b'~': break
    return {b'[A': 'up', b'OA': 'up', b'[B': 'down', b'OB': 'down', b'[H': 'home', b'[F': 'end', b'': 'esc'}.get(seq, '')


def select(question, labels, default=0, quit_key=False, out=None):
    """Pick one of labels with the arrow keys. Returns its index; None for q (when quit_key) or when this is not a
    terminal that can do it, in which case nothing is printed and the caller asks its plain question."""
    if not interactive() or not labels:
        return None
    try:
        import termios, tty
        fd = sys.stdin.fileno(); saved = termios.tcgetattr(fd)
    except Exception:       # no termios (Windows) or not a real terminal
        return None
    out = out or sys.stdout
    colour = not os.environ.get('NO_COLOR')
    on, dim, off = ('\033[36m', '\033[2m', '\033[0m') if colour else ('', '', '')
    cur = default if 0 <= default < len(labels) else 0
    cols = os.get_terminal_size().columns if hasattr(os, 'get_terminal_size') else 80
    hint = '↑↓ move · Enter choose' + (' · q quit' if quit_key else '')

    def draw(first=False):
        if not first:
            out.write(f'\033[{len(labels) + 1}A')
        out.write(f'\r\033[K{on}?{off} {question}  {dim}{hint}{off}\n')
        for i, l in enumerate(labels):
            l = l if len(l) <= cols - 8 else l[:cols - 9] + '…'      # one row each, so the redraw stays in place
            out.write(f'\r\033[K  {on}❯ {i + 1}  {l}{off}\n' if i == cur else f'\r\033[K    {i + 1}  {l}\n')
        out.flush()

    typed = ''
    out.write('\033[?25l'); draw(True)
    try:
        tty.setcbreak(fd)
        while True:
            k = _key(fd)
            if k == 'up' or k == 'k': cur = (cur - 1) % len(labels); typed = ''
            elif k == 'down' or k == 'j': cur = (cur + 1) % len(labels); typed = ''
            elif k == 'home': cur = 0
            elif k == 'end': cur = len(labels) - 1
            elif k == 'enter': break
            elif quit_key and k in ('q', 'Q', 'esc'): cur = None; break
            elif k.isdigit():                              # a number jumps to that row; two digits for long lists
                typed = (typed + k)[-2:]
                n = int(typed) if 1 <= int(typed) <= len(labels) else int(k)
                if 1 <= n <= len(labels): cur = n - 1
            else: continue
            draw()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, saved)
        out.write('\033[?25h'); out.flush()
    # leave one line behind: the question and the answer
    out.write(f'\033[{len(labels) + 1}A\r\033[J{on}?{off} {question}: ' + (labels[cur] if cur is not None else 'quit') + '\n'); out.flush()
    return cur
