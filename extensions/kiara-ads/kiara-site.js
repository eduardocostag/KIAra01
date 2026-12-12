// Bridge between Kiara's site and the extension: start a run, and (fallback) call Kiara's API with the site's session.
(() => {
  const origin = window.location.origin
  document.documentElement.dataset.kiaraAds = chrome.runtime.getManifest().version
  window.addEventListener("message", event => {
    if (event.source !== window || event.origin !== origin) return
    const request = event.data
    if (request?.source !== "kiara-app" || request.type !== "ads-browser-start") return
    if (typeof request.runId !== "string" || !/^[0-9a-f-]{36}$/i.test(request.runId)) return
    const reply = error => window.postMessage({ source: "kiara-ads-extension", type: "ads-browser-started",
      requestId: request.requestId, error }, origin)
    chrome.runtime.sendMessage({ type: "kiara-ads-start", runId: request.runId, startUrl: request.startUrl, origin })
      .then(response => reply(response?.error || null))
      .catch(() => reply("A extensão Kiara Ads não respondeu. Confira se ela está ativa no Chrome."))
  })
  chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
    if (message?.type !== "kiara-ads-fetch" || !/^[a-z0-9/-]{1,120}$/.test(message.path || "")) return
    fetch(`/api/marketing/${message.path}`, {
      method: message.method === "POST" ? "POST" : "GET", credentials: "same-origin", cache: "no-store",
      headers: { "Content-Type": "application/json" },
      body: message.method === "POST" ? JSON.stringify(message.body || {}) : undefined,
    }).then(async response => sendResponse({ status: response.status, data: await response.json().catch(() => ({})) }))
      .catch(() => sendResponse({ status: 0, data: {} }))
    return true
  })
})()
