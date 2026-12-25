"""实验配置、正式评分和逐点预测的共享导入入口。批次只追加，不覆盖历史结果。"""

import json
import math
import sqlite3
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    _LOCAL = ZoneInfo("Asia/Shanghai")
except ZoneInfoNotFoundError:  # 没有 IANA 时区数据库的系统按现代北京时间处理
    _LOCAL = timezone(timedelta(hours=8))


class ImportProblem(ValueError):
    """对外只返回字段路径和校验原因，不回传整条业务数据。"""

    def __init__(self, errors: list[dict[str, str]]):
        self.errors = errors
        super().__init__("；".join(f"{e['path']} {e['message']}" for e in errors))


def _fail(path, message):
    raise ImportProblem([{"path": path, "message": message}])


def _object(value, path):
    if not isinstance(value, dict):
        _fail(path, "应为 JSON 对象")
    return value


def _array(value, path):
    if not isinstance(value, list):
        _fail(path, "应为数组")
    return value


def _text(value, path, *, optional=False):
    if optional and value is None:
        return ""
    if not isinstance(value, str) or (not optional and not value.strip()):
        _fail(path, "应为字符串" if optional else "应为非空字符串")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        _fail(path, "包含无效 Unicode 字符")
    return value


def _integer(value, path, *, minimum=-(2**63)):
    if type(value) is not int or not minimum <= value < 2**63:
        _fail(path, "应为非负整数" if minimum == 0 else "应为 64 位整数")
    return value


def _number(value, path, *, nullable=False, nonnegative=False):
    if nullable and value is None:
        return None
    if type(value) not in (int, float):
        _fail(path, "应为数字" + ("或 null" if nullable else ""))
    try:
        number = float(value)
    except OverflowError:
        _fail(path, "数值超出范围")
    if not math.isfinite(number) or (nonnegative and number < 0):
        _fail(path, "应为有限非负数" if nonnegative else "应为有限数")
    return number


def _source(item, path, is_demo):
    # 来源只由调用者决定，客户端无法把明细挂到另一类数据上。
    if "is_demo" in item and item["is_demo"] is not is_demo:
        _fail(path + ".is_demo", "与当前导入数据源不一致")


def _months(config, path):
    items = _array(config.get("test_months"), path)
    if not items:
        _fail(path, "至少需要一个测试月")
    months = set()
    for i, item in enumerate(items):
        field = f"{path}[{i}]"
        try:
            d = date.fromisoformat(item)
        except (ValueError, TypeError):
            _fail(field, "测试月应为有效的 YYYY-MM-01")
        if item != d.isoformat() or d.day != 1:
            _fail(field, "测试月应为有效的 YYYY-MM-01")
        if item[:7] in months:
            _fail(field, "测试月份重复")
        months.add(item[:7])
    return months


