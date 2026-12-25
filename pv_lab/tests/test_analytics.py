"""在内存库中检查从正式评分、同种子配对到逐点回放的结果。"""
import unittest

from backend import analytics
from backend.ingest import ingest
from backend.storage import connect, init_db


MONTH = "2026-03"
SCENE = "pv_ultra_short"


def run_data(template, kwh, seed=42, station="sd_feicheng", **changes):
    run_id = f"{station}-{template}-{seed}"
    score = dict(month=MONTH, expected_n=4, valid_n=4, assessment_kwh=kwh,
                 rule_version="v1", protocol_id="p1", sample_id="mask", split_id="fold")
    score.update(changes)
    return dict(run_id=run_id, template_id=template, seed=seed, code_version="c",
                data_version="v", scores=[score],
                config=dict(exp_id=run_id, station=station, scenario=SCENE,
                            test_months=[MONTH + "-01"]))


class TestAnalytics(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        init_db(self.db)
        self.a = run_data("A", 12800)
        self.b = run_data("B", 14592)
        self.args = (self.db, self.a["run_id"], self.b["run_id"], MONTH)

    def cells(self, demo=0):
        return analytics.matrix(self.db, SCENE, "A", "B", demo)["cells"]

    def test_summary_and_source_isolation(self):
        ingest(self.db, {"runs": [self.a, self.b]})
        self.assertEqual(self.cells(1), [])
        cell, = self.cells()
        self.assertEqual(cell["saved_kwh"], -1792)
        self.assertAlmostEqual(cell["gain"], -0.14)
        self.assertIsNone(cell["passed"])
        self.assertEqual(analytics.slices(*self.args), {"rows": [], "expected_n": 4, "paired_n": 0})

    def test_coverage_and_versions(self):
        for key, value in [("valid_n", 2), ("sample_id", "other"), ("rule_version", "v2"),
                           ("split_id", "other"), ("protocol_id", "p2")]:
            ingest(self.db, {"runs": [run_data("A", 10, station=key),
                                      run_data("B", 8, station=key, **{key: value})]})
        for cell in self.cells():
            self.assertEqual(cell["status"], "blocked")
            self.assertIsNone(cell["gain"])
            self.assertTrue(cell["reason"])
            if cell["station"] == "valid_n":
                self.assertEqual(cell["coverage"], 0.5)

    def test_seed_repeat_and_acceptance(self):
        runs = [run_data("A", 20, seed=1, target_kwh=10), run_data("A", 10, seed=2, target_kwh=10),
                run_data("B", 11, seed=1, target_kwh=10), run_data("B", 5, seed=2, target_kwh=10)]
        ingest(self.db, {"runs": runs[:3]})
        self.assertIn("种子", self.cells()[0]["reason"])
        ingest(self.db, {"runs": runs[3:]})
        cell, = self.cells()
        self.assertEqual(cell["saved_kwh"], 7)
        self.assertIs(cell["passed"], False)  # B 均分 8，但种子 1 的 11 超出门槛
        ingest(self.db, {"runs": [dict(runs[3], run_id="duplicate")]})
        self.assertIn("重复", self.cells()[0]["reason"])

    def test_failed_run_and_missing_score(self):
        failed = dict(self.b, scores=[], status="timeout")
        ingest(self.db, {"runs": [self.a, failed, run_data("A", 2, station="other")]})
        result = {cell["station"]: cell for cell in self.cells()}
        self.assertIn("超时", result["sd_feicheng"]["reason"])
        self.assertEqual(result["other"]["status"], "missing")

    def test_effects_and_overall(self):
        for run in (self.a, self.b):
            run["scores"].append(dict(run["scores"][0], month="overall"))
        self.b["config"]["test_months"].append("2026-04-01")
        ingest(self.db, {"runs": [self.a, self.b, run_data("A", 0, station="zero"),
                                  run_data("B", 2, station="zero"), run_data("A", 8, station="other")]})
        zero, = analytics.matrix(self.db, SCENE, "A", "B", 0, ["zero"], [MONTH])["cells"]
        self.assertIsNone(zero["gain"])
        self.assertEqual(zero["saved_kwh"], -2)
        row, = analytics.effects(self.db, SCENE, "A", 0)["effects"]
        self.assertEqual((row["planned"], row["comparable"], row["losses"]), (3, 2, 2))
        self.assertAlmostEqual(row["mean_gain"], -0.14)
        self.assertEqual(row["saved_kwh"], -897)
        full, = analytics.effects(self.db, SCENE, "A", 0, months=["overall"])["effects"]
        self.assertEqual(full["comparable"], 0)
        with self.assertRaises(ValueError):
            analytics.effects(self.db, SCENE, "A", 0, months=[MONTH, "overall"])

    def test_replay_compound_key_and_actual_mismatch(self):
        points = []
        for run, fc in ((self.a, 120), (self.b, 90)):
            for hour in ("10", "11"):
                points.append(dict(run_id=run["run_id"], issue_time=f"2026-03-18T{hour}:30:00+08:00",
                                   target_time="2026-03-18T04:30:00Z", actual_kw=100, final_kw=fc))
        ingest(self.db, {"runs": [self.a, self.b], "points": points})
        slices = analytics.slices(*self.args)
        self.assertEqual(slices["paired_n"], 2)
        self.assertEqual([row["lead_min"] for row in slices["rows"]], [60, 120])
        self.assertEqual(slices["rows"][0]["mae_saved"], 10)
        self.assertEqual(slices["rows"][0]["bias_b"], -10)
        args = (*self.args, "2026-03-18", 120)
        replay, = analytics.replay(*args)["points"]
        self.assertEqual(replay["issue_time"], "2026-03-18T10:30:00+08:00")
        self.assertEqual(replay["target_time"], "2026-03-18T12:30:00+08:00")
        self.db.execute("UPDATE points SET actual_kw=99 WHERE run_id=?", (self.b["run_id"],))
        with self.assertRaisesRegex(ValueError, "实测"):
            analytics.slices(*self.args)
        with self.assertRaisesRegex(ValueError, "实测"):
            analytics.replay(*args)
