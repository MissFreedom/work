import {h,fmt,delta,pct,cls,monthName,stationName,opt,field,go,title,metric,empty,table,tile} from './ui.js'

const noteButton='<button data-act="note">＋ 记录假设</button>'
const seedSelect=(c,s)=>c?.pairs.length?field('seed','曲线种子',c.pairs.map(p=>String(p.seed)),s.seed,true):''
const current=(s)=>h(stationName(s.station,s.demo))+' · '+h(monthName(s.month))
const passLabel=c=>c.passed===true?'全部达标':c.passed===false?'存在未达标':'未指定适用门槛'
const kv=(k,v)=>`<span>${k}</span><b>${v}</b>`
function axes(s,c){
 return `<div class="pairs">${kv('基线 A',fmt(c.a_kwh,2)+' kWh')}${kv('候选 B',fmt(c.b_kwh,2)+' kWh')}${kv('节省量',delta(c.saved_kwh,2)+' kWh')}${kv('最低评分覆盖',pct(c.coverage))}${kv('可比种子',c.pairs.length+' 组')}</div>`
}
export function overview(s,cat,cells,c){
 const periods = cat.months.filter(m=>(s.month==='overall')===(m==='overall'))
 const visible=cells.filter(x=>periods.includes(x.month)),valid=visible.filter(x=>x.status==='ok')
 const worse=valid.filter(x=>x.saved_kwh<0).sort((x,y)=>x.saved_kwh-y.saved_kwh)
 const better=valid.filter(x=>x.saved_kwh>0),rated=valid.filter(x=>x.gain!=null)
 const mean=rated.length?rated.reduce((x,y)=>x+y.gain,0)/rated.length:null
 const kpis=metric('可比场站周期',valid.length+' / '+visible.length,cat.stations.length+' 座场站 · '+periods.length+' 个周期')+
  metric('平均改善率',pct(mean,true),'等权 · 排除零基线',cls(mean))+
  metric('改善 / 退化',better.length+' / '+worse.length,'持平 '+(valid.length-better.length-worse.length)+' 项')+
  metric('待核对',visible.length-valid.length,'缺跑或不满足配对条件')
 const map=new Map(visible.map(x=>[JSON.stringify([x.station,x.month]),x]))
 const limit=visible.reduce((a,v)=>Math.max(a,Math.abs(v.gain||0)),0)
 const matrix=cat.stations.map(st=>{
  const values=periods.map(m=>{
    const d=map.get(JSON.stringify([st,m]))
    if(!d)return '<td>—</td>'
    const label=d.status==='ok'?(d.gain==null?'零基线':pct(d.gain,true)):d.status==='missing'?'缺跑':'不可比'
    const attrs=`data-site="${h(st)}" data-period="${h(m)}" title="${h(d.reason||('A − B  '+delta(d.saved_kwh)+' kWh'))}"`
    return '<td>'+tile(d.gain,limit,label,attrs,st===s.station&&m===s.month)+'</td>'
  }).join('')
  return `<tr><th>${h(stationName(st,s.demo))}</th>${values}</tr>`
 }).join('')
 const detail=`<section class="box focus">
 <div class="line"><h2>${current(s)}</h2><span class="pill">${c.status==='ok'?'已配对':'待核对'}</span></div>
 <div><div class="big ${cls(c.gain)}">${c.status==='ok'?pct(c.gain,true):'不可比'}</div><small>候选相对基线的考核电量改善率</small></div>
 ${axes(s,c)}
 <div class="sub ${c.reason?'warn':''}">${c.reason?h(c.reason):passLabel(c)+(c.target_kwh==null?'':' · ≤ '+fmt(c.target_kwh)+' kWh')}</div>
 ${go('runs','查看配置与评分','link')}
 ${c.status==='ok'&&s.month!=='overall'?go('heat','定位异常时段 →','primary'):go('effects','查看其他候选 →','primary')}
 </section>`
 const rows=worse.slice(0,8).map(d=>`<tr><td>${h(stationName(d.station,s.demo))}</td><td>${h(monthName(d.month))}</td>
 <td>${fmt(d.a_kwh)}</td><td>${fmt(d.b_kwh)}</td><td class="bad">${fmt(-d.saved_kwh)}</td>
 <td><button data-site="${h(d.station)}" data-period="${h(d.month)}" data-to="${s.month==='overall'?'runs':'heat'}">排查 →</button></td></tr>`).join('')
 return title('场站总览','跨站锁定同一组配置，按站点和测试周期比较考核电量。',go('effects','比较更多方案')+noteButton)+
 `<div class="kpis">${kpis}</div><div class="twocol"><div class="box">
 <div class="line"><h2>场站 × ${s.month==='overall'?'整期':'测试月'}</h2><span class="muted">点击格子查看对照</span></div>
 ${table(['场站',...periods.map(monthName)],matrix,'matrix')}
 <div class="legend"><span class="good">＋ 改善</span><span class="bad">− 退化</span><span>灰色为缺失、不可比、持平或零基线</span></div>
 <p class="help">改善率 = (基线 − 候选) / 基线。多种子先配对再取均值，整期与月度分开展示。</p>
 </div>${detail}</div>
 <section class="box mt"><div class="line"><h2>优先排查</h2><small>按新增考核电量降序 · 最多 8 项</small></div>
 ${rows?table(['场站','周期','基线 kWh','候选 kWh','新增 kWh',''],rows):'<p class="help">当前没有可比的退化项。</p>'}</section>`
}

