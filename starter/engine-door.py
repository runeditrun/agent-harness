#!/usr/bin/python3 -I
"""The sealed company's only way to a container engine: rer's isolated build, and nothing else (README.md, "Sealed start").

rer's isolated deploy builds a release inside a pinned, network-disabled container and needs an engine on a local Unix
socket. That socket is the owner's login: whoever can talk to it can mount any folder of this computer. The seal (seal.sb)
refuses every engine socket. seal.py starts this door OUTSIDE the seal, anchored to the sealed starter's PID, listening in
the company's short temp folder; the seal's processes get it as DOCKER_HOST. rer is unchanged: it runs `docker`.

The door parses each request itself and sends the engine a request it wrote, never the client's bytes: method, a checked
path, the checked query re-encoded, and a body whose length it counted. It forwards only what rer's isolated build sends:
  - the liveness ping and `info` (reduced to what rer reads);
  - volumes named rer-deploy-<uuid>-inputs on the local driver, created and removed;
  - containers named rer-deploy-<uuid>-registry and -build whose whole creation body equals rer's shape for that stage:
    the pinned image, rer's own scripts (by SHA-256, PINNED), no bind mounts, devices, capabilities or environment, a
    read-only root, private IPC and cgroup namespace, memory, CPU and process limits, the bridge network for the registry
    stage and none for the build;
  - attach, start, wait, resize, inspect and removal of the door's own containers, and the pull of the pinned image.
A body is read as the engine's Go decoder would read it where the two differ: a key repeated in any letter case is refused
(Go merges repeated objects and matches field names without regard to case), a repeated query key is refused (Go takes the first), and only fields that are plain zero values are
treated as absent (an empty MaskedPaths or ReadonlyPaths is not: it unmasks /proc). A rer whose isolated build sends
another shape is refused by name: PINNED gains it after a review, never a looser rule.

No engine: the door closes the client's connection as a dead socket does, so rer says "requires a running local Docker
Engine". A refusal is a 403 naming why. When the anchor ends (or on SIGTERM) the door removes what it made and exits.
usage: engine-door.py --listen <socket> --anchor <pid> --upstream <engine socket> [--upstream <another>...]
"""
import argparse, hashlib, json, os, re, signal, socket, sys, threading, time
from urllib.parse import parse_qsl, urlencode

# rer's isolated build by what it sends (cli/isolated-build.mjs, -registry.mjs, -guest.mjs, -seccomp.mjs's socketFilter).
# rer 0.2.209 and runeditrun/base sd/rer-iso-1 (23265fe8) send the same four.
PINNED = {
    'rer 0.2.209': {
        'image': 'docker.io/library/node:22.20.0-bookworm-slim@sha256:b21fe589dfbe5cc39365d0544b9be3f1f33f55f3c86c87a76ff65a02f8f5848e',
        'registry': '97aa07f16b5e86789f9c70873b567d3063680efcecdcd0e08f0d56a2f8bfd354',
        'guest': 'b689506528ce9fa79e636936fdd1e6f7f7ec3a1f321a0e219e0667c3c66b31a0',
        'socketFilter': '434cefcb019cf40fc1527b4b4bd895e74f252a29326e217e33911efc0dc974b7',
    },
}
UUID = r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}'
NAME = re.compile(r'rer-deploy-(%s)-(registry|build)' % UUID)
VOLUME = re.compile(r'rer-deploy-%s-inputs' % UUID)
PATH = re.compile(r'(/v1\.(?:4[1-9]|[5-9][0-9]))?((?:/[A-Za-z0-9._-]+)+)')   # API 1.41 or later, or the engine's own
MAX_BODY, MAX_LIVE, MAX_VOLUMES, MAX_CONNECTIONS = 4 * 1024 * 1024, 8, 8, 32
# Go maps: kept whole (a key with an empty value still asks for something). Struct fields: a plain zero value is absent.
STRUCTS = {'HostConfig', 'LogConfig', 'RestartPolicy', 'NetworkingConfig', 'VolumeOptions', 'BindOptions', 'TmpfsOptions', 'DriverConfig'}
EMPTY_LISTS = {'Binds', 'VolumesFrom', 'CapAdd', 'Dns', 'DnsOptions', 'DnsSearch', 'ExtraHosts', 'GroupAdd', 'Links', 'Devices',
               'DeviceCgroupRules', 'DeviceRequests', 'Ulimits', 'BlkioWeightDevice', 'BlkioDeviceReadBps', 'BlkioDeviceWriteBps',
               'BlkioDeviceReadIOps', 'BlkioDeviceWriteIOps', 'Env', 'OnBuild', 'Shell'}
