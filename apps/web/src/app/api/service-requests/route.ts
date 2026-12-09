import { kiaraApi } from "@/lib/api/server-client"

export async function GET(request: Request) {
  const status = new URL(request.url).searchParams.get("status")
  return kiaraApi(`/v1/service-requests?status=${["open", "done", "cancelled", "all"].includes(status ?? "") ? status : "open"}`)
}
