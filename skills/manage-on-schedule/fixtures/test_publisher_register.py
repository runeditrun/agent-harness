"""The manager's take registers the publisher packet itself, through the take command, with git and rer faked."""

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
SERVING, NEXT, OTHER = "5" * 40, "9" * 40, "7" * 40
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
sys.exit(release['serving'] != {'version': version, 'commit': commit} or packet['commit'] != commit
         or store.with_suffix('.gz.sha256').read_text() != expected
         or hashlib.sha256(store.read_bytes()).hexdigest() != packet['sha256'])
"""
# The paired rer's receipt: VERIFIED unless the envelope's signature was altered.
NODE = """#!{python}
import json, sys
from pathlib import Path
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
    """A publisher handoff archive: the signed bundle and its statement."""
    statement = json.dumps({"project": project, "repository": "https://github.com/just-every/run-uptime",
                            "version": version, "tag": "v" + version, "publicCommit": commit, "keyId": "key"}).encode()
    envelope = json.dumps({"payload": base64.b64encode(statement).decode(), "signatures": [{"sig": signature}]}).encode()
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w:gz") as tar:
        info = tarfile.TarInfo("bundle/rer-release.dsse.json")
        info.size = len(envelope)
        tar.addfile(info, io.BytesIO(envelope))
    return output.getvalue()


class PublisherRegisterTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.company = company = Path(scratch.name).resolve()
        (company / "passes/.lock").mkdir(parents=True)
        (company / "bin").mkdir()
        for name, text in (("bin/node", NODE.format(python=sys.executable)), ("bin/git", GIT.format(company=company))):
            (company / name).write_text(text)
            (company / name).chmod(0o700)
        keep = company / "keep"
        (keep / ".tools").mkdir(parents=True)
        (keep / ".tools/putback.py").write_text(STORE)
        (keep / "verify.py").write_text(VERIFIER)
        (keep / "anchors.json").write_text("{}")
        self.policy = {"publisher_anchors": "keep/anchors.json", "publisher_handoffs": "handoffs",
                       "tools": {"uptime": {"publisher_putback": "keep/verify.py", "publisher_project": "just-every/uptime-monitor"}}}
        (company / "pass-policy.json").write_text(json.dumps(self.policy))
        (company / "release-watch.json").write_text(json.dumps(
            [{"tool": "uptime", "repository": "just-every/run-uptime", "after": "v0.5.50"}]))
        (company / "starter.json").write_text(json.dumps({"rer": str(company / "rer.mjs")}))
        retained = packet("0.5.58", SERVING)
        self.store = keep / "work/put-back/uptime"
        self.store.mkdir(parents=True)
        (self.store / "0.5.58.tar.gz").write_bytes(retained)
        digest = hashlib.sha256(retained).hexdigest()
        (self.store / "0.5.58.tar.gz.sha256").write_text(f"{digest}  0.5.58.tar.gz\n")
        self.registry = keep / "publisher-packets.json"
        self.registry.write_text(json.dumps({"uptime": {"serving": {"version": "0.5.58", "commit": SERVING},
                                                        "packets": {"0.5.58": {"commit": SERVING, "sha256": digest}}}}, indent=2))
        self.environment = {"PATH": f"{company / 'bin'}:{os.environ['PATH']}", "MANAGER_RUNNER_PID": "runner",
                            "RER_STARTER_NODE": str(company / "bin/node"), "RER_STARTER_SETTINGS": str(company / "starter.json")}

    def hand_off(self, version, archive):
        (self.company / "handoffs/uptime").mkdir(parents=True, exist_ok=True)
        (self.company / f"handoffs/uptime/{version}.tar.gz").write_bytes(archive)

    def take(self, tag, commit):
        """The manager's take command after its serving readback, in its pass."""
        (self.company / "tags").write_text(f"{'b' * 40}\trefs/tags/{tag}\n{commit}\trefs/tags/{tag}^{{}}\n")
        return subprocess.run([sys.executable, "-I", str(WATCH), str(self.company), "--finish-release", "uptime", tag, commit, "--taken"],
                              env=self.environment, capture_output=True, text=True)

    def verify(self, version, commit):
        return subprocess.run([sys.executable, "-IB", str(self.registry.with_name("verify.py")), "uptime", version, commit]).returncode

    def state(self):
        return self.registry.read_bytes(), sorted(p.name for p in self.store.iterdir())

    def test_a_take_registers_the_signed_handoff_and_its_put_back_restores_the_registry(self):
        before = self.registry.read_bytes()
        archive = packet("0.5.59", NEXT)
        self.hand_off("0.5.59", archive)
        done = self.take("v0.5.59", NEXT)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("publisher packet registered as serving", done.stdout)
        release = json.loads(self.registry.read_text())["uptime"]
        self.assertEqual(release["serving"], {"version": "0.5.59", "commit": NEXT})
        self.assertEqual(release["packets"]["0.5.59"], {"commit": NEXT, "sha256": hashlib.sha256(archive).hexdigest()})
        self.assertEqual((self.store / "0.5.59.tar.gz").read_bytes(), archive)
        self.assertEqual(self.verify("0.5.59", NEXT), 0)
        self.assertNotEqual(self.verify("0.5.58", SERVING), 0)
        # Registering again changes nothing.
        again = subprocess.run([sys.executable, "-IB", str(REGISTER), str(self.company), "uptime", "v0.5.59", NEXT],
                               env=self.environment, capture_output=True, text=True)
        self.assertIn("already serving", again.stdout)
        # The replaced registry is kept byte for byte, and restoring it puts the predecessor back.
        kept, = (self.registry.parent / "history").iterdir()
        self.assertEqual(kept.read_bytes(), before)
        self.registry.write_bytes(kept.read_bytes())
        self.assertEqual(self.verify("0.5.58", SERVING), 0)

    def test_unverified_handoffs_change_nothing_and_hold_with_their_reason(self):
        cases = {
            "an altered signature": (lambda: self.hand_off("0.5.59", packet("0.5.59", NEXT, signature="altered")),
                                     "v0.5.59", NEXT, "signature does not verify"),
            "another version's valid packet": (lambda: self.hand_off("0.5.59", packet("0.5.57", NEXT)),
                                               "v0.5.59", NEXT, "names a different release"),
            "another project's valid packet": (lambda: self.hand_off("0.5.59", packet("0.5.59", NEXT, project="just-every/lamp")),
                                               "v0.5.59", NEXT, "names a different release"),
            "a commit the take did not read back": (lambda: self.hand_off("0.5.60", packet("0.5.60", OTHER)),
                                                    "v0.5.60", NEXT, "names a different release"),
            "no anchors": (lambda: (self.hand_off("0.5.59", packet("0.5.59", NEXT)), self.policy.pop("publisher_anchors"),
                                    (self.company / "pass-policy.json").write_text(json.dumps(self.policy))),
                           "v0.5.59", NEXT, "holds no publisher anchors"),
        }
        before = self.state()
        for name, (arrange, tag, commit, reason) in cases.items():
            with self.subTest(name):
                arrange()
                done = self.take(tag, commit)
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertIn("publisher packet held", done.stdout)
                self.assertIn(reason, done.stdout)
                self.assertEqual(self.state(), before)
                self.assertFalse((self.registry.parent / "history").exists())
        # Without a take, a valid packet for a release that does not serve is refused too.
        self.policy["publisher_anchors"] = "keep/anchors.json"
        (self.company / "pass-policy.json").write_text(json.dumps(self.policy))
        self.hand_off("0.5.61", packet("0.5.61", OTHER))
        direct = subprocess.run([sys.executable, "-IB", str(REGISTER), str(self.company), "uptime", "v0.5.61", OTHER],
                                env=self.environment, capture_output=True, text=True)
        self.assertNotEqual(direct.returncode, 0)
        self.assertIn("no serving take", direct.stderr)
        self.assertEqual(self.state(), before)


if __name__ == "__main__":
    unittest.main()
