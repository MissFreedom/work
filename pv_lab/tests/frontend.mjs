// Node >= 20。只读联调，启动 python run.py --demo 后执行。无需安装 npm 包。
import assert from 'node:assert/strict'
import * as pages from '../frontend/pages.js'
import {api,h} from '../frontend/ui.js'

const addr=process.env.PV_URL||'http://127.0.0.1:8000'
const nativeFetch=globalThis.fetch
globalThis.fetch=(path,options)=>nativeFetch(new URL(path,addr),options)
const s={demo:1,scenario:'pv_ultra_short',station:'sd_feicheng',a:'unet_l1',b:'unet_assess',
 month:'2026-03',day:'2026-03-18',lead:120,seed:'42',area:'all',period:'all'}
const catalog=await api('catalog',{demo:s.demo})
assert.equal(catalog.stations.length,5,'请启用 --demo')
const {demo,scenario,a,b,month,station}=s
const {cells}=await api('matrix',{demo,scenario,a,b})
const c=cells.find(r=>r.month===month&&r.station===station)
assert.equal(c.saved_kwh,-1792)
assert.equal(c.gain,-.14)
assert.equal(c.passed,null)
assert.equal(cells.filter(d=>d.status==='ok').length,13)
assert.match(pages.overview(s,catalog,cells,c),/-14.0%/)
const {runs}=await api('runs',{demo,scenario,station,month})
const view=pages.runs(s,c,runs)
assert.match(view,/考核训练的置零收益/)
assert.match(view,/pv_optim.use_assessment_loss/)
const {a_run,b_run}=c.pairs[0]
const data=await api('slices',{month,a_run,b_run})
assert.equal(data.paired_n,11904)
const worst=data.rows.reduce((x,y)=>x.mae_saved<y.mae_saved?x:y)
assert.equal(worst.day,s.day)
assert.equal(worst.lead_min,s.lead)
assert.match(pages.heat(s,c,data,worst),/244.3/)
const {points}=await api('replay',{a_run,b_run,month,day:s.day,lead_min:s.lead})
assert.equal(points.length,96)
assert.ok(points[50].b_kw>points[50].a_kw)
assert.match(pages.replay(s,c,data.rows),/预测回放/)
const {effects}=await api('effects',{demo,scenario,a})
assert.match(pages.effects(s,effects),/低学习率/)
assert.equal(effects.length,5)
assert.equal(h('<script>'), '&lt;script&gt;')
assert.match(pages.notes(s,[{id:1,created_at:'2026-04-01',context:s,title:'<b>',hypothesis:'test',next_action:'go',state:'待验证'}]),/&lt;b&gt;/)
for(const file of ['/','/app.js','/ui.js','/style.css','/examples/points.csv','/openapi.json']){
 const response=await fetch(file)
 assert.equal(response.status,200,file)
 await response.text()
}
console.log('PASS · 页面渲染函数与本地 HTTP 接口联调')
