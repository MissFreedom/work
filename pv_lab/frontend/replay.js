import {h, fmt, delta} from './ui.js'

const series = [
  {key:'actual_kw', name:'实测', color:'var(--ink)', width:2.8},
  {key:'a_kw', name:'基线 A', color:'var(--sea)', width:2.3, dash:'7 4'},
  {key:'b_kw', name:'候选 B', color:'var(--hot)', width:2.1},
  {key:'b_raw_kw', name:'B 原始预测', color:'var(--blue)', width:2, dash:'2 4'}
]
const hour = n => String(n).padStart(2, '0')
const clock = seconds => hour(Math.floor(seconds/3600))+':'+hour(Math.floor(seconds/60)%60)
const timeLabel = iso => String(iso).slice(11, 19).replace(/:00$/, '')
const readable = n => Math.abs(n)>=1e7 ? n.toExponential(2) : fmt(n, 2)
const secondsOfDay = iso => {
  const [hh,mm,ss] = String(iso).slice(11,19).split(':').map(Number)
  return hh*3600 + mm*60 + ss
}
const loss = p => Math.abs(p.b_kw - p.actual_kw)
const worsening = p => loss(p) - Math.abs(p.a_kw - p.actual_kw)
const maximum = (rows, score) => rows.reduce((k,p,i)=>score(p)>score(rows[k]) ? i : k, 0)

// 明细可能只到了一部分。只连接有重复观测依据的常规间隔，断档留白。
function cadence(rows){
  const counts = new Map()
  for(let i=1;i<rows.length;i++){
    const gap = rows[i].sec - rows[i-1].sec
    if(gap>0) counts.set(gap, (counts.get(gap)||0)+1)
  }
  const [step,n] = [...counts].sort((a,b)=>b[1]-a[1] || a[0]-b[0])[0] || []
  return n>=2 ? step : null
}

function scale(rows, visible){
  let low=0, high=0
  for(const p of rows)for(const {key} of visible){
    if(Number.isFinite(p[key])){low=Math.min(low,p[key]); high=Math.max(high,p[key])}
  }
  const raw = (high-low || 1)/5
  const unit = 10**Math.floor(Math.log10(raw))
  const step = ([1,2,2.5,5,10].find(n=>n*unit>=raw) || 10)*unit
  const min = Math.floor(low/step)
  const max = Math.max(min+1,Math.ceil(high/step))
  const ticks = Array.from({length:max-min+1}, (_,i)=>(min+i)*step)
  return {ticks, low:min*step, high:max*step}
}

// 遇到断点或空的原始值重新落笔。单独的点没有线段，用小圆点明确标出。
function trace(rows, s, x, y, step){
  let path='', dots=''
  const adjacent = (p, q) => q && step && Math.abs(p.sec-q.sec)===step && Number.isFinite(q[s.key])
  rows.forEach((p,i)=>{
    if(!Number.isFinite(p[s.key]))return
    const u=x(p.sec).toFixed(2), v=y(p[s.key]).toFixed(2)
    const connected=adjacent(p, rows[i-1])
    path+=(connected?'L':'M')+u+' '+v
    if(!connected && !adjacent(p,rows[i+1])){
      dots+='<circle cx="'+u+'" cy="'+v+'" r="3" fill="'+s.color+'"/>'
    }
  })
  return '<path d="'+path+'" stroke="'+s.color+'" stroke-width="'+s.width+'" stroke-dasharray="'+(s.dash||'none')+'" fill="none" stroke-linejoin="round" stroke-linecap="round"/>'+dots
}

