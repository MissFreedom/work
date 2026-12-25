"""光伏实验的只读分析。

业务评分来自 scores，逐点误差来自 points，两者不能互相换算。所有改善值的
方向为基线 A 减候选 B。汇总和明细分别按实验数据源隔离。
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
import json
from statistics import fmean

_LOCAL = timezone(timedelta(hours=8))
_OVERALL = "overall"

# 每个分数只读取一次，不在站月循环中请求数据库或扫描逐点表。
_SELECT = """
    SELECT r.run_id, r.station, r.scenario, r.template_id, r.seed, r.is_demo,
           r.status, r.code_version, r.data_version, s.month, s.rule_version,
           s.protocol_id, s.split_id, s.sample_id, s.expected_n, s.valid_n,
           s.assessment_kwh, s.target_kwh,
           CASE WHEN s.month='overall' THEN r.config_json END AS period_config
      FROM runs r JOIN scores s ON r.run_id=s.run_id
"""

_MATCH = (
    ("rule_version", "考核规则版本"),
    ("protocol_id", "评估协议"),
    ("code_version", "代码版本"),
    ("data_version", "数据版本"),
    ("split_id", "训练与测试切分"),
    ("expected_n", "应评点数"),
)


def _month(value):
    try:
        day = date.fromisoformat(value + "-01")
        if day.isoformat()[:-3] == value:
            return value
    except (TypeError, ValueError):
        pass
    raise ValueError("测试月须为 YYYY-MM，时段分析和回放不支持整期分数")


def _period(row):
    """整期的月集合由原配置给出，与是否上传过各月独立评分无关。"""
    try:
        months = json.loads(row["period_config"])["test_months"]
        if isinstance(months, list) and months and all(
            isinstance(m, str) and len(m) == 10 and m.endswith("-01") for m in months
        ):
            if len(set(months)) == len(months):
                return tuple(sorted(_month(m[:7]) for m in months))
    except (KeyError, ValueError, TypeError):
        pass
    return None


def _problem(rows):
    """已锁定模板和种子之后，检查两个方案、所有种子的评估条件。"""
    if len({r["is_demo"] for r in rows}) != 1:
        return "模拟与真实数据不能混用"
    if len({(r["scenario"], r["station"], r["month"]) for r in rows}) != 1:
        return "场站、场景或测试月不同"
    if rows[0]["month"] == _OVERALL:
        periods = {_period(r) for r in rows}
        if None in periods or len(periods) != 1:
            return "整期测试月份集合缺失或不一致"
    for r in rows:
        if r["status"] != "ok":
            status = {"failed": "运行失败", "timeout": "运行超时"}.get(r["status"], "尚未完成")
            return f'{r["run_id"]} {status}'
        if r["assessment_kwh"] is None:
            return "缺少正式考核分数"
    for key, label in _MATCH:
        values = {r[key] for r in rows}
        if len(values) != 1 or None in values or "" in values:
            return f"{label}缺失或不一致"
    if rows[0]["expected_n"] <= 0:
        return "无应评样本"
    if any(r["valid_n"] != r["expected_n"] for r in rows):
        return "有效样本覆盖不完整"
    sample_ids = {r["sample_id"] for r in rows}
    if not all(sample_ids) or len(sample_ids) != 1:
        return "有效样本指纹缺失或不一致"
    return ""


def _mean_score(rows):
    if not rows or len({r["seed"] for r in rows}) != len(rows):
        return None
    if any(r["status"] != "ok" or r["assessment_kwh"] is None for r in rows):
        return None
    return fmean(r["assessment_kwh"] for r in rows)


def _cell(station, month, left, right):
    rows = [*left, *right]
    av, bv = _mean_score(left), _mean_score(right)
    coverage = None
    if left and right and all(r["expected_n"] and r["valid_n"] is not None for r in rows):
        coverage = min(r["valid_n"] / r["expected_n"] for r in rows)
    result = {
        "station": station, "month": month, "status": "blocked", "reason": "",
        "a_kwh": av, "b_kwh": bv, "saved_kwh": None, "gain": None,
        "coverage": coverage, "pairs": [], "target_kwh": None, "passed": None,
    }
    if not left or not right:
        missing = "基线和候选" if not rows else ("基线" if not left else "候选")
        result.update(status="missing", reason=f"{missing}缺少该周期的运行或评分记录")
        return result

    by_a = {r["seed"]: r for r in left}
    by_b = {r["seed"]: r for r in right}
    if None in by_a or None in by_b:
        result["reason"] = "缺少随机种子"
    elif len(by_a) != len(left) or len(by_b) != len(right):
        result["reason"] = "同一模板和种子存在重复运行，无法唯一配对"
    elif by_a.keys() != by_b.keys():
        result["reason"] = "两侧随机种子集合不一致"
    else:
        result["reason"] = _problem(rows)
    if result["reason"]:
        return result

    saved = av - bv
    targets = {r["target_kwh"] for r in rows}
    threshold = targets.pop() if len(targets) == 1 else None
    result.update(
        status="ok", saved_kwh=saved, gain=saved / av if av else None,
        target_kwh=threshold,
        passed=None if threshold is None else all(r["assessment_kwh"] <= threshold for r in right),
        pairs=[{"seed": seed, "a_run": by_a[seed]["run_id"], "b_run": by_b[seed]["run_id"]}
               for seed in sorted(by_a)],
    )
    return result


def _load(db, scenario, demo, stations, months, templates=None, monthly_only=False):
    """构造共有站点和月份坐标，保留整行缺跑的模板。列表过滤采用绑定变量。"""
    if demo not in (0, 1):
        raise ValueError("未知数据源")
    station_ids = list(dict.fromkeys(stations)) if stations is not None else [
        r[0] for r in db.execute(
            "SELECT DISTINCT station FROM runs WHERE scenario=? AND is_demo=? ORDER BY station",
            (scenario, demo),
        )
    ]
    periods = list(dict.fromkeys(months)) if months is not None else [
        r[0] for r in db.execute(
            """SELECT DISTINCT s.month FROM runs r JOIN scores s ON s.run_id=r.run_id
               WHERE r.scenario=? AND r.is_demo=? ORDER BY s.month""", (scenario, demo)
        ) if not monthly_only or r[0] != _OVERALL
    ]
    for period in periods:
        if period != _OVERALL:
            _month(period)

    grouped = defaultdict(list)
    if not periods or not station_ids:
        return station_ids, periods, grouped
    sql = _SELECT + " WHERE r.scenario=? AND r.is_demo=?"
    params = [scenario, demo]
    for column, values in (("r.template_id", templates), ("r.station", station_ids if stations is not None else None),
                           ("s.month", periods if months is not None else None)):
        if values is not None:
            sql += f" AND {column} IN ({','.join('?' for _ in values)})"
            params.extend(values)
    if monthly_only:
        sql += " AND s.month<>'overall'"
    for row in db.execute(sql, params):
        grouped[row["template_id"], row["station"], row["month"]].append(row)

    # 失败运行可以没有 scores 行。按原配置补上已计划的月度尝试，防止只比较
    # 成功的种子。没有整期评分行时无法推定曾计划整期评分。
    failed = db.execute(
        """SELECT run_id, station, template_id, seed, status, config_json AS period_config
           FROM runs r WHERE scenario=? AND is_demo=? AND status IN ('failed','timeout')
           AND NOT EXISTS (SELECT 1 FROM scores s WHERE s.run_id=r.run_id)""",
        (scenario, demo),
    )
    selected = set(station_ids)
    for row in failed:
        if row["station"] not in selected or (templates and row["template_id"] not in templates):
            continue
        for month in set(_period(row) or ()).intersection(periods):
            key = row["template_id"], row["station"], month
            grouped[key].append(dict(row, month=month, is_demo=demo, scenario=scenario,
                                     assessment_kwh=None, expected_n=None))
    return station_ids, periods, grouped


def _cells(grouped, station_ids, periods, a, b):
    for station in station_ids:
        for month in periods:
            yield _cell(station, month, grouped.get((a, station, month), ()),
                        grouped.get((b, station, month), ()))


def matrix(db, scenario, a, b, demo, stations=None, months=None):
    """按站月取同一组种子的均分。正式验收按候选每次运行分别判断。"""
    if a == b:
        raise ValueError("请为基线与候选选择不同的配置模板")
    ids, periods, grouped = _load(db, scenario, demo, stations, months, templates=(a, b))
    return {"cells": list(_cells(grouped, ids, periods, a, b))}


def effects(db, scenario, a, demo, stations=None, months=None):
    """逐候选计算可比站月等权结果，每行显示独立的分母。"""
    if months and _OVERALL in months and len(set(months)) > 1:
        raise ValueError("不能把整期与月度结果混合统计")
    ids, periods, grouped = _load(db, scenario, demo, stations, months, monthly_only=months is None)
    candidates = db.execute(
        """SELECT template_id, min(template_name) AS template_name FROM runs
           WHERE scenario=? AND is_demo=? AND template_id<>?
           GROUP BY template_id ORDER BY template_id""", (scenario, demo, a)
    )
    output = []
    for template, name in candidates:
        comparable = [c for c in _cells(grouped, ids, periods, a, template) if c["status"] == "ok"]
        gains = [c["gain"] for c in comparable if c["gain"] is not None]
        savings = [c["saved_kwh"] for c in comparable]
        output.append({
            "template_id": template, "template_name": name, "planned": len(ids) * len(periods),
            "comparable": len(comparable), "wins": sum(x > 0 for x in savings),
            "losses": sum(x < 0 for x in savings), "ties": sum(x == 0 for x in savings),
            "mean_gain": fmean(gains) if gains else None,
            "saved_kwh": fmean(savings) if savings else None,
        })
    return {"effects": output}


def _validate_pair(db, a_run, b_run, month):
    _month(month)
    if a_run == b_run:
        raise ValueError("基线与候选不能是同一次运行")
    rows = db.execute(_SELECT + " WHERE r.run_id IN (?,?) AND s.month=?", (a_run, b_run, month)).fetchall()
    if len(rows) != 2:
        raise LookupError("找不到所选运行在该月的两份评分记录")
    if rows[0]["template_id"] == rows[1]["template_id"]:
        raise ValueError("请选择两个不同的配置模板")
    if rows[0]["seed"] is None or rows[0]["seed"] != rows[1]["seed"]:
        raise ValueError("随机种子缺失或不一致")
    error = _problem(rows)
    if error:
        raise ValueError(error)
    return rows[0]["expected_n"]


# 以完整的预测键连接，避免同一目标时刻的不同起报相互串配。实测值在聚合时
# 单独核验，不能直接在 JOIN 中过滤掉标签冲突，掩盖数据错位。
_POINTS = """
    FROM points a JOIN points b
       ON b.issue_time=a.issue_time AND b.target_time=a.target_time
      AND b.lead_min=a.lead_min AND b.month=a.month AND b.day=a.day
    WHERE a.run_id=? AND b.run_id=? AND a.month=? AND a.is_valid=1 AND b.is_valid=1
