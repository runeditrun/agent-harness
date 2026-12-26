"""Exercise release-watch with signed notices and fixture GitHub and manager edges."""

import contextlib
from datetime import datetime
from email.message import Message
import io
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import OpenerDirector


FIXTURES = Path(__file__).resolve().parent
WATCH = FIXTURES.parent / "release-watch.py"
RER = FIXTURES.parents[2] / "starter/fixtures/node_modules/.bin/rer"
REPOSITORY = "publisher/tool"
TAG = "v1.2.0"
NEWER_TAG = "v1.3.0"
OLDER_TAG = "v1.1.0"
COMMIT = "a" * 40
TAG_OBJECT = "b" * 40
OTHER_COMMIT = "c" * 40
OTHER_TAG_OBJECT = "d" * 40
TREE = "e" * 40
VERIFY_RUN = {"runId": 121, "workflowId": 15, "workflowFile": ".github/workflows/verify.yml",
              "event": "push", "branch": TAG}
PACKAGE_RUN = {**VERIFY_RUN, "runId": 122, "workflowId": 16, "workflowFile": ".github/workflows/package.yml"}
NEWER_RUN = {**VERIFY_RUN, "runId": 123, "branch": NEWER_TAG}
OLDER_RUN = {**VERIFY_RUN, "runId": 125, "branch": OLDER_TAG}
UNRELATED_RUN = {**VERIFY_RUN, "runId": 124, "workflowId": 17, "workflowFile": ".github/workflows/docs.yml"}
ENVELOPE = "rer-release.dsse.json"
SITE = "rer-release-site.tar.gz"


def notice(tag, sha, tag_object, gates):
    signed_gates = {"publishCheck": {"status": "PASS", "findings": 0}}
    for name, run in gates.items():
        signed_gates[name] = {**run, "repository": REPOSITORY, "provider": "github", "commit": sha}
        if name == "verify":
            signed_gates[name].update(status="PASS", conclusion="success")
    document = {"release": tag[1:], "project": REPOSITORY, "provenance": {
        "kind": "publisher-release", "repository": f"https://github.com/{REPOSITORY}",
        "tag": tag, "revision": sha, "tree": TREE, "gates": signed_gates,
    }}
    return {"tag": tag, "sha": sha, "tagObject": tag_object,
            "path": f"site/tool/{tag[1:]}/release.json", "document": json.dumps(document)}


def site_archive(notice):
    document = notice["document"].encode()
    release = tarfile.TarInfo(notice["path"])
    release.size = len(document)
    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as archive:
        archive.addfile(release, io.BytesIO(document))
    return packed.getvalue()


