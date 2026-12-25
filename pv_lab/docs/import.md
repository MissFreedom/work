# 实验数据导入指南

实验结果可通过 HTTP 接口、前端导入页或命令行写入。三者使用同一批次校验逻辑。下文中的命令从工程根目录执行，服务地址按默认的 `http://127.0.0.1:8000` 编写。

## 1. 选择导入方式

| 已有数据 | 建议提交 | 可用功能 |
|---|---|---|
| 实验配置和正式评分 | JSON 的 `runs` 数组，评分放在每条运行的 `scores` 内 | 运行列表、站月矩阵、配置和收益比较 |
| 上述结果及逐点预测 | 同一 JSON 同时包含 `runs` 和 `points` | 整批提交后可查看配对时段和曲线 |
| 已有月度评分，后来拿到预测明细 | CSV 或只有 `points` 的 JSON | 逐批补充曲线，按已导入的共同有效点诊断 |
| 只有整期得分 | 在 `scores` 中使用 `"month":"overall"` | 整期比较。若还要回放，首次写入运行时就应提供对应月度记录 |
| 只有配置，没有实际得分 | 先由评估程序导出结果 | 单独的配置不能计算正式考核电量 |

运行和评分只追加。提交新运行时请一次列出该运行计划保留的全部评分范围。接口仅支持后续追加**逐点明细**，不提供对既有运行补写评分或覆盖配置的操作。尚未确定评分字段时建议先做试导入。

## 2. 在独立数据库中跑通样例

先按 README 安装项目依赖。启动如下服务，使用新的数据库路径，避免把练习数据放进生产结果库。

```bash
python run.py --db data/tutorial.sqlite3
```

另开终端，进入同一工程根目录。接口直接接收文件内容，不使用 multipart。下面的命令适用于 Bash。

```bash
API=http://127.0.0.1:8000/api/v1

curl -fsS "$API/health"

# 先校验两次运行及其分数，再提交。dry_run 省略时默认为 false。
curl -sS -H 'Content-Type: application/json' \
  --data-binary @examples/runs.json "$API/imports?dry_run=true"
curl -sS -H 'Content-Type: application/json' \
  --data-binary @examples/runs.json "$API/imports?dry_run=false"

# 上一步真正提交后，才可以单独校验或追加引用这些运行的 CSV。
curl -sS -H 'Content-Type: text/csv' \
  --data-binary @examples/points.csv "$API/imports?dry_run=true"
curl -sS -H 'Content-Type: text/csv' \
  --data-binary @examples/points.csv "$API/imports?dry_run=false"
```

检查每个响应的成功计数后再执行下一步。正式提交 JSON 返回 `{"runs":2,"scores":2,"points":0,"dry_run":false}`，CSV 返回 `{"runs":0,"scores":0,"points":192,"dry_run":false}`。样例为两组模拟预测，每组 96 个目标点，只覆盖 2026 年 3 月 18 日，提前 120 分钟。该样例的应评范围就这一天。

也可在一个新的库中直接导入 `examples/sample.json`，它合并了同一组 JSON 与 CSV 数据。**两种方式任选一种**，重复导入相同运行会报错。

- `examples/config.json` 保留肥城的配置示例，嵌入 `runs[].config` 使用。路径仅作为元数据保存，服务不会去打开其中的原始目录。
- `examples/make_sample.py` 在示例配置上生成两组对照，运行它会重写同目录的三个样例数据文件。
- 接口导入的数据进入本地数据源，查询时用 `demo=false`。通过 `--demo` 初始化的数据单独标记，不能通过本接口为演示运行追加明细。
- 数据库内的运行编号全局唯一。真实运行建议使用组织约定的命名空间，避免与工程预置的 `demo_` 或样例 `sample_` 编号冲突。

### 核对站月和回放

```bash
curl -fsS "$API/catalog?demo=false"
curl -fsS "$API/matrix?scenario=pv_ultra_short&a=unet_l1&b=unet_assess&station=sample_feicheng&month=2026-03"
curl -fsS "$API/slices?a_run=sample_202603_0&b_run=sample_202603_1&month=2026-03"
curl -fsS "$API/replay?a_run=sample_202603_0&b_run=sample_202603_1&month=2026-03&day=2026-03-18&lead_min=120"
```

验收时检查矩阵的 `status` 为 `ok`，基线 1,050 kWh，候选 920 kWh，节省 130 kWh，`gain` 约为 0.12381。时段统计的 `paired_n` 应为 96，回放应返回 96 组配对点。若只导入了运行与评分，矩阵仍可比较，曲线暂时为空。

## 3. HTTP 请求格式

