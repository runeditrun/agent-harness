"""A pass's key lookups read the company's own store and route table, whatever the caller's environment holds."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


RUN_PASS = Path(__file__).resolve().parent.parent / "run-pass.sh"

# The model: records the credential paths it was given.
AGENT = """#!/bin/bash
cat > /dev/null
printf '%s\\n%s\\n' "${ORCH_CREDS_STORE-unset}" "${ORCH_CREDS_ROUTES-unset}" > "$PWD/seen"
"""


class PassCredsTest(unittest.TestCase):
    def company(self, access=None):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        company = Path(scratch.name).resolve()
        (company / "bin").mkdir()
        (company / "bin/claude").write_text(AGENT)
        (company / "bin/claude").chmod(0o755)
        if access is not None:
            (company / "handover.json").write_text(json.dumps({"access": access}))
        return company

    def seen(self, company):
        owner = {"ORCH_CREDS_STORE": "/owner/.env", "ORCH_CREDS_ROUTES": "/owner/.orchestrator/creds/routes.json"}
        env = {"PATH": f"{company}/bin:/usr/bin:/bin", "HOME": str(company), **owner}
        done = subprocess.run(["/bin/bash", str(RUN_PASS), str(company), "claude", "--user"],
                              env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return (company / "seen").read_text().splitlines()

    def test_the_handover_access_names_the_tables(self):
        store, routes = "/companies/a/creds/store.env", "/companies/a/creds/routes.json"
        company = self.company({"credsStore": store, "credsRoutes": routes})
        self.assertEqual(self.seen(company), [store, routes])

    def test_without_handover_access_the_company_folder_creds_are_used(self):
        company = self.company()
        self.assertEqual(self.seen(company), [os.path.join(company, "creds/store.env"), os.path.join(company, "creds/routes.json")])


if __name__ == "__main__":
    unittest.main()