class WatchCompany(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = shutil.which("node")
        cls.anchors, cls.assets = cls.signed_notices()

    @classmethod
    def signed_notices(cls):
        notices = {
            "verified": notice(TAG, COMMIT, TAG_OBJECT, {"verify": VERIFY_RUN}),
            "moved": notice(TAG, OTHER_COMMIT, OTHER_TAG_OBJECT, {"verify": VERIFY_RUN}),
            "multiple": notice(TAG, COMMIT, TAG_OBJECT, {"verify": VERIFY_RUN, "package": PACKAGE_RUN}),
            "older": notice(OLDER_TAG, OTHER_COMMIT, OTHER_TAG_OBJECT, {"verify": OLDER_RUN}),
            "newer": notice(NEWER_TAG, OTHER_COMMIT, OTHER_TAG_OBJECT, {"verify": NEWER_RUN}),
            "same_commit": notice(NEWER_TAG, COMMIT, OTHER_TAG_OBJECT, {"verify": NEWER_RUN}),
            "untrusted": notice(TAG, COMMIT, TAG_OBJECT, {"verify": VERIFY_RUN}),
            "no_workflow": notice(TAG, COMMIT, TAG_OBJECT, {}),
        }
        signed = subprocess.run(
            [cls.node, str(FIXTURES / "sign-release-watch-notices.mjs"), str(RER)],
            input=json.dumps({"repository": REPOSITORY, "tree": TREE, "notices": notices}),
            check=True, capture_output=True, text=True,
        )
        result = json.loads(signed.stdout)
        assets = {name: {ENVELOPE: json.dumps(result["envelopes"][name]).encode(), SITE: site_archive(subject)}
                  for name, subject in notices.items()}
        return json.dumps(result["anchors"]), assets

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(dir=FIXTURES)
        self.addCleanup(scratch.cleanup)
        self.company = Path(scratch.name)
        target = {"tool": "tool", "repository": REPOSITORY, "after": "v1.0.0"}
        (self.company / "release-watch.json").write_text(json.dumps([target]))
        (self.company / "pass-policy.json").write_text(json.dumps({"publisher_anchors": "anchors.json"}))
        (self.company / "anchors.json").write_text(self.anchors)
        self.model_log = self.company / "called"
        self.runner = self.company / "pack/skills/manage-on-schedule/run-pass.sh"
        self.runner.parent.mkdir(parents=True)
        self.set_runner()
        self.calls = []
        self.notice_calls = []
        self.notices = {TAG: self.assets["verified"]}
        self.set_remote()

    def set_runner(self, status=0):
        self.runner.write_text(f'exit {status}\n' if status else 'printf "%s\\n" "$@" >> "$1/called"\n')

    def set_remote(self, latest=TAG, exact_sha=COMMIT, newer_pending=False, exact_object=TAG_OBJECT, latest_sha=COMMIT):
        git = self.company / "git"
        pending = (f"printf '%s\\t%s\\n' '{OTHER_TAG_OBJECT}' 'refs/tags/{NEWER_TAG}' "
                   f"'{OTHER_COMMIT}' 'refs/tags/{NEWER_TAG}^{{}}'") if newer_pending else ':'
        # A peeled annotated tag and a higher prerelease check both ordering and the exact commit.
        git.write_text(f"""#!/bin/sh
set -eu
test "${{GH_TOKEN:-}}${{GIT_CONFIG_COUNT:-}}" = ''
test "$HOME" = /var/empty
test "$5" = https://github.com/{REPOSITORY}.git
if [ "$6" = 'v*' ]; then
  {pending}
  printf '%s\\t%s\\n' '{TAG_OBJECT}' 'refs/tags/{latest}'
  printf '%s\\t%s\\n' '{latest_sha}' 'refs/tags/{latest}^{{}}' '{OTHER_COMMIT}' 'refs/tags/v8.0.0-beta.1'
elif [ "$6" = 'refs/tags/{NEWER_TAG}' ] && [ "$6" != 'refs/tags/{latest}' ]; then
  {pending}
else
  printf '%s\\t%s\\n' '{exact_object}' 'refs/tags/{latest}'
  printf '%s\\t%s\\n' '{exact_sha}' 'refs/tags/{latest}^{{}}'
fi
""")
        git.chmod(0o755)

    def run_watch(self, *runs, status=200, headers=None, error_message=b"", command=("codex",), missing=(), now=None):
        responses = dict(runs)

        def reply(request, data=None, code=200, headers=None):
            response_headers = Message()
            for key, value in (headers or {}).items():
                response_headers[key] = value
            if code != 200:
                raise HTTPError(request.full_url, code, "fixture", response_headers, io.BytesIO(error_message))
            response = io.BytesIO(data)
            response.headers = response_headers
            return response

        def respond(request, timeout):
            url = urlsplit(request.full_url)
            self.assertEqual((url.scheme, url.query), ("https", ""))
            self.assertEqual(request.get_method(), "GET")
            self.assertIsNone(request.get_header("Authorization"))
            if request.full_url == "https://runeditrun.com/agents/release-keys.json":
                keys = json.loads(self.anchors)
                keys["schemaVersion"] = 2
                keys["keys"][0]["projects"] = [REPOSITORY]
                return reply(request, json.dumps(keys).encode())
            releases = f"/repos/{REPOSITORY}/releases/tags/"
            if url.netloc == "api.github.com" and url.path.startswith(releases):
                tag = url.path.removeprefix(releases)
                self.notice_calls.append(tag)
                if tag not in self.notices:
                    return reply(request, code=404)
                metadata = {"tag_name": tag, "draft": False, "prerelease": False}
                return reply(request, json.dumps(metadata).encode())
            assets = f"/{REPOSITORY}/releases/download/"
            if url.netloc == "github.com" and url.path.startswith(assets):
                tag, filename = url.path.removeprefix(assets).split("/", 1)
                self.assertIn(filename, (ENVELOPE, SITE))
                data = self.notices[tag].get(filename)
                return reply(request, data) if data is not None else reply(request, code=404)

            self.calls.append(request)
            prefix = f"/repos/{REPOSITORY}/actions/runs/"
            self.assertEqual(url.netloc, "api.github.com")
            self.assertTrue(url.path.startswith(prefix), url.path)
            run_id = int(url.path.removeprefix(prefix))
            if run_id in missing:
                return reply(request, code=404)
            if status != 200:
                return reply(request, code=status, headers=headers)
            self.assertIn(run_id, responses)
            return reply(request, json.dumps(responses[run_id]).encode(), headers=headers)

        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return now.astimezone(tz) if tz else now.astimezone().replace(tzinfo=None)

        args = [str(WATCH), str(self.company), *command]
        env = {"PATH": str(self.company) + os.pathsep + os.environ["PATH"], "GH_TOKEN": "fixture", "GIT_CONFIG_COUNT": "1",
               "RER_STARTER_RER": str(RER), "RER_STARTER_NODE": self.node}
        with (
            patch.dict(os.environ, env),
            patch.object(sys, "argv", args),
            patch.object(sys, "path", sys.path.copy()),
            patch.dict(sys.modules),
            patch("datetime.datetime", Clock) if now is not None else contextlib.nullcontext(),
            contextlib.redirect_stdout(io.StringIO()) as logs,
            patch.object(OpenerDirector, "open", side_effect=respond),
        ):
            original_umask = os.umask(0o077)
            try:
                with self.assertRaises(SystemExit) as result:
                    runpy.run_path(str(WATCH), run_name="__main__")
            finally:
                os.umask(original_umask)
        return result.exception.code, logs.getvalue()

    def verify(self, run=VERIFY_RUN, **overrides):
        return run["runId"], {
            "id": run["runId"], "workflow_id": run["workflowId"], "path": run["workflowFile"],
            "head_sha": COMMIT, "head_branch": run["branch"], "event": run["event"],
            "repository": {"full_name": REPOSITORY}, "head_repository": {"full_name": REPOSITORY},
            "status": "completed", "conclusion": "success", **overrides,
        }

    def requested_runs(self):
        return [int(urlsplit(request.full_url).path.rsplit("/", 1)[1]) for request in self.calls]
