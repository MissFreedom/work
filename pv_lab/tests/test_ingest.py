"""导入边界与回滚测试。只使用内存 SQLite，不接触本机业务数据。"""

import json
import unittest
from pathlib import Path

from backend.import_api import FormatError, parse_file
from backend.ingest import ImportProblem, ingest
from backend.storage import connect, init_db


def sample_run():
    return {
        "run_id": "R01", "template_id": "unet_l1", "seed": 42,
        "code_version": "c1", "data_version": "d1",
        "config": {
            "exp_id": "E01", "station": "sd_feicheng", "scenario": "pv_ultra_short",
            "test_months": ["2026-03-01"],
            "hyperparams": {"validation": {"kfold": "false"}},
            "acceptance": {"metric": "assessment_kwh", "target": {"op": "<=", "value": 33000}},
        },
        "scores": [{
            "month": "2026-03", "rule_version": "v1", "protocol_id": "p1",
            "split_id": "s1", "sample_id": "k1", "expected_n": 3, "valid_n": 2,
            "assessment_kwh": 0,
        }],
    }


def sample_point(**overrides):
    return {
        "run_id": "R01", "issue_time": "2026-02-28T15:00:00Z",
        "target_time": "2026-02-28T16:00:00Z", "actual_kw": 0, "final_kw": 0,
        **overrides,
    }


