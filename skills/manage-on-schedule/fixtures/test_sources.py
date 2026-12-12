"""Run the actual scheduled hook with and without a private pack binding."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


class ScheduledSources(unittest.TestCase):
    def test_all_roles_respect_business_and_private_exclusions(self):
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder).resolve()
            (home / "passes").mkdir()
            (home / "record").mkdir()
            (home / "record/orders.md").write_text("Orders are ready.")
            pack = home / "pack"
            pack.mkdir()
            for script in Path(__file__).resolve().parents[1].glob("*.py"):
                shutil.copyfile(script, pack / script.name)
            binding = pack / "excluded-sources.json"

            def check(tool, expected, **payload):
                event = json.dumps({"tool_name": tool, "tool_input": payload})
                for role in ("manager", "specialist", "helper"):
                    result = subprocess.run([sys.executable, "-I", pack / "pass-guard.py", home,
                                             home / "record", role + "-test"], input=event, cwd=home,
                                            capture_output=True, text=True, timeout=10)
                    self.assertEqual(result.returncode, expected, (role, tool, result.stderr))

            check("Read", 2, file_path="~/.codex/memories/MEMORY.md")
            check("exec_command", 2, cmd="cat ~/.claude/projects/old/session.jsonl")
            check("Read", 2, file_path="../sibling/record/orders.md")
            check("Bash", 2, command="rer business call tool.switch")
            check("Bash", 2, command="python3 pack/skills/cut-over/cutover.py apply --plan plan.json")
            check("mcp__provider__connect", 2)
            binding.write_text(json.dumps({"hosts": ["old.example"], "paths": ["archive/source"],
                                           "literals": ["withheld-feed"]}))
            (home / "link").symlink_to(home / "archive/source")
            check("WebFetch", 2, url="https://api.old.example/data")
            check("Read", 2, file_path="link/orders.md")
            check("Bash", 2, command="cat archive/source/orders.md")
            check("exec_command", 2, cmd="rer business call read_relay --key withheld-feed")
            check("Read", 0, file_path="record/orders.md")
            check("Bash", 0, command="cat record/orders.md && rer business call read_policy --json")
            check("WebFetch", 0, url="https://gold.example/data")
            binding.write_text('{"hosts": "old.example"}')
            check("Read", 2, file_path="record/orders.md")
