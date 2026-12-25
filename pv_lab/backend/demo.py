"""可重复生成的演示数据。考核分为模拟输入，独立于用于诊断的功率曲线。"""
from __future__ import annotations

import calendar
import math
import sqlite3
from datetime import datetime, timedelta, timezone

MONTHS = ("2026-02", "2026-03", "2026-04")
LEADS = (15, 60, 120, 240)
CST = timezone(timedelta(hours=8))
BASE_KWH = (
    (10400, 12800, 11700),
    (15500, 16600, 15300),
    (19800, 17800, 16700),
    (9600, 10500, 13400),
    (22000, 23000, 20000),
)
GAINS_PCT = (
    (7.7, -14, 13.3),
    (5.2, 6.5, 8.4),
    (-2.8, 3.1, None),
    (3.5, -6.8, 2.2),
    (11.7, 4.9, -4.3),
)


def _scores(station: int, month: int):
    """与分析示例中的月度分数对应。None 表示从未运行，不填成零。"""
    a = BASE_KWH[station][month]
    gain = GAINS_PCT[station][month]
    b = None if gain is None else round(a * (1 - gain / 100))
    if station == 0:
        b = (9600, 14592, 10140)[month]
    return (
        a, b, a + 40 + 11 * station + 35 * month,
        None if b is None else b + 25 + 40 * station + 14 * month,
        round(a * (0.982 - 0.051 * math.sin(2 * station + month + 1))),
        round(a * (1.03 + 0.088 * math.cos(3 * station + month))),
    )


def _day(station: int, month: int, day: int, capacity: float, leads):
    """按目标时刻生成同一份实测，所有时效和方案共享。日间以容量比例建模。"""
    sin, cos, exp = math.sin, math.cos, math.exp
    special = station == 0 and month == 1 and day == 18
    u = 1 + station * 3.34 + month * 2.5 + day * 1.24
    center = 12.5 if special else 12.35 + sin(u) * 2.7
    shade = 49 if special else 8 + 15 * (1 + cos(u * 1.7))
    peak = 82 if special else 68 + 13 * cos(u * 0.7)
    weather = "多云" if shade >= 25 else "晴"
    scale = capacity / 100

    def kw(pct):
        return round(min(100, max(0, pct)) * scale, 3)

    for slot in range(96):
        t = slot / 4
        night = t <= 6 or t >= 18
        p = max(0, sin(math.pi * (t - 6) / 12)) ** 1.35 * peak
        offset = t - center
        actual = 0.0 if night else kw(p - shade * exp(-((offset / 0.62) ** 2)))
        for lead in leads:
            k = LEADS.index(lead)
            length = (0.2, 0.6, 1, 1.32)[k]
            if night:
                residual = kw((0.24 + 0.52 * (1 + sin(t * 2 + day))) * length)
                raw = (residual,) * 6
                final = (0.0, 0.0, residual, residual, 0.0, 0.0)
            else:
                err = ((0.22, 0.55, 1, 0.76)[k] if special else
                       0.18 + 0.20 * cos(u + k * 1.3) + 0.37 * length)
                a = (p - shade * (1 - 17 / 49 * length)
                     * exp(-(((offset - 0.15 * length) / (0.62 + 0.14 * length)) ** 2))
                     + 2 * length * sin(t * 3))
                b = (p - shade * (1 - 40 / 49 * err)
                     * exp(-(((offset - 0.6 * err) / (0.62 + 0.28 * err)) ** 2))
                     - 3 * err * cos(t * 2))
                low_lr = b * 0.55 + a * 0.45 + 1.6 * cos(t + u)
                tcn = (p - 0.72 * shade * exp(-(((offset + 0.35 * length) / 0.72) ** 2))
                       + 3.3 * length * cos(t * 2 + u))
                raw = final = kw(a), kw(b), kw(a), kw(b), kw(low_lr), kw(tcn)
            yield slot, lead, actual, raw, final, weather


# 中文名称与原型中的 A/B 选项一致。演示容量明确以 kW 计。
STATIONS = (("sd_feicheng", 20000), ("demo_b", 26000), ("demo_c", 35000),
            ("demo_d", 16000), ("demo_e", 42000))
# 模板 ID、显示名、模型、考核损失、夜间置零、学习率
TEMPLATES = (
    ("unet_l1", "Unet · L1", "Unet", False, True, 0.005),
    ("unet_assess", "Unet · 考核损失", "Unet", True, True, 0.005),
    ("unet_raw", "L1 · 不置零", "Unet", False, False, 0.005),
    ("assess_raw", "考核 · 不置零", "Unet", True, False, 0.005),
    ("unet_lr", "Unet · 低学习率", "Unet", True, True, 0.001),
    ("tcn_l1", "TCN · L1", "TCN", False, True, 0.005),
)
# 特意保留不同的样本集合，供前端演示不可比原因。
_INCOMPLETE = {(3, 2, 1), (4, 0, 5)}


def _run_id(s, j):
    return f"demo_{STATIONS[s][0]}_{TEMPLATES[j][0]}_42"


