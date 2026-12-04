"""Exercise the manager's comparison at its CLI with immutable Git input."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


CHECK = Path(__file__).resolve().parents[1] / "put-back-migrations.py"


class PutBackTest(unittest.TestCase):
    def test_reverse_target_against_complete_d1_read(self):
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)

            def git(*args):
                return subprocess.check_output(["git", "-C", folder, *args], text=True).strip()

            git("init", "-q")
            spec = repo / "management/integration/deployment-spec.json"
            spec.parent.mkdir(parents=True)
            sql = "CREATE TABLE requests (id TEXT PRIMARY KEY)"
            digest = hashlib.sha256(sql.encode()).hexdigest()
            entry = dict(name="requests.sql", binding="DB", sql=sql, sha256=digest)
            spec.write_text(json.dumps(dict(schema=1, resources=[dict(kind="d1", binding="DB")],
                                            migrations=[entry])))
            git("add", ".")
            git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-qm", "Fixture")
            sha = git("rev-parse", "HEAD")
            spec.unlink()  # The current checkout may be on a different release.
            ledger = repo / "read.json"

            def check(rows, expected, *extra):
                ledger.write_text(json.dumps([dict(success=True, results=rows)]))
                run = subprocess.run([sys.executable, CHECK, repo, sha, "DB", ledger, *extra],
                                     capture_output=True, text=True)
                self.assertEqual(json.loads(run.stdout)["coverage"], expected)
                self.assertEqual(run.returncode, 0 if expected == "equal" else 1)

            row = dict(name=entry["name"], state="applied", sha256=digest, ledger_total=1)
            check([row], "equal")
            check([dict(row, name="forward.sql")], "different")
            check([dict(row, sha256="0" * 64)], "different")
            check([dict(row, state="applying")], "unknown")
            check([dict(row, ledger_total=2)], "unknown")
            check([], "unknown")
            plain = dict(id=1, name=entry["name"], applied_at="2026-01-01", ledger_total=1)
            check([plain], "unknown")
            check([plain], "equal", "--untracked-source", sha)