/** 挂载单日、固定预测提前量的回放。返回卸载函数，调用方在换页时释放观察器。 */
export function mountReplay(node, points){
  const rows=points.map(p=>({...p,sec:secondsOfDay(p.target_time)}))
    .filter(p=>Number.isFinite(p.sec) && p.sec>=0 && p.sec<86400)
    .sort((a,b)=>a.sec-b.sec)
  if(!rows.length){
    node.innerHTML='<div class="sub">当前时段没有可配对的有效预测。</div>'
    return ()=>{}
  }
  const hasRaw=rows.some(p=>Number.isFinite(p.b_raw_kw))
  const step=cadence(rows)
  const breaks=rows.filter((p,i)=>i && (!step || p.sec-rows[i-1].sec!==step)).length
  const worst=maximum(rows,worsening)
  const worse=worsening(rows[worst])>0
  const initial=worse ? worst : maximum(rows,loss)
  const key=s=>'<span style="white-space:nowrap;font-size:13px"><svg viewBox="0 0 22 6" width="22" height="6" aria-hidden="true" style="vertical-align:middle;margin-right:5px"><path d="M0 3 H22" stroke="'+s.color+'" stroke-width="'+s.width+'" stroke-dasharray="'+(s.dash||'none')+'"/></svg>'+s.name+'</span>'
  const meta = !step && rows.length>1 ? '间隔不确定，仅显示采样点' :
    breaks ? breaks+' 处间隔异常，曲线已断开' : '按目标时刻排列'
  node.innerHTML=`
    <div class="line">
      <div class="chartLegend">
        ${series.slice(0,3).map(key).join('')}
        ${hasRaw?'<label class="inline"><input type="checkbox" data-raw>'+key(series[3])+'</label>':''}
      </div>
      <button type="button" class="link" data-jump>${worse?'定位最大退化':'定位 B 最大误差'}</button>
    </div>
    <div class="line muted" style="margin-top:12px">
      <span>功率（kW）</span><span>${rows.length} 个配对点 · ${meta}</span>
    </div>
    <svg class="chart" role="img" aria-label="实测、基线与候选功率曲线，横轴为当天北京时间，纵轴为千瓦"></svg>
    <input type="range" aria-label="按目标时刻查看配对点" min="0" max="${rows.length-1}" value="${initial}" step="1" ${rows.length===1?'disabled':''} style="height:25px;margin:0">
    <div data-readout style="overflow-wrap:anywhere"></div>
    <p class="help">偏差 = 预测 − 实测，正值为高估。移动指针、轻触曲线或使用滑块的方向键查看配对点。</p>`
  const find=s=>node.querySelector(s)
  const svg=find('.chart'), slider=find('[type=range]'), toggle=find('[data-raw]')
  const readout=find('[data-readout]')
  const controller=new AbortController()
  const opt={signal:controller.signal}
  let width, left, right, x, y, visible, cursor, index=initial

  function update(i){
    index=i
    const p=rows[i], u=x(p.sec), target=timeLabel(p.target_time)
    const issue=(p.issue_time.slice(0,10)===p.target_time.slice(0,10)?'':p.issue_time.slice(0,10)+' ')+timeLabel(p.issue_time)
    slider.value=i
    slider.setAttribute('aria-valuetext',target+'，实测 '+fmt(p.actual_kw)+'，基线 '+fmt(p.a_kw)+'，候选 '+fmt(p.b_kw)+' 千瓦')
    const badgeX=Math.min(right-32,Math.max(left+32,u))
    cursor.innerHTML=`
      <path d="M${u} 29 V${y.bottom}" stroke="var(--muted)" stroke-dasharray="3 3"/>
      <rect x="${badgeX-32}" y="2" width="64" height="22" rx="5" fill="var(--dark)"/>
      <text x="${badgeX}" y="17" text-anchor="middle" fill="#fff" font-size="12">${h(target)}</text>
      ${visible.filter(s=>Number.isFinite(p[s.key])).map(s=>
        '<circle cx="'+u+'" cy="'+y(p[s.key])+'" r="4.1" fill="'+s.color+'" stroke="white" stroke-width="1.4"/>'
      ).join('')}`
    const quality=[p.quality_a && 'A '+p.quality_a, p.quality_b && 'B '+p.quality_b].filter(Boolean).join('，')
    const cards=visible.map(s=>{
      const v=p[s.key]
      const caption=s.key==='actual_kw' ? '实测参考' : Number.isFinite(v) && Number.isFinite(p.actual_kw) ?
        '偏差 '+delta(v-p.actual_kw,2)+' kW' : '无配对值'
      return '<div><small>'+s.name+' · kW</small><b style="color:'+s.color+'">'+readable(v)+'</b><small>'+caption+'</small></div>'
    }).join('')
    readout.innerHTML=`
      <div class="line"><div><b>目标 ${h(target)}</b>　<span class="muted">起报 ${h(issue)}</span></div>
      <span class="muted">${h(p.weather||'天气未记录')} · ${h(quality||'无质量标记')}</span></div>
      <div class="reading">${cards}</div>`
  }

  function draw(){
    width=Math.max(200,Math.round(svg.getBoundingClientRect().width))
    const height=width<450?228:width<770?265:307
    visible=series.slice(0,toggle?.checked?4:3)
    const {ticks,low,high}=scale(rows,visible)
    const labels=ticks.map(t=>Math.abs(t)>=1e7 || (t!==0 && Math.abs(t)<.01)?t.toExponential(1):fmt(t,3))
    left=Math.max(41,...labels.map(t=>t.length*7.2+12))
    right=width-20
    const bottom=height-29
    x=seconds=>left+seconds/86400*(right-left)
    y=v=>bottom-5-(v-low)/(high-low)*(bottom-40)
    y.bottom=bottom
    const horizontal=ticks.map((t,i)=>
      '<text x="'+(left-9)+'" y="'+(y(t)+4)+'" text-anchor="end">'+labels[i]+'</text><path d="M'+left+' '+y(t)+' H'+right+'" stroke="'+(t===0?'#bacad7':'var(--border)')+'"/>')
    const stepHours=right-left<175 ? 12 : right-left<280 ? 8 : right-left<460 ? 6 : right-left<740 ? 4 : 2
    const hours=[]
    for(let t=0;t<=24;t+=stepHours)hours.push('<text x="'+x(t*3600)+'" y="'+(height-8)+'" text-anchor="middle">'+clock(t*3600)+'</text>')
    svg.setAttribute('viewBox','0 0 '+width+' '+height)
    svg.innerHTML='<g font-size="11.5" fill="var(--muted)">'+horizontal.join('')+hours.join('')+'</g>'+
      visible.map(s=>trace(rows,s,x,y,step)).join('')+'<g data-cursor></g>'
    cursor=svg.querySelector('[data-cursor]')
    update(index)
  }

  function pointAt(e){
    const rect=svg.getBoundingClientRect()
    const sec=((e.clientX-rect.left)*width/rect.width-left)/(right-left)*86400
    let lo=0,hi=rows.length-1
    while(lo<hi){
      const mid=(lo+hi)>>1
      if(rows[mid].sec<sec)lo=mid+1
      else hi=mid
    }
    if(lo>0 && sec-rows[lo-1].sec <= rows[lo].sec-sec)lo--
    if(lo!==index)update(lo)
  }

  draw()
  toggle?.addEventListener('change',draw,opt)
  slider.addEventListener('input',()=>update(Number(slider.value)),opt)
  svg.addEventListener('pointermove',pointAt,opt)
  svg.addEventListener('pointerdown',pointAt,opt)
  find('[data-jump]').addEventListener('click',()=>update(initial),opt)
  const resize=new ResizeObserver(()=>{
    if(Math.max(200,Math.round(svg.getBoundingClientRect().width))!==width)draw()
  })
  resize.observe(node)
  return ()=>{resize.disconnect();controller.abort()}
}
