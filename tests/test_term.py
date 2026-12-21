"""Arrow keys in the questions the tools ask, driven through a pseudo-terminal the way a person's keyboard does.
Linux only.
    python tests/test_term.py
"""
import os
import pty
import re
import select
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UP, DOWN = b'\x1b[A', b'\x1b[B'
n = 0


def check(cond, msg):
    global n; n += 1
    if not cond:
        print('FAIL', msg); sys.exit(1)
    print('ok  ', msg)


def session(args, keys, wait_for, env=None, timeout=20):
    """Run a command on a pseudo-terminal, send each key group after its cue appears. Returns everything it printed."""
    m, s = pty.openpty()
    p = subprocess.Popen([sys.executable, '-m'] + args, stdin=s, stdout=s, stderr=s, cwd=ROOT, close_fds=True,
                         env={**os.environ, 'TERM': 'xterm-256color', 'COLUMNS': '120', **(env or {})})
    os.close(s); out = b''; steps = list(zip(wait_for, keys)); end = time.time() + timeout
    while time.time() < end:
        if select.select([m], [], [], 0.1)[0]:
            try:
                d = os.read(m, 4096)
            except OSError:
                break
            if not d: break
            out += d
        if steps and steps[0][0] in out:
            time.sleep(0.15); os.write(m, steps.pop(0)[1])
        if p.poll() is not None and not select.select([m], [], [], 0.2)[0]:
            break
    if p.poll() is None: p.kill()
    os.close(m)
    return re.sub(r'\x1b\[[0-9;?]*[A-Za-z]', '', out.decode(errors='replace'))


CUE = 'What do you want to do?'.encode()
out = session(['wsdk.cli'], [DOWN + DOWN + b'\r'], [CUE])
check('^[[' not in out and '? What do you want to do?: Find cameras on this network' in out, 'start screen: Down, Down, Enter chooses the third entry, and no ^[[B is printed')
check('No camera answered' in out or 'http://' in out, 'the chosen command (wisecon cameras) then runs')
out = session(['wsdk.cli'], [UP + b'\r'], [CUE])
check('What do you want to do?: Open the Developer Guide' in out, 'Up from the first entry wraps to the last')
out = session(['wsdk.cli'], [b'q'], [CUE])
check('What do you want to do?: quit' in out and 'Traceback' not in out, 'q leaves')
out = session(['wsdk.cli'], [b'3\r'], [CUE])
check('What do you want to do?: Find cameras on this network' in out, 'a number still works')
out = session(['wsdk.cli'], [b'\x03'], [CUE])
check('Traceback' not in out, 'Ctrl-C leaves without a traceback')

# text questions: arrow keys edit the line instead of being printed
out = session(['wsdk.cli', 'make'], [b'/nonexistenX\x7ft' + UP + DOWN + b'\r', b'\x03'], [b'Model file', b'no such file'])
check('^[[' not in out and 'X\x08' in out and 'no such file' in out, 'model file question: Backspace edits the line, Up and Down are not printed as ^[[A')

# not a terminal: plain lines as before
p = subprocess.run([sys.executable, '-m', 'wsdk.cli'], cwd=ROOT, capture_output=True, text=True, stdin=subprocess.DEVNULL)
check(p.returncode == 0 and 'wisecon make' in p.stdout and '\x1b[' not in p.stdout, 'in a script: the help text, no screen control codes')

print(f'{n} checks passed')