`POST /api/v1/imports?dry_run=true|false`。文件用 UTF-8，可带 BOM。请求体上限 32 MiB，每批最多 100,000 条预测明细，两个限制同时生效。较大的文件请按运行和目标日期分批。

### JSON 运行与评分

顶层仅允许 `runs` 和 `points`，至少一个数组非空。单批中先写运行和评分，再处理所引用的预测点。以下是独立的结构示意，实际接入时替换为真实版本、清单标识和数值。

```json
{
  "runs": [
    {
      "run_id": "example_fc_202603_s42",
      "template_id": "unet_assess_v1",
      "template_name": "Unet · 考核损失",
      "seed": 42,
      "code_version": "example-build-01",
      "data_version": "example-fc-data-01",
      "status": "ok",
      "wall_seconds": 1450,
      "config": {
        "exp_id": "EXAMPLE-FC-01",
        "scenario": "pv_ultra_short",
        "station": "sd_feicheng",
        "test_months": ["2026-03-01"],
        "hyperparams": {"model": "Unet", "learning_rate": 0.005},
        "pv_optim": {"night_zero": true, "use_assessment_loss": true}
      },
      "scores": [
        {
          "month": "2026-03",
          "rule_version": "example-rule-01",
          "protocol_id": "example-15min-120",
          "split_id": "example-fc-202603-split",
          "sample_id": "example-fc-202603-mask",
          "expected_n": 2976,
          "valid_n": 2976,
          "assessment_kwh": 14592,
          "target_kwh": null
        }
      ]
    }
  ]
}
```

| 字段 | 类型及约定 |
|---|---|
| `run_id` | 必填字符串。唯一标识一次具体运行。每次独立重训、重跑或更换随机种子都应有独立编号 |
| `template_id` / `template_name` | 跨站复用的配置模板编号必填，显示名可省略，默认使用编号。模型、算子组合或关键超参变化应使用新模板编号 |
| `seed` | 必填整数。同一站月内，基线与候选的种子集合应相同 |
| `code_version` / `data_version` | 必填字符串。分别标识实际代码快照及当前场站的输入和标签快照 |
| `config` | 必填对象。保留原始配置，至少含 `exp_id`、`scenario`、`station` 及无重复的 `test_months` 数组。月份采用 `YYYY-MM-01` |
| `status` / `wall_seconds` | 状态默认为 `ok`，也可用 `failed` 或 `timeout`。耗时使用非负秒数，可省略 |
| `scores` | 成功运行至少一条，失败运行可省略。需要让失败原因出现在某个月的矩阵中时，保留该月评分记录并将得分设为 `null` |
| `scores[].month` | `YYYY-MM` 必须属于配置测试月，或者使用 `overall` 表示整个测试期。一个运行的同一范围只能出现一次 |
| `rule_version` / `protocol_id` | 分别标识评分规则及评估协议。协议应含时区、时步、提前量、权重与缺报处理 |
| `split_id` / `sample_id` | 标识训练与评估切分，以及实际参评样本清单。两者均由上游生成并提交 |
| `expected_n` / `valid_n` | 应评和有效点数，均为非负整数，后者不得超过前者。应评数应按协议排除正式豁免点 |
| `assessment_kwh` | 正式评分器的非负考核电量。成功运行必须显式提供该键，未知可填 `null`，此时无法进行严格比较 |
| `target_kwh` | 对本条评分适用的门槛。可省略或填 `null`。例如 33,000 的适用周期未确定时，不要按月填入 |

`overall` 应使用正式评分器独立计算的结果。接口不会把月度分数相加，也不会把配置中的验收门槛自动应用到所有月份。只有整期评分、同时需要曲线时，可以在首次提交时一并提供各月的元数据和 `assessment_kwh: null`，但这些月份不会开放严格对照和配对回放。若要直接回放，请先备齐双方月度得分与可比条件。

### CSV 或 JSON 预测明细

CSV 只承载逐点数据。下例可与上文独立运行结构配套使用。

```csv
run_id,issue_time,target_time,actual_kw,raw_kw,final_kw,is_valid,quality_flag,weather
example_fc_202603_s42,2026-03-18T10:30:00+08:00,2026-03-18T12:30:00+08:00,6410.873,14462.027,14462.027,true,,多云
```

