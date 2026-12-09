/** Meta's JavaScript SDK, loaded once and only when someone decides to connect. Used by the one-click Meta logins. */
export type FacebookSdk = {
  init(options: { appId: string; autoLogAppEvents: boolean; xfbml: boolean; version: string }): void
  login(callback: (response: { authResponse?: { code?: string } | null }) => void, options: Record<string, unknown>): void
}
declare global { interface Window { FB?: FacebookSdk; fbAsyncInit?: () => void } }

export function loadFacebookSdk(appId: string, version: string): Promise<FacebookSdk> {
  if (window.FB) return Promise.resolve(window.FB)
  return new Promise((resolve, reject) => {
    window.fbAsyncInit = () => {
      window.FB!.init({ appId, autoLogAppEvents: true, xfbml: false, version })
      resolve(window.FB!)
    }
    const script = document.createElement("script")
    script.src = "https://connect.facebook.net/en_US/sdk.js"
    script.async = true
    script.crossOrigin = "anonymous"
    script.onerror = () => reject(new Error("Não foi possível abrir a Meta. Desative bloqueadores de anúncio para este site e tente de novo."))
    document.body.appendChild(script)
  })
}

/** Opens Meta's login window with Kiara's configuration and resolves with the one-time code. */
export async function metaLoginCode(appId: string, configId: string, version: string, extras?: Record<string, unknown>): Promise<string> {
  const FB = await loadFacebookSdk(appId, version)
  return new Promise<string>((resolve, reject) => {
    FB.login((response) => {
      const value = response.authResponse?.code
      if (value) resolve(value)
      else reject(new Error("A conexão com a Meta não foi concluída."))
    }, { config_id: configId, response_type: "code", override_default_response_type: true, ...(extras ? { extras } : {}) })
  })
}
