# 光伏优化实验分析工作台

面向光伏超短期预测的本地分析工程。前端使用浏览器原生 JavaScript 模块、CSS 和 SVG，后端使用 Python、FastAPI 与 SQLite。单个服务同时提供前端、接口及样例。日常运行无需 Node、前端打包、云端账号或外部数据库。

## 1. 启动

建议使用 Python 3.11 或 3.12。在解压后的 `pv_lab` 目录打开终端。

```bash
python -m venv .venv
```

macOS 或 Linux 激活环境用 `source .venv/bin/activate`，Windows PowerShell 用 `.\.venv\Scripts\Activate.ps1`。若系统只提供 python3，创建环境时用 python3。

```bash
python -m pip install -r requirements.txt
python run.py --demo
```

打开 [工作台](http://127.0.0.1:8000/)。请通过该地址加载页面，直接双击 HTML 无法调用服务。初次启动会生成 5 个场站、6 套配置、30 次运行、88 条评分和 134,400 个模拟预测点。再次使用同一库启动不会重复插入演示数据。默认仅监听本机，按 Ctrl+C 停止服务。

只使用自己的数据，可不带 `--demo` 并指定全新的数据库文件。

```bash
python run.py --db data/experiments.sqlite3 --port 8000
```

数据库默认位于 `data/lab.sqlite3`，目录自动创建。同一库中的演示与导入数据通过数据源切换，互不参与对照。有导入数据时首页优先显示导入数据。切换数据源后可在左侧重新进入所需页面。演示开关仅控制是否初始化，省略该参数不会删除已有数据。

## 2. 从肥城模拟案例开始

1. 在右上角选择「模拟数据」，使用肥城、2026-03、基线 Unet · L1 和候选 Unet · 考核损失。切换场站时通过模板 ID 保留同一组配置。超过 8 个场站后可直接搜索站点编码。
2. 在场站总览点选站月。肥城 3 月的模拟分数分别是 12,800 和 14,592 kWh，候选多考核 1,792 kWh。未指定周期门槛，不判定是否通过。
3. 打开实验对比，检查模型、学习率、序列长度、版本、样本、随机种子与开关差异。双开关消融只展示相同基线条件下的单种子结果，缺实验的格子不填零。
4. 进入时段诊断，选择 3 月 18 日提前 120 分钟。点击回放，查看两次预测与实测，切换候选原始预测，检查天气与质量标记。
5. 选择「记录假设」，写下可能原因及验证计划。诊断记录保存在 SQLite 中，可更新状态并恢复筛选条件。恢复时按当前库重新查询，保留当时的运行 ID 供追溯，并非不可变的结果存档。
6. 在优化分析页相对统一基线比较多个方案。可只观察一个场站、一个周期或全部单月。切换到整期时请将范围设为「当前周期」。

上述数字和天气均为工程内合成数据。肥城 3 月提供完整逐点模拟数据，其余站月只准备了 18、19 日的曲线用来演示部分导入。选择示例站 C 的 4 月可看到缺跑，示例站 D 的 4 月可看到覆盖不完整。

## 3. 数据导入

详细格式、必填字段、错误说明、Python 请求示例与完整接入流程见 [导入指南](docs/import.md)。

- **页面导入**　进入「数据导入」，上传或粘贴文件。先点「校验并预览」，核对数量后点「确认写入」。也可以填入完整样例试用。样例实际提交后保存在导入数据源，建议在单独的练习库中操作。
- **HTTP 导入**　使用 `POST /api/v1/imports`，请求体直接传 JSON 或 CSV。查询参数 `dry_run=true` 会执行相同校验并回滚，显式改为 `false` 后提交。上限为每批 32 MiB、100,000 条明细。
- **离线导入**　无需启动服务。在相同数据库上使用下方命令。多个请求分别提交，请先成功导入评分再导入逐点文件。

```bash
python import_data.py examples/runs.json --db data/experiments.sqlite3 --dry-run
python import_data.py examples/runs.json --db data/experiments.sqlite3
python import_data.py examples/points.csv --db data/experiments.sqlite3
```

`examples/sample.json` 是上述运行和曲线的合并版本，两种方式任选一种。重复运行 ID 或相同运行内的重复预测键会导致整个批次回滚。原始实验配置示例在 `examples/config.json`，实际接入时放在每条运行的 `config` 字段中。路径只作为元数据，程序不会访问配置中的训练目录。

## 4. 接口与项目结构

[交互式接口文档](http://127.0.0.1:8000/docs) 与 [OpenAPI JSON](http://127.0.0.1:8000/openapi.json) 由当前服务生成。交互式文档的 Swagger UI 依赖 CDN，如在隔离环境中使用，可直接查阅本地导入指南和 OpenAPI JSON。分析前端本身不依赖 CDN。工程另附 [接口定义快照](docs/openapi.json)。

| 方法与路径 | 用途 |
|---|---|
| GET /api/v1/health | 服务状态及两个数据源的运行数 |
| GET /api/v1/catalog | 站点、周期、场景和模板列表 |
| GET /api/v1/matrix | 严格对照与可比性阻断原因 |
| GET /api/v1/runs | 同一场站的配置、状态和当前周期分数 |
| GET /api/v1/slices | 共同有效样本的目标日期与时效分桶 |
| GET /api/v1/replay | 同一目标日、指定提前量的逐点功率 |
| GET /api/v1/effects | 多方案改善率、胜负和覆盖面 |
| POST /api/v1/imports | 原子试导入或追加提交 |
| GET、POST /api/v1/notes | 查询与创建诊断记录 |
| PATCH /api/v1/notes/{note_id} | 更新验证状态 |

| 路径 | 责任 |
|---|---|
| run.py、import_data.py | Web 服务和离线导入入口 |
| backend/app.py | 路由、请求体上限、应用生命周期 |
| backend/storage.py | 表结构、键约束与索引 |
| backend/import_api.py、backend/ingest.py | 文件解析、业务校验和事务 |
| backend/analytics.py | 评分配对、效果分析、逐点聚合 |
| backend/demo.py | 可重复初始化的演示数据 |
| frontend/app.js、pages.js、ui.js | 页面状态、视图、请求与公共组件 |
| frontend/importer.js、replay.js | 导入流程和交互式预测曲线 |
| examples/、tests/、docs/ | 样例、测试、文档 |

## 5. 解释结果时的边界

- `assessment_kwh` 由外部正式评估器提供。较低为优，单月与整期分别写入。评分中提供的 `target_kwh` 只适用于该条范围。示例配置未明确 33,000 kWh 适用于哪个周期，因此默认留空。多种子对照需候选各次运行都符合明确且一致的门槛，才显示全部达标。
- 评分对照要求同场景、站点、月份、种子集合、规则、协议、代码版本、数据版本、切分、实际样本指纹与完整应评覆盖。模板 ID 应由实验系统稳定分配，调参后请换模板 ID。系统不会从少量预测点推算全量样本指纹。不同模板的可比范围仍可能不同。
- 先对相同种子配对的 A、B 分别取均值，再算节省量 A − B 与改善率 (A − B) / A。零基线保留节省量，比例留空。多站结果按可比站月等权。实际样本对齐使用起报和目标时间，提前量按二者时间差推导，时间戳必须含时区，按北京时间划分目标日期。
- 回放展示共同有效明细，曲线缺口不能推定为零。诊断指标 MAE 为 kW，偏差定义为预测减实测。正式分数与诊断指标不能互相替代。每个站月的明细可以分批导入，页面会展示已配对数量。
- 这是本地单用户应用，未内置账号、权限、远程任务队列或训练执行器。请勿直接对公网开放。若多人部署，先增加认证、访问控制与备份。数据库使用 WAL 模式，备份宜在停止服务后执行或通过 SQLite 备份接口完成。

## 6. 运行测试

```bash
python -m unittest discover -s tests -v
```

如有 Node.js 20 或更新版本，可以在服务已带演示数据启动时运行只读前端联调测试。该测试通过 HTTP 查询后端，检验渲染函数和样例数值，不会写入业务库。

```bash
node tests/frontend.mjs
```

非默认端口可设置环境变量 `PV_URL`。测试覆盖 JSON/CSV 校验与回滚、来源隔离、重复行、缺分与零基线、样本错配、整期对照、预测回放和诊断状态。
