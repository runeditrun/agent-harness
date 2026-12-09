"""The sealed company's engine door (engine-door.py): rer's isolated build passes, nothing else does.

The create bodies are what the docker CLI (29.5, API 1.54) sent for rer 0.2.209's isolated build, zero values and all,
captured from rer's own isolatedBuild against a stub engine; the scripts are stand-ins pinned by their SHA-256."""
import hashlib, importlib.util, json, os, shutil, socket, socketserver, subprocess, sys, tempfile, threading, time, unittest
from pathlib import Path

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location('engine_door', HERE / 'engine-door.py')
door = importlib.util.module_from_spec(spec)
spec.loader.exec_module(door)

IMAGE = 'docker.io/library/node:22.20.0-bookworm-slim@sha256:' + 'b' * 64
SCRIPTS = {k: f'// {k}\n' + 'x' * 400 for k in ('registry', 'guest', 'socketFilter')}
PIN = {'test': {'image': IMAGE, **{k: hashlib.sha256(v.encode()).hexdigest() for k, v in SCRIPTS.items()}}}
UUID = '70b80c6f-f269-4dc4-8c52-c42cea5023bc'
VOLUME, REGISTRY, BUILD = (f'rer-deploy-{UUID}-{part}' for part in ('inputs', 'registry', 'build'))


def cli_body(stage, **change):
    """The whole body the docker CLI sends for one of rer's two `docker run` calls."""
    registry = stage == 'registry'
    host = {'Binds': None, 'ContainerIDFile': '', 'LogConfig': {'Type': 'none', 'Config': {}}, 'NetworkMode': 'bridge' if registry else 'none',
            'PortBindings': {}, 'RestartPolicy': {'Name': 'no', 'MaximumRetryCount': 0}, 'AutoRemove': False, 'VolumeDriver': '',
            'VolumesFrom': None, 'ConsoleSize': [0, 0], 'CapAdd': None, 'CapDrop': ['ALL'], 'CgroupnsMode': 'private', 'Dns': None,
            'DnsOptions': [], 'DnsSearch': [], 'Devices': [], 'IpcMode': 'private', 'Links': None, 'OomScoreAdj': 0, 'PidMode': '',
            'Privileged': False, 'PublishAllPorts': False, 'ReadonlyRootfs': True, 'SecurityOpt': ['no-new-privileges'], 'UTSMode': '',
            'UsernsMode': '', 'ShmSize': 0, 'Isolation': '', 'CpuShares': 0, 'Memory': 512 * 1024 ** 2 if registry else 5 * 1024 ** 3,
            'NanoCpus': 2000000000, 'CgroupParent': '', 'BlkioWeightDevice': [], 'MemorySwap': 0, 'MemorySwappiness': -1,
            'OomKillDisable': False, 'PidsLimit': 256, 'Ulimits': [], 'MaskedPaths': None, 'ReadonlyPaths': None,
            'Mounts': [{'Type': 'volume', 'Source': VOLUME, 'Target': '/trusted', 'VolumeOptions': {'NoCopy': True}}]}
    cmd = ['--kill-after=5', '590', '/usr/local/bin/node', '--input-type=module', '-e', SCRIPTS['registry']]
    if not registry:
        host.update({'MemorySwap': 5 * 1024 ** 3, 'Mounts': [{**host['Mounts'][0], 'ReadOnly': True}],
                     'Tmpfs': {'/tmp': 'rw,nosuid,nodev,mode=1777,size=256m', '/work': 'rw,exec,nosuid,nodev,uid=1000,gid=1000,mode=0700,size=4g'}})
        cmd = ['-e', SCRIPTS['socketFilter'], '/usr/bin/timeout', '--kill-after=5', '1190', '/usr/local/bin/node', '--input-type=module', '-e', SCRIPTS['guest']]
    body = {'Hostname': '', 'Domainname': '', 'User': '' if registry else '1000:1000', 'AttachStdin': True, 'AttachStdout': True,
            'AttachStderr': True, 'Tty': False, 'OpenStdin': True, 'StdinOnce': True, 'Env': None, 'Cmd': cmd, 'Image': IMAGE,
            'Volumes': {}, 'WorkingDir': '', 'Entrypoint': ['/usr/bin/timeout'] if registry else ['/usr/bin/perl'], 'Labels': {},
            'HostConfig': host, 'NetworkingConfig': {'EndpointsConfig': {}}}
    for key, value in change.items():
        if key.startswith('host_'): body['HostConfig'][key[5:]] = value
        else: body[key] = value
    return body


