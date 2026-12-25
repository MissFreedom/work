"""HTTP、命令行共用的导入文件解析器。"""
import csv
import io
import json
import math

MAX_BYTES=32 * 1024 * 1024
LIMIT=100_000

class FormatError(ValueError):
    def __init__(self, path, message):
        self.errors = [{'path':path,'message':message}]
        super().__init__(message)

def _unique(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise FormatError('$',f'重复 JSON 字段 {key}')
        result[key]=value
    return result

def _finite(token):
    n=float(token)
    if not math.isfinite(n):
        raise FormatError('$','不支持非有限数字')
    return n

def _point_csv(text):
    reader=csv.DictReader(io.StringIO(text,newline=''), strict=True)
    numeric={'actual_kw','raw_kw','final_kw'}
    required={'run_id','issue_time','target_time','actual_kw','final_kw'}
    allowed=required|{'raw_kw','is_valid','quality_flag','weather'}
    keys=reader.fieldnames or []
    if len(keys)!=len(set(keys)) or not required.issubset(keys) or set(keys)-allowed:
        raise FormatError('header','列名错误。必需 '+', '.join(sorted(required))+'。可选 raw_kw, is_valid, quality_flag, weather')
    rows=[]
    for i,row in enumerate(reader):
        if None in row or None in row.values():
            raise FormatError(f'points[{i}]','CSV 列数不一致')
        for k,v in row.items():
            v=v.strip()
            if k in numeric:
                try:
                    row[k]=_finite(v) if v else None
                except (ValueError,OverflowError) as exc:
                    raise FormatError(f'points[{i}].{k}','应为有限数字或空值') from exc
            elif k=='is_valid':
                if v.lower() not in ('true','false','1','0'):
                    raise FormatError(f'points[{i}].is_valid','请填写 true/false 或 1/0')
                row[k]=v.lower() in ('true','1')
            else:
                row[k]=v
        rows.append(row)
        if len(rows)>LIMIT:
            raise FormatError('points',f'单次最多 {LIMIT} 条明细，请分批提交')
    return {'points':rows}

def parse_file(raw: bytes, is_csv=False):
    if len(raw)>MAX_BYTES:
        raise FormatError('$','单次不得超过 32 MiB')
    try:
        text=raw.decode('utf-8-sig')
        body=_point_csv(text) if is_csv else json.loads(
            text,object_pairs_hook=_unique,parse_float=_finite,parse_constant=_finite)
        if not isinstance(body,dict):
            raise FormatError('$','顶层必须是包含 runs 或 points 的 JSON 对象')
        if isinstance(body.get('points'),list) and len(body['points'])>LIMIT:
            raise FormatError('points',f'单次最多 {LIMIT} 条明细，请分批提交')
        if set(body)-{'runs','points'}:
            raise FormatError('$','顶层仅支持 runs 和 points。请将实验配置放入 runs[].config，并提供评分记录')
        return body
    except FormatError:
        raise
    except json.JSONDecodeError as e:
        raise FormatError(f'line {e.lineno}, column {e.colno}',e.msg) from e
    except (ValueError, csv.Error,RecursionError, OverflowError) as e:
        raise FormatError('$','格式错误，请检查 UTF-8 编码、数值或嵌套层级') from e
