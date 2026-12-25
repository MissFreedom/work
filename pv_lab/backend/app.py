"""HTTP 服务。静态应用和接口同源，本地单用户使用。"""
import json
import sqlite3
from contextlib import asynccontextmanager, closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, FastAPI, Query, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool

from . import analytics, storage
from .ingest import ImportProblem, ingest
from .import_api import FormatError, MAX_BYTES, parse_file

ROOT = Path(__file__).resolve().parents[1]

class Note(BaseModel):
    model_config=ConfigDict(str_strip_whitespace=True,extra='forbid')
    title: str=Field(min_length=1,max_length=128)
    hypothesis: str=Field(min_length=1,max_length=2000)
    next_action: str=Field(min_length=1,max_length=2000)
    context: dict[str,str|int|bool|None]

class NoteState(BaseModel):
    state: Literal['待验证','验证中','已验证','已排除']

def create_app(path: Path | str=ROOT/'data'/'lab.sqlite3', demo: bool=False):
    path=Path(path).resolve()
    def connect():
        return closing(storage.connect(str(path)))

    @asynccontextmanager
    async def lifespan(app):
        path.parent.mkdir(parents=True,exist_ok=True)
        with connect() as db:
            storage.init_db(db)
            if demo:
                from .demo import seed_demo
                seed_demo(db)
        yield

    app=FastAPI(title='光伏优化实验分析',version='1.0.0',lifespan=lifespan)
    api=APIRouter(prefix='/api/v1')

    @app.exception_handler(ImportProblem)
    @app.exception_handler(FormatError)
    async def bad_data(request,exc):
        return JSONResponse(status_code=422,content={'message':'导入失败，未写入本批数据','errors':exc.errors})

    @app.exception_handler(ValueError)
    @app.exception_handler(LookupError)
    async def bad_query(request,exc):
        return JSONResponse(status_code=404 if isinstance(exc,LookupError) else 422,
                            content={'message':str(exc)})

    @app.exception_handler(sqlite3.OperationalError)
    async def busy(request,exc):
        if 'locked' not in str(exc).lower():
            raise exc
        return JSONResponse(status_code=503,content={'message':'数据库写入繁忙，请稍后重试'})

    @api.get('/health',summary='服务状态与数据源')
    def health():
        with connect() as db:
            rows=db.execute('SELECT is_demo,COUNT(*) AS n FROM runs GROUP BY is_demo')
            counts={r['is_demo']:r['n'] for r in rows}
        return {'ok':True,'demo_runs':counts.get(1,0),'local_runs':counts.get(0,0)}

    @api.get('/catalog',summary='场景、场站、模板和可选月份')
    def catalog(demo:bool=False,scenario:str|None=None):
        with connect() as db:
            scenes=[r[0] for r in db.execute('SELECT DISTINCT scenario FROM runs WHERE is_demo=? ORDER BY 1',(demo,))]
            scene=scenario if scenario in scenes else next(iter(scenes),None)
            args=demo,scene
            stations=[r[0] for r in db.execute('SELECT DISTINCT station FROM runs WHERE is_demo=? AND scenario=? ORDER BY 1',args)]
            templates=[dict(r) for r in db.execute('''SELECT template_id,min(template_name) AS template_name FROM runs
                WHERE is_demo=? AND scenario=? GROUP BY template_id ORDER BY template_id''',args)]
            months=[r[0] for r in db.execute('''SELECT DISTINCT month FROM scores JOIN runs USING(run_id)
                WHERE is_demo=? AND scenario=? ORDER BY month''',args)]
        return dict(scenarios=scenes,scenario=scene,stations=stations,templates=templates,months=months)

    @api.get('/matrix',summary='同站同月严格配对，gain 为小数')
    def matrix(scenario:str,a:str,b:str,demo:bool=False,station:list[str]|None=Query(None),
               month:list[str]|None=Query(None)):
        with connect() as db:
            return analytics.matrix(db,scenario,a,b,int(demo),station,month)

    @api.get('/runs',summary='站内运行记录，包含配置与选中月份的评分')
    def runs(scenario:str,station:str,month:str,demo:bool=False):
        with connect() as db:
            rows=db.execute('''SELECT r.*,s.month,s.rule_version,s.protocol_id,s.split_id,s.sample_id,
                s.assessment_kwh,s.target_kwh,s.expected_n,s.valid_n FROM runs r
                LEFT JOIN scores s ON r.run_id=s.run_id AND s.month=?
                WHERE r.scenario=? AND r.station=? AND r.is_demo=?
                ORDER BY s.assessment_kwh IS NULL,s.assessment_kwh,r.template_id,r.seed''',
                (month,scenario,station,demo))
            result=[]
            for row in rows:
                obj=dict(row)
                obj['config']=json.loads(obj.pop('config_json'))
                result.append(obj)
        return {'runs':result}

    @api.get('/slices',summary='按目标日期和提前量聚合共同有效样本，功率 kW')
    def slices(a_run:str,b_run:str,month:str):
        with connect() as db:
            return analytics.slices(db,a_run,b_run,month)

    @api.get('/replay',summary='指定日期和提前量的逐点预测回放')
    def replay(a_run:str,b_run:str,month:str,day:str,lead_min:int=Query(gt=0)):
        with connect() as db:
            return analytics.replay(db,a_run,b_run,month,day,lead_min)

    @api.get('/effects',summary='多个候选模板分别与基线配对，默认只计月度')
    def effects(scenario:str,a:str,demo:bool=False,station:list[str]|None=Query(None),
                month:list[str]|None=Query(None)):
        with connect() as db:
            return analytics.effects(db,scenario,a,int(demo),station,month)

    def commit(raw,is_csv,preview):
        payload=parse_file(raw,is_csv)
        with connect() as db:
            return ingest(db,payload,dry_run=preview)

    @api.post('/imports',summary='导入 JSON 运行与评分、明细，或追加 CSV 明细',
        description='dry_run=true 先校验，false 提交。JSON 示例见 /examples/runs.json，CSV 示例见 /examples/points.csv。CSV 直接提交 text/csv 请求体。',
        openapi_extra={'requestBody':{'required':True,'content':{
            'application/json':{'schema':{'type':'object','properties':{
                'runs':{'type':'array','items':{'type':'object'}},
                'points':{'type':'array','items':{'type':'object'}}}},
                'example':json.loads((ROOT/'examples/runs.json').read_text(encoding='utf-8'))},
            'text/csv':{'schema':{'type':'string'}}}}})
    async def upload(request:Request,dry_run:bool=False):
        content_type=request.headers.get('content-type','').split(';')[0].strip().lower()
        if content_type not in ('application/json','text/csv'):
            return JSONResponse(status_code=415,content={'message':'请用 application/json 或 text/csv 直接发送文件内容'})
        raw=bytearray()
        async for chunk in request.stream():
            if len(raw)+len(chunk)>MAX_BYTES:
                return JSONResponse(status_code=413,content={'message':'超过 32 MiB，请分批导入'})
            raw.extend(chunk)
        return await run_in_threadpool(commit,raw,content_type=='text/csv',dry_run)

    @api.post('/notes',summary='保存诊断假设与当前筛选快照',status_code=201)
    def create_note(note:Note):
        source = note.context.get("demo")
        if type(source) not in (int,bool) or source not in (0,1):
            raise ValueError("快照中的 demo 只能为布尔值或 0/1")
        note.context["demo"]=bool(source)
        if not all(isinstance(note.context.get(k),str) and note.context[k].strip()
                   for k in ("station","scenario","month")):
            raise ValueError("快照中的场站、场景和月份应为非空字符串")
        data=json.dumps(note.context,ensure_ascii=False)
        if len(data)>8192 or not {'demo','station','scenario','month'}.issubset(note.context):
            raise ValueError('请提供场景、场站、月份和数据源，快照长度不超过 8192 字符')
        with connect() as db, db:
            cur=db.execute('''INSERT INTO notes (created_at,context_json,title,hypothesis,next_action,state)
                VALUES (?,?,?,?,?,'待验证')''',(datetime.now(timezone.utc).isoformat(),data,note.title,note.hypothesis,note.next_action))
            return {'id':cur.lastrowid,'state':'待验证'}

    @api.get('/notes',summary='诊断记录及上下文')
    def notes(demo:bool=False):
        result=[]
        with connect() as db:
            for row in db.execute('SELECT * FROM notes ORDER BY id DESC'):
                item=dict(row)
                item['context']=json.loads(item.pop('context_json'))
                if item['context'].get('demo')==demo:
                    result.append(item)
        return {'notes':result}

    @api.patch('/notes/{note_id}',summary='更新验证状态')
    def update_note(note_id:int,body:NoteState):
        with connect() as db, db:
            if not db.execute('UPDATE notes SET state=? WHERE id=?',(body.state,note_id)).rowcount:
                raise LookupError('没有该记录')
        return {'id':note_id,'state':body.state}

    app.include_router(api)
    app.mount('/examples',StaticFiles(directory=ROOT/'examples'),name='examples')
    app.mount('/',StaticFiles(directory=ROOT/'frontend',html=True),name='ui')
    return app