QUERY = {'attach': {'stream', 'stdin', 'stdout', 'stderr'}, 'start': set(), 'wait': {'condition'}, 'resize': {'h', 'w'}, 'json': set(),
         None: {'force', 'v'}}


class Refused(Exception):
    pass


def strict_json(body):
    def pairs(items):   # Go merges a repeated key's objects and matches field names without regard to case
        keys = [k.casefold() for k, _ in items]
        if len(keys) != len(set(keys)): raise Refused('a body with a repeated key (in any case)')
        return dict(items)
    try: value = json.loads(body.decode('utf-8'), object_pairs_hook=pairs, parse_constant=lambda c: (_ for _ in ()).throw(Refused('a body with ' + c)))
    except (ValueError, UnicodeDecodeError): raise Refused('a body that is not JSON')
    if not isinstance(value, dict): raise Refused('a body that is not one JSON object')
    return value


def strict_query(query, allowed):
    if ';' in query: raise Refused('a query with ;')
    try: items = parse_qsl(query, keep_blank_values=True, strict_parsing=bool(query))
    except ValueError: raise Refused('a query that does not parse')
    keys = [k for k, _ in items]
    if len(keys) != len(set(keys)): raise Refused('a repeated query key')
    if not set(keys) <= allowed: raise Refused('a query key rer does not send: ' + ', '.join(sorted(set(keys) - allowed)))
    return dict(items)


def normal(struct):
    """A create body's struct as the engine reads it, with the client's plain zero values (absent to Go) left out."""
    out = {}
    for key, value in struct.items():
        if value is None or value is False or value == '' or (type(value) in (int, float) and value == 0): continue
        if value == [] and key in EMPTY_LISTS or (key, value) in (('MemorySwappiness', -1), ('ConsoleSize', [0, 0])): continue
        if isinstance(value, dict):
            if key in STRUCTS: value = normal(value)
            if not value: continue
        elif isinstance(value, list) and key == 'Mounts':
            value = [normal(v) if isinstance(v, dict) else v for v in value]
        out[key] = value
    if out.get('RestartPolicy') == {'Name': 'no'}: del out['RestartPolicy']
    return out


def first_difference(want, got, path='body'):
    if isinstance(want, dict) and isinstance(got, dict):
        for key in sorted(set(want) | set(got)):
            if key not in want: return f'{path}.{key} is not allowed'
            if key not in got: return f'{path}.{key} is missing'
            found = first_difference(want[key], got[key], f'{path}.{key}')
            if found: return found
        return None
    if isinstance(want, list) and isinstance(got, list) and len(want) == len(got):
        for i, (w, g) in enumerate(zip(want, got)):
            found = first_difference(w, g, f'{path}[{i}]')
            if found: return found
        return None
    return None if type(want) is type(got) and want == got else f'{path} differs'


def script(text):
    """A long Cmd element is one of rer's scripts: compared by its SHA-256."""
    return 'sha256:' + hashlib.sha256(text.encode()).hexdigest() if isinstance(text, str) and len(text) > 256 else text


