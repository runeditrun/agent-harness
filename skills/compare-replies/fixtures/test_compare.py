"""The comparison a manager makes in one sitting, through the pack command, from fictional evidence only."""
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest

COMMAND = Path(__file__).resolve().parents[1] / "compare.py"

# Fictional: a made-up shop, made-up people and words. Two turns in one conversation, a test turn, a turn nobody
# answered, a reply recorded but never confirmed delivered, and a draft written after the answer was seen.
EVIDENCE = {
    "company": "Fictional Teapots",
    "window": {"from": "2026-12-14", "to": "2026-12-20"},
    "read_note": "Read the old support tool's history with the company's existing read access; it reaches back to 16 Dec only.",
    "turns": [
        {"thread": "T-200", "turn": "2", "received_at": "2026-12-18T10:00:00Z", "kind": "real",
         "customer_words": "Still no tracking number, please check again.",
         "seen_answer_first": "no",
         "mine": {"action": "hold", "words": "Draft-B: your parcel left on 17 Dec, tracking FT-1.",
                  "why": "the carrier shows no scan yet; I would check with them before promising"},
         "actual": {"recorded": "no", "attempted": "no", "held": "no", "delivered": "no"}, "same": "different",
         "gaps": "Nobody replied to this turn."},
        {"thread": "T-100", "turn": "1", "received_at": "2026-12-16T09:00:00+10:00", "kind": "test",
         "kind_why": "sent from the team's own test address", "customer_words": "test please ignore",
         "mine": {"action": "nothing"}, "actual": {"recorded": "no"}},
        {"thread": "T-200", "turn": "1", "received_at": "2026-12-17T08:30:00Z", "kind": "real",
         "customer_words": "Where is my teapot order?", "seen_answer_first": "yes",
         "mine": {"action": "reply", "words": "Draft-A: it ships tomorrow; tracking follows."},
         "actual": {"recorded": "yes", "attempted": "unknown", "held": "no", "delivered": "unknown",
                    "words": "Actual-A: shipping tomorrow.", "by": "staff", "at": "2026-12-17T11:00:00Z"},
         "same": "same"},
    ],
}


def run(*args, cwd):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": cwd, "TMPDIR": cwd}
    return subprocess.run([sys.executable, "-I", str(COMMAND), *args], cwd=cwd, env=env, capture_output=True, text=True,
                          timeout=60)