def policy_with_volume():
    policy = door.Policy(PIN)
    policy.volumes.add(VOLUME)
    return policy


class Policy(unittest.TestCase):
    def check(self, policy, method, target, body=b''):
        try: return policy.check(method, target, body.encode() if isinstance(body, str) else body)
        except door.Refused as why: return 'REFUSED: ' + str(why)

    def test_rers_own_requests_pass(self):
        policy = door.Policy(PIN)
        for method, target, body in (('HEAD', '/v1.54/_ping', b''), ('GET', '/v1.54/info', b''),
                                     ('POST', '/v1.54/volumes/create', json.dumps({'Driver': 'local', 'Name': VOLUME})),
                                     ('POST', '/v1.54/images/create?fromImage=docker.io%2Flibrary%2Fnode&tag=sha256%3A' + 'b' * 64, b'')):
            self.assertNotIn('REFUSED', str(self.check(policy, method, target, body)), target)
        policy.volumes.add(VOLUME)
        for name, stage in ((REGISTRY, 'registry'), (BUILD, 'build')):
            self.assertNotIn('REFUSED', str(self.check(policy, 'POST', '/v1.54/containers/create?name=' + name, json.dumps(cli_body(stage)))), stage)

    def test_a_tenant_cannot_widen_what_it_runs(self):
        good = json.dumps(cli_body('build'))
        bad = {
            'a host folder bind': cli_body('build', host_Binds=['/:/host']),
            'a bind mount': cli_body('build', host_Mounts=[{'Type': 'bind', 'Source': '/', 'Target': '/host'}]),
            'a volume made a bind by its driver': cli_body('build', host_Mounts=[{'Type': 'volume', 'Source': VOLUME, 'Target': '/trusted', 'ReadOnly': True,
                'VolumeOptions': {'NoCopy': True, 'DriverConfig': {'Name': 'local', 'Options': {'type': 'none', 'o': 'bind', 'device': '/'}}}}]),
            'privileged': cli_body('build', host_Privileged=True),
            'the host network': cli_body('build', host_NetworkMode='host'),
            'a network for the build stage': cli_body('build', host_NetworkMode='bridge'),
            'a second network endpoint': cli_body('build', NetworkingConfig={'EndpointsConfig': {'bridge': {}}}),
            'a capability back': cli_body('build', host_CapAdd=['SYS_ADMIN']),
            'a writable root': cli_body('build', host_ReadonlyRootfs=False),
            'unmasked /proc': cli_body('build', host_MaskedPaths=[], host_ReadonlyPaths=[]),
            'a tmpfs over the inputs': cli_body('build', host_Tmpfs={**cli_body('build')['HostConfig']['Tmpfs'], '/trusted': ''}),
            'another image': cli_body('build', Image='alpine'),
            'another script': cli_body('build', Cmd=['-e', 'x' * 300, '/usr/bin/timeout', '--kill-after=5', '1190', '/usr/local/bin/node', '--input-type=module', '-e', SCRIPTS['guest']]),
            'an environment': cli_body('build', Env=['X=1']),
            'root on the build stage': cli_body('build', User=''),
            'a number for a flag': cli_body('build', host_ReadonlyRootfs=1),
        }
        for what, body in bad.items():
            self.assertIn('REFUSED', str(self.check(policy_with_volume(), 'POST', '/v1.54/containers/create?name=' + BUILD, json.dumps(body))), what)
        # The engine's decoder reads these past a filter that reads JSON the usual way (review/go-semantics.txt).
        repeated = '{"HostConfig": {"Binds": ["/:/host"], "Privileged": true}, ' + good[1:]
        folded = good[:-1] + ', "user": "", "image": "alpine"}'
        folded_host = good.replace('"ReadonlyRootfs": true', '"ReadonlyRootfs": true, "readonlyRootfs": false')
        for what, body in (('a repeated key', repeated), ('a field in another case', folded), ('a host field in another case', folded_host)):
            self.assertIn('REFUSED', str(self.check(policy_with_volume(), 'POST', '/v1.54/containers/create?name=' + BUILD, body)), what)
        for target in ('/v1.54/containers/create?name=evil&name=' + BUILD, '/v1.54/containers/create?name=' + BUILD + '&platform=linux/amd64',
                       '/v1.23/containers/create?name=' + BUILD):
            self.assertIn('REFUSED', str(self.check(policy_with_volume(), 'POST', target, good)), target)
        self.assertIn('REFUSED', str(self.check(policy_with_volume(), 'POST', '/v1.54/containers/create?name=mine', good)))
        self.assertIn('REFUSED', str(self.check(policy_with_volume(), 'POST', '/v1.54/containers/create?name=' + BUILD, json.dumps(cli_body('registry')))))
        self.assertIn('REFUSED', str(self.check(door.Policy(PIN), 'POST', '/v1.54/containers/create?name=' + BUILD, good)), 'before its volume')

    def test_nothing_else_reaches_the_engine(self):
        policy = policy_with_volume()
        policy.containers['c' * 64] = BUILD
        for method, target, body in (('GET', '/v1.54/containers/json', b''), ('POST', f'/v1.54/containers/{BUILD}/exec', b'{}'),
                                     ('POST', '/v1.54/containers/someone-elses/start', b''), ('POST', f'/v1.23/containers/{BUILD}/start', b'{"Binds":["/:/h"]}'),
                                     ('POST', f'/v1.54/containers/{BUILD}/start', b'{"Binds":["/:/h"]}'), ('POST', f'/v1.54/containers/{BUILD}/update', b'{}'),
                                     ('PUT', f'/v1.54/containers/{BUILD}/archive?path=/', b''), ('GET', '/v1.54/images/json', b''),
                                     ('POST', '/v1.54/images/create?fromImage=alpine&tag=latest', b''),
                                     ('POST', '/v1.54/images/create?fromImage=docker.io%2Fevil%2Fx&fromImage=docker.io%2Flibrary%2Fnode&tag=sha256%3A' + 'b' * 64, b''),
                                     ('POST', '/v1.54/volumes/create', json.dumps({'Name': VOLUME.replace('70b8', '80b8'), 'DriverOpts': {'type': 'none', 'o': 'bind', 'device': '/'}})),
                                     ('DELETE', '/v1.54/volumes/someone-elses', b''), ('POST', '/v1.54/networks/create', b'{}'), ('GET', '/v1.54/events', b''),
                                     ('POST', '/v1.54/build', b''), ('GET', '/v1.54/containers/../info', b'')):
            self.assertIn('REFUSED', str(self.check(policy, method, target, body)), (method, target))


