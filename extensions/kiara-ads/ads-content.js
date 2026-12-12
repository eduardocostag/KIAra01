// Kiara Ads on Google Ads and the Meta Ads Manager: one pointer per agent, a small panel, and the step loop.
// The page is described as numbered elements; Kiara's API answers with one action for one agent.
(() => {
  if (window.top !== window || window.__kiaraAds) return
  window.__kiaraAds = true

  const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))
  const send = message => chrome.runtime.sendMessage(message).then(answer => {
    if (answer?.error) throw new Error(answer.error)
    return answer
  })
  const INTERACTIVE = "input:not([type=hidden]), textarea, select, button, a[href], [contenteditable=true], [role=button], " +
    "[role=combobox], [role=option], [role=radio], [role=checkbox], [role=tab], [role=menuitem], [role=menuitemradio], " +
    "[role=switch], [role=textbox], [role=listitem][tabindex], [role=link], material-radio, material-checkbox"

  let agents = {}
  let run = null
  let running = false
  let paused = false
  let layer = null
  let panel = null
  const pointers = {}

  // ---- look ------------------------------------------------------------------------------------------------------
  function ui() {
    if (layer) return
    layer = document.createElement("div")
    layer.id = "kiara-ads-layer"
    layer.style.cssText = "position:fixed;inset:0;pointer-events:none;z-index:2147483646;font-family:Inter,system-ui,sans-serif"
    document.documentElement.appendChild(layer)
    panel = document.createElement("div")
    panel.id = "kiara-ads-panel"
    panel.style.cssText = "position:fixed;left:50%;bottom:18px;transform:translateX(-50%);z-index:2147483647;pointer-events:auto;" +
      "background:rgba(17,24,39,.94);color:#fff;border-radius:16px;padding:10px 14px;box-shadow:0 10px 30px rgba(0,0,0,.35);" +
      "display:flex;gap:12px;align-items:center;font:500 13px Inter,system-ui,sans-serif;max-width:min(680px,92vw)"
    panel.innerHTML = `<span style="width:10px;height:10px;border-radius:50%;background:#a855f7;box-shadow:0 0 12px #a855f7"></span>
      <div style="min-width:0;flex:1"><div data-k="title" style="font-weight:700">Kiara montando sua campanha</div>
      <div data-k="say" style="opacity:.8;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">Preparando a equipe…</div></div>
      <span data-k="count" style="opacity:.7;white-space:nowrap"></span>
      <button data-k="pause" style="all:unset;cursor:pointer;padding:6px 10px;border-radius:10px;background:#374151">Pausar</button>
      <button data-k="stop" style="all:unset;cursor:pointer;padding:6px 10px;border-radius:10px;background:#7f1d1d">Parar</button>`
    document.documentElement.appendChild(panel)
    panel.querySelector('[data-k="pause"]').onclick = async () => {
      paused = !paused
      panel.querySelector('[data-k="pause"]').textContent = paused ? "Continuar" : "Pausar"
      await send({ type: "kiara-ads-pause", paused })
      if (!paused) void loop()
    }
    panel.querySelector('[data-k="stop"]').onclick = async () => {
      running = false
      await send({ type: "kiara-ads-api", path: "ads-browser/{run}/finish", method: "POST",
        body: { status: "cancelled", note: "Parado pelo dono no Chrome." } }).catch(() => null)
      await send({ type: "kiara-ads-end", forget: true }).catch(() => null)
      say("Parado. Nada foi publicado.", "Montagem parada")
      setTimeout(() => { layer?.remove(); panel?.remove(); layer = panel = null }, 2500)
    }
  }

  function say(text, title) {
    if (!panel) return
    if (text) panel.querySelector('[data-k="say"]').textContent = text
    if (title) panel.querySelector('[data-k="title"]').textContent = title
  }

  function counts(view) {
    if (!panel || !view) return
    const alone = view.learned_steps + view.ai_steps ? Math.round(100 * view.learned_steps / (view.learned_steps + view.ai_steps)) : 0
    panel.querySelector('[data-k="count"]').textContent = `${view.tasks_done}/${view.tasks_total} · ${alone}% sozinha`
  }

  function pointer(key) {
    if (pointers[key]) return pointers[key]
    const agent = agents[key] || { name: key, color: "#6b7280" }
    const element = document.createElement("div")
    const slot = Object.keys(pointers).length
    element.style.cssText = `position:absolute;left:${window.innerWidth - 150}px;top:${110 + slot * 54}px;` +
      "transition:left .7s cubic-bezier(.2,.8,.2,1),top .7s cubic-bezier(.2,.8,.2,1),opacity .3s;opacity:.55"
    element.innerHTML = `<svg width="26" height="30" viewBox="0 0 26 30" style="filter:drop-shadow(0 2px 3px rgba(0,0,0,.35))">
      <path d="M2 2 L2 24 L8 18 L12.5 28 L16.5 26.2 L12 16.5 L20.5 16.5 Z" fill="${agent.color}" stroke="#fff" stroke-width="2"
      stroke-linejoin="round"/></svg><span style="position:absolute;left:20px;top:24px;white-space:nowrap;padding:5px 12px;
      border-radius:999px;background:${agent.color};color:#fff;font:800 15px Inter,system-ui,sans-serif;
      box-shadow:0 4px 12px rgba(0,0,0,.25);border:2px solid rgba(255,255,255,.85)">${agent.name}</span>`
    layer.appendChild(element)
    pointers[key] = element
    return element
  }

  async function moveTo(key, x, y) {
    for (const [name, element] of Object.entries(pointers)) element.style.opacity = name === key ? "1" : ".55"
    const element = pointer(key)
    element.style.opacity = "1"
    element.style.left = `${x - 3}px`
    element.style.top = `${y - 3}px`
    await sleep(750)
  }

  function ripple(key, x, y) {
    // A ring where the specialist clicked, in its color, so the owner sees each click happen.
    const color = (agents[key] || {}).color || "#a855f7"
    const ring = document.createElement("div")
    ring.style.cssText = `position:absolute;left:${x - 14}px;top:${y - 14}px;width:28px;height:28px;border-radius:50%;` +
      `border:3px solid ${color};opacity:.9;transform:scale(.4);transition:transform .45s ease-out,opacity .45s ease-out`
    layer.appendChild(ring)
    requestAnimationFrame(() => { ring.style.transform = "scale(1.6)"; ring.style.opacity = "0" })
    setTimeout(() => ring.remove(), 500)
  }

  function typing(key, on) {
    const pill = pointers[key]?.querySelector("span")
    if (!pill) return
    const name = (agents[key] || {}).name || key
    pill.textContent = on ? `${name} digitando…` : name
  }

  function team() {
    for (const key of Object.keys(agents)) pointer(key)
  }

  // ---- reading the page --------------------------------------------------------------------------------------------
  function visible(element) {
    if (element.closest("#kiara-ads-layer, #kiara-ads-panel")) return false
    const rect = element.getBoundingClientRect()
    if (rect.width < 2 || rect.height < 2) return false
    const style = getComputedStyle(element)
    return style.visibility !== "hidden" && style.display !== "none" && Number(style.opacity) > 0.05
  }

  function labelOf(element) {
    const byIds = (element.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean)
      .map(id => document.getElementById(id)?.innerText || "").join(" ")
    const own = element.id ? document.querySelector(`label[for="${CSS.escape(element.id)}"]`)?.innerText : ""
    const text = element.getAttribute("aria-label") || byIds || own || element.closest("label")?.innerText ||
      element.getAttribute("placeholder") || element.getAttribute("title") ||
      (["INPUT", "TEXTAREA", "SELECT"].includes(element.tagName) ? "" : element.innerText) || ""
    let label = text.replace(/\s+/g, " ").trim()
    if (!label && ["INPUT", "TEXTAREA"].includes(element.tagName)) {
      // Material fields: the floating label sits next to the input inside the same field wrapper.
      const wrapper = element.closest("material-input, material-auto-suggest-input, .input-container, [class*=input]")
      label = (wrapper?.querySelector("label, .label-text, [class*=label]")?.innerText || "").replace(/\s+/g, " ").trim()
    }
    return label.slice(0, 150)
  }

  function snapshot() {
    const elements = []
    let index = 0
    // Numbers from the last look are dropped first: a field of the previous wizard step must never answer for a new one.
    for (const old of document.querySelectorAll("[data-kiara-i]")) delete old.dataset.kiaraI
    for (const element of document.querySelectorAll(INTERACTIVE)) {
      if (elements.length >= 160) break
      const file = element.tagName === "INPUT" && element.type === "file"
      if (!file && !visible(element)) continue
      if (element.parentElement?.closest("[role=option], [role=radio], [role=checkbox], button") && !["INPUT", "TEXTAREA"].includes(element.tagName)) continue
      element.dataset.kiaraI = String(index)
      const value = "value" in element && typeof element.value === "string" ? element.value : (element.isContentEditable ? element.innerText : "")
      const checked = element.getAttribute("aria-checked") ?? element.getAttribute("aria-selected") ??
        (element.type === "checkbox" || element.type === "radio" ? String(element.checked) : null)
      elements.push({
        i: index, tag: element.tagName.toLowerCase().slice(0, 20), role: (element.getAttribute("role") || "").slice(0, 30),
        type: (element.getAttribute("type") || "").slice(0, 20),
        label: file ? `enviar arquivo (${element.getAttribute("accept") || "qualquer"})`.slice(0, 150) : labelOf(element),
        value: file ? "" : value.slice(0, 300),
        ...(checked === null ? {} : { checked: checked === "true" }),
        disabled: element.disabled === true || element.getAttribute("aria-disabled") === "true",
      })
      index += 1
    }
    const heading = [...document.querySelectorAll("h1, h2, [role=heading]")].find(visible)
    return { url: location.href, step: (heading?.innerText || document.title || "").replace(/\s+/g, " ").trim().slice(0, 200), elements }
  }

  function find(index) {
    return document.querySelector(`[data-kiara-i="${index}"]`)
  }

  function center(element) {
    const rect = element.getBoundingClientRect()
    return { x: Math.round(rect.left + Math.min(rect.width / 2, 60)), y: Math.round(rect.top + rect.height / 2) }
  }

  // ---- acting ------------------------------------------------------------------------------------------------------
  async function act(action, page) {
    const result = { ok: false, task: action.task || "", action: action.action, page: action.page || page, source: action.source || "",
      done: Boolean(action.done), role: "", tag: "", label: "", error: "" }
    const element = find(action.i)
    if (!element) return { ...result, error: "elemento sumiu" }
    result.role = element.getAttribute("role") || ""
    result.tag = element.tagName.toLowerCase()
    result.label = element.type === "file" ? `enviar arquivo (${element.getAttribute("accept") || "qualquer"})` : labelOf(element)
    if (action.action === "upload") return upload(action, element, result)
    element.scrollIntoView({ block: "center", behavior: "smooth" })
    await sleep(450)
    const point = center(element)
    await moveTo(action.agent, point.x, point.y)
    try {
      if (action.action === "click") {
        ripple(action.agent, point.x, point.y)
        await send({ type: "kiara-ads-input", kind: "click", x: point.x, y: point.y })
        result.ok = true
      } else if (action.action === "press") {
        element.focus()
        await send({ type: "kiara-ads-input", kind: "press", key: action.key || "Enter" })
        result.ok = true
      } else if (action.action === "select" && element.tagName === "SELECT") {
        const option = [...element.options].find(item => item.text.trim() === action.text || item.value === action.text)
        if (option) {
          element.value = option.value
          element.dispatchEvent(new Event("change", { bubbles: true }))
          result.ok = true
        } else result.error = "opção não encontrada"
      } else {
        ripple(action.agent, point.x, point.y)
        await send({ type: "kiara-ads-input", kind: "click", x: point.x, y: point.y })
        await sleep(150)
        const field = document.activeElement && document.activeElement !== document.body ? document.activeElement : element
        if (typeof field.select === "function") field.select()
        else if (field.isContentEditable) document.getSelection()?.selectAllChildren(field)
        typing(action.agent, true)
        try { await send({ type: "kiara-ads-input", kind: "type", text: action.text }) } finally { typing(action.agent, false) }
        await sleep(250)
        const now = ("value" in field ? field.value : field.innerText) || ""
        const first = String(action.text).split("\n")[0].slice(0, 12)
        result.ok = now.includes(first)
        if (!result.ok) result.error = "o campo não ficou com o texto"
      }
    } catch (error) {
      result.error = String(error?.message || error).slice(0, 200)
    }
    return result
  }

  async function upload(action, input, result) {
    // The hidden file input gets the campaign's art the way a drop would; the Criativo pointer goes to the media area.
    const target = input.closest("[role=dialog], form, section") || input.parentElement || document.body
    const point = center(target.getBoundingClientRect().width ? target : document.body)
    await moveTo(action.agent, point.x, Math.max(80, Math.min(point.y, innerHeight - 80)))
    try {
      if (input.tagName !== "INPUT" || input.type !== "file") throw new Error("não é um campo de arquivo")
      const media = await send({ type: "kiara-ads-media", url: action.text })
      const bytes = Uint8Array.from(atob(media.data), char => char.charCodeAt(0))
      const transfer = new DataTransfer()
      transfer.items.add(new File([bytes], media.name, { type: media.type }))
      input.files = transfer.files
      input.dispatchEvent(new Event("input", { bubbles: true }))
      input.dispatchEvent(new Event("change", { bubbles: true }))
      await sleep(2500)
      result.ok = true
    } catch (error) {
      result.error = String(error?.message || error).slice(0, 200)
    }
    return result
  }

  async function handover(text) {
    running = false
    say(text, "Agora é com você")
    const publish = [...document.querySelectorAll("button, [role=button]")].find(item => visible(item) && /publicar|publish/i.test(item.innerText || ""))
    if (publish) {
      publish.scrollIntoView({ block: "center", behavior: "smooth" })
      await sleep(500)
      const point = center(publish)
      await moveTo("revisao", point.x, point.y)
      publish.style.outline = "3px solid #a855f7"
      publish.style.outlineOffset = "3px"
    }
    await send({ type: "kiara-ads-end", forget: true }).catch(() => null)
  }

  async function loop() {
    if (running || !run) return
    running = true
    let result = null
    while (running && !paused) {
      let action
      try {
        await sleep(700)
        const page = snapshot()
        action = (await send({ type: "kiara-ads-api", path: "ads-browser/{run}/step", method: "POST",
          body: { ...page, ...(result ? { result } : {}) } })).data
      } catch (error) {
        say(String(error?.message || error), "A Kiara parou por um instante")
        running = false
        return
      }
      result = null
      if (!action || typeof action.action !== "string") {
        say("A Kiara respondeu de um jeito inesperado. Recarregue a página para tentar de novo.", "A Kiara parou por um instante")
        running = false
        return
      }
      if (action.run) counts(action.run)
      if (action.agent && agents[action.agent] && action.say) say(`${agents[action.agent].name}: ${action.say.replace(/^[^:]+:\s*/, "")}`)
      if (action.action === "stop") { await handover("A montagem já terminou."); return }
      if (action.action === "review") { await handover(action.say || "Confira o resumo e clique em Publicar."); return }
      if (action.action === "goto") {
        if (/^https:\/\/(ads\.google\.com|adsmanager\.facebook\.com)\//.test(action.url)) location.href = action.url
        running = false
        return
      }
      if (action.action === "wait") { await sleep(Math.min(Number(action.ms) || 1000, 5000)); continue }
      if (action.action === "scroll") { window.scrollBy({ top: innerHeight * 0.7, behavior: "smooth" }); await sleep(600); continue }
      result = await act(action, location.href)
      if (!result.ok) say(`${agents[action.agent]?.name || "Kiara"}: tentando de outro jeito`)
    }
    running = false
  }

  async function start() {
    const answer = await send({ type: "kiara-ads-run" }).catch(() => null)
    if (!answer?.run) return
    run = answer.run
    paused = Boolean(run.paused)
    ui()
    try {
      const view = (await send({ type: "kiara-ads-api", path: "ads-browser/{run}", method: "GET" })).data
      agents = view.agents || {}
      say(null, `Kiara montando: ${view.name || "campanha"}`)
      counts(view)
      if (!["waiting", "running"].includes(view.status)) { await handover("Essa montagem já foi concluída."); return }
    } catch (error) {
      say(String(error?.message || error), "Não consegui falar com a Kiara")
      return
    }
    team()
    if (paused) {
      panel.querySelector('[data-k="pause"]').textContent = "Continuar"
      say("Pausado")
      return
    }
    void loop()
  }

  void start()
})()