def expected(pin, stage, volume):
    """The one create body each stage of rer's isolated build may send, plain zero values left out."""
    mount = {'Type': 'volume', 'Source': volume, 'Target': '/trusted', 'VolumeOptions': {'NoCopy': True}}
    host = {'CapDrop': ['ALL'], 'CgroupnsMode': 'private', 'IpcMode': 'private', 'LogConfig': {'Type': 'none'}, 'NanoCpus': 2000000000,
            'PidsLimit': 256, 'ReadonlyRootfs': True, 'SecurityOpt': ['no-new-privileges']}
    shared = {'AttachStdin': True, 'AttachStdout': True, 'AttachStderr': True, 'OpenStdin': True, 'StdinOnce': True, 'Image': pin['image']}
    if stage == 'registry':
        host.update({'Memory': 512 * 1024 ** 2, 'NetworkMode': 'bridge', 'Mounts': [mount]})
        return {**shared, 'Entrypoint': ['/usr/bin/timeout'], 'HostConfig': host,
                'Cmd': ['--kill-after=5', '590', '/usr/local/bin/node', '--input-type=module', '-e', 'sha256:' + pin['registry']]}
    host.update({'Memory': 5 * 1024 ** 3, 'MemorySwap': 5 * 1024 ** 3, 'NetworkMode': 'none', 'Mounts': [{**mount, 'ReadOnly': True}],
                 'Tmpfs': {'/work': 'rw,exec,nosuid,nodev,uid=1000,gid=1000,mode=0700,size=4g', '/tmp': 'rw,nosuid,nodev,mode=1777,size=256m'}})
    return {**shared, 'Entrypoint': ['/usr/bin/perl'], 'User': '1000:1000', 'HostConfig': host,
            'Cmd': ['-e', 'sha256:' + pin['socketFilter'], '/usr/bin/timeout', '--kill-after=5', '1190', '/usr/local/bin/node',
                    '--input-type=module', '-e', 'sha256:' + pin['guest']]}


class Policy:
    """What the sealed company may ask the engine. It remembers the containers and volumes it made: only those can be touched."""
    def __init__(self, pinned=PINNED):
        self.pinned, self.lock = pinned, threading.Lock()
        self.containers, self.volumes, self.pending = {}, set(), 0   # id -> name

    def owns(self, ref):
        return ref in self.containers or ref in self.containers.values()

    def check(self, method, target, body):
        """The request to send the engine, (method, path, query, kind); raises Refused."""
        path, _, query = target.partition('?')
        m = PATH.fullmatch(path)
        if not m: raise Refused('a path rer does not send')
        version, p = m[1] or '', m[2]
        def plain(allowed=frozenset()):
            if body: raise Refused('a body on a request rer sends without one')
            return strict_query(query, allowed)
        if p == '/_ping' and method in ('GET', 'HEAD'): return method, version + p, plain(), 'ping'
        if p == '/info' and method == 'GET': return method, version + p, plain(), 'info'
        if p == '/volumes/create' and method == 'POST': return method, version + p, strict_query(query, set()), self.volume(body)
        if p == '/containers/create' and method == 'POST': return method, version + p, self.create(strict_query(query, {'name'}), body), 'create'
        if p == '/images/create' and method == 'POST':
            q = plain({'fromImage', 'tag'})
            if not any((q.get('fromImage'), q.get('tag')) == (pin['image'].split(':', 1)[0], pin['image'].rsplit('@', 1)[1]) for pin in self.pinned.values()):
                raise Refused('an image other than the pinned one')
            return method, version + p, q, 'pull'
        m = re.fullmatch(r'/volumes/([^/]+)', p)
        if m and method == 'DELETE':
            if m[1] not in self.volumes: raise Refused('a volume this door did not create')
            return method, version + p, plain({'force'}), 'volume-rm'
        m = re.fullmatch(r'/containers/([^/]+)(?:/(attach|start|wait|resize|json))?', p)
        if m and self.owns(m[1]) and (method, m[2]) in (('POST', 'attach'), ('POST', 'start'), ('POST', 'wait'), ('POST', 'resize'), ('GET', 'json'), ('DELETE', None)):
            q = plain(QUERY[m[2]])
            if m[2] == 'wait' and q.get('condition', 'not-running') not in ('not-running', 'next-exit', 'removed'): raise Refused('a wait condition rer does not send')
            if m[2] == 'resize' and not all(re.fullmatch(r'[0-9]{1,5}', q.get(k, '0')) for k in 'hw'): raise Refused('a resize that is not two numbers')
            return method, version + p, q, 'attach' if m[2] == 'attach' else 'container-rm' if method == 'DELETE' else 'container'
        raise Refused('a request rer\'s isolated build does not send')

    def volume(self, body):
        spec = strict_json(body)
        if not (set(spec) <= {'Name', 'Driver'} and isinstance(spec.get('Name'), str) and VOLUME.fullmatch(spec['Name']) and spec.get('Driver') in (None, '', 'local')):
            raise Refused('a volume that is not one rer-deploy-<uuid>-inputs on the local driver')
        with self.lock:
            if len(self.volumes) >= MAX_VOLUMES: raise Refused('more volumes at once than rer\'s builds need')
        return 'volume'

    def create(self, q, body):
        name = NAME.fullmatch(q.get('name', ''))
        if not name: raise Refused('a container not named rer-deploy-<uuid>-registry or -build')
        volume = f'rer-deploy-{name[1]}-inputs'
        if volume not in self.volumes: raise Refused('a container before its own volume')
        spec = strict_json(body)
        got = normal(spec)
        if isinstance(got.get('Cmd'), list): got['Cmd'] = [script(c) for c in got['Cmd']]
        found = [first_difference(normal(expected(pin, name[2], volume)), got) for pin in self.pinned.values()]
        if all(found): raise Refused(f'a container body that is not rer\'s {name[2]} stage: {found[0]}')
        with self.lock:
            if len(self.containers) + self.pending >= MAX_LIVE: raise Refused('more containers at once than rer\'s builds need')
            self.pending += 1
        return q

    def done(self, kind, method, path, query, body, status, payload):
        """Remember what the engine made or removed."""
        with self.lock:
            if kind == 'create':
                self.pending -= 1
                if status == 201 and isinstance(payload, dict) and isinstance(payload.get('Id'), str): self.containers[payload['Id']] = query['name']
            elif kind == 'volume' and status == 201:
                self.volumes.add(json.loads(body)['Name'])
            elif kind == 'container-rm' and status in (204, 404):
                ref = path.rsplit('/', 1)[1]
                for cid, name in list(self.containers.items()):
                    if ref in (cid, name): del self.containers[cid]
            elif kind == 'volume-rm' and status in (204, 404):
                self.volumes.discard(path.rsplit('/', 1)[1])