function flatten(o,prefix='',out=new Map()){
 for(const [key,val] of Object.entries(o)){
  const name=prefix?prefix+'.'+key:key
  if(!prefix&&['station','exp_id','created_by','data_state','code_state','scenario'].includes(key))continue
  if(val&&typeof val==='object'&&!Array.isArray(val))flatten(val,name,out)
  else out.set(name,JSON.stringify(val))
 }
 return out
}
export function runs(s,c,list){
 if(!list.length)return empty('当前场站没有运行记录')
 const pair=c?.pairs.find(x=>String(x.seed)===s.seed)
 const pick=(key,rid)=>list.find(r=>r.run_id===rid)??list.find(r=>r.template_id===key)
 const left=pick(s.a,pair?.a_run),right=pick(s.b,pair?.b_run)
 const body=list.map(r=>{
  const cfg=r.config.hyperparams||{},pv=r.config.pv_optim||{}
  const mark=x=>x===true?'开':x===false?'关':'—'
  const label=r.status==='timeout'?'超时':r.status==='failed'?'失败':r.month==null?'缺评分':fmt(r.assessment_kwh,2)
  const chosen=r.template_id===s.a?'A':r.template_id===s.b?'B':''
  return `<tr class="${chosen?'active':''}"><td><b>${chosen}</b></td><td>${h(r.template_name)}<br><small>${h(r.run_id)}</small></td>
  <td>${h(cfg.model||'—')}</td><td>${h(cfg.learning_rate??'—')}</td><td>${h(cfg.seq_len??'—')}</td>
  <td>${mark(pv.use_assessment_loss)} / ${mark(pv.night_zero)}</td><td>${r.seed}</td><td>${fmt(r.wall_seconds)}</td>
  <td><b>${label}</b></td><td>${fmt(r.valid_n)} / ${fmt(r.expected_n)}</td>
  <td><button data-config="${h(r.run_id)}">详情</button> <button data-set="a" data-id="${h(r.template_id)}">设为 A</button> <button data-set="b" data-id="${h(r.template_id)}">设为 B</button></td></tr>`
 }).join('')
 let diff=''
 if(left&&right&&left!==right){
  const a=flatten(left.config),b=flatten(right.config)
  const ks=[...new Set([...a.keys(),...b.keys()])].filter(k=>a.get(k)!==b.get(k))
  const changes=ks.map(k=>[k,a.get(k),b.get(k)])
  const meta=['seed','rule_version','protocol_id','code_version','data_version','split_id','sample_id'].map(k=>[k,left[k],right[k]])
  const trs=changes.concat(meta).map(([k,x,y])=>`<tr class="${x!==y?'diff':''}"><td class="kv">${h(k)}</td><td class="detail kv">${h(x??'—')}</td><td class="detail kv">${h(y??'—')}</td></tr>`).join('')
  diff=`<div class="box"><div class="line"><h2>配置差异与配对依据</h2>${seedSelect(c,s)}</div>
  <p class="help">${pair?'已匹配相同种子':'未配对，仅展示每个模板的首条运行'} · ${ks.length} 项声明配置不同。${ks.length>1?'多项同时变化，不能将收益归给单个因素。':'请同时核对实际生效配置。'}</p>
  ${table(['字段','A · '+h(left.run_id),'B · '+h(right.run_id)],trs)}</div>`
 }
 return title('实验对比',current(s)+' · 原始结果按考核电量排序，未通过配对检查的分数仅供核对。',noteButton)+
 `<div class="stack"><div class="box"><div class="line"><h2>全部运行</h2><span class="muted">${list.length} 次运行</span></div>
 ${table(['','模板 / 运行','模型','学习率','序列长度','考核损失 / 置零','种子','耗时 s','考核 kWh','有效 / 应评','操作'],body)}
 <div id="configPreview"></div></div>
 ${c?.reason?'<div class="sub warn">'+h(c.reason)+'</div>':''}${diff}${ablation(s,list,left)}</div>`
}