class FakeEngine(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    """Reads requests the way Go's net/http does where it matters here: a chunked body wins over a length."""
    daemon_threads = True

    def __init__(self, path):
        self.seen = []
        super().__init__(path, self.Handler)

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            while True:
                line = self.rfile.readline()
                if not line.strip(): return
                method, target, _ = line.decode().split(' ', 2)
                headers = {}
                while True:
                    h = self.rfile.readline()
                    if h in (b'\r\n', b'\n', b''): break
                    k, _, v = h.decode().partition(':'); headers[k.strip().lower()] = v.strip()
                if headers.get('transfer-encoding') == 'chunked':
                    body = b''
                    while (n := int(self.rfile.readline().strip() or b'0', 16)):
                        body += self.rfile.read(n); self.rfile.readline()
                    self.rfile.readline()
                else:
                    body = self.rfile.read(int(headers.get('content-length', 0)))
                path = door.PATH.fullmatch(target.split('?')[0])[2]
                self.server.seen.append((method, path))
                if path.endswith('/attach'):
                    self.wfile.write(b'HTTP/1.1 101 UPGRADED\r\nContent-Type: application/vnd.docker.raw-stream\r\nConnection: Upgrade\r\nUpgrade: tcp\r\n\r\nFIRST:')
                    seen = hashlib.sha256()
                    while (part := self.rfile.read1(65536)): seen.update(part)
                    time.sleep(0.3)   # the engine keeps answering after stdin ended, as a running container does
                    self.wfile.write(b'ENGINE-OUTPUT:' + seen.hexdigest().encode())
                    return
                if path == '/images/create':   # a pull streams its progress as chunks
                    self.wfile.write(b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nTransfer-Encoding: chunked\r\n\r\n'
                                     b'15\r\n{"status":"Pulling"}\n\r\n12\r\n{"status":"Done"}\n\r\n0\r\n\r\n')
                    continue
                code, payload = 200, {}
                if path == '/info': payload = {'SecurityOptions': ['name=seccomp,profile=builtin'], 'Name': 'owners-mac', 'Containers': 41}
                elif path == '/containers/create': code, payload = 201, {'Id': 'a' * 64}
                elif path == '/volumes/create': code, payload = 201, json.loads(body)
                elif method == 'DELETE': code = 204
                out = json.dumps(payload).encode() if code != 204 else b''
                self.wfile.write(f'HTTP/1.1 {code} X\r\nContent-Type: application/json\r\nContent-Length: {len(out)}\r\n\r\n'.encode() + out)


def ask(path, raw):
    s = socket.socket(socket.AF_UNIX); s.settimeout(10); s.connect(path); s.sendall(raw)
    data = b''
    while True:
        head, sep, rest = data.partition(b'\r\n\r\n')
        if sep and b'Content-Length: ' in head and len(rest) >= int(head.split(b'Content-Length: ')[1].split(b'\r\n')[0]): break
        part = s.recv(65536)
        if not part: break
        data += part
    s.close()
    return (int(data.split(b' ', 2)[1]) if data else 0), data.partition(b'\r\n\r\n')[2]


def request(method, target, body=b''):
    return f'{method} {target} HTTP/1.1\r\nHost: x\r\nContent-Length: {len(body)}\r\n\r\n'.encode() + body


class Served(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='edoor', dir='/tmp')
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.engine_path, self.door = f'{self.tmp}/e.sock', f'{self.tmp}/door.sock'
        self.engine = FakeEngine(self.engine_path)
        threading.Thread(target=self.engine.serve_forever, daemon=True).start()
        self.addCleanup(self.engine.server_close)
        self.addCleanup(self.engine.shutdown)
        self.anchor = subprocess.Popen(['sleep', '60'])
        self.addCleanup(self.anchor.wait)
        self.addCleanup(self.anchor.kill)
        # The door's own process, with the test pin in place of rer's.
        runner = (f'import importlib.util, sys; s = importlib.util.spec_from_file_location("d", {str(HERE / "engine-door.py")!r}); d = importlib.util.module_from_spec(s); '
                  f's.loader.exec_module(d); d.PINNED.clear(); d.PINNED.update({PIN!r}); d.Policy.__init__.__defaults__ = (d.PINNED,); '
                  f'sys.argv = ["door", "--listen", {self.door!r}, "--anchor", "{self.anchor.pid}", "--upstream", {self.tmp + "/none.sock"!r}, "--upstream", {self.engine_path!r}]; d.main()')
        self.proc = subprocess.Popen([sys.executable, '-I', '-c', runner], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.proc.stderr.close)
        self.addCleanup(self.proc.wait)
        self.addCleanup(self.proc.kill)
        for _ in range(100):
            if os.path.exists(self.door): break
            time.sleep(0.05)

    def make(self, name, stage):
        self.assertEqual(ask(self.door, request('POST', '/v1.54/volumes/create', json.dumps({'Driver': 'local', 'Name': VOLUME}).encode()))[0], 201)
        code, body = ask(self.door, request('POST', f'/v1.54/containers/create?name={name}', json.dumps(cli_body(stage)).encode()))
        self.assertEqual((code, json.loads(body)['Id']), (201, 'a' * 64))

    def test_the_door_forwards_rers_flow_and_nothing_else_then_cleans_up(self):
        self.make(REGISTRY, 'registry')
        code, body = ask(self.door, request('GET', '/v1.54/info'))
        self.assertEqual((code, sorted(json.loads(body))), (200, ['SecurityOptions']))   # the computer's name and container count do not cross
        code, _ = ask(self.door, request('POST', f'/v1.54/containers/create?name={BUILD}', json.dumps(cli_body('build', host_Binds=['/:/h'])).encode()))
        self.assertEqual(code, 403)
        self.assertEqual(self.engine.seen.count(('POST', '/containers/create')), 1, 'the refused create never reached the engine')
        self.anchor.kill(); self.anchor.wait()
        self.proc.wait(timeout=15)
        self.assertIn(('DELETE', f'/containers/{"a" * 64}'), self.engine.seen)
        self.assertIn(('DELETE', f'/volumes/{VOLUME}'), self.engine.seen)
        self.assertFalse(os.path.exists(self.door))

    def test_a_smuggled_request_never_reaches_the_engine(self):
        smuggled = b'POST /v1.54/containers/create?name=evil HTTP/1.1\r\nHost: x\r\nContent-Length: 2\r\n\r\n{}'
        cl_te = b'GET /v1.54/_ping HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n' % (5 + len(smuggled)) + smuggled
        bare_lf = b'GET /v1.54/_ping HTTP/1.1\nHost: x\nTransfer-Encoding: chunked\n\n0\r\n\r\n' + smuggled
        folded = b'GET /v1.54/_ping HTTP/1.1\r\nHost: x\r\nX: y\r\n Transfer-Encoding: chunked\r\nContent-Length: 0\r\n\r\n' + smuggled
        for what, raw in (('a length and a chunked encoding', cl_te), ('a folded header', folded)):
            self.assertEqual(ask(self.door, raw)[0], 403, what)
        ask(self.door, bare_lf)   # read whole by the door, then the smuggled request is its own, checked and refused
        time.sleep(0.3)
        self.assertNotIn(('POST', '/containers/create'), self.engine.seen)

    def test_an_attached_build_streams_its_input_in_and_its_output_back_after_stdin_ends(self):
        self.make(REGISTRY, 'registry')
        s = socket.socket(socket.AF_UNIX); s.settimeout(20); s.connect(self.door)
        payload = os.urandom(3 * 1024 * 1024)
        s.sendall(f'POST /v1.54/containers/{REGISTRY}/attach?stream=1&stdin=1&stdout=1&stderr=1 HTTP/1.1\r\nHost: x\r\nConnection: Upgrade\r\nUpgrade: tcp\r\n\r\n'.encode())
        head = b''
        while b'\r\n\r\n' not in head: head += s.recv(4096)
        self.assertTrue(head.startswith(b'HTTP/1.1 101'))
        s.sendall(payload); s.shutdown(socket.SHUT_WR)          # what the docker client does when stdin ends
        out = head.split(b'\r\n\r\n', 1)[1]
        while (part := s.recv(65536)): out += part
        s.close()
        self.assertEqual(out, b'FIRST:ENGINE-OUTPUT:' + hashlib.sha256(payload).hexdigest().encode())

    def test_the_pinned_image_pull_streams_through(self):
        s = socket.socket(socket.AF_UNIX); s.settimeout(10); s.connect(self.door)
        s.sendall(request('POST', '/v1.54/images/create?fromImage=docker.io%2Flibrary%2Fnode&tag=sha256%3A' + 'b' * 64))
        data = b''
        while not data.endswith(b'0\r\n\r\n'): data += s.recv(4096)
        s.close()
        self.assertIn(b'{"status":"Pulling"}', data)
        self.assertIn(b'{"status":"Done"}', data)

    def test_a_stopped_engine_reads_as_one(self):
        self.engine.shutdown(); self.engine.server_close(); os.unlink(self.engine_path)
        s = socket.socket(socket.AF_UNIX); s.settimeout(10); s.connect(self.door)
        s.sendall(b'GET /v1.54/info HTTP/1.1\r\nHost: x\r\n\r\n')
        self.assertEqual(s.recv(4096), b'', 'the door closes, as a dead socket does, so the docker client reports a stopped engine')
        s.close()


@unittest.skipUnless(sys.platform == 'darwin', 'the seal is macOS sandbox-exec')
class SealRefusesEngines(unittest.TestCase):
    def test_a_sealed_process_reaches_the_door_and_no_engine(self):
        text = (HERE / 'seal.sb').read_text()
        rule = text[text.rindex('(deny network-outbound\n  (remote unix-socket (path-regex #"/docker'):]
        with tempfile.TemporaryDirectory(prefix='eseal', dir='/tmp') as tmp:
            profile = Path(tmp, 't.sb'); profile.write_text('(version 1)\n(allow default)\n' + rule)
            paths = {'docker desktop': 'u/.docker/run/docker.sock', 'its app': 'u/Library/Containers/com.docker.docker/Data/docker.raw.sock',
                     'its network helper': 'r/com.docker.vmnetd.sock', 'colima': 'u/.colima/default/docker.sock', 'any docker.sock': 'x/docker.sock',
                     'the door': 'co/engine-door.sock'}
            servers = []
            for rel in paths.values():
                p = Path(tmp, rel); p.parent.mkdir(parents=True, exist_ok=True)
                s = socket.socket(socket.AF_UNIX); s.bind(str(p)); s.listen(1); servers.append(s)
            probe = 'import socket,sys\ns=socket.socket(socket.AF_UNIX)\ntry: s.connect(sys.argv[1]); print("ok")\nexcept OSError as e: print(e.strerror)'
            for name, rel in paths.items():
                got = subprocess.run(['/usr/bin/sandbox-exec', '-f', str(profile), '/usr/bin/python3', '-I', '-c', probe, str(Path(tmp, rel))],
                                     capture_output=True, text=True).stdout.strip()
                self.assertEqual(got, 'ok' if name == 'the door' else 'Operation not permitted', name)
            for s in servers: s.close()


if __name__ == '__main__':
    unittest.main()
