"""Exercise the HappyToHelp take door with the publisher, Worker, Business and rer edges faked."""

import base64
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import unittest


FIXTURES = Path(__file__).resolve().parent
TAKE = FIXTURES.parent / "happytohelp_take.py"
KEY = "happytohelp:just-every/run-happytohelp:"
SIGNED_67 = "60805580328ab155dcee61891bfe6ceb3000df36"
SUCCESSOR, EARLIER = "8" * 40, "6" * 40
CONTRACT = {"id": "happytohelp.installer-drafts", "revision": 1, "installerJob": "support-drafts",
            "scope": "happytohelp.drafts.prepare", "resource": "happytohelp://draft-jobs/next"}
# The company's verifier passes, and opens a packet, only when it retains that release.
VERIFIER = """import shutil, sys
from pathlib import Path
tool, version, commit, *unpack = sys.argv[1:]
packet = Path(__file__).parent / 'packets' / version
if tool != 'happytohelp' or unpack[:1] not in ([], ['--unpack']) or (packet / 'commit').read_text() != commit: sys.exit(1)
if unpack: shutil.copytree(packet, unpack[1])
"""
# One stand-in for node: the serving readback, and the paired rer's signature receipt.
NODE = """#!{python}
import json, sys
from pathlib import Path
if sys.argv[1].endswith('happytohelp-serving.mjs'):
    serving = json.loads((Path.cwd() / 'serving.json').read_text())
    if serving.pop('release') != sys.argv[3:5]: sys.exit(1)
    print(json.dumps(serving))
elif sys.argv[1].endswith('serving-deployment.mjs'):
    # The registration's own readback of the deploy record the starter selects.
    assert sys.argv[2] == str(Path.cwd() / 'production.json')
    serving = json.loads((Path.cwd() / 'serving.json').read_text())
    version, commit = serving.pop('release')
    print(json.dumps({{**serving, 'version': version, 'sourceCommit': commit, 'declared': True, 'sourceTree': None}}))
else:
    company = Path(sys.argv[1]).parent
    assert sys.argv[2:4] == ['release', 'receipt'] and sys.argv[7] == str(company / 'anchors.json')
    signed = not (company / 'forged').exists() and (Path(sys.argv[5]) / 'rer-release.dsse.json').is_file()
    print(json.dumps({{'verdict': 'VERIFIED'}} if signed else {{'verdict': 'REFUSED', 'code': 'SIGNATURE_INVALID'}}, separators=(',', ':')))
    sys.exit(0 if signed else 1)
"""
GIT = """#!/bin/sh
cat "{company}/tags"
"""


def statement(version, commit):
    payload = json.dumps({"project": "just-every/happytohelp", "repository": "https://github.com/just-every/run-happytohelp",
                          "version": version, "tag": "v" + version, "publicCommit": commit, "keyId": "key", "files": []}).encode()
    return json.dumps({"payload": base64.b64encode(payload).decode()}).encode()


class HappyToHelpTakeTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir=FIXTURES)
        self.addCleanup(scratch.cleanup)
        self.company = Path(scratch.name).resolve()
        # This test is the runner: it holds the pass lock as the manager seat and starts the pass-end step.
        (self.company / "passes/.lock").mkdir(parents=True)
        (self.company / "passes/.lock/manager").write_text(str(os.getpid()))
        (self.company / "passes/.lock/runner").write_text(f"manager {os.getpid()}")
        (self.company / "bin").mkdir()
        for name, text in (("bin/node", NODE.format(python=sys.executable)), ("bin/git", GIT.format(company=self.company))):
            (self.company / name).write_text(text)
            (self.company / name).chmod(0o700)
        (self.company / "verify.py").write_text(VERIFIER)
        (self.company / "anchors.json").write_text("{}")
        (self.company / "pass-policy.json").write_text(json.dumps(
            {"publisher_anchors": "anchors.json", "tools": {"happytohelp": {"publisher_putback": "verify.py"}}}))
        self.settings = self.company / "starter.json"
        self.state = self.company / "production.json"

    def private(self, path, value):
        path.write_text(json.dumps(value))
        path.chmod(0o600)

    def seat(self, version, commit):
        release = {"version": version, "sourceCommit": commit}
        self.private(self.settings, {
            "rer": str(self.company / "rer.mjs"), "happyToHelpRelease": {"stateFile": str(self.state)},
            "nativeDraftSetup": {**release, "installer": {"job": "support-drafts"}},
            "specialists": {"happytohelp": {**release, "draftWork": {"sourceCommit": commit}}}})

    def serve(self, version, commit, deployment="first"):
        self.private(self.state, {"receipt": {"source": {"version": version}}})
        serving = {"origin": "https://support.example", "installationId": "installation", "sourceSha": "d" * 40,
                   "versionId": deployment, "fingerprint": "f" * 64}
        (self.company / "serving.json").write_text(json.dumps({**serving, "release": [version, commit]}))
        (self.company / "tags").write_text(f"{'b' * 40}\trefs/tags/v{version}\n{commit}\trefs/tags/v{version}^{{}}\n")
        return serving

    def retain(self, version, commit, envelope, source=None):
        bundle = self.company / "packets" / version / "bundle"
        bundle.mkdir(parents=True, exist_ok=True)
        (bundle.parent / "commit").write_text(commit)
        # The company's registry names this packet as the serving release.
        (self.company / "publisher-packets.json").write_text(json.dumps(
            {"happytohelp": {"serving": {"version": version, "commit": commit}, "packets": {version: {"commit": commit}}}}))
        (bundle / "rer-release.dsse.json").write_bytes(envelope)
        with tarfile.open(bundle / "public-source.tar", "w") as archive:
            for name, value in (source or {}).items():
                info, body = tarfile.TarInfo("./" + name), json.dumps(value).encode()
                info.size = len(body)
                archive.addfile(info, io.BytesIO(body))

    def request(self, version, commit):
        prior = self.rows().get(KEY + "v" + version)
        (self.company / "passes/.lock/happytohelp-take.json").write_text(
            json.dumps({"tag": "v" + version, "commit": commit, "prior": prior, "reconcile": False}))

    def end_pass(self):
        environment = {"PATH": f"{self.company / 'bin'}:{os.environ['PATH']}", "MANAGER_RUNNER_PID": str(os.getpid())}
        done = subprocess.run([sys.executable, "-IB", str(TAKE), str(self.settings), str(self.company / "bin/node")],
                              cwd=self.company, env=environment, capture_output=True, text=True)
        (self.company / "passes/.lock/happytohelp-take.json").unlink(missing_ok=True)
        return done

    def rows(self):
        path = self.company / "passes/release-dispositions.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def seated(self):
        seat = json.loads(self.settings.read_text())["specialists"]["happytohelp"]
        return seat["version"], seat["sourceCommit"], seat["draftWork"]["sourceCommit"]

    def test_the_proved_signed_release_admits_draft_work_and_moves_the_adopted_seat(self):
        self.seat("0.4.66", EARLIER)
        serving = self.serve("0.4.67", SIGNED_67)
        self.retain("0.4.67", SIGNED_67, (FIXTURES / "happytohelp-0.4.67.dsse.json").read_bytes())
        self.request("0.4.67", SIGNED_67)
        self.assertEqual(self.end_pass().returncode, 0)
        row = self.rows()[KEY + "v0.4.67"]
        self.assertEqual((row["taken"], row["serving"], row["draft"]["contract"], row["draft"]["basis"]),
                         (True, serving, "happytohelp.installer-drafts/1", "qualified statement"))
        self.assertEqual(self.seated(), ("0.4.67", SIGNED_67, SIGNED_67))

    def test_a_take_without_matching_publisher_evidence_is_kept_and_holds_draft_work(self):
        declared = {"agent-contracts.json": {"schema": "rer-agent-contracts/1", "seed": "happytohelp", "contracts": [CONTRACT]},
                    "deploy.json": {"installerJob": "support-drafts"}}
        policy = self.company / "pass-policy.json"
        with_anchors = policy.read_text()
        cases = {
            "no packet": lambda: None,
            "another commit's packet": lambda: self.retain("0.4.68", EARLIER, statement("0.4.68", EARLIER), declared),
            "a statement for another release": lambda: self.retain("0.4.68", SUCCESSOR, statement("0.4.67", SIGNED_67), declared),
            "a refused signature": lambda: (self.retain("0.4.68", SUCCESSOR, statement("0.4.68", SUCCESSOR), declared),
                                            (self.company / "forged").write_text("")),
            "no anchors": lambda: (self.retain("0.4.68", SUCCESSOR, statement("0.4.68", SUCCESSOR), declared),
                                   (self.company / "forged").unlink(), policy.write_text(json.dumps(
                                       {"tools": {"happytohelp": {"publisher_putback": "verify.py"}}}))),
            "no signed contract": lambda: (policy.write_text(with_anchors),
                                           self.retain("0.4.68", SUCCESSOR, statement("0.4.68", SUCCESSOR))),
            "a different signed contract": lambda: self.retain("0.4.68", SUCCESSOR, statement("0.4.68", SUCCESSOR), {
                **declared, "agent-contracts.json": {**declared["agent-contracts.json"], "contracts": [{**CONTRACT, "revision": 2}]}}),
            "no installer job": lambda: self.retain("0.4.68", SUCCESSOR, statement("0.4.68", SUCCESSOR),
                                                    {**declared, "deploy.json": {}}),
        }
        self.seat("0.4.67", SIGNED_67)
        serving = self.serve("0.4.68", SUCCESSOR)
        self.request("0.4.68", SUCCESSOR)
        for name, arrange in cases.items():
            with self.subTest(name):
                arrange()
                done = self.end_pass()
                self.assertEqual(done.returncode, 0)
                self.assertIn("draft work held", done.stdout)
                self.assertEqual(self.rows()[KEY + "v0.4.68"], {"commit": SUCCESSOR, "retry_at": None, "taken": True, "serving": serving})
                self.assertEqual(self.seated(), ("0.4.67", SIGNED_67, SIGNED_67))

    def test_evidence_after_the_take_admits_on_a_later_pass_and_an_interrupted_seat_move_completes(self):
        self.seat("0.4.67", SIGNED_67)
        self.serve("0.4.68", SUCCESSOR)
        self.request("0.4.68", SUCCESSOR)
        self.assertIn("draft work held", self.end_pass().stdout)
        self.retain("0.4.68", SUCCESSOR, statement("0.4.68", SUCCESSOR), {
            "agent-contracts.json": {"schema": "rer-agent-contracts/1", "seed": "happytohelp", "contracts": [CONTRACT]},
            "deploy.json": {"installerJob": "support-drafts"}})
        self.assertEqual(self.end_pass().returncode, 0)
        self.assertEqual(self.rows()[KEY + "v0.4.68"]["draft"]["basis"], "signed declaration")
        self.assertEqual(self.seated(), ("0.4.68", SUCCESSOR, SUCCESSOR))
        # The row was saved and the settings write was lost.
        self.seat("0.4.67", SIGNED_67)
        self.assertEqual(self.end_pass().returncode, 0)
        self.assertEqual(self.seated(), ("0.4.68", SUCCESSOR, SUCCESSOR))

    def test_a_redeployed_release_is_admitted_afresh_only_by_an_explicit_take(self):
        self.seat("0.4.67", SIGNED_67)
        self.serve("0.4.67", SIGNED_67)
        self.retain("0.4.67", SIGNED_67, (FIXTURES / "happytohelp-0.4.67.dsse.json").read_bytes())
        self.request("0.4.67", SIGNED_67)
        self.end_pass()
        first = self.rows()[KEY + "v0.4.67"]
        redeployed = self.serve("0.4.67", SIGNED_67, deployment="second")
        self.end_pass()
        self.assertEqual(self.rows()[KEY + "v0.4.67"], first)
        self.request("0.4.67", SIGNED_67)
        (self.company / "tags").write_text("")
        self.assertNotEqual(self.end_pass().returncode, 0)
        self.assertEqual(self.rows()[KEY + "v0.4.67"], first)
        self.serve("0.4.67", SIGNED_67, deployment="second")
        self.request("0.4.67", SIGNED_67)
        self.assertEqual(self.end_pass().returncode, 0)
        self.assertEqual(self.rows()[KEY + "v0.4.67"], {**first, "serving": redeployed})


if __name__ == "__main__":
    unittest.main()