class Reader:
    """Buffered reads from a socket whose unread bytes can be handed on (a hijacked stream's first bytes)."""
    def __init__(self, sock):
        self.sock, self.buf = sock, b''

    def fill(self):
        part = self.sock.recv(65536)
        self.buf += part
        return bool(part)

    def line(self, limit=16384):
        while b'\n' not in self.buf:
            if len(self.buf) > limit or not self.fill(): raise ValueError('no line')
        line, _, self.buf = self.buf.partition(b'\n')
        return line.rstrip(b'\r')

    def read(self, n):
        while len(self.buf) < n:
            if not self.fill(): raise ValueError('short body')
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def some(self, n):
        """Up to n bytes: what is buffered, else one read."""
        if not self.buf and not self.fill(): raise ValueError('closed')
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def take(self):
        out, self.buf = self.buf, b''
        return out


def read_message(reader, limit=MAX_BODY):
    """(start line, headers, body or None when the body runs to close). Refuses what Go and this parser could read apart."""
    start = reader.line()
    if not start: return None
    headers = {}
    while True:
        line = reader.line()
        if not line: break
        if line[:1] in (b' ', b'\t'): raise Refused('a folded header')
        k, sep, v = line.decode('latin-1').partition(':')
        if not sep or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", k): raise Refused('a malformed header')
        k = k.lower()
        if k in headers and k in ('content-length', 'transfer-encoding', 'host'): raise Refused('a repeated ' + k)
        headers[k] = v.strip()
    te, cl = headers.get('transfer-encoding'), headers.get('content-length')
    if te is not None and cl is not None: raise Refused('both a length and a transfer encoding')
    if te is not None:
        if te.lower() != 'chunked': raise Refused('a transfer encoding other than chunked')
        body = b''
        while True:
            size = reader.line(64).split(b';')[0].strip()
            if not re.fullmatch(rb'[0-9A-Fa-f]{1,8}', size): raise Refused('a malformed chunk')
            n = int(size, 16)
            if len(body) + n > limit: raise Refused('a body too large')
            if n == 0:
                while reader.line(): pass
                return start.decode('latin-1'), headers, body
            body += reader.read(n)
            if reader.line(8): raise Refused('a malformed chunk')
    if cl is not None:
        if not re.fullmatch(r'[0-9]{1,10}', cl): raise Refused('a malformed length')
        if int(cl) > limit: raise Refused('a body too large')
        return start.decode('latin-1'), headers, reader.read(int(cl))
    return start.decode('latin-1'), headers, b''


