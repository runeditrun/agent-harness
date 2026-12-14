"""Run the actual scheduled hook with and without a private pack binding."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class ScheduledSources(unittest.TestCase):
    def test_all_roles_respect_business_and_private_exclusions(self):
        with tempfile.TemporaryDirectory() as folder:
            parent = Path(folder).resolve()
            home = parent / "own"
            home.mkdir()
            (parent / "sibling").mkdir()
            (home / "passes").mkdir()
            (home / "record").mkdir()
            (home / "record/orders.md").write_text("Orders are ready.")
            pack = home / "pack"
            pack.mkdir()
            for script in Path(__file__).resolve().parents[1].glob("*.py"):
                shutil.copyfile(script, pack / script.name)
            binding = pack / "excluded-sources.json"
            env = dict(os.environ, CODEX_HOME=str(home / "agent-home"))

            def check(tool, expected, **payload):
                event = json.dumps({"tool_name": tool, "tool_input": payload})
                for role in ("manager", "specialist", "helper"):
                    result = subprocess.run([sys.executable, "-I", pack / "pass-guard.py", home,
                                             home / "record", role + "-test"], input=event, cwd=home,
                                            env=env, capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, expected, (role, tool, result.stderr))

            check("Read", 2, file_path="~/.codex/memories/MEMORY.md")
            check("Bash", 2, command="history")
            check("exec_command", 2, cmd="builtin history 5 | head")
            check("Read", 2, file_path="~/.codex/session_index.jsonl")
            check("Bash", 2, command="cat " + env["CODEX_HOME"] + "/session_index.jsonl")
            check("Bash", 0, command="cat record/history.md")
            check("mcp__business__read_relay", 0, key="orders", path="/items")
            check("exec_command", 2, cmd="cat ~/.claude/projects/old/session.jsonl")
            check("Read", 2, file_path="../sibling/record/orders.md")
            check("Bash", 2, command="rer business call tool.switch")
            check("Bash", 2, command="python3 pack/skills/cut-over/cutover.py apply --plan plan.json")
            check("mcp__provider__connect", 2)
            check("Bash", 0, command="rer business tools --json")
            check("Bash", 2, command="rer business domain prove --method txt")
            check("Bash", 2, command="rer business call business.domain.prove --method txt --json")
            check("mcp__business__cloudflare_dns_create", 2, purpose="signing")
            check("Write", 2, file_path="passes/domain-work.json")
            create = "rer business call cloudflare_dns_create --grant-id 11111111-1111-4111-a111-111111111111 --purpose "
            for args in ("proof --json", "signing --json", "proof --name other.example",
                         "signing --args-file records", "proof --json && rer business call mail.send"):
                check("exec_command", 2, cmd=create + args)
            binding.write_text(json.dumps({"hosts": ["old.example"], "paths": ["archive/source"],
                                           "literals": ["withheld-feed"]}))
            (home / "link").symlink_to(home / "archive/source")
            check("WebFetch", 2, url="https://api.old.example/data")
            check("Read", 2, file_path="link/orders.md")
            check("Bash", 2, command="cat archive/source/orders.md")
            check("exec_command", 2, cmd="rer business call read_relay --key withheld-feed")
            check("exec_command", 0, cmd="rer business call read_relay --key withheld-feed-summary")
            check("Bash", 0, command="python3 -c \"from pathlib import Path; "
                  "Path('record/note.md').write_text('Skipped withheld-feed today')\"")
            check("Bash", 0, command="cat pack/company_work.py")
            check("Bash", 2, command="python3 pack/company_work.py")
            check("Bash", 0, command="source ENV.sh && rer business tools --json")
            check("Bash", 2, command="cat ENV.sh")
            check("Read", 2, file_path="creds/service.env")
            check("Read", 0, file_path="record/orders.md")
            check("Bash", 0, command="cat record/orders.md && rer business call read_policy --json")
            check("WebFetch", 0, url="https://gold.example/data")
            binding.write_text(json.dumps({"literals": ["read_relay --key retired"],
                                           "relay_keys": ["offline"], "relay_paths": ["/archive"]}))
            check("Bash", 2, command="rer business call read_relay --path /items --key 'retired'")
            check("mcp__business__read_relay", 2, key="retired", path="/items")
            check("exec_command", 2, cmd="rer business call read_relay --key=offline --path=/items")
            check("mcp__business__read_relay", 2, path="/archive/data", key="orders")
            check("Bash", 2, command="rer business call read_relay --key orders --path /archive/data")
            check("mcp__business__read_relay", 0, key="orders", path="/archives/data")
            check("Bash", 0, command="cat record/archive/orders.md && rer business call read_relay --key orders --path /items")
            binding.write_text('{"hosts": "old.example"}')
            check("Read", 2, file_path="record/orders.md")
