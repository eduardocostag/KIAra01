// Settings and administration live outside the modules (opened from the module selector).
const leadPaths = ["leads", "hunter", "pipeline", "concorrencia", "conteudo", "followups", "fila", "presencial", "empresa", "equipe", "plano", "automation"]
// Conversations belong to the attendance side (WhatsApp), not to prospecting.
const whatsappPaths = ["whatsapp", "inbox"]

export function modulePrefixForPath(pathname: string): string | null {
  if (pathname === "/app/chat" || pathname.startsWith("/app/chat/")) return "/app/chat"
  if (whatsappPaths.some((path) => pathname === `/app/${path}` || pathname.startsWith(`/app/${path}/`))) return "/app/whatsapp"
  if (pathname === "/app/atendimento" || pathname.startsWith("/app/atendimento/")) return "/app/atendimento"
  if (pathname === "/app/marketing" || pathname.startsWith("/app/marketing/")) return "/app/marketing"
  if (pathname === "/app/ti" || pathname.startsWith("/app/ti/")) return "/app/ti"
  return leadPaths.some((path) => pathname === `/app/${path}` || pathname.startsWith(`/app/${path}/`)) ? "/app/leads" : null
}

export function isModuleNavActive(pathname: string, hash: string, href: string): boolean {
  const [path, section] = href.split("#")
  if (section) return pathname === path && hash === `#${section}`
  // A module's home ("Visão geral") is only active on itself, not on every page below it.
  if (["/app/whatsapp", "/app/chat", "/app/marketing", "/app/leads"].includes(path)) return pathname === path && !hash
  return pathname === path || pathname.startsWith(`${path}/`)
}