export function heat(s,c,data,chosen){
 const {rows,paired_n,expected_n}=data
 const days=[...new Set(rows.map(r=>r.day))].sort()
 const leads=[...new Set(rows.map(r=>r.lead_min))].sort((x,y)=>x-y)
 const byKey=new Map(rows.map(r=>[r.day+'/'+r.lead_min,r]))
 const limit=rows.reduce((a,r)=>Math.max(a,Math.abs(r.mae_saved)),0)
 const body=days.map(day=>`<tr><th>${h(day.slice(5))}</th>${leads.map(t=>{
  const r=byKey.get(day+'/'+t)
  if(!r)return '<td>—</td>'
  const attr=`data-day="${day}" data-lead="${t}" title="A ${fmt(r.mae_a)} · B ${fmt(r.mae_b)} kW · ${r.n} 个点"`
  return '<td>'+tile(r.mae_saved,limit,delta(r.mae_saved),attr,r===chosen)+'</td>'
 }).join('')}</tr>`).join('')
 const ranked=[...rows].sort((x,y)=>x.mae_saved-y.mae_saved).slice(0,6)
 return title('时段诊断',current(s)+' · 固定种子，按目标日期与预测提前量比较。',seedSelect(c,s)+noteButton)+
 `<div class="sub ${paired_n<expected_n?'warn':''}">已配对明细 ${fmt(paired_n)} / ${fmt(expected_n)} 点（${pct(paired_n/expected_n)}） · ${paired_n<expected_n?'仅展示已导入的共同样本，不能外推至整月。':'按有效实测样本计算。'} 热图显示 MAE 的差，单位 kW，不能直接换算为考核电量。</div>
 <div class="twocol mt"><div class="box"><div class="line"><h2>平均绝对误差改善量</h2><small>A − B · kW</small></div>
 <div class="legend"><span class="good">＋ 误差减小</span><span class="bad">− 误差增大</span><span>空白为缺少配对</span></div>
 ${table(['目标日',...leads.map(l=>'+'+l+' 分钟')],body,'matrix heat')}</div>
 <div class="stack"><section class="box focus"><h2>${h(chosen.day)} · +${chosen.lead_min} 分钟</h2>
 <div class="big ${cls(chosen.mae_saved)}">${delta(chosen.mae_saved)} <small>kW</small></div>
 <div class="pairs">${kv('基线 MAE',fmt(chosen.mae_a)+' kW')}${kv('候选 MAE',fmt(chosen.mae_b)+' kW')}${kv('候选偏差',delta(chosen.bias_b)+' kW')}${kv('有效点数',chosen.n)}</div>
 ${go('replay','回放选中时段 →','primary')}</section>
 <section class="box"><h2>按改善量从低到高</h2>${ranked.map(r=>`<button class="rank ${r===chosen?'active':''}" data-day="${r.day}" data-lead="${r.lead_min}"><span>${r.day.slice(5)} · +${r.lead_min} 分钟</span><b class="${cls(r.mae_saved)}">${delta(r.mae_saved)}</b></button>`).join('')}</section></div></div>`
}

