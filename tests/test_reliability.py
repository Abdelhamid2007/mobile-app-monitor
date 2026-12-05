"""scripts/reliability.py: false alarms of replayed paths, over one or several runs."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))
import reliability  # noqa: E402


def replays_json(folder, persona, outcomes, trace="login", sha="abc"):
    path = Path(folder) / persona / "replays.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    replays = [{"index": i + 1, "internet": "open", "outcome": o, "durationMs": 20000 + 100 * i,
                "divergences": [] if o == "pass" else [{"type": "element_missing", "stepId": "s4"}]}
               for i, o in enumerate(outcomes)]
    path.write_text(json.dumps({"schema": 1, "persona": persona, "times": len(outcomes), "traces": [
        {"id": trace, "sha256": sha, "status": "replayed", "recorded": "pass", "replays": replays},
        {"id": "broken", "sha256": "x", "status": "invalid"}]}))
    return path


class Reliability(unittest.TestCase):
    def run_cli(self, *args):
        out = io.StringIO()
        with redirect_stdout(out):
            code = reliability.main(list(args))
        return code, out.getvalue()

    def test_hundred_clean_replays_over_two_runs_pass_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            replays_json(Path(tmp) / "run1", "anna", ["pass"] * 50)
            replays_json(Path(tmp) / "run2", "anna", ["pass"] * 50)
            code, out = self.run_cli(tmp)
            self.assertEqual(code, 0)
            self.assertIn("| anna | login | 100 | 0 | 0 % (3.7 %) | 0 |", out)
            self.assertIn("prêt pour le monitoring", out)

    def test_divergences_are_false_alarms_and_alerts_need_two_in_a_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcomes = ["pass"] * 96 + ["fail", "pass", "fail", "fail"]
            replays_json(tmp, "anna", outcomes)
            code, out = self.run_cli(tmp, "--json")
            row = json.loads(out)[0]
            self.assertEqual(code, 1)
            self.assertEqual((row["replays"], row["false_alarms"], row["alerts_with_threshold"]), (100, 3, 1))
            self.assertEqual(row["stops"], {"element_missing à l'étape s4": 3})
            self.assertTrue(row["verdict"].startswith("pas prêt"))
            _, md = self.run_cli(tmp, "--threshold", "1")
            self.assertIn("element_missing à l'étape s4 (3 fois)", md)

    def test_too_few_replays(self):
        with tempfile.TemporaryDirectory() as tmp:
            replays_json(tmp, "anna", ["pass"] * 20 + ["not_run"])
            row = json.loads(self.run_cli(tmp, "--json")[1])[0]
            self.assertEqual(row["replays"], 20)    # a replay that could not run is not a false alarm
            self.assertEqual(row["verdict"], "pas encore : 80 replays de plus nécessaires")

    def test_changed_trace_is_flagged_and_nothing_found_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            replays_json(Path(tmp) / "a", "anna", ["pass"] * 3, sha="v1")
            replays_json(Path(tmp) / "b", "anna", ["pass"] * 3, sha="v2")
            self.assertIn("a changé entre les exécutions (2 versions)", self.run_cli(tmp)[1])
        with tempfile.TemporaryDirectory() as tmp:
            code, out = self.run_cli(tmp)
            self.assertEqual(code, 1)
            self.assertIn("Aucun replay trouvé", out)

    def test_wilson(self):
        self.assertAlmostEqual(reliability.wilson_upper(0, 100), 0.037, places=3)
        self.assertIsNone(reliability.wilson_upper(0, 0))


if __name__ == "__main__":
    unittest.main()
