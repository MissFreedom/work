import { api, fmt, h, title } from './ui.js'

const MAX_BYTES = 32 * 1024 * 1024
const PREVIEW_BYTES = 1024 * 1024
const types = { json: 'application/json', csv: 'text/csv' }
const examples = {
  json: '{"runs": [{"run_id": "...", "config": {...}, "scores": [...]}], "points": [...]}',
  csv: 'run_id,issue_time,target_time,actual_kw,raw_kw,final_kw,is_valid,quality_flag,weather'
}

export function mountImporter(node, onDone) {
  // 使用页面自己的容器。切换页面后，已发出的请求只能更新已卸载的旧容器。
  const root = document.createElement('div')
  node.replaceChildren(root)
  root.innerHTML = title('导入实验数据', '先校验本批内容，确认数量后写入本地数据源。已有运行和预测点不会被覆盖。',
    '<a href="/docs" target="_blank" rel="noopener">接口文档 ↗</a>') + `
    <div class="twocol" style="align-items:start">
      <section class="box stack">
        <div class="line">
          <h2>选择数据</h2>
          <div class="actions">
            <button type="button" class="link" data-fill>填入完整样例</button>
            <button type="button" data-clear>清空</button>
          </div>
        </div>
        <div class="fileBox">
          <strong>拖放一个 JSON 或 CSV 文件到此处</strong>
          <input type="file" accept=".json,.csv,application/json,text/csv" aria-label="选择本地文件">
          <small>UTF-8 编码 · 单批不超过 32 MiB 和 100,000 条明细</small>
        </div>
        <div>
          <div class="line">
            <label class="inline">内容格式
              <select aria-label="内容格式">
                <option value="json">JSON · 运行、评分或明细</option>
                <option value="csv">CSV · 追加明细</option>
              </select>
            </label>
            <small data-size style="overflow-wrap:anywhere"></small>
          </div>
          <textarea aria-label="粘贴或编辑导入数据" class="uploadText" rows="8" wrap="off"
            spellcheck="false" autocapitalize="off" autocomplete="off" style="margin-top:10px"></textarea>
          <p class="muted" data-hint></p>
        </div>
        <div class="line">
          <div class="actions">
            <button type="button" data-check>校验并预览</button>
            <button type="button" class="primary" data-write disabled>确认写入</button>
          </div>
          <span class="pill" data-stage>待选择数据</span>
        </div>
        <div data-receipt aria-live="polite" hidden></div>
      </section>
      <div class="stack">
        <section class="box focus guide">
          <h2>接入顺序</h2>
          <div>
            <h3>01　实验与评分</h3>
            将原始配置放在 <code>runs[].config</code>，评分放在 <code>scores</code>。
            单月和整期结果分别提交到同一份运行记录中。
            <a href="/examples/runs.json" download>下载运行与评分模板 ↓</a>
          </div>
          <div>
            <h3>02　逐点预测</h3>
            用已有的 <code>run_id</code> 补充明细。起报和目标时刻需带时区，
            功率单位为 kW。曲线按目标时刻的北京时间归属月份。
            <a href="/examples/points.csv" download>下载预测明细模板 ↓</a>
          </div>
          <div class="sub">
            也可将运行和逐点预测合并为一个 JSON，一次写入。
            完整样例与以上两个模板包含相同数据，请选择一种方式。
            <a href="/examples/sample.json" download>下载完整 JSON 样例 ↓</a>
          </div>
        </section>
        <section class="box guide">
          <h2>批量导入接口</h2>
          <p class="mt"><code>POST /api/v1/imports</code></p>
          直接发送 JSON 或 CSV 文件内容。先加 <code>?dry_run=true</code> 试导入。
          任一行校验失败，本批数据全部回滚。
        </section>
      </div>
    </div>`

  const get = selector => root.querySelector(selector)
  const file = get('input[type=file]'), zone = get('.fileBox')
  const editor = get('textarea'), format = get('select')
  const clear = get('[data-clear]'), fill = get('[data-fill]')
  const check = get('[data-check]'), write = get('[data-write]')
  const stage = get('[data-stage]'), receipt = get('[data-receipt]')
  const hint = get('[data-hint]'), size = get('[data-size]')
  let busy = false, committed = false, verified = null
  let largeFile = null, filename = '', byteSize = 0, hasData = false

  function controls() {
    for (const item of [file, format, editor, fill, clear]) item.disabled = busy
    check.disabled = busy || committed || !hasData || byteSize > MAX_BYTES
    write.disabled = busy || committed || !verified
    root.setAttribute('aria-busy', String(busy))
  }
  function showStage(text, state = '') {
    stage.textContent = text
    stage.className = 'pill ' + state
  }
  function report(html = '') {
    receipt.innerHTML = html
    receipt.hidden = !html
  }
  function content() {
    return largeFile || editor.value
  }
  function invalidate() {
    verified = null
    committed = false
    report()
    const text = content()
    byteSize = new Blob([text]).size
    hasData = !!text.trim()
    editor.placeholder = '在此粘贴数据，或使用上方文件选择器。\n' + examples[format.value]
    size.textContent = [filename, byteSize ? fmt(byteSize / 1024, 2) + ' KiB' : ''].filter(Boolean).join(' · ')
    hint.textContent = largeFile
      ? '大文件仅预览开头，校验和写入使用完整文件。请在本地修改后重新选择。'
      : format.value === 'csv'
        ? '请包含表头。关联运行和对应月度评分需已写入。'
        : '支持粘贴 JSON 对象。顶层至少包含 runs 或 points 中的一项。'
    if (byteSize > MAX_BYTES) showStage('超过 32 MiB，请拆分文件', 'bad')
    else showStage(hasData ? '待校验' : '待选择数据')
    controls()
  }
  function replaceText(text, type, name) {
    format.value = type
    filename = name
    largeFile = new Blob([text]).size > PREVIEW_BYTES ? text : null
    editor.readOnly = !!largeFile
    editor.value = largeFile ? text.slice(0, 16000) : text
    editor.scrollTop = 0
    editor.scrollLeft = 0
    invalidate()
  }
  function failure(err, writing = false) {
    verified = null
    const errors = Array.isArray(err.errors) ? err.errors : []
    const details = errors.map(e =>
      `<div class="sub"><code>${h(e.path)}</code><div>${h(e.message)}</div></div>`).join('')
    const uncertain = writing && !errors.length
    showStage(uncertain ? '请核对写入结果' : '请检查数据', 'bad')
    report(`<div class="stack" role="alert">
      <div class="sub warn">${h(err.message || '请求失败')}
        ${uncertain ? '<br>请先查看已有运行记录，确认未写入后再重试。' : ''}
      </div>
      ${details ? '<small>字段索引从 0 开始，points[0] 对应表头后的第一条数据。</small>' + details : ''}
    </div>`)
  }
  async function load(files) {
    if (busy) return
    busy = true
    controls()
    report()
    showStage('读取中…')
    try {
      let name, type, bytes
      if (files) {
        if (files.length !== 1) throw new Error('一次请选择一个文件。')
        const source = files[0]
        name = source.name
        if (!/\.(json|csv)$/i.test(name)) throw new Error('请选择 .json 或 .csv 文件。')
        if (source.size > MAX_BYTES) throw new Error('文件超过 32 MiB，请分批导入。')
        type = name.toLowerCase().endsWith('.csv') ? 'csv' : 'json'
        bytes = await source.arrayBuffer()
      } else {
        name = 'sample.json'
        type = 'json'
        const response = await fetch('/examples/sample.json')
        if (!response.ok) throw new Error('完整样例暂时无法读取，请检查本地服务。')
        bytes = await response.arrayBuffer()
      }
      let text
      try {
        text = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
      } catch {
        throw new Error('无法按 UTF-8 读取，请转换文件编码后重新选择。')
      }
      if (!text.trim()) throw new Error('所选文件为空。')
      replaceText(text, type, name)
      if (!files) hint.textContent = '此样例含 2 次运行和 192 条模拟明细。提交后将写入本地导入数据源。'
    } catch (err) {
      failure(err)
    } finally {
      file.value = ''
      busy = false
      controls()
    }
  }

  async function submit(preview) {
    if (busy || committed || !hasData || byteSize > MAX_BYTES) return
    const body = content(), type = format.value
    if (!preview && (!verified || verified.body !== body || verified.type !== type)) {
      invalidate()
      return
    }
    busy = true
    verified = null
    controls()
    report()
    showStage(preview ? '正在校验…' : '正在写入…')
    try {
      const result = await api('imports', { dry_run: preview }, {
        method: 'POST', headers: { 'Content-Type': types[type] }, body
      })
      const summary = [['运行', result.runs], ['评分', result.scores], ['预测点', result.points]]
      if (result.dry_run !== preview || summary.some(([, n]) => !Number.isSafeInteger(n) || n < 0)) {
        throw new Error('未收到预期的导入回执。')
      }
      if (preview) verified = { body, type }
      committed = !preview
      showStage(preview ? '校验通过' : '已写入', 'good')
      report(`<section class="sub" style="background:var(--mint)">
        <div class="line">
          <h3 class="good">${preview ? '本批预览 · 尚未写入' : '导入成功 · 本地数据源'}</h3>
          ${preview ? '<span>核对数量后点击「确认写入」</span>' : '<button type="button" data-open class="primary">查看导入数据 →</button>'}
        </div>
        <div class="reading">${summary.map(([label, n]) =>
          `<div><small>${label}</small><b>${fmt(n, 0)}</b></div>`).join('')}</div>
        <div class="muted mt output">${h(filename || '粘贴内容')} · ${h(type.toUpperCase())}</div>
      </section>`)
      if (committed) get('[data-open]').addEventListener('click', () => onDone(), { once: true })
    } catch (err) {
      failure(err, !preview)
    } finally {
      busy = false
      controls()
    }
  }

  file.addEventListener('change', () => { if (file.files.length) load(file.files) })
  zone.addEventListener('dragover', e => {
    e.preventDefault()
    if (!busy) zone.classList.add('over')
  })
  zone.addEventListener('dragleave', () => zone.classList.remove('over'))
  zone.addEventListener('drop', e => {
    e.preventDefault()
    zone.classList.remove('over')
    if (!busy && e.dataTransfer.files.length) load(e.dataTransfer.files)
  })
  format.addEventListener('change', invalidate)
  editor.addEventListener('input', e => {
    if (busy) return
    filename = ''
    if (e.inputType === 'insertFromPaste') {
      const first = editor.value.trimStart().split('\n', 1)[0]
      if (first.startsWith('{')) format.value = 'json'
      else if (first.includes('run_id') && first.includes('target_time')) format.value = 'csv'
    }
    invalidate()
  })
  clear.addEventListener('click', () => {
    replaceText('', format.value, '')
    editor.focus()
  })
  fill.addEventListener('click', () => load(null))
  check.addEventListener('click', () => submit(true))
  write.addEventListener('click', () => submit(false))
  invalidate()
}