- 必需列为 `run_id`、`issue_time`、`target_time`、`actual_kw`、`final_kw`。可选列为 `raw_kw`、`is_valid`、`quality_flag`、`weather`。不要添加其它 CSV 列或重复表头。
- 使用带时区的 ISO 8601 时间，精确到秒，支持 `Z` 或 `+08:00` 等偏移。提前量由两者相减得到，必须为正整数分钟。按目标时间所在的北京时间日期和月份入库，跨月起报也按此规则处理。
- 功率单位为 kW。实测值与最终预测在有效点上必填，原始预测可空。不要把 MW 数值直接写入 kW 字段。非有限数值不被接受。
- 缺省 `is_valid` 时按有效点处理。若存在这列，使用 `true`、`false`、`1` 或 `0`。无效点允许缺失实测或最终预测，可在 `quality_flag` 记录原因。CSV 中空数值留空，JSON 中用 `null`。
- 每行通过运行编号关联到该目标月份的评分记录。相同运行内，起报时刻与目标时刻的组合必须唯一。同一目标时刻的多个预测提前量应各自保留。
- JSON 格式可以用 `{"points":[...]}`，每个对象的键名与 CSV 相同，数值使用原生数字。若还提交 `month`、`day`、`lead_min`，必须与时间推导值一致。
- 允许先导入部分明细。累计有效行数不得超过该月 `valid_n`，累计无效行数不得超过 `expected_n - valid_n`。分批导入不能重复发送首尾相同的边界记录。

## 4. 接入已有实验流水线

下例只使用 Python 标准库。从工程根目录运行，使用独立数据库时可先执行完整样例的试导入。也可把 `payload` 换成现有训练程序输出的字典。

```python
import json
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

API = "http://127.0.0.1:8000/api/v1"

def submit(payload, *, dry_run=True):
    data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
    req = Request(
        f"{API}/imports?dry_run={str(dry_run).lower()}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=60) as response:
            return json.load(response)
    except HTTPError as exc:
        print(exc.code, exc.read().decode("utf-8"))
        raise

payload = json.loads(Path("examples/sample.json").read_text(encoding="utf-8"))
print(submit(payload))
# 核对预览计数后，对同一份数据执行下行即可正式提交。
# print(submit(payload, dry_run=False))
```

无须 HTTP 服务的批处理也可以使用命令行。下例使用另一份独立的数据库。

```bash
python import_data.py examples/sample.json --db data/offline.sqlite3 --dry-run
python import_data.py examples/sample.json --db data/offline.sqlite3
```

### 保护可比性

1. 由上游在评分完成后冻结本次输入、标签、切分和有效样本清单。建议按场站、起报时间、目标时间、提前量排序，统一时间、容量及功率单位，把实测版本、掩码和权重一起纳入样本指纹。预测值和实验编号无需纳入样本指纹。
2. 只有评估条件相同才可复用相同指纹。接口会核对提供的标识符，不会从部分明细推断整个样本集合。不要用文件数量、总字节数或统一占位符替代真实版本。
3. 同一数据源、场景、站点、月份、模板和种子只保留一条参与比较的运行。相同组合用新运行编号重复提交会导致配对歧义。修正历史数据时，建议用新的数据库重建，或为重新评估的配置系列使用独立且可识别的模板版本。
4. 严格对照要求两组运行成功、得分已知、种子配齐、相关版本和切分相同、应评点数大于零且覆盖完整。整期还要求测试月集合一致。基线为零时仅给绝对差额，比例留空。
5. 核对 `paired_n` 和 `expected_n`。前者统计已导入并能逐点配对的有效明细，后者来自正式评分的应评数。二者不同时，曲线和 MAE 只代表当前已配对的子集。正式考核电量仍取评分器输出。

## 5. 错误定位与恢复

同一请求内任一错误都会回滚整个批次。试导入执行相同校验并回滚，不预留编号。多次请求分别提交，后一批失败不影响已成功的数据。

| 现象 | 处理方式 |
|---|---|
| HTTP 413 | 超过 32 MiB。拆成一次运行与评分提交，再按目标日期拆分明细 |
| HTTP 415 | 检查是否直接发送 `application/json` 或 `text/csv` 请求体 |
| HTTP 422 | 查看 `errors[].path` 和 `message`。索引从 0 开始，`points[0]` 是 CSV 表头之后的第一条数据。先修复运行级错误再校验明细 |
| HTTP 503 | SQLite 写锁繁忙。串行提交较大批次，稍后再试 |
| 请求超时、连接断开 | 写入结果可能未知。先用 `GET /api/v1/runs?scenario=...&station=...&month=...` 核对运行，再用原批次进行试导入检查重复键。确认未写入才重试 |
| 有分数但矩阵不可比 | 查 `cells[].reason`，优先核对种子、样本标识、协议、代码、数据版本以及实际覆盖 |
| 矩阵可比但曲线为空 | 检查是否导入双方同月的明细，起报与目标时刻是否一致，日期和提前量是否有共同有效点。实测值不一致会阻断相应查询 |

服务默认用于本地单用户场景。配置文件可能包含内部路径或业务标识，导入前应清理不需要的凭证。建议仅将 API 暴露给受信任的本地调用方。