class OneSitting(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.company = Path(self.folder.name)
        self.evidence = self.company / "work" / "evidence.json"
        self.evidence.parent.mkdir()

    def tearDown(self):
        self.folder.cleanup()

    def put(self, data):
        self.evidence.write_text(json.dumps(data))

    def test_comparison_pairs_each_turn_and_keeps_words_out_of_counts(self):
        self.put(EVIDENCE)
        done = run("build", "work/evidence.json", cwd=self.folder.name)
        self.assertEqual(done.returncode, 0, done.stderr)
        again = run("build", "work/evidence.json", cwd=self.folder.name)
        self.assertEqual(again.returncode, 0, again.stderr)
        # A second build the same day makes its own private folder; the first stays as it was.
        builds = sorted((self.company / "work" / "comparisons").iterdir())
        self.assertEqual(len(builds), 2)
        for folder in builds:
            self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
            self.assertEqual({stat.S_IMODE(f.stat().st_mode) for f in folder.iterdir()}, {0o600})
        out = builds[0]
        page = (out / "comparison.md").read_text()
        # Conversations by their earliest turn, turns in time order, each draft beside its own turn's facts.
        order = [page.index(s) for s in ("test please ignore", "Where is my teapot order?", "Draft-A", "Actual-A",
                                          "Still no tracking number", "Draft-B")]
        self.assertEqual(order, sorted(order))
        first, second = page.split("· Turn ` 2 `")
        self.assertNotIn("Draft-B", first)
        self.assertNotIn("Actual-A", second)
        self.assertIn("No reply is recorded; no send was attempted;", second)
        self.assertIn("A reply is recorded; whether a send was attempted is not known; it was not held back; "
                      "delivery is not known.", first)
        numbers = json.loads((out / "counts.json").read_text())
        self.assertEqual((numbers["turns"], numbers["conversations"], numbers["kind"]), (3, 2, {"real": 2, "test": 1}))
        self.assertEqual(numbers["actual"]["delivered"], {"unknown": 2, "no": 1})
        self.assertEqual(numbers["mine"], {"hold": 1, "nothing": 1, "reply": 1})
        self.assertEqual(numbers["sent_by_this_command"], 0)
        raw = (out / "counts.json").read_text()
        for private in ("Teapot", "teapot", "T-200", "Draft", "Actual", "staff", "test address"):
            self.assertNotIn(private, raw)
        self.assertNotIn("<script", (out / "comparison.html").read_text())
        self.assertEqual(sorted(p.name for p in out.iterdir()), ["comparison.html", "comparison.md", "counts.json"])

    def test_unclear_evidence_is_refused_whole_and_nothing_is_written(self):
        bad = json.loads(json.dumps(EVIDENCE))
        bad["turns"][1]["thread"], bad["turns"][1]["turn"] = "T-200", "2"
        bad["turns"][2]["actual"]["delivered"] = "probably"
        bad["turns"][2]["mine"] = {"action": "reply"}
        self.put(bad)
        done = run("build", "work/evidence.json", cwd=self.folder.name)
        self.assertEqual(done.returncode, 2)
        for part in ("the same thread and turn as turn", "actual.delivered: not one of", "mine.words"):
            self.assertIn(part, done.stderr)
        self.assertNotIn("probably", done.stderr)
        self.assertFalse((self.company / "work" / "comparisons").exists())

    def test_desks_keep_their_own_threads_and_escaped_words_count_alike(self):
        # Fictional: two desks whose names differ only in punctuation reuse thread 1 turn 1; one desk's source text
        # varies by turn under one explicit desk. Written as JSON escapes, the file builds as it does in characters.
        desks = {"turns": [
            {"thread": 1, "turn": 1, "source": "Help (East)", "customer_words": "Lid cracked ☕", "mine": {"action": "nothing"}},
            {"thread": 1, "turn": 1, "source": "Help (West)", "customer_words": "Wrong colour", "mine": {"action": "nothing"}},
            {"thread": 1, "turn": 2, "desk": "Help (West)", "source": "Help (West), mail copy",
             "customer_words": "Photo attached", "mine": {"action": "nothing"}}]}
        self.evidence.write_text(json.dumps(desks, ensure_ascii=True))
        done = run("build", "work/evidence.json", "--out", "work/desks", cwd=self.folder.name)
        self.assertEqual(done.returncode, 0, done.stderr)
        numbers = json.loads((self.company / "work" / "desks" / "counts.json").read_text())
        self.assertEqual((numbers["turns"], numbers["conversations"]), (3, 2))
        page = (self.company / "work" / "desks" / "comparison.md").read_text()
        self.assertIn("· desk ` Help (East) `", page)
        self.assertIn("Lid cracked ☕", page)
        desks["turns"].append(dict(desks["turns"][2], source="Help (West) export"))
        self.evidence.write_text(json.dumps(desks, ensure_ascii=False))
        again = run("build", "work/evidence.json", "--out", "work/again", cwd=self.folder.name)
        self.assertEqual(again.returncode, 2)
        self.assertIn("turn 4: the same thread and turn as turn 3, in the same desk", again.stderr)

    def test_a_turn_it_could_not_judge_earns_no_match_or_draft(self):
        # Fictional: the history points to a photo it cannot see. A judged pair given anyway stays on the page as a
        # Check, and no total credits it as a match or a draft seen first.
        unjudged = {"thread": "T-300", "turn": "1", "seen_answer_first": "yes", "same": "same",
                    "mine": {"action": "unknown", "why": "it points to a photo the history does not hold"}}
        self.put({"turns": [EVIDENCE["turns"][2], unjudged, {**unjudged, "turn": "2"}, {"thread": "T-300", "turn": "3"}]})
        done = run("build", "work/evidence.json", "--out", "work/u", cwd=self.folder.name)
        self.assertEqual(done.returncode, 2)
        self.assertIn("turn 4 mine.action: not one of", done.stderr)
        self.put({"turns": [EVIDENCE["turns"][2], unjudged, {**unjudged, "turn": "2"}]})
        done = run("build", "work/evidence.json", "--out", "work/u", cwd=self.folder.name)
        self.assertEqual(done.returncode, 0, done.stderr)
        numbers = json.loads((self.company / "work" / "u" / "counts.json").read_text())
        self.assertEqual((numbers["turns"], numbers["mine"]), (3, {"reply": 1, "unknown": 2}))
        self.assertEqual((numbers["same"], numbers["seen_answer_first"]), ({"same": 1}, {"yes": 1}))
        self.assertEqual(numbers["could_not_judge"], {"seen_answer_first": {"yes": 2}, "judgment_given": 2})
        self.assertIn("seen before drafting on 1.", done.stdout)
        page = (self.company / "work" / "u" / "comparison.md").read_text()
        self.assertEqual(page.count("Check: the pair is judged same while the action is unknown."), 2)

    def test_a_decision_without_draft_words_is_not_called_a_draft(self):
        # Fictional: one reply drafted after seeing the answer, beside a hold and a nothing with no words, both seen
        # first and both judged. Their judgments stay counted; only the reply is a draft seen before drafting.
        bare = {"thread": "T-400", "seen_answer_first": "yes", "same": "partly"}
        self.put({"turns": [EVIDENCE["turns"][2], {**bare, "turn": "1", "mine": {"action": "hold", "why": "refund"}},
                            {**bare, "turn": "2", "mine": {"action": "nothing"}}]})
        done = run("build", "work/evidence.json", "--out", "work/d", cwd=self.folder.name)
        self.assertEqual(done.returncode, 0, done.stderr)
        numbers = json.loads((self.company / "work" / "d" / "counts.json").read_text())
        self.assertEqual((numbers["same"], numbers["seen_answer_first"]), ({"same": 1, "partly": 2}, {"yes": 3}))
        self.assertEqual(numbers["decided_without_draft"], {"turns": 2, "seen_answer_first": {"yes": 2}})
        self.assertIn("seen before drafting on 1, and before deciding on 2 of the 2 decisions", done.stdout)
        page = (self.company / "work" / "d" / "comparison.md").read_text()
        self.assertEqual(page.count("this draft is not independent"), 1)
        self.assertEqual(page.count("The actual answer was seen before deciding; no draft words are given."), 2)

    def test_the_page_opens_with_what_would_have_gone_out_and_collided(self):
        # Fictional: a reply, a turn passed to the owner, a prospect their script had mailed the day before, and a newsletter
        # to 40 people. With nothing read of those scripts, a `no` is not known; naming what was read makes it a no.
        send = {"kind": "real", "mine": {"action": "send", "words": "Draft-S", "would_send_at": "2026-12-19T09:00:00Z"}}
        turns = [{**EVIDENCE["turns"][2], "collides": "no"}, {**EVIDENCE["turns"][0], "mine": {"action": "pass"}},
                 {**send, "thread": "P-1", "turn": "1", "outbound": "prospect", "collides": "yes",
                  "collides_why": "Script-X on 18 Dec"},
                 {**send, "thread": "N-1", "turn": "1", "outbound": "subscriber", "mine": {**send["mine"], "people": 40}}]
        built = []
        for name, more in (("bare", {}), ("read", {"scripts_read": "Log-Y", "needs_from_owner": "Need-Z"})):
            self.put({"turns": turns, **more})
            done = run("build", "work/evidence.json", "--out", "work/" + name, cwd=self.folder.name)
            self.assertEqual(done.returncode, 0, done.stderr)
            out = self.company / "work" / name
            raw = (out / "counts.json").read_text()
            built.append((json.loads(raw)["would_go_out"], (out / "comparison.html").read_text()))
            for private in ("Script-X", "Log-Y", "Need-Z", "Draft-S"):
                self.assertNotIn(private, raw + done.stdout)
        (bare, _), (read, page) = built
        self.assertEqual(bare["collides"], {"yes": 1, "no": 0, "unknown": 2})
        self.assertEqual(read["collides"], {"yes": 1, "no": 1, "unknown": 1})
        self.assertEqual((read["turns"], read["replies"], read["outbound_people"]["subscriber"]), (3, 1, 40))
        # The owner's question is answered above the first case.
        first_screen = page.split('id="case-1"')[0]
        for part in ("Script-X", "Log-Y", "Need-Z", "send log"):
            self.assertIn(part, first_screen)

    def test_the_owners_answers_carry_every_draft_word_and_none_of_the_customers(self):
        # Fictional: a newsletter long enough to need several answers, with a link and a question after it, and a
        # reply that greets, quotes and gives the address of the customer who wrote in.
        letter = "\r\n\r\n".join(f"Para{n} the kite flies well in light wind." * 90 for n in range(12))
        letter += " See https://kites.example/winter then? Ask us."
        reply = ("Hi Ivo,\nYou wrote: \"The string snapped on my first flight.\" We will mail ivo.r@post.example a "
                 "new line; Ivo Ranta's order ships today.\nMaya")
        self.put({"company": "Fictional Kites", "keep_local": ["Ranta"], "turns": [
            {"thread": "N-1", "turn": "1", "outbound": "subscriber",
             "mine": {"action": "hold", "people": 300, "words": letter, "why": "a script mailed them on 17 Dec"}},
            {"thread": "S-1", "turn": "1", "from": "Ivo <ivo.r@post.example>",
             "customer_words": "The string snapped on my first flight. Send another?",
             "mine": {"action": "reply", "words": reply}},
            {"thread": "S-2", "turn": "1", "mine": {"action": "nothing"}}]})
        done = run("drafts", "work/evidence.json", "--out", "work/answers", cwd=self.folder.name)
        self.assertEqual(done.returncode, 0, done.stderr)
        files = sorted((self.company / "work" / "answers").iterdir(), key=lambda p: int(p.stem.split("-")[1]))
        answers = [f.read_text() for f in files]
        self.assertGreater(len(answers), 2)
        self.assertEqual({stat.S_IMODE(f.stat().st_mode) for f in files}, {0o600})
        for number, text in enumerate(answers, 1):
            # request.reply's limit and characters: the Business refuses more than 16,000 UTF-16 units, a control
            # character other than tab and line feed, and a link followed anywhere by ? or #.
            self.assertLessEqual(len(text.encode("utf-16-le")) // 2, 16000)
            self.assertNotRegex(text, r"[\x00-\x08\x0b-\x1f\x7f]|https?://")
            self.assertTrue(text.startswith(f"Part {number} of {len(answers)}."))
        joined = "\n".join(answers)
        for n in range(12):
            self.assertEqual(joined.count(f"Para{n} the kite"), 90)
        for kept in ("https[://]kites.example/winter then? Ask us.", "a script mailed them", "1 of 2 · Held · to 300 "
                     "subscribers", "Hi [customer],", "[customer's words]", "[address]", "[customer]'s order", "Maya"):
            self.assertIn(kept, joined)
        for private in ("Ivo", "ivo.r", "Ranta", "string snapped"):
            self.assertNotIn(private, joined + done.stdout)

    def test_words_never_land_in_the_shared_pack(self):
        self.put(EVIDENCE)
        target = COMMAND.parent / "fixtures" / "out-should-not-exist"
        done = run("build", str(self.evidence), "--out", str(target), cwd=self.folder.name)
        self.assertEqual(done.returncode, 2)
        self.assertFalse(target.exists())


if __name__ == "__main__":
    unittest.main()
