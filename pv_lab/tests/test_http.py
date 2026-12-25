"""用独立临时数据库验证真实 HTTP 路由与请求体解析，不启动网络监听。"""

from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import create_app


API = "/api/v1"
FILTER = {"scenario": "pv_ultra_short", "station": "sample_feicheng", "month": "2026-03"}
PAIR = {"a_run": "sample_202603_0", "b_run": "sample_202603_1", "month": "2026-03"}


class TestHTTP(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        folder = stack.enter_context(TemporaryDirectory())
        app = create_app(path=Path(folder) / "test.sqlite3")
        self.client = stack.enter_context(TestClient(app))
        self.runs = self.client.get("/examples/runs.json").json()

    def get(self, endpoint, **params):
        response = self.client.get(API + endpoint, params=params)
        self.assertEqual(response.status_code, 200, response.text[:300])
        return response.json()

    def upload(self, status=200, **options):
        response = self.client.post(API + "/imports", **options)
        self.assertEqual(response.status_code, status, response.text[:300])
        return response.json()

    def test_preview_and_two_step_json_import(self):
        preview = self.upload(json=self.runs, params={"dry_run": True})
        self.assertEqual(preview, {"dry_run": True, "runs": 2, "scores": 2, "points": 0})
        self.assertEqual(self.get("/health")["local_runs"], 0)
        self.assertEqual(self.upload(json=self.runs)["runs"], 2)
        self.assertEqual(self.get("/health")["local_runs"], 2)
        self.assertEqual(self.get("/slices", **PAIR)["paired_n"], 0)
        payload = {"points": [
            {"run_id": run, "issue_time": "2026-03-18T10:30:00+08:00",
             "target_time": "2026-03-18T12:30:00+08:00", "actual_kw": 500,
             "final_kw": value}
            for run, value in [(PAIR["a_run"], 540), (PAIR["b_run"], 480)]
        ]}
        self.assertEqual(self.upload(json=payload)["points"], 2)
        slices = self.get("/slices", **PAIR)
        self.assertEqual((slices["paired_n"], slices["expected_n"]), (1, 96))
        self.assertEqual(slices["rows"][0]["mae_saved"], 20)
        error = self.upload(422, json=payload)
        self.assertEqual(error["errors"][0]["path"], "points[0].target_time")
        self.assertEqual(self.get("/slices", **PAIR)["paired_n"], 1)

    def test_csv_analytics_and_catalog(self):
        self.upload(json=self.runs)
        csv_file = self.client.get("/examples/points.csv").content
        csv_options = {"content": csv_file, "headers": {"Content-Type": "text/csv; charset=utf-8"}}
        self.assertEqual(self.upload(params={"dry_run": True}, **csv_options)["points"], 192)
        self.assertEqual(self.get("/slices", **PAIR)["paired_n"], 0)
        self.assertEqual(self.upload(**csv_options)["points"], 192)
        self.assertEqual(self.get("/catalog")["stations"], [FILTER["station"]])
        self.assertEqual(self.get("/catalog", demo=True)["stations"], [])
        runs = self.get("/runs", **FILTER)["runs"]
        self.assertEqual({r["run_id"] for r in runs}, {PAIR["a_run"], PAIR["b_run"]})
        cell, = self.get("/matrix", **FILTER, a="unet_l1", b="unet_assess")["cells"]
        self.assertEqual(cell["status"], "ok")
        self.assertAlmostEqual(cell["gain"], 130 / 1050)
        self.assertIsNone(cell["passed"])
        effect, = self.get("/effects", **FILTER, a="unet_l1")["effects"]
        self.assertEqual((effect["wins"], effect["comparable"]), (1, 1))
        bucket, = self.get("/slices", **PAIR)["rows"]
        self.assertEqual((bucket["day"], bucket["lead_min"], bucket["n"]), ("2026-03-18", 120, 96))
        points = self.get("/replay", **PAIR, day=bucket["day"], lead_min=bucket["lead_min"])["points"]
        self.assertEqual(len(points), 96)
        item = points[0]
        delta = datetime.fromisoformat(item["target_time"]) - datetime.fromisoformat(item["issue_time"])
        self.assertEqual(delta.total_seconds(), 120 * 60)

    def test_rejected_imports_are_atomic(self):
        self.upload(415, content=b"bad", headers={"Content-Type": "text/plain"})
        self.upload(422, content=b'{"runs":', headers={"Content-Type": "application/json"})
        self.upload(422, content=b"bad,header", headers={"Content-Type": "text/csv"})
        with patch("backend.app.MAX_BYTES", 8):
            self.upload(413, json=self.runs)
        invalid = {**self.runs, "points": [{"run_id": PAIR["a_run"], "issue_time": "bad"}]}
        failed = self.upload(422, json=invalid)
        self.assertEqual(failed["errors"][0]["path"], "points[0].issue_time")
        self.assertEqual(self.get("/health")["local_runs"], 0)

    def test_invalid_queries(self):
        self.assertEqual(self.client.get(API + "/slices", params=PAIR).status_code, 404)
        self.upload(json=self.runs)
        for path, params in [
            ("/matrix", dict(FILTER, a="unet_l1", b="unet_l1")),
            ("/replay", dict(PAIR, day="2026-03-01", lead_min=0)),
            ("/replay", dict(PAIR, day="2026-02-01", lead_min=120)),
            ("/slices", dict(PAIR, month="overall")),
        ]:
            with self.subTest(path=path, params=params):
                self.assertEqual(self.client.get(API + path, params=params).status_code, 422)

    def test_note_snapshot_and_status(self):
        self.upload(json=self.runs)
        context = dict(FILTER, **PAIR, demo=False, day="2026-03-18", lead_min=120)
        body = {"title": "正午误差", "hypothesis": "气象输入滞后",
                "next_action": "核对气象输入实际到达时间", "context": context}
        url = API + "/notes"
        for demo in (2, "false", None):
            invalid = dict(body, context=dict(context, demo=demo))
            self.assertEqual(self.client.post(url, json=invalid).status_code, 422)
        response = self.client.post(url, json=body)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["state"], "待验证")
        note_url = f"{url}/{response.json()['id']}"
        self.assertEqual(self.client.patch(note_url, json={"state": "无效"}).status_code, 422)
        self.assertEqual(self.client.patch(url + "/999", json={"state": "已排除"}).status_code, 404)
        self.assertEqual(self.client.patch(note_url, json={"state": "验证中"}).status_code, 200)
        saved, = self.get("/notes")["notes"]
        self.assertEqual(saved["state"], "验证中")
        self.assertEqual(saved["context"], context)
        self.assertEqual(self.get("/notes", demo=True)["notes"], [])
        other = dict(body, context=dict(context, demo=1))
        self.assertEqual(self.client.post(url, json=other).status_code, 201)
        self.assertIs(self.get("/notes", demo=True)["notes"][0]["context"]["demo"], True)
