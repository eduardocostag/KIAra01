// Kiara Ads: opens Google Ads for a run, calls Kiara's API for each agent step, and types/clicks with real input
// (Chrome DevTools Protocol through chrome.debugger), the way a person would.
const KIARA_ORIGINS = new Set(["https://kiaraleads.com.br", "https://www.kiaraleads.com.br", "https://kiaralead.vercel.app"])
const START_URL = "https://ads.google.com/aw/campaigns/new"
const attached = new Set()

async function runs() {
  return (await chrome.storage.session.get("runs")).runs || {}
}

async function saveRun(tabId, value) {
  const all = await runs()
  if (value) all[tabId] = value
  else delete all[tabId]
  await chrome.storage.session.set({ runs: all })
}

async function relay(path, method, body) {
  // Fallback: any open Kiara tab calls the API with the site's own session.
  const tabs = await chrome.tabs.query({ url: [...KIARA_ORIGINS].map(origin => `${origin}/*`) })
  for (const tab of tabs) {
    try {
      const answer = await chrome.tabs.sendMessage(tab.id, { type: "kiara-ads-fetch", path, method, body })
      if (answer && answer.status) return answer
    } catch { /* tab without the bridge yet */ }
  }
  return { status: 0, data: {} }
}

async function api(origin, path, method = "GET", body) {
  if (!/^[a-z0-9/-]{1,120}$/.test(path)) throw new Error("Caminho inválido.")
  let answer
  try {
    const response = await fetch(`${origin}/api/marketing/${path}`, {
      method, credentials: "include", cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: method === "POST" ? JSON.stringify(body || {}) : undefined,
    })
    answer = { status: response.status, data: await response.json().catch(() => ({})) }
  } catch {
    answer = { status: 0, data: {} }
  }
  if (answer.status === 0 || answer.status === 401 || answer.status === 403) {
    const relayed = await relay(path, method, body)
    if (relayed.status) answer = relayed
  }
  if (answer.status === 401 || answer.status === 403) throw new Error("Entre na Kiara neste Chrome e tente de novo.")
  if (answer.status < 200 || answer.status >= 300) throw new Error(answer.data?.error?.message || "A Kiara não respondeu agora.")
  return answer.data
}

async function attach(tabId) {
  if (attached.has(tabId)) return
  await chrome.debugger.attach({ tabId }, "1.3")
  attached.add(tabId)
}

async function cdp(tabId, method, params) {
  await attach(tabId)
  return chrome.debugger.sendCommand({ tabId }, method, params)
}

async function click(tabId, x, y) {
  await cdp(tabId, "Input.dispatchMouseEvent", { type: "mouseMoved", x, y })
  await cdp(tabId, "Input.dispatchMouseEvent", { type: "mousePressed", x, y, button: "left", clickCount: 1 })
  await cdp(tabId, "Input.dispatchMouseEvent", { type: "mouseReleased", x, y, button: "left", clickCount: 1 })
}

const KEYS = {
  Enter: { key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: "\r" },
  Tab: { key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 },
  Escape: { key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 },
  ArrowDown: { key: "ArrowDown", code: "ArrowDown", windowsVirtualKeyCode: 40 },
}

async function press(tabId, name) {
  const key = KEYS[name] || KEYS.Enter
  await cdp(tabId, "Input.dispatchKeyEvent", { type: "keyDown", ...key })
  await cdp(tabId, "Input.dispatchKeyEvent", { type: "keyUp", ...key, text: undefined })
}

async function type(tabId, text) {
  // Word by word so the owner sees it being written, still fast enough for long keyword lists.
  const parts = String(text).match(/\S+\s*|\s+/g) || []
  for (const part of parts) {
    const lines = part.split("\n")
    for (let index = 0; index < lines.length; index += 1) {
      if (index > 0) await press(tabId, "Enter")
      if (lines[index]) await cdp(tabId, "Input.insertText", { text: lines[index] })
    }
    await new Promise(resolve => setTimeout(resolve, 35))
  }
}

async function detach(tabId) {
  if (!attached.has(tabId)) return
  attached.delete(tabId)
  try { await chrome.debugger.detach({ tabId }) } catch { /* already gone */ }
}

chrome.debugger.onDetach.addListener(source => { if (source.tabId) attached.delete(source.tabId) })
chrome.tabs.onRemoved.addListener(tabId => { attached.delete(tabId); void saveRun(tabId, null) })

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  const tabId = sender.tab?.id
  const handle = async () => {
    switch (message?.type) {
      case "kiara-ads-start": {
        if (!KIARA_ORIGINS.has(message.origin) || !sender.tab?.url?.startsWith(message.origin)) throw new Error("Origem não autorizada.")
        const tab = await chrome.tabs.create({ url: START_URL, active: true })
        await saveRun(tab.id, { runId: message.runId, origin: message.origin, paused: false })
        return { ok: true }
      }
      case "kiara-ads-run":
        return { run: (await runs())[tabId] || null }
      case "kiara-ads-pause": {
        const run = (await runs())[tabId]
        if (run) await saveRun(tabId, { ...run, paused: Boolean(message.paused) })
        return { ok: true }
      }
      case "kiara-ads-api": {
        const run = (await runs())[tabId]
        if (!run) throw new Error("Nenhuma montagem ativa nesta guia.")
        const path = String(message.path || "").replace("{run}", run.runId)
        return { data: await api(run.origin, path, message.method, message.body) }
      }
      case "kiara-ads-input": {
        if (!(await runs())[tabId]) throw new Error("Nenhuma montagem ativa nesta guia.")
        if (!sender.tab?.url?.startsWith("https://ads.google.com/")) throw new Error("Só no Google Ads.")
        if (message.kind === "click") await click(tabId, message.x, message.y)
        else if (message.kind === "type") await type(tabId, message.text)
        else if (message.kind === "press") await press(tabId, message.key)
        return { ok: true }
      }
      case "kiara-ads-end": {
        await detach(tabId)
        if (message.forget) await saveRun(tabId, null)
        return { ok: true }
      }
      default:
        return null
    }
  }
  handle().then(result => sendResponse(result), error => sendResponse({ error: error?.message || "Falhou." }))
  return true
})