"""
_MISMATCH = "a.actual_kw IS NULL OR b.actual_kw IS NULL OR a.actual_kw<>b.actual_kw"
_CONFLICT = "相同起报和目标时刻的实测功率不一致，请核查实测版本"


def slices(db, a_run, b_run, month):
    """日 × 提前量的共同有效点统计，n 为已导入并能配对的数量。"""
    expected = _validate_pair(db, a_run, b_run, month)
    query = f"""
        SELECT a.day AS day, a.lead_min AS lead_min, count(*) AS n,
               avg(abs(a.final_kw-a.actual_kw)) AS mae_a,
               avg(abs(b.final_kw-b.actual_kw)) AS mae_b,
               avg(b.final_kw-b.actual_kw) AS bias_b,
               max({_MISMATCH}) AS mismatch
        {_POINTS}
        GROUP BY a.day, a.lead_min ORDER BY a.day, a.lead_min
    """
    rows = []
    for rec in db.execute(query, (a_run, b_run, month)):
        item = dict(rec)
        if item.pop("mismatch"):
            raise ValueError(_CONFLICT)
        item["mae_saved"] = item["mae_a"] - item["mae_b"]
        rows.append(item)
    return {"rows": rows, "expected_n": expected, "paired_n": sum(item["n"] for item in rows)}


def replay(db, a_run, b_run, month, day, lead_min):
    """固定提前量的逐点滚动回放。仅返回所选站点本地日期内真实存在的配对。"""
    _validate_pair(db, a_run, b_run, month)
    try:
        valid_day = day == date.fromisoformat(day).isoformat() and day[:7] == month
    except (TypeError, ValueError):
        valid_day = False
    if not valid_day:
        raise ValueError("回放日期须为所选测试月中的 YYYY-MM-DD")
    if type(lead_min) is not int or not 0 < lead_min < 2**63:
        raise ValueError("预测提前量须为正整数分钟")
    query = f"""
        SELECT a.issue_time AS issue_time, a.target_time AS target_time,
               a.actual_kw AS actual_kw, a.final_kw AS a_kw, b.final_kw AS b_kw,
               a.raw_kw AS a_raw_kw, b.raw_kw AS b_raw_kw,
               a.quality_flag AS quality_a, b.quality_flag AS quality_b,
               coalesce(nullif(a.weather,''), b.weather, '') AS weather,
               ({_MISMATCH}) AS mismatch
        {_POINTS} AND a.day=? AND a.lead_min=? ORDER BY a.target_time
    """
    points = []
    for rec in db.execute(query, (a_run, b_run, month, day, lead_min)):
        item = dict(rec)
        if item.pop("mismatch"):
            raise ValueError(_CONFLICT)
        for key in ("issue_time", "target_time"):
            item[key] = datetime.fromtimestamp(item[key], tz=_LOCAL).isoformat()
        points.append(item)
    return {"points": points}