class Door:
    def __init__(self, upstreams, policy, log):
        self.upstreams, self.policy, self.log = upstreams, policy, log
        self.lock, self.slots = threading.Lock(), threading.BoundedSemaphore(MAX_CONNECTIONS)

    def note(self, *parts):
        with self.lock:
            print(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'engine-door:', *parts, file=self.log, flush=True)

    def engine(self):
        for path in self.upstreams:
            try:
                s = socket.socket(socket.AF_UNIX); s.settimeout(30); s.connect(path); s.settimeout(None)
                return s
            except OSError:
                s.close()
        raise OSError('no engine')

    @staticmethod
    def answer(conn, code, message):
        body = json.dumps({'message': message}).encode()
        conn.sendall(f'HTTP/1.1 {code} Refused\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n'.encode() + body)

    def serve(self, conn):
        up = engine = None
        try:
            client = Reader(conn)
            while True:
                start = ''
                try:
                    msg = read_message(client)
                    if msg is None: return
                    start, headers, body = msg
                    parts = start.split(' ')
                    if len(parts) != 3 or parts[2] != 'HTTP/1.1': raise Refused('a request line rer does not send')
                    method, path, query, kind = self.policy.check(parts[0], parts[1], body)
                except Refused as why:
                    self.note('REFUSE', start[:120], '-', why)
                    return self.answer(conn, 403, 'This engine door only runs rer\'s isolated build: refused ' + str(why) + '.')
                self.note('ALLOW', method, path)
                status, payload, reusable = 0, None, False
                try:
                    if up is None:
                        try: up = self.engine()
                        except OSError: return   # no engine: close, as a dead socket does
                        engine = Reader(up)
                    target = path + ('?' + urlencode(query) if query else '')
                    head = f'{method} {target} HTTP/1.1\r\nHost: docker\r\nUser-Agent: rer-engine-door\r\n'
                    if method == 'POST' or body: head += f'Content-Type: application/json\r\nContent-Length: {len(body)}\r\n'
                    if kind == 'attach': head += 'Connection: Upgrade\r\nUpgrade: tcp\r\n'
                    up.sendall(head.encode() + b'\r\n' + body)
                    status_line, rheaders, raw = self.response_head(engine)
                    status = int(status_line.split(' ', 2)[1])
                    if status == 101:
                        if kind != 'attach': return
                        conn.sendall(raw + engine.take())
                        pending = client.take()
                        if pending: up.sendall(pending)
                        back = threading.Thread(target=pipe, args=(up, conn), daemon=True)
                        back.start()
                        pipe(conn, up)   # the client's stdin ends first; the engine's output is still coming, so wait for it
                        back.join()
                        return
                    if kind in ('info', 'create'):
                        data = whole_body(engine, rheaders)
                        payload = json.loads(data) if data else None
                        if kind == 'info' and status == 200:
                            data = json.dumps({k: v for k, v in payload.items() if k in ('SecurityOptions', 'OSType', 'Architecture', 'ServerVersion')}).encode()
                        conn.sendall(f'{status_line}\r\nContent-Type: application/json\r\nContent-Length: {len(data)}\r\n\r\n'.encode() + data)
                        reusable = True
                    else:
                        conn.sendall(raw)
                        reusable = relay(engine, conn, rheaders, status, method == 'HEAD')
                finally:
                    self.policy.done(kind, method, path, query, body, status, payload)
                if not reusable or rheaders.get('connection', '').lower() == 'close': return
        except (OSError, ValueError):
            return
        finally:
            for s in (up, conn):
                try: s and s.close()
                except OSError: pass
            self.slots.release()

    @staticmethod
    def response_head(engine):
        lines = [engine.line()]
        headers = {}
        while True:
            line = engine.line()
            lines.append(line)
            if not line: break
            k, _, v = line.decode('latin-1').partition(':')
            headers[k.strip().lower()] = v.strip()
        return lines[0].decode('latin-1'), headers, b'\r\n'.join(lines) + b'\r\n'

    def cleanup(self):
        """Remove what this door's company left in the engine."""
        for ref in list(self.policy.containers): self.quiet('DELETE', f'/containers/{ref}?force=1')
        for volume in list(self.policy.volumes): self.quiet('DELETE', f'/volumes/{volume}?force=1')

    def quiet(self, method, target):
        try:
            s = self.engine(); s.settimeout(10)
            s.sendall(f'{method} {target} HTTP/1.1\r\nHost: docker\r\nConnection: close\r\n\r\n'.encode()); s.recv(4096); s.close()
        except OSError:
            pass


