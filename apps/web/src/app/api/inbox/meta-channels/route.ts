import { kiaraApi } from "@/lib/api/server-client"
/** Instagram Direct + Messenger in the inbox: GET says what is linked, POST turns them on (same Meta connection as Marketing). */
export async function GET() {
  return kiaraApi("/v1/inbox/meta-channels")
}
export async function POST() {
  return kiaraApi("/v1/inbox/meta-channels/activate", { method: "POST", body: "{}" })
}