def _run(db, item, path, is_demo):
    _object(item, path)
    _source(item, path, is_demo)
    run_id = _text(item.get("run_id"), path + ".run_id")
    template = _text(item.get("template_id"), path + ".template_id")
    status = item.get("status", "ok")
    if status not in ("ok", "failed", "timeout"):
        _fail(path + ".status", "仅允许 ok、failed 或 timeout")
    config = _object(item.get("config"), path + ".config")
    months = _months(config, path + ".config.test_months")
    try:
        raw = json.dumps(config, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        raw.encode("utf-8")
    except (ValueError, TypeError, RecursionError):
        _fail(path + ".config", "配置必须是可序列化的有限 JSON 数据")
    values = (
        run_id,
        _text(config.get("exp_id"), path + ".config.exp_id"),
        _text(config.get("station"), path + ".config.station"),
        _text(config.get("scenario"), path + ".config.scenario"),
        template,
        _text(item.get("template_name", template), path + ".template_name"),
        _integer(item.get("seed"), path + ".seed"),
        _text(item.get("code_version"), path + ".code_version"),
        _text(item.get("data_version"), path + ".data_version"),
        raw, status,
        _number(item.get("wall_seconds"), path + ".wall_seconds", nullable=True, nonnegative=True),
        int(is_demo),
    )
    scores = _array(item.get("scores", []), path + ".scores")
    if not scores and status == "ok":
        _fail(path + ".scores", "成功运行至少应有一条月度或整期评分")
    try:
        db.execute("""INSERT INTO runs
            (run_id,exp_id,station,scenario,template_id,template_name,seed,code_version,
             data_version,config_json,status,wall_seconds,is_demo)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""", values)
    except sqlite3.IntegrityError:
        _fail(path + ".run_id", "运行编号已存在，请使用新的编号")
    seen = set()
    for i, score in enumerate(scores):
        field = f"{path}.scores[{i}]"
        _object(score, field)
        month = _text(score.get("month"), field + ".month")
        if month != "overall" and month not in months:
            _fail(field + ".month", "应为配置中的测试月份 YYYY-MM 或 overall")
        if month in seen:
            _fail(field + ".month", "该运行的评分范围重复")
        seen.add(month)
        expected = _integer(score.get("expected_n"), field + ".expected_n", minimum=0)
        valid = _integer(score.get("valid_n"), field + ".valid_n", minimum=0)
        if valid > expected:
            _fail(field + ".valid_n", "有效点数不能大于应评点数")
        if status == "ok" and "assessment_kwh" not in score:
            _fail(field + ".assessment_kwh", "缺少正式评分，未知时请显式填写 null")
        db.execute("""INSERT INTO scores
            (run_id,month,rule_version,protocol_id,split_id,sample_id,expected_n,valid_n,
             assessment_kwh,target_kwh) VALUES (?,?,?,?,?,?,?,?,?,?)""", (
            run_id, month,
            _text(score.get("rule_version"), field + ".rule_version"),
            _text(score.get("protocol_id"), field + ".protocol_id"),
            _text(score.get("split_id"), field + ".split_id"),
            _text(score.get("sample_id"), field + ".sample_id"),
            expected, valid,
            _number(score.get("assessment_kwh"), field + ".assessment_kwh",
                    nullable=True, nonnegative=True),
            _number(score.get("target_kwh"), field + ".target_kwh",
                    nullable=True, nonnegative=True),
        ))
    return len(scores)


@lru_cache(maxsize=8192)
def _parse_time(value):
    dt = datetime.fromisoformat(value[:-1] + "+00:00" if value.endswith("Z") else value)
    if dt.tzinfo is None or dt.microsecond or dt.utcoffset().microseconds:
        raise ValueError
    return int(dt.timestamp()), dt.astimezone(_LOCAL).date().isoformat()


def _time(value, path):
    if isinstance(value, str):
        try:
            return _parse_time(value)
        except (ValueError, OverflowError, OSError):
            pass
    _fail(path, "应为精确到秒、带时区的 ISO 8601 时间，如 2026-03-01T09:00:00+08:00")


def _remaining(db, run_id, month, path, is_demo):
    row = db.execute("""SELECT s.expected_n,s.valid_n
        FROM runs r LEFT JOIN scores s ON s.run_id=r.run_id AND s.month=?
        WHERE r.run_id=? AND r.is_demo=?""", (month, run_id, int(is_demo))).fetchone()
    if row is None:
        _fail(path + ".run_id", "当前数据源中找不到该运行")
    expected, valid = row
    if expected is None:
        _fail(path + ".target_time", f"目标时刻归属 {month}，该运行缺少对应月度评分")
    n, ok = db.execute("""SELECT count(*),coalesce(sum(is_valid),0) FROM points
        WHERE run_id=? AND month=?""", (run_id, month)).fetchone()
    # 按 is_valid 索引。部分批次不能提前占用另一类样本的配额。
    return [expected - valid - (n - ok), valid - ok]


def _point(db, item, path, is_demo, remaining):
    _object(item, path)
    _source(item, path, is_demo)
    run_id = _text(item.get("run_id"), path + ".run_id")
    issue, _ = _time(item.get("issue_time"), path + ".issue_time")
    target, day = _time(item.get("target_time"), path + ".target_time")
    month = day[:7]
    lead, remainder = divmod(target - issue, 60)
    if lead <= 0 or remainder:
        _fail(path + ".target_time", "目标须晚于起报，间隔须为正整数分钟")
    for key, derived in (("month", month), ("day", day), ("lead_min", lead)):
        if key in item and (type(item[key]) is not type(derived) or item[key] != derived):
            _fail(path + "." + key, f"与时间推导值 {derived} 不一致")
    valid = item.get("is_valid", True)
    if type(valid) not in (int, bool) or valid not in (0, 1):
        _fail(path + ".is_valid", "应为布尔值或 0、1")
    valid = int(valid)
    key = (run_id, month)
    if key not in remaining:
        remaining[key] = _remaining(db, run_id, month, path, is_demo)
    values = (
        run_id, month, day, issue, target, lead,
        _number(item.get("actual_kw"), path + ".actual_kw", nullable=not valid),
        _number(item.get("raw_kw"), path + ".raw_kw", nullable=True),
        _number(item.get("final_kw"), path + ".final_kw", nullable=not valid),
        valid,
        _text(item.get("quality_flag"), path + ".quality_flag", optional=True),
        _text(item.get("weather"), path + ".weather", optional=True),
    )
    try:
        db.execute("""INSERT INTO points
            (run_id,month,day,issue_time,target_time,lead_min,actual_kw,raw_kw,final_kw,
             is_valid,quality_flag,weather) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""", values)
    except sqlite3.IntegrityError:
        _fail(path + ".target_time", "该运行下起报时刻与目标时刻组合重复")
    remaining[key][valid] -= 1
    if remaining[key][valid] < 0:
        limit = "valid_n" if valid else "expected_n - valid_n"
        _fail(path + ".is_valid", f"{month} 该类明细累计点数超过 {limit}")


def ingest(db: sqlite3.Connection, payload: dict, *, dry_run: bool = False,
           is_demo: bool = False) -> dict:
    """整批校验并追加。试导入执行相同校验后回滚，已有外层事务时仅管理本批保存点。"""
    _object(payload, "$")
    _source(payload, "$", is_demo)
    runs = _array(payload.get("runs", []), "runs")
    points = _array(payload.get("points", []), "points")
    if not runs and not points:
        _fail("$", "runs、points 至少一个数组非空")
    own = not db.in_transaction
    db.execute("BEGIN IMMEDIATE" if own else "SAVEPOINT pv_batch")
    try:
        count = 0
        remaining = {}
        errors = []
        for name, rows in (("runs", runs), ("points", points)):
            for i, item in enumerate(rows):
                path = f"{name}[{i}]"
                try:
                    if name == "runs":
                        count += _run(db, item, path, is_demo)
                    else:
                        _point(db, item, path, is_demo, remaining)
                except ImportProblem as err:
                    errors.extend(err.errors)
                    if len(errors) >= 30:
                        break
            # 运行有误时先修复运行，避免向用户报告误导性的明细级联错误。
            if errors:
                raise ImportProblem(errors)
        if own:
            db.execute("ROLLBACK" if dry_run else "COMMIT")
        else:
            if dry_run:
                db.execute("ROLLBACK TO pv_batch")
            db.execute("RELEASE pv_batch")
    except BaseException:
        if db.in_transaction:
            if own:
                db.execute("ROLLBACK")
            else:
                db.execute("ROLLBACK TO pv_batch")
                db.execute("RELEASE pv_batch")
        raise
    return {"runs": len(runs), "scores": count, "points": len(points), "dry_run": dry_run}
