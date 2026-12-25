// 所有外部值写入页面前先转义。图表和表格共用数值口径。
export const el = s=>document.querySelector(s)
export const h = s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;')
  .replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'","&#39;")
export const fmt = (n,d=1)=>n==null?'—':Number(n).toLocaleString('zh-CN',{maximumFractionDigits:d})
export const delta = (v,d=1)=>v==null?'—':(v>0?'+':'')+fmt(v,d)
export const pct = (n,sign=false)=>n==null?'—':(sign&&n>0?'+':'')+(100*n).toFixed(1)+'%'
export const cls = n=>n>0?'good':n<0?'bad':''
export const monthName=m=>m==='overall'?'整期':m
export const stationName=(s,demo)=>demo?({sd_feicheng:'肥城',demo_b:'示例站 B',demo_c:'示例站 C',demo_d:'示例站 D',demo_e:'示例站 E'}[s]||s):s
export const opt=(v,t,current)=>`<option value="${h(v)}" ${String(v)===String(current)?'selected':''}>${h(t)}</option>`
export const field=(k,title,items,current,inline=false)=>`<label class="${inline?'inline':''}">${title}<select data-field="${k}">${items.map(x=>Array.isArray(x)?opt(x[0],x[1],current):opt(x,x,current)).join('')}</select></label>`
export const go=(page,label,style='')=>`<button class="${style}" data-page="${page}">${label}</button>`
export const title=(t,caption,actions='')=>`<div class="titleBar"><div><h1>${t}</h1><p class="muted">${caption}</p></div><div class="actions">${actions}</div></div>`
export const metric=(t,v,desc='',c='')=>`<div class="metric"><span class="muted">${t}</span><b class="${c}">${v}</b><small>${desc}</small></div>`
export const empty=(t,caption='',btn='')=>`<section class="box empty"><h2>${h(t)}</h2><p class="muted">${h(caption)}</p><div>${btn}</div></section>`
export const table=(head,body,css='')=>`<div class="scroll"><table class="${css}"><thead><tr>${head.map(v=>'<th>'+v+'</th>').join('')}</tr></thead><tbody>${body}</tbody></table></div>`
export const tile=(v,max,label,attrs,selected=false)=>{
  const alpha=Math.min(.24,.05+.19*Math.abs(v||0)/Math.max(.00001,max))
  const bg=v>0?`rgba(0,144,117,${alpha})`:v<0?`rgba(217,86,38,${alpha})`:'#edf1f5'
  return `<button class="cell ${cls(v)} ${selected?'active':''}" style="background:${bg}" aria-pressed="${selected}" ${attrs}>${label}</button>`
}
export const api=async (name,query={},options={})=>{
  const params=new URLSearchParams()
  for(const [key,v] of Object.entries(query))if(v!=null)params.set(key,v)
  const r=await fetch('/api/v1/'+name+'?'+params,options)
  const data=await r.json().catch(()=>({message:'服务响应异常，请查看后端日志'}))
  if(!r.ok){
    const e=new Error(data.message||data.detail?.[0]?.msg||'查询失败')
    e.errors=data.errors||[]
    throw e
  }
  return data
}
export const send=(route,data,method='POST')=>api(route,{},{
  method,headers:{'Content-Type':'application/json'},body:JSON.stringify(data)
})
let timer
export function toast(msg){
  const node=el('#toast')
  clearTimeout(timer)
  node.textContent=msg;node.hidden=false
  timer=setTimeout(()=>node.hidden=true,3500)
}
