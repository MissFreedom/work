"""从原始配置生成最小可复现的模拟导入样例，用于联调。"""
import json, csv, math
from pathlib import Path
from datetime import datetime, timedelta
from copy import deepcopy
here = Path(__file__).parent
source = json.loads((here/'config.json').read_text(encoding='utf-8'))
runs, points = [], []
for i in (0,1):
    config=deepcopy(source)
    config.update(station='sample_feicheng', exp_id=f'SAMPLE-{i}', test_months=['2026-03-01'],created_by='sample')
    config.pop('data_state')
    config['pv_optim']['use_assessment_loss']=bool(i)
    rid='sample_202603_'+str(i)
    def score(month, val):
        return dict(month=month,rule_version='sample_rule_v1',protocol_id='sample_15m_120',
                    split_id='sample_split',sample_id='sample_set_20260318',expected_n=96,
                    valid_n=96,assessment_kwh=val,target_kwh=None)
    runs.append(dict(run_id=rid,template_id=['unet_l1','unet_assess'][i],
                     template_name=['Unet · L1','Unet · 考核损失'][i],
                     seed=42, code_version='demo_commit_01',data_version='sample_202603',
                     config=config, status='ok',wall_seconds=520+i*100,
                     scores=[score('2026-03',[1050,920][i])]))
    for k in range(96):
        t=datetime.fromisoformat('2026-03-18T00:00:00+08:00')+timedelta(minutes=15*k)
        p=max(0, math.sin(math.pi*(k-24)/48))*15000
        actual=round(max(0,p-6000*math.exp(-((k-50)/3)**2)),2)
        raw=round(max(0,p-(2300 if i==0 else 4300)*math.exp(-((k-51)/3)**2)+350*math.sin(k)),2)
        points.append(dict(run_id=rid,issue_time=(t-timedelta(hours=2)).isoformat(),target_time=t.isoformat(),
            actual_kw=actual,raw_kw=raw,final_kw=raw if 24<k<72 else 0,is_valid=True,quality_flag='',weather='多云'))
for name,data in [('runs',{'runs':runs}),('sample',{'runs':runs,'points':points})]:
    (here/f'{name}.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
with (here/'points.csv').open('w',encoding='utf-8-sig',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=list(points[0]))
    writer.writeheader()
    writer.writerows(points)