export function replay(s,c,rows){
 const days=[...new Set(rows.map(r=>r.day))].sort(),leads=rows.filter(v=>v.day===s.day).map(v=>v.lead_min)
 return title('预测回放',current(s)+' · 北京时间，按相同提前量展示滚动预测。',go('heat','← 返回热图')+noteButton)+
 `<div class="box"><div class="line"><h2>实测与预测功率</h2><div class="actions">${seedSelect(c,s)}
 ${field('day','目标日',days,s.day,true)}${field('lead','提前量',leads.map(t=>[t,t+' 分钟']),s.lead,true)}</div></div>
 <div id="replayBody" class="mt"></div></div>
 <div class="sub mt">检查实测突变、限电和停机记录，再核对原始预测与后处理差异。气象输入需验证起报时刻是否已经可用。</div>`
}

export function effects(s,records){
 const sorted=[...records].sort((a,b)=>(b.mean_gain??-Infinity)-(a.mean_gain??-Infinity))
 const body=sorted.map(v=>`<tr class="${s.b===v.template_id?'active':''}">
 <td>${h(v.template_name)}<br><small>${h(v.template_id)}</small></td><td>${v.comparable} / ${v.planned}</td>
 <td>${v.wins} / ${v.ties} / ${v.losses}</td><td><span class="pbar"><i style="width:${100*v.wins/(v.comparable||1)}%"></i><i class="loss" style="width:${100*v.losses/(v.comparable||1)}%"></i></span>${v.comparable?pct(v.wins/v.comparable):'—'}</td>
 <td class="${cls(v.mean_gain)}"><b>${pct(v.mean_gain,true)}</b></td><td>${delta(v.saved_kwh)}</td>
 <td><button data-set="b" data-id="${h(v.template_id)}" data-to="overview">查看站点 →</button></td></tr>`).join('')
 return title('优化分析','锁定基线 A，逐一比较其他模型、算子和超参数模板。',noteButton)+
 `<section class="box"><div class="line"><h2>候选方案稳定性</h2><div class="actions">
 ${field('area','范围',[['all','全部场站'],['one','当前场站']],s.area,true)}
 ${field('period','周期',[['all','全部单月'],['one','当前周期']],s.period,true)}</div></div>
 ${table(['候选模板','可比 / 计划','胜 / 平 / 负','胜率','平均改善率','平均节省 kWh',''],body)}
 <p class="help">每个可比场站周期等权。平均改善率剔除零基线，平均节省量保留零基线。各方案可比范围可能不同，请先核实缺跑项。</p></section>
 <section class="box mt"><h2>优先验证什么</h2><p class="help">在实验对比页确认仅一个因素变化，再比较同站、同月、同种子结果。夜间置零可优先用原始预测回放验证。训练损失或学习率变化需对照重训。将假设和验证方案保存到诊断记录。</p><div class="actions mt">${go('runs','核对配置差异')}${go('overview','检查退化场站')}</div></section>`
}

