import {el,h,opt,field,go,empty,stationName,monthName,api,send,toast} from './ui.js'
import * as pages from './pages.js'
import {mountReplay} from './replay.js'
import {mountImporter} from './importer.js'

const navigation=[
 ['overview','场站总览','M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z'],
 ['runs','实验对比','M4 6h15m-4-4 4 4-4 4M20 18H5m4 4-4-4 4-4'],
 ['heat','时段诊断','M3 5h18v16H3z M3 10h18M8 3v4m8-4v4M7 14h2m3 0h1m3 0h1m-10 3h2m3 0h1'],
 ['replay','预测回放','M3 3v18h18M6 15l4-5 3 3 7-9'],
 ['effects','优化分析','M4 19V9m5 10V4m5 15v-6m5 6V7'],
 ['notes','诊断记录','M5 3h14v18H5z M9 8h6m-6 4h6m-6 4h3'],
 ['import','数据导入','M4 15v5h16v-5M12 16V3M7 8l5-5 5 5']
]
const start={page:'overview',demo:1,scenario:'pv_ultra_short',station:'sd_feicheng',month:'2026-03',
  a:'unet_l1',b:'unet_assess',day:'2026-03-18',lead:120,seed:'',period:'all',area:'all'}
let state={...start},cat,revision=0,cleanup,runRows=[],noteRows=[],activePair
const view=el('#view')
function readState(values){
 const s={...start}
 for(const k of Object.keys(start)){
  if(values[k]!=null)s[k]=typeof start[k]==='number'?Number(values[k]):String(values[k])
 }
 if(!navigation.some(n=>n[0]===s.page))s.page='overview'
 s.demo=s.demo===1?1:0
 return s
}
function saveURL(){
 const params=new URLSearchParams(state)
 history.replaceState(null,'','#'+params)
}
function normalize(s,c){
 s.scenario=c.scenario||''
 if(c.months.length===1&&c.months[0]==='overall')s.period='one'
 const choose=(values,current)=>values.includes(current)?current:values[0]||''
 s.station=choose(c.stations,s.station)
 s.month=choose(c.months,s.month)
 const ids=c.templates.map(t=>t.template_id)
 s.a=choose(ids,s.a)
 s.b=choose(ids.filter(v=>v!==s.a),s.b)
}
function chrome(s,c){
 const name=navigation.find(n=>n[0]===s.page)[1]
 document.title=name+' · 光伏实验室'
 el('#crumb').textContent=name
 el('#source').value=String(s.demo)
 el('#source').classList.toggle('demo',!!s.demo)
 el('#nav').innerHTML=navigation.map(([k,label,path],i)=>
  `${i===0?'<span>实验分析</span>':i===5?'<span>工作区</span>':''}<button data-page="${k}" class="${s.page===k?'active':''}" ${s.page===k?'aria-current="page"':''}><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${path}"/></svg>${label}</button>`).join('')
 const templates=c.templates.map(t=>[t.template_id,t.template_name])
 const sourceNames=c.scenarios.map(x=>[x,x==='pv_ultra_short'?'光伏超短期':x])
 el('#filters').innerHTML=!c.stations.length||['import','notes'].includes(s.page)?'':
 `<div class="filterGrid">${field('scenario','场景',sourceNames,s.scenario)}
 <div class="stationGroup"><span>场站</span><div class="station"><button data-step="-1" aria-label="上一个场站">‹</button>
 ${c.stations.length>8?`<input aria-label="搜索场站编码" type="search" placeholder="搜索场站编码" id="siteSearch" list="stations" value="${h(s.station)}"><datalist id="stations">${c.stations.map(v=>`<option value="${h(v)}"></option>`).join('')}</datalist>`:`<select aria-label="当前场站" data-field="station">${c.stations.map(x=>opt(x,s.demo?stationName(x,1)+' · '+x:x,s.station)).join('')}</select>`}
 <button data-step="1" aria-label="下一个场站">›</button></div></div>
 ${field('month','测试周期',c.months.map(m=>[m,monthName(m)]),s.month)}
 ${field('a','基线 A',templates,s.a)}${field('b','候选 B',s.b?templates:[['','暂无候选']],s.b)}</div>`
}
function setTemplate(k,v){
 if(k==='a'&&state.b===v)state.b=state.a
 if(k==='b'&&state.a===v)state.a=state.b
 state[k]=v
}
function onlyDate(s){
 if(s.day?.slice(0,7)!==s.month)s.day=s.month+'-'+(s.day?.slice(8,10)||'18')
}
async function render(){
 const rev=++revision,s={...state}
 const obsolete=()=>rev!==revision
 if(typeof cleanup==='function')cleanup()
 cleanup=null
 activePair=null
 view.setAttribute('aria-busy','true')
 try{
  const c=await api('catalog',{demo:s.demo,scenario:s.scenario})
  if(obsolete())return
  if(s.demo&&c.stations.includes('sd_feicheng'))c.stations=['sd_feicheng',...c.stations.filter(v=>v!=='sd_feicheng')]
  cat=c;normalize(s,c);state=s;chrome(s,c);saveURL()
  const base={scenario:s.scenario,demo:s.demo,a:s.a}
  if(s.page==='import'){
    mountImporter(view,()=>{state={...start,demo:0};render()})
    return
  }
  if(s.page==='notes'){
    const response=await api('notes',{demo:s.demo})
    if(!obsolete()){
      noteRows=response.notes;view.innerHTML=pages.notes(s,noteRows)
    }
    return
  }
  if(!s.station){
    view.innerHTML=empty(s.demo?'未加载模拟数据':'还没有导入运行数据',
    s.demo?'启动时添加 --demo 参数即可生成演示数据。':'可以导入实验结果或用内置样例验证流程。',go('import','打开导入页','primary'))
    return
  }
  if((!s.month||!s.b)&&s.page!=='runs'){
    view.innerHTML=empty('需要两个不同的实验模板及评分','可先在实验对比页检查已有运行。',go('runs','查看运行')+' '+go('import','补充数据','primary'))
    return
  }
  if(s.page==='effects'){
   const selected=s.period==='one'?s.month:null
   const response=await api('effects',{...base,station:s.area==='one'?s.station:null,month:selected})
   if(!obsolete())view.innerHTML=pages.effects(s,response.effects)
   return
  }
  const {cells}=s.b&&s.month?await api('matrix',{...base,b:s.b,...(s.page==='overview'?{}:{station:s.station,month:s.month})}):{cells:[]}
  if(obsolete())return
  const cell=cells.find(r=>r.station===s.station&&r.month===s.month)
  const pair=cell?.pairs.find(p=>String(p.seed)===s.seed)||cell?.pairs[0]
  if(pair){s.seed=String(pair.seed);activePair=pair;saveURL()}
  if(s.page==='overview'){
    view.innerHTML=pages.overview(s,c,cells,cell)
    return
  }
  if(s.page==='runs'){
    const response=await api('runs',{scenario:s.scenario,demo:s.demo,station:s.station,month:s.month})
    if(!obsolete()){
      runRows=response.runs;view.innerHTML=pages.runs(s,cell,runRows)
    }
    return
  }
  if(!pair||s.month==='overall'){
    view.innerHTML=empty('暂时无法回放',cell?.reason||'请选择有配对明细的单月，整期分数不做时段拆分。',go('runs','核对配置与评分'))
    return
  }
  const q={a_run:pair.a_run,b_run:pair.b_run,month:s.month}
  const data=await api('slices',q)
  if(obsolete())return
  if(!data.rows.length){
    view.innerHTML=empty('缺少共同有效的逐点预测','请为当前两次运行补充相同起报和目标时刻的明细。',go('import','追加明细','primary'))
    return
  }
  onlyDate(s)
  const chosen=data.rows.find(x=>x.day===s.day&&x.lead_min===s.lead)||
    data.rows.find(x=>x.day===s.day)||data.rows.reduce((prev,x)=>x.mae_saved<prev.mae_saved?x:prev)
  s.day=chosen.day;s.lead=chosen.lead_min;saveURL()
  if(s.page==='heat'){
    view.innerHTML=pages.heat(s,cell,data,chosen)
    const sc=view.querySelector('.scroll'),sel=sc.querySelector('.active')
    if(sel){
      const bounds=sel.getBoundingClientRect(),outer=sc.getBoundingClientRect()
      if(bounds.top<outer.top+45||bounds.bottom>outer.bottom)sc.scrollTop+=bounds.top-outer.top-sc.clientHeight/2
      if(bounds.right>outer.right)sc.scrollLeft+=bounds.left-outer.left-sc.clientWidth/2
    }
    return
  }
  const {points}=await api('replay',{...q,lead_min:s.lead,day:s.day})
  if(obsolete())return
  view.innerHTML=pages.replay(s,cell,data.rows)
  cleanup=mountReplay(el('#replayBody'),points)
 }catch(e){
  if(!obsolete())view.innerHTML=empty('无法加载当前视图',e.message,'<button data-act="retry">重试</button> '+go('import','检查导入'))
 }finally{
  if(!obsolete())view.removeAttribute('aria-busy')
 }
}
function navigate(page){
 if(state.page!==page){
  saveURL();history.pushState(null,'',location.href)
  state.page=page
  window.scrollTo({top:0})
 }
 render()
}
document.addEventListener('focusin',e=>{if(e.target.id==='siteSearch')e.target.select()})
document.addEventListener('change',async e=>{
 const n=e.target,k=n.dataset.field
 if(n.id==='siteSearch'){
  if(!cat.stations.includes(n.value)){
    n.value=state.station
    toast('请从列表中选择现有的场站编码')
    return
  }
  state.station=n.value
  render()
 }else if(n.id==='source'){
  state={...start,demo:Number(n.value)}
  render()
 }else if(k){
  if(k==='a'||k==='b')setTemplate(k,n.value)
  else state[k]=k==='lead'?Number(n.value):n.value
  render()
 }else if(n.dataset.note){
  try{
   await send('notes/'+n.dataset.note,{state:n.value},'PATCH')
   toast('状态已更新')
  }catch(e){toast(e.message);render()}
 }
})
document.addEventListener('click',e=>{
 const btn=e.target.closest('button')
 if(!btn)return
 const d=btn.dataset
 if(d.page){navigate(d.page);return}
 if(d.step){
   const list=cat.stations
   state.station=list[(list.indexOf(state.station)+Number(d.step)+list.length)%list.length]
 }else if(d.site){
   state.station=d.site;state.month=d.period
 }else if(d.day){
   state.day=d.day;state.lead=Number(d.lead)
 }else if(d.set){
   setTemplate(d.set,d.id)
 }else if(d.config){
   const info=runRows.find(x=>x.run_id===d.config)
   const holder=el('#configPreview')
   if(info&&holder){
     holder.innerHTML=`<details open class="mt"><summary>运行配置 · ${h(info.run_id)}</summary><pre>${h(JSON.stringify(info,null,2))}</pre></details>`
     holder.scrollIntoView({block:'nearest'})
   }
   return
 }else if(d.restore){
   const record=noteRows.find(x=>String(x.id)===d.restore)
   if(record){state=readState(record.context);render()}
   return
 }else if(d.close){
   el('#noteDialog').close();return
 }else if(d.act==='note'){
   const form=el('#noteForm')
   form.reset()
   form.elements.title.value=state.station+' · '+monthName(state.month)+' 实验排查'
   el('#noteContext').textContent=state.a+' 对照 '+state.b+(['heat','replay'].includes(state.page)?' · '+state.day+' +'+state.lead+' 分钟':'')
   el('#noteDialog').showModal()
   return
 }else if(d.act!=='retry')return
 if(d.to)navigate(d.to)
 else render()
})
el('#noteForm').addEventListener('submit',async e=>{
 e.preventDefault()
 const context={...state,...activePair,seed:state.seed}
 if(!['heat','replay'].includes(state.page)){delete context.day;delete context.lead}
 const button=e.target.querySelector('button[type=submit]')
 button.disabled=true
 try{
  await send('notes',{...Object.fromEntries(new FormData(e.target)),context})
  el('#noteDialog').close();toast('已保存到诊断记录')
  if(state.page==='notes')render()
 }catch(err){el('#noteContext').textContent=err.message}
 finally{button.disabled=false}
})
const readURL=()=>readState(Object.fromEntries(new URLSearchParams(location.hash.slice(1))))
addEventListener('popstate',()=>{state=readURL();render()})
async function init(){
 state=readURL()
 if(!location.hash){
  try{
    const status=await api('health')
    state.demo=status.local_runs||!status.demo_runs?0:1
  }catch(err){toast(err.message)}
 }
 await render()
}
init()
