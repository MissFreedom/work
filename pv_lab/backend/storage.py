"""SQLite 数据库的显式初始化。模块导入时不会创建或修改数据库。"""

import sqlite3


_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY NOT NULL,
    exp_id TEXT NOT NULL,
    station TEXT NOT NULL,
    scenario TEXT NOT NULL,
    template_id TEXT NOT NULL,
    template_name TEXT NOT NULL,
    seed INTEGER NOT NULL,
    code_version TEXT NOT NULL,
    data_version TEXT NOT NULL,
    config_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ok', 'failed', 'timeout')),
    wall_seconds REAL CHECK (wall_seconds >= 0),
    is_demo INTEGER NOT NULL CHECK (is_demo IN (0, 1))
);
CREATE INDEX IF NOT EXISTS runs_lookup
    ON runs(is_demo, scenario, station, template_id, seed);
CREATE INDEX IF NOT EXISTS runs_by_template
    ON runs(is_demo, template_id, station);

-- 整期与月度独立写入。缺省门槛表示此范围的验收条件尚未确认。
CREATE TABLE IF NOT EXISTS scores (
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    month TEXT NOT NULL CHECK (month = 'overall' OR month GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'),
    rule_version TEXT NOT NULL,
    protocol_id TEXT NOT NULL,
    split_id TEXT NOT NULL,
    sample_id TEXT NOT NULL,
    expected_n INTEGER NOT NULL CHECK (expected_n >= 0),
    valid_n INTEGER NOT NULL CHECK (valid_n BETWEEN 0 AND expected_n),
    assessment_kwh REAL CHECK (assessment_kwh >= 0),
    target_kwh REAL CHECK (target_kwh >= 0),
    PRIMARY KEY (run_id, month)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS scores_by_month ON scores(month, run_id);

-- 明细可后续分批追加，起报和目标联合去重，月份和日期按目标时刻归属。
CREATE TABLE IF NOT EXISTS points (
    run_id TEXT NOT NULL,
    month TEXT NOT NULL CHECK (month <> 'overall'),
    day TEXT NOT NULL CHECK (substr(day, 1, 7) = month AND length(day) = 10),
    issue_time INTEGER NOT NULL,
    target_time INTEGER NOT NULL,
    lead_min INTEGER NOT NULL CHECK (lead_min > 0 AND target_time - issue_time = 60 * lead_min),
    actual_kw REAL,
    raw_kw REAL,
    final_kw REAL,
    is_valid INTEGER NOT NULL CHECK (is_valid IN (0, 1)),
    quality_flag TEXT NOT NULL DEFAULT '',
    weather TEXT NOT NULL DEFAULT '',
    CHECK (is_valid = 0 OR (actual_kw IS NOT NULL AND final_kw IS NOT NULL)),
    FOREIGN KEY (run_id, month) REFERENCES scores(run_id, month),
    PRIMARY KEY (run_id, issue_time, target_time)
) WITHOUT ROWID;
CREATE INDEX IF NOT EXISTS points_by_day
    ON points(run_id, month, day, lead_min, target_time, is_valid);

CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY,
    created_at TEXT NOT NULL,
    context_json TEXT NOT NULL,
    title TEXT NOT NULL,
    hypothesis TEXT NOT NULL,
    next_action TEXT NOT NULL,
    state TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS notes_latest ON notes(created_at DESC, id DESC);
"""


def connect(path: str) -> sqlite3.Connection:
    """每个请求使用独立连接。调用者负责关闭连接。"""
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def init_db(db: sqlite3.Connection) -> None:
    """可重复初始化。直接逐句执行，避免 executescript 提交外层尚未完成的事务。"""
    if not db.in_transaction:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("PRAGMA journal_mode = WAL")
    db.execute("SAVEPOINT pv_schema")
    try:
        for statement in _SCHEMA.split(";"):
            if statement.strip():
                db.execute(statement)
    except BaseException:
        db.execute("ROLLBACK TO pv_schema")
        raise
    finally:
        db.execute("RELEASE pv_schema")
