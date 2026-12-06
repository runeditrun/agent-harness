"""A manager pass keeps the publisher-packet registry on the release that serves.

Driven through the manager's take command and the runner's pass-end step, with the
publisher's tags, the Worker's health and the paired rer faked at the edge.
"""

import base64
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest


WATCH = Path(__file__).resolve().parents[1] / "release-watch.py"
REGISTER = Path(__file__).resolve().parents[1] / "publisher_register.py"
C58, C59, C60, C61 = "5" * 40, "9" * 40, "6" * 40, "1" * 40
# The company's store reader and verifier, in the layout a company keeps under its protected paths.
STORE = """import hashlib, tarfile
from pathlib import Path
STORE = Path(__file__).resolve().parents[1] / 'work/put-back'
def unpack(archive, checksum, dest):
    if checksum.read_text() != hashlib.sha256(archive.read_bytes()).hexdigest() + '  ' + archive.name + '\\n':
        raise ValueError('SHA-256 mismatch')
    with tarfile.open(archive) as tar:
        tar.extractall(dest, filter='data')
"""
VERIFIER = """import hashlib, json, runpy, sys
from pathlib import Path
root = Path(__file__).resolve().parent
tool, version, commit = sys.argv[1:4]
release = json.loads((root / 'publisher-packets.json').read_text())[tool]
packet = release['packets'][version]
store = runpy.run_path(str(root / '.tools/putback.py'))['STORE'] / tool / (version + '.tar.gz')
expected = packet['sha256'] + '  ' + store.name + '\\n'
sys.exit((root / 'refuse').exists() or release['serving'] != {'version': version, 'commit': commit} or packet['commit'] != commit
         or store.with_suffix('.gz.sha256').read_text() != expected
         or hashlib.sha256(store.read_bytes()).hexdigest() != packet['sha256'])
"""
# One stand-in for node: the Worker's serving readback against the named deploy record, and the
# paired rer's receipt, VERIFIED unless the envelope's signature was altered.
NODE = """#!{python}
import json, sys
from pathlib import Path
company = Path({company!r})
if sys.argv[1].endswith('serving-deployment.mjs'):
    assert sys.argv[2] == str(company / 'deploy/.rer/deploy/production.json')
    worker = company / 'worker.json'
    print(worker.read_text() if worker.exists() else json.dumps({{'held': 'health'}}))
    sys.exit(0 if worker.exists() else 1)
assert sys.argv[2:4] == ['release', 'receipt']
envelope = json.loads((Path(sys.argv[5]) / 'rer-release.dsse.json').read_text())
signed = envelope['signatures'] == [{{'sig': 'publisher'}}] and Path(sys.argv[7]).is_file()
print(json.dumps({{'verdict': 'VERIFIED'}} if signed else {{'verdict': 'REFUSED'}}, separators=(',', ':')))
sys.exit(0 if signed else 1)
"""
GIT = """#!/bin/sh
cat "{company}/tags"
"""


def packet(version, commit, signature="publisher", project="just-every/uptime-monitor"):
    """A publisher handoff archive: the signed bundle, and a delivery the publisher did not sign."""
    statement = json.dumps({"project": project, "repository": "https://github.com/just-every/run-uptime",
                            "version": version, "tag": "v" + version, "publicCommit": commit, "keyId": "key",
                            "publicTree": "7" * 40, "files": [{"path": "release-receipt.json"}]}).encode()
    envelope = json.dumps({"payload": base64.b64encode(statement).decode(), "signatures": [{"sig": signature}]}).encode()
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as tar:
        for name, body in (("bundle/rer-release.dsse.json", envelope), ("bundle/release-receipt.json", b"{}"),
                           ("emitted-delivery.tgz", version.encode())):
            info = tarfile.TarInfo(name)
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
    return output.getvalue()


class PublisherRegisterTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.company = company = Path(scratch.name).resolve()
        # This test is the runner: it holds the pass lock as the manager seat.
        (company / "passes/.lock").mkdir(parents=True)
        (company / "passes/.lock/runner").write_text(f"manager {os.getpid()}")
        (company / "bin").mkdir()
        for name, text in (("bin/node", NODE.format(python=sys.executable, company=str(company))),
                           ("bin/git", GIT.format(company=company))):
            (company / name).write_text(text)
            (company / name).chmod(0o700)
        keep = self.keep = company / "keep"
        (keep / ".tools").mkdir(parents=True)
        (keep / ".tools/putback.py").write_text(STORE)
        (keep / "verify.py").write_text(VERIFIER)
        (keep / "anchors.json").write_text("{}")
        (company / "deploy/.rer/deploy").mkdir(parents=True)
        (company / "deploy/.rer/deploy/production.json").write_text("{}")
        self.policy = {"publisher_anchors": "keep/anchors.json", "publisher_handoffs": "handoffs",
                       "tools": {"uptime": {"publisher_putback": "keep/verify.py", "publisher_project": "just-every/uptime-monitor",
                                            "deploy_state": "deploy/.rer/deploy/production.json"}}}
        self.write_policy()
        (company / "release-watch.json").write_text(json.dumps(
            [{"tool": "uptime", "repository": "just-every/run-uptime", "after": "v0.5.50"}]))
        (company / "starter.json").write_text(json.dumps({"rer": str(company / "rer.mjs")}))
        # 0.5.58 serves: the manager took it earlier and its packet is retained and pinned.
        retained = packet("0.5.58", C58)
        self.store = keep / "work/put-back/uptime"
        self.store.mkdir(parents=True)
        (self.store / "0.5.58.tar.gz").write_bytes(retained)
        digest = hashlib.sha256(retained).hexdigest()
        (self.store / "0.5.58.tar.gz.sha256").write_text(f"{digest}  0.5.58.tar.gz\n")
        self.registry = keep / "publisher-packets.json"
        self.registry.write_text(json.dumps({"uptime": {"serving": {"version": "0.5.58", "commit": C58},
                                                        "packets": {"0.5.58": {"commit": C58, "sha256": digest}}}}, indent=2))
        (company / "passes/release-dispositions.json").write_text(json.dumps(
            {"uptime:just-every/run-uptime:v0.5.58": {"commit": C58, "retry_at": None, "taken": True}}))
        self.deploy("0.5.58", C58, "first")
        self.environment = {"PATH": f"{company / 'bin'}:{os.environ['PATH']}", "MANAGER_RUNNER_PID": str(os.getpid()),
                            "RER_STARTER_NODE": str(company / "bin/node")}

    def write_policy(self):
        (self.company / "pass-policy.json").write_text(json.dumps(self.policy))

    def deploy(self, version, commit, deployment):
        """What the company's Worker serves now, as its deploy record and health agree."""
        (self.company / "worker.json").write_text(json.dumps({
            "version": version, "sourceCommit": commit, "declared": False, "sourceTree": None,
            "origin": "https://uptime.example", "sourceSha": commit, "versionId": deployment, "fingerprint": "f" * 64}))

    def hand_off(self, version, archive):
        (self.company / "handoffs/uptime").mkdir(parents=True, exist_ok=True)
        (self.company / f"handoffs/uptime/{version}.tar.gz").write_bytes(archive)

    def take(self, tag, commit):
        """The manager's take command, inside its pass. The agent never sees the starter settings."""
        (self.company / "tags").write_text(f"{'b' * 40}\trefs/tags/{tag}\n{commit}\trefs/tags/{tag}^{{}}\n")
        return subprocess.run([sys.executable, "-I", str(WATCH), str(self.company), "--finish-release", "uptime", tag, commit, "--taken"],
                              env=self.environment, capture_output=True, text=True)

    def end_pass(self):
        """The runner's pass-end step."""
        return subprocess.run([sys.executable, "-IB", str(REGISTER), str(self.company / "starter.json"), str(self.company / "bin/node")],
                              cwd=self.company, env=self.environment, capture_output=True, text=True)

    def roll(self, version, commit, deployment, handoff=True):
        self.deploy(version, commit, deployment)
        if handoff:
            self.hand_off(version, packet(version, commit))
        self.assertEqual(self.take("v" + version, commit).returncode, 0)
        return self.end_pass()

    def serving(self):
        return json.loads(self.registry.read_text())["uptime"]["serving"]

    def verify(self, version, commit):
        return subprocess.run([sys.executable, "-IB", str(self.keep / "verify.py"), "uptime", version, commit]).returncode

    def state(self):
        return self.registry.read_bytes(), sorted(str(p.relative_to(self.keep)) for p in self.keep.rglob("*") if p.is_file())

    def test_the_next_take_registers_once_and_its_put_back_restores_the_registry(self):
        before = self.registry.read_bytes()
        done = self.roll("0.5.59", C59, "second")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("publisher packet registered as serving", done.stdout)
        self.assertIn("signed 1 files, 1 other members are pinned by digest only", done.stdout)
        self.assertEqual(self.serving(), {"version": "0.5.59", "commit": C59})
        self.assertEqual(self.verify("0.5.59", C59), 0)
        registered = self.state()
        # Later passes find it registered and change nothing.
        again = self.end_pass()
        self.assertEqual((again.returncode, again.stdout), (0, ""))
        self.assertEqual(self.state(), registered)
        # The replaced registry is kept byte for byte beside what the publisher signed in the archive.
        kept, = (self.keep / "history").glob("*-uptime-v0.5.59.json")
        self.assertEqual(kept.read_bytes(), before)
        cover = json.loads(kept.with_suffix(".coverage.json").read_text())
        self.assertEqual(cover["publisher_signed"], ["bundle/release-receipt.json"])
        self.assertEqual([member["path"] for member in cover["outside_signature"]], ["emitted-delivery.tgz"])
        self.registry.write_bytes(kept.read_bytes())
        self.assertEqual(self.verify("0.5.58", C58), 0)

    def test_only_the_release_the_deployment_serves_is_taken_or_registered(self):
        before = self.state()
        # The publisher names 0.5.59 and its signed handoff is here, but the Worker still serves 0.5.58.
        self.hand_off("0.5.59", packet("0.5.59", C59))
        refused = self.take("v0.5.59", C59)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("take held: the Worker serves v0.5.58", refused.stdout)
        self.assertEqual(self.end_pass().returncode, 0)
        self.assertEqual(self.state(), before)
        # 0.5.60 is taken before its handoff exists: the take stands and the registration is held.
        late = self.roll("0.5.60", C60, "third", handoff=False)
        self.assertEqual(late.returncode, 79)
        self.assertIn("uptime publisher packet held: no publisher handoff for v0.5.60", late.stdout)
        self.assertEqual(self.state(), before)
        # Its handoff arrives and the next pass registers it with no further step.
        self.hand_off("0.5.60", packet("0.5.60", C60))
        self.assertEqual(self.end_pass().returncode, 0)
        self.assertEqual(self.serving(), {"version": "0.5.60", "commit": C60})
        # 0.5.61 now serves. The genuine packets and takes of superseded releases change nothing.
        self.assertEqual(self.roll("0.5.61", C61, "fourth").returncode, 0)
        current = self.state()
        self.hand_off("0.5.59", packet("0.5.59", C59))
        self.assertEqual(self.end_pass().returncode, 0)
        self.assertEqual(self.state(), current)
        self.assertEqual(self.serving(), {"version": "0.5.61", "commit": C61})

    def test_a_return_to_a_taken_release_registers_its_retained_packet_again(self):
        self.assertEqual(self.roll("0.5.59", C59, "second").returncode, 0)
        # The manager puts 0.5.58 back: a new deployment of a release it took, whose packet is retained.
        self.deploy("0.5.58", C58, "third")
        done = self.end_pass()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.serving(), {"version": "0.5.58", "commit": C58})
        self.assertEqual(self.verify("0.5.58", C58), 0)
        row = json.loads((self.company / "passes/release-dispositions.json").read_text())["uptime:just-every/run-uptime:v0.5.58"]
        self.assertEqual(row["serving"]["versionId"], "third")

    def test_a_held_registration_changes_nothing_and_a_retry_registers(self):
        self.deploy("0.5.59", C59, "second")
        self.assertEqual(self.take("v0.5.59", C59).returncode, 0)
        before = self.state()
        holds = {
            "an altered signature": (lambda: self.hand_off("0.5.59", packet("0.5.59", C59, signature="altered")),
                                     "signature does not verify"),
            "another project's signed packet": (lambda: self.hand_off("0.5.59", packet("0.5.59", C59, project="just-every/lamp")),
                                                "names a different release"),
            "another release's signed packet": (lambda: self.hand_off("0.5.59", packet("0.5.58", C58)),
                                                "names a different release"),
            "no anchors": (lambda: (self.hand_off("0.5.59", packet("0.5.59", C59)), self.policy.pop("publisher_anchors"), self.write_policy()),
                           "holds no publisher anchors"),
            "no deploy record named": (lambda: (self.policy.update(publisher_anchors="keep/anchors.json"),
                                                self.policy["tools"]["uptime"].pop("deploy_state"), self.write_policy()),
                                       "names no deploy_state"),
            "an unreadable Worker": (lambda: (self.policy["tools"]["uptime"].update(deploy_state="deploy/.rer/deploy/production.json"),
                                              self.write_policy(), (self.company / "worker.json").rename(self.company / "worker.down")),
                                     "health could not be read"),
            "a pass another runner holds": (lambda: ((self.company / "worker.down").rename(self.company / "worker.json"),
                                                     (self.company / "passes/.lock/runner").write_text("manager 1")),
                                            "only inside the company's own manager pass"),
            "the company's verifier refusing": (lambda: ((self.company / "passes/.lock/runner").write_text(f"manager {os.getpid()}"),
                                                         (self.keep / "refuse").write_text("")),
                                                "verifier refused the registered packet"),
        }
        for name, (arrange, reason) in holds.items():
            with self.subTest(name):
                arrange()
                done = self.end_pass()
                self.assertEqual(done.returncode, 79, done.stdout + done.stderr)
                self.assertIn("uptime publisher packet held", done.stdout)
                self.assertIn(reason, done.stdout)
                (self.keep / "refuse").unlink(missing_ok=True)
                self.assertEqual(self.state(), before)
        retry = self.end_pass()
        self.assertEqual(retry.returncode, 0, retry.stdout + retry.stderr)
        self.assertEqual(self.serving(), {"version": "0.5.59", "commit": C59})
        self.assertEqual(len(list((self.keep / "history").glob("*.json"))), 2)


if __name__ == "__main__":
    unittest.main()