def _run(s, j):
    station, capacity = STATIONS[s]
    template, title, model, assess, zero, lr = TEMPLATES[j]
    run_id = _run_id(s, j)
    scores = []
    for m, month in enumerate(MONTHS):
        score = _scores(s, m)[j]
        if score is None:
            continue
        expected = calendar.monthrange(2026, m + 2)[1] * 96 * len(LEADS)
        missing = 6 if (s, m, j) in _INCOMPLETE else 0
        scores.append({
            "month": month,
            "rule_version": "demo-rule-v1",
            "protocol_id": "demo-15min-4leads",
            "split_id": f"demo-{station}-{month}-12m",
            "sample_id": f"demo-{station}-{month}-missing{missing}",
            "expected_n": expected,
            "valid_n": expected - missing,
            "assessment_kwh": score,
            # 用户配置未注明验收周期，不能把 33000 当作每月门槛。
            "target_kwh": None,
        })
    config = {
        "exp_id": "E20260907001" if (s, j) == (0, 1) else f"DEMO-{s + 1:02d}-{j + 1:02d}",
        "scenario": "pv_ultra_short",
        "station": station,
        "test_months": [score["month"] + "-01" for score in scores],
        "train_window_months": 12,
        "hyperparams": {
            "model": model, "train_epochs": 30, "loss": "l1loss",
            "batch_size": 128, "learning_rate": lr, "optimizer": "AdamW",
            "norm_method": "standard", "opt_kwargs": {"weight_decay": 0.001},
            "patience": 12, "validation": {"valid_size": 2016, "kfold": "false"},
            "seq_len": 192, "predict_mode": "TimeSeries", "model_init_level": 1,
        },
        "pv_optim": {"night_zero": zero, "use_assessment_loss": assess},
        "data_deal": 1,
        "install_capacity": capacity,
        "code_state": {"framework": "gate_a_baseline_20260907", "dirty": False},
        "data_state": {"original_data_path": f"demo/{station}", "files": 8760,
                       "bytes": 5730786961},
        "acceptance": {"metric": "assessment_kwh", "target": {"op": "<=", "value": 33000}},
        "budget": {"max_wall_seconds": 14400},
        "safety_contract": None,
        "created_by": "demo",
    }
    if model == "Unet":
        config["hyperparams"].update(image_size=6, feature_map_channels=[64, 128, 256])
    else:
        config["hyperparams"].update(kernel_size=3, channels=[32, 64, 128])
    return {
        "run_id": run_id,
        "template_id": template,
        "template_name": title,
        "seed": 42,
        "code_version": "gate_a_baseline_20260907",
        "data_version": f"demo-{station}-v1",
        "status": "ok",
        "wall_seconds": (4150, 4600, 4150, 4600, 4920, 2630)[j] + 120 * s,
        "config": config,
        "scores": scores,
    }


def _point_batches():
    """每个批次最多四天，控制初始化时的额外内存。"""
    batch = []
    limit = 4 * 96 * len(LEADS) * len(TEMPLATES)
    for s, (_, capacity) in enumerate(STATIONS):
        for m in range(len(MONTHS)):
            days = range(1, 32) if (s, m) == (0, 1) else (18, 19)
            run_ids = [(j, _run_id(s, j)) for j, score in enumerate(_scores(s, m))
                       if score is not None]
            day_points = 96 * len(LEADS) * len(run_ids)
            for day in days:
                if len(batch) + day_points > limit:
                    yield batch
                    batch = []
                start = datetime(2026, m + 2, day, tzinfo=CST)
                # 同一天的时刻字符串在时效、模板之间复用；起报可在上一个自然日。
                times = {i: (start + timedelta(minutes=i * 15)).isoformat()
                         for i in range(-16, 96)}
                for slot, lead, actual, raw, final, weather in _day(s, m, day, capacity, LEADS):
                    for j, run_id in run_ids:
                        valid = not ((s, m, j) in _INCOMPLETE and day == 18
                                     and lead == 120 and 46 <= slot < 52)
                        batch.append({
                            "run_id": run_id,
                            "issue_time": times[slot - lead // 15],
                            "target_time": times[slot],
                            "actual_kw": actual,
                            "raw_kw": raw[j] if valid else None,
                            "final_kw": final[j] if valid else None,
                            "is_valid": valid,
                            "quality_flag": "" if valid else "缺报",
                            "weather": weather,
                        })
    if batch:
        yield batch


def seed_demo(db: sqlite3.Connection) -> dict:
    """显式调用才加载。全批次同一事务，不覆盖已有数据，重复执行返回零增量。"""
    from .ingest import ingest

    counts = {"runs": 0, "scores": 0, "points": 0, "dry_run": False}
    nested = db.in_transaction
    db.execute("SAVEPOINT seed_demo" if nested else "BEGIN IMMEDIATE")
    try:
        if not db.execute("SELECT 1 FROM runs WHERE is_demo=1 LIMIT 1").fetchone():
            runs = [_run(s, j) for s in range(len(STATIONS)) for j in range(len(TEMPLATES))]
            counts.update(ingest(db, {"runs": runs}, is_demo=True))
            for batch in _point_batches():
                result = ingest(db, {"points": batch}, is_demo=True)
                counts["points"] += result["points"]
        db.execute("RELEASE SAVEPOINT seed_demo" if nested else "COMMIT")
    except BaseException:
        if nested:
            db.execute("ROLLBACK TO SAVEPOINT seed_demo")
            db.execute("RELEASE SAVEPOINT seed_demo")
        else:
            db.rollback()
        raise
    return counts
