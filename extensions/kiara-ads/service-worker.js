// Kiara Ads: opens Google Ads for a run, calls Kiara's API for each agent step, and types/clicks with real input
// (Chrome DevTools Protocol through chrome.debugger), the way a person would.
const KIARA_ORIGINS = new Set(["https://kiaraleads.com.br", "https://www.kiaraleads.com.br", "https://kiaralead.vercel.app"])
const START_URLS = new Set(["https://ads.google.com/aw/campaigns/new", "https://adsmanager.facebook.com/adsmanager/manage/campaigns"])
const AD_PAGES = /^https:\/\/(ads\.google\.com|adsmanager\.facebook\.com|business\.facebook\.com|www\.facebook\.com\/adsmanager)\//
const MEDIA = /^https:\/\/[a-z0-9-]+\.supabase\.co\/storage\/v1\/object\/public\//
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
    // Without a session the site answers with its login page (a redirect, HTML): that counts as "not signed in".
    const json = (response.headers.get("content-type") || "").includes("application/json")
    answer = response.redirected || !json ? { status: 401, data: {} } : { status: response.status, data: await response.json().catch(() => ({})) }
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

async function openBeside(kiaraTab, url) {
  // Kiara on the left, the ads manager on the right: the owner watches each specialist's pointer working in real time.
  const saved = (await chrome.storage.session.get("adsWindow")).adsWindow
  if (saved) {
    try {
      await chrome.windows.update(saved, { focused: true })
      return await chrome.tabs.create({ windowId: saved, url, active: true })
    } catch { /* the owner closed it: open a new one */ }
  }
  const kiara = await chrome.windows.get(kiaraTab.windowId)
  const left = kiara.left ?? 0, top = kiara.top ?? 0
  const width = kiara.width ?? 1366, height = kiara.height ?? 800
  const kiaraWidth = Math.max(420, Math.round(width * 0.36))
  let window
  try {
    if (kiara.state !== "normal") await chrome.windows.update(kiara.id, { state: "normal" })
    await chrome.windows.update(kiara.id, { left, top, width: kiaraWidth, height })
    window = await chrome.windows.create({ url, left: left + kiaraWidth, top, width: width - kiaraWidth, height, focused: true, type: "normal" })
  } catch {
    // Odd screens (or a window off-screen) refuse the split: a new window anyway, the owner places it.
    try { window = await chrome.windows.create({ url, focused: true, type: "normal" }) } catch { window = null }
  }
  if (!window) return chrome.tabs.create({ url, active: true })
  await chrome.storage.session.set({ adsWindow: window.id })
  return window.tabs[0]
}

chrome.windows.onRemoved.addListener(async windowId => {
  if ((await chrome.storage.session.get("adsWindow")).adsWindow === windowId) await chrome.storage.session.remove("adsWindow")
})

async function type(tabId, text) {
  // Short fields letter by letter, like a person typing; long texts (keywords, captions) word by word.
  const value = String(text)
  if (value.length <= 120 && !value.includes("\n")) {
    for (const char of value) {
      await cdp(tabId, "Input.insertText", { text: char })
      await new Promise(resolve => setTimeout(resolve, 28 + Math.random() * 40))
    }
    return
  }
  const parts = value.match(/\S+\s*|\s+/g) || []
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
        if (!START_URLS.has(message.startUrl)) throw new Error("Endereço de anúncios não reconhecido.")
        const tab = await openBeside(sender.tab, message.startUrl)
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
        if (!AD_PAGES.test(sender.tab?.url || "")) throw new Error("Só no Google Ads ou no Gerenciador de Anúncios.")
        if (message.kind === "click") await click(tabId, message.x, message.y)
        else if (message.kind === "type") await type(tabId, message.text)
        else if (message.kind === "press") await press(tabId, message.key)
        return { ok: true }
      }
      case "kiara-ads-media": {
        // The approved campaign's art, read here (the ads page cannot read Kiara's storage) and handed over as base64.
        if (!(await runs())[tabId] || !MEDIA.test(message.url || "")) throw new Error("Mídia não autorizada.")
        const response = await fetch(message.url, { cache: "no-store" })
        if (!response.ok) throw new Error("Não consegui baixar a arte da campanha.")
        const blob = await response.blob()
        if (blob.size > 30 * 1024 * 1024) throw new Error("A mídia passou de 30 MB.")
        const bytes = new Uint8Array(await blob.arrayBuffer())
        let binary = ""
        for (let index = 0; index < bytes.length; index += 0x8000) binary += String.fromCharCode(...bytes.subarray(index, index + 0x8000))
        return { data: btoa(binary), type: blob.type || "image/jpeg", name: message.url.split("/").pop().split("?")[0] || "arte.jpg" }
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