class TestIngest(unittest.TestCase):
    def setUp(self):
        self.db = connect(":memory:")
        self.addCleanup(self.db.close)
        init_db(self.db)

    def counts(self):
        return tuple(self.db.execute(f"SELECT count(*) FROM {t}").fetchone()[0]
                     for t in ("runs", "scores", "points"))

    def rejected(self, payload, path, **kwargs):
        before = self.counts()
        with self.assertRaises(ImportProblem) as caught:
            ingest(self.db, payload, **kwargs)
        self.assertEqual(caught.exception.errors[0]["path"], path)
        self.assertEqual(self.counts(), before)

    def test_examples_end_to_end(self):
        examples = Path(__file__).resolve().parents[1] / "examples"
        runs = parse_file((examples / "runs.json").read_bytes())
        points = parse_file((examples / "points.csv").read_bytes(), is_csv=True)
        ingest(self.db, runs)
        ingest(self.db, points)
        self.assertEqual(self.counts(), (2, 2, 192))
        self.assertFalse(self.db.execute("PRAGMA foreign_key_check").fetchall())

    def test_dry_run_and_raw_config(self):
        run = sample_run()
        payload = {"runs": [run], "points": [sample_point()]}
        expected = {"runs": 1, "scores": 1, "points": 1, "dry_run": True}
        self.assertEqual(ingest(self.db, payload, dry_run=True), expected)
        self.assertEqual(self.counts(), (0, 0, 0))
        ingest(self.db, payload)
        init_db(self.db)
        self.assertEqual(self.counts(), (1, 1, 1))
        row = self.db.execute("SELECT * FROM runs JOIN scores USING (run_id)").fetchone()
        self.assertEqual(json.loads(row["config_json"]), sample_run()["config"])
        self.assertEqual(row["assessment_kwh"], 0)
        self.assertIsNone(row["target_kwh"])
        self.assertEqual(row["template_name"], "unet_l1")
        self.rejected(payload, "runs[0].run_id", dry_run=True)

    def test_same_target_two_forecasts_and_local_month(self):
        ingest(self.db, {"runs": [sample_run()]})
        first = sample_point()
        second = sample_point(issue_time="2026-02-28T22:00:00+08:00")
        ingest(self.db, {"points": [first, second]})
        result = self.db.execute("SELECT day,lead_min FROM points ORDER BY lead_min").fetchall()
        self.assertEqual([tuple(r) for r in result], [("2026-03-01", 60), ("2026-03-01", 120)])
        duplicate = sample_point(target_time="2026-03-01T00:00:00+08:00")
        self.rejected({"points": [duplicate]}, "points[0].target_time")

    def test_counts_across_batches_and_invalid_rows(self):
        ingest(self.db, {"runs": [sample_run()]})
        missing = sample_point(is_valid=False, actual_kw=None, final_kw=None)
        ingest(self.db, {"points": [missing]})
        extra = dict(missing, target_time="2026-03-01T00:15:00+08:00")
        self.rejected({"points": [extra]}, "points[0].is_valid")
        items = [sample_point(target_time=f"2026-03-01T00:{minute}:00+08:00")
                 for minute in ("15", "30", "45")]
        self.rejected({"points": items}, "points[2].is_valid")
        ingest(self.db, {"points": items[:2]})
        self.assertEqual(self.counts(), (1, 1, 3))
        self.rejected({"points": items[2:]}, "points[0].is_valid")

    def test_bad_points_roll_back_runs_and_previous_points(self):
        for field, value in (
            ("issue_time", "2026-03-01T00:00:00"), ("target_time", "2026-02-28T16:30:01Z"),
            ("target_time", "2026-02-28T15:00:00Z"), ("target_time", "2026-04-01T00:00:00+08:00"),
            ("actual_kw", None), ("raw_kw", float("nan")), ("final_kw", "23"),
            ("lead_min", 59), ("is_valid", "false"), ("weather", 2),
        ):
            with self.subTest(field=field, value=value):
                first = sample_point(issue_time="2026-02-28T14:00:00Z")
                invalid = sample_point(**{field: value})
                self.rejected({"runs": [sample_run()], "points": [first, invalid]},
                              f"points[1].{field}")
                self.assertFalse(self.db.in_transaction)

    def test_reject_bad_config_and_scores(self):
        self.rejected({}, "$")
        self.rejected({"runs": [sample_run(), sample_run()]}, "runs[1].run_id")
        for month in ("2026-03-03", "2026-13-01", None):
            run = sample_run()
            run["config"]["test_months"] = [month]
            self.rejected({"runs": [run]}, "runs[0].config.test_months[0]")
        for key, value in (("month", "2026-01"), ("valid_n", 4), ("expected_n", True),
                           ("assessment_kwh", -1), ("sample_id", "")):
            run = sample_run()
            run["scores"][0][key] = value
            self.rejected({"runs": [run]}, f"runs[0].scores[0].{key}")

    def test_summary_only_and_failed_run(self):
        run = sample_run()
        run["scores"][0].update(month="overall", assessment_kwh=12570, target_kwh=33000)
        failed = dict(sample_run(), run_id="R02", status="timeout")
        del failed["scores"]
        ingest(self.db, {"runs": [run, failed]})
        self.assertEqual(self.counts(), (2, 1, 0))
        self.rejected({"points": [sample_point()]}, "points[0].target_time")

    def test_demo_and_local_isolation(self):
        for demo in (True, False):
            run_id = "demo_A" if demo else "real_B"
            ingest(self.db, {"runs": [dict(sample_run(), run_id=run_id)]}, is_demo=demo)
            item = sample_point(run_id=run_id)
            self.rejected({"points": [item]}, "points[0].run_id", is_demo=not demo)
            ingest(self.db, {"points": [item]}, is_demo=demo)

    def test_outer_transaction_survives_preview_and_error(self):
        self.db.execute("BEGIN")
        ingest(self.db, {"runs": [sample_run()]})
        ingest(self.db, {"points": [sample_point()]}, dry_run=True)
        self.rejected({"points": [sample_point(), sample_point()]}, "points[1].target_time")
        self.assertEqual(self.counts(), (1, 1, 0))
        self.assertTrue(self.db.in_transaction)
        self.db.rollback()
        self.assertEqual(self.counts(), (0, 0, 0))

    def test_file_parser_rejects_ambiguous_or_nonfinite_json(self):
        for raw in (b'{"runs":[],"runs":[]}', b'{"points":[{"actual_kw":NaN}]}'):
            with self.assertRaises(FormatError):
                parse_file(raw)