export function notes(s,list){
 return title('诊断记录','按当前数据源展示。保存实验背景、待验证假设和下一步行动。',s.station&&s.month?noteButton:'')+
 (list.length?'<div class="stack">'+list.map(n=>{
  const u=n.context
  return `<section class="box"><div class="line"><h2>${h(n.title)}</h2><select aria-label="诊断状态" data-note="${n.id}">${['待验证','验证中','已验证','已排除'].map(x=>opt(x,x,n.state)).join('')}</select></div>
  <p class="help">${h(u.station)} · ${h(u.month)} · ${h(u.a)} / ${h(u.b)} · ${h(u.day||'')} ${u.lead?'+'+h(u.lead)+' 分钟':''}</p>
  <div class="noteBody"><div class="sub"><h3>观察与假设</h3>${h(n.hypothesis)}</div><div class="sub"><h3>验证计划</h3>${h(n.next_action)}</div></div>
  <div class="line"><small>${h(new Date(n.created_at).toLocaleString('zh-CN'))}</small><button data-restore="${n.id}">还原分析条件 →</button></div></section>`
 }).join('')+'</div>':empty('还没有诊断记录','在总览、配置对比或回放中记录假设，便于复测。',go('overview','查看总览')))
}

// 单站单种子的局部消融，两个开关之外的声明配置和评分条件必须相同。
function ablation(s,runs,left){
 const switches=['pv_optim.use_assessment_loss','pv_optim.night_zero']
 const groupKey=r=>{
  const rest=[...flatten(r.config)].filter(([k])=>!switches.includes(k)).sort(([x],[y])=>x.localeCompare(y))
  return JSON.stringify([r.seed,r.month,r.code_version,r.data_version,r.rule_version,r.protocol_id,
    r.split_id,r.sample_id,r.expected_n,rest])
 }
 if(!left||!left.month)return ''
 const group=groupKey(left)
 const same=runs.filter(r=>groupKey(r)===group&&r.expected_n>0&&r.expected_n===r.valid_n&&
   r.status==='ok'&&r.assessment_kwh!=null&&typeof r.config.pv_optim?.night_zero==='boolean'&&
   typeof r.config.pv_optim?.use_assessment_loss==='boolean')
 if(!same.includes(left))return ''
 const values=[]
 const matrix=[false,true].map(a=>{
   const cols=[false,true].map(b=>{
     const matches=same.filter(r=>r.config.pv_optim.use_assessment_loss===a&&r.config.pv_optim.night_zero===b)
     if(matches.length!==1){
       values.push(null)
       return '<td class="muted">'+(matches.length?'多条结果':'缺少对照')+'</td>'
     }
     const r=matches[0]
     values.push(r.assessment_kwh)
     const name=r.template_id===s.a?' A':r.template_id===s.b?' B':''
     return `<td><button data-set="b" data-id="${h(r.template_id)}" title="${h(r.template_name)}" ${name===' A'?'disabled':''}>${fmt(r.assessment_kwh,2)} kWh${name}</button></td>`
   }).join('')
   return '<tr><td>考核损失'+(a?'开启':'关闭')+'</td>'+cols+'</tr>'
 }).join('')
 const [v00,v01,v10,v11]=values
 const summary=values.every(n=>n!==null)?
   `基础训练的置零收益 ${delta(v00-v01,2)} kWh，考核训练的置零收益 ${delta(v10-v11,2)} kWh。两者相差 ${fmt(Math.abs((v00-v01)-(v10-v11)),2)} kWh。`:
   '补齐四组可比实验后可查看置零在不同训练目标下的收益。'
 return `<section class="box"><div class="line"><h2>双开关消融</h2><small>基线条件 · 种子 ${left.seed} · ${h(monthName(s.month))}</small></div>
 <p class="help">固定其他声明配置与评分条件，使用单个种子的独立结果。点击分数将对应模板设为候选 B。</p>
 ${table(['训练设置','夜间置零关闭','夜间置零开启'],matrix)}<div class="sub mt">${summary}</div></section>`
}