def whole_body(engine, headers):
    if 'content-length' in headers: return engine.read(int(headers['content-length']))
    data = b''
    if headers.get('transfer-encoding', '').lower() == 'chunked':
        while True:
            n = int(engine.line(64).split(b';')[0].strip() or b'0', 16)
            if n == 0:
                while engine.line(): pass
                return data
            data += engine.read(n); engine.line(8)
    return data


def relay(engine, conn, headers, status, head_request):
    """Pass a response body on: by length, by chunks, or until close. True when the connection can carry another request."""
    if head_request or status in (204, 304) or 100 <= status < 200: return True
    if 'content-length' in headers:
        left = int(headers['content-length'])
        while left:
            part = engine.some(left)
            conn.sendall(part); left -= len(part)
        return True
    if headers.get('transfer-encoding', '').lower() == 'chunked':
        while True:
            line = engine.line(64)
            conn.sendall(line + b'\r\n')
            n = int(line.split(b';')[0].strip() or b'0', 16)
            if n == 0:
                while True:
                    trailer = engine.line(); conn.sendall(trailer + b'\r\n')
                    if not trailer: return True
            left = n + 2
            while left:
                part = engine.some(left)
                conn.sendall(part); left -= len(part)
    conn.sendall(engine.take())
    while engine.fill(): conn.sendall(engine.take())
    return False


def pipe(a, b):
    """Copy a to b until a ends, then end b's writing side: a hijacked attach is two such pipes."""
    try:
        while True:
            data = a.recv(65536)
            if not data: break
            b.sendall(data)
    except OSError: pass
    try: b.shutdown(socket.SHUT_WR)
    except OSError: pass


def alive(pid):
    try: os.kill(pid, 0); return True
    except ProcessLookupError: return False
    except PermissionError: return True


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--listen', required=True); ap.add_argument('--anchor', type=int, required=True)
    ap.add_argument('--upstream', action='append', required=True)
    args = ap.parse_args()
    door = Door(args.upstream, Policy(), sys.stderr)
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    try: os.unlink(args.listen)
    except FileNotFoundError: pass
    srv = socket.socket(socket.AF_UNIX)
    old = os.umask(0o077); srv.bind(args.listen); os.umask(old)
    mine = os.stat(args.listen).st_ino
    srv.listen(16); srv.settimeout(1)
    door.note('listening', args.listen, 'anchor', args.anchor)
    while not stop.is_set() and alive(args.anchor):
        try: conn, _ = srv.accept()
        except socket.timeout: continue
        except OSError: break
        if not door.slots.acquire(blocking=False):
            conn.close(); continue
        threading.Thread(target=door.serve, args=(conn,), daemon=True).start()
    door.cleanup()
    try:   # a later start's door may listen at the same path by now: remove only this door's socket
        if os.stat(args.listen).st_ino == mine: os.unlink(args.listen)
    except OSError: pass
    door.note('ended')


if __name__ == '__main__':
    main()
