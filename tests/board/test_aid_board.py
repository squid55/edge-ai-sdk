"""labgrid + pytest: power-cycle the camera, deploy aid and a package over NFS, run the same API smoke.

    pytest tests/board -k nvt --lg-env tests/board/labgrid.yaml --lg-coordinator <host> --wpk ci.wpk --aid camera/aid

Needs: labgrid (pip install labgrid), the farm's exporter running, NFS share mounted on the camera at /mnt/nfs.
The checks are the same as tests/board_smoke.sh so a failure here and a failure on the PC simulator mean the same thing.
"""
import json
import os
import shutil
import subprocess
import time

import pytest

NFS_DIR = os.environ.get('NFS_DIR', os.path.expanduser('~/novatek-npu/nfs'))


def pytest_addoption(parser):
    parser.addoption('--wpk', required=True); parser.addoption('--aid', required=True)


@pytest.fixture(scope='module')
def camera(target, request):
    """labgrid 'target' fixture gives the locked place; bring it up fresh."""
    power = target.get_driver('NetworkPowerDriver'); shell = target.get_driver('ShellDriver')
    power.cycle()
    target.activate(shell)                       # waits for login prompt on the serial console, logs in
    shell.run_check('mount -t nfs -o nolock,tcp 192.168.10.1:' + NFS_DIR + ' /mnt/nfs || true')
    shutil.copy(request.config.getoption('--aid'), NFS_DIR); shutil.copy(request.config.getoption('--wpk'), NFS_DIR)
    shell.run_check('cp /mnt/nfs/aid /usr/bin/aid && chmod +x /usr/bin/aid')
    shell.run_check('(/usr/bin/aid --backend vendor_ai --ctl /var/run/aid.ctl >/tmp/aid.log 2>&1 &)')
    ip = target.get_resource('NetworkService').address
    for _ in range(60):
        if subprocess.run(['curl', '-sf', f'http://{ip}:8080/api/health'], capture_output=True).returncode == 0:
            break
        time.sleep(1)
    else:
        pytest.fail('daemon API never came up; console log:\n' + shell.run('cat /tmp/aid.log')[0].__str__())
    yield ip, shell
    shell.run('killall aid')


def test_health(camera):
    ip, _ = camera
    h = json.loads(subprocess.check_output(['curl', '-sf', f'http://{ip}:8080/api/health']))
    assert h['ok'] and h['backend'] == 'vendor_ai'


def test_smoke_and_perf(camera, request, tmp_path):
    ip, shell = camera
    out = subprocess.run(['bash', 'tests/board_smoke.sh', request.config.getoption('--wpk'), '10'],
                         env={**os.environ, 'DP_HOST': ip}, capture_output=True, text=True)
    (tmp_path / 'result.txt').write_text(out.stdout)
    assert out.returncode == 0, out.stdout + out.stderr
    base = f"tests/baselines/{request.node.callspec.id if hasattr(request.node, 'callspec') else 'nt98566'}.json"
    if os.path.exists(base):
        assert subprocess.run(['python3', 'tests/perf_gate.py', str(tmp_path / 'result.txt'), base]).returncode == 0
    print(shell.run('dmesg | tail -5')[0])
