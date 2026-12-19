"""Find Wisecon cameras on the LAN without typing addresses. UDP broadcast, stdlib only.

Camera side (daemon): respond(info_fn) answers "WISECON-DISCOVER" with a JSON line. Tool side: find(timeout) -> list.
"""
import json, socket, threading, time

PORT = 18080
MAGIC = b'WISECON-DISCOVER 1'


def _local_ip_towards(addr):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((addr, 9)); return s.getsockname()[0]
    except OSError:
        return '127.0.0.1'
    finally:
        s.close()


def respond(info_fn, port=PORT):
    """Run in the daemon: info_fn() -> dict (host, http_port, version, target, running, models). Returns the thread."""
    def loop():
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, 'SO_REUSEPORT'):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)   # several daemons on one PC (tests) all answer
        s.bind(('', port))
        while True:
            try:
                data, addr = s.recvfrom(256)
                if not data.startswith(MAGIC):
                    continue
                info = dict(info_fn()); ip = _local_ip_towards(addr[0])
                info['url'] = f"http://{ip}:{info.pop('http_port')}"
                s.sendto(json.dumps(info).encode(), addr)
            except Exception:  # noqa
                time.sleep(0.2)
    t = threading.Thread(target=loop, daemon=True, name='discover'); t.start(); return t


def find(timeout=1.5, port=PORT, extra_hosts=()):
    """Broadcast on every interface plus loopback; collect unique cameras by url."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1); s.settimeout(0.25)
    targets = {'255.255.255.255', '127.0.0.1', *extra_hosts}
    try:
        for ip in {i[4][0] for i in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}:
            targets.add(ip.rsplit('.', 1)[0] + '.255')     # /24 directed broadcast, good enough for a desk and a site LAN
    except OSError:
        pass
    found = {}
    end = time.time() + timeout
    for t in targets:
        try:
            s.sendto(MAGIC, (t, port))
        except OSError:
            pass
    while time.time() < end:
        try:
            data, addr = s.recvfrom(4096)
            j = json.loads(data.decode()); j['from'] = addr[0]
            key = f"{j.get('host')}:{j['url'].rsplit(':', 1)[-1]}"     # one camera answers on loopback and on the LAN: keep the LAN url
            if key not in found or found[key]['url'].startswith('http://127.'):
                found[key] = j
        except (socket.timeout, ValueError):
            continue
    s.close()
    return sorted(found.values(), key=lambda j: (j.get('host', ''), j['url']))


if __name__ == '__main__':
    for c in find():
        print(f"{c['url']:28} {c.get('host','')[:24]:24} v{c.get('version')} {c.get('target')} running={c.get('running')} models={c.get('models')}")
