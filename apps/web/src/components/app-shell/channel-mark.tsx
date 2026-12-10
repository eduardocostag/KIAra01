import { SourceMark } from "@/components/brand/source-mark"
import { channelGroup } from "@/lib/inbox-channels"
import { cn } from "@/lib/utils"

/** The channel's own mark (WhatsApp, Instagram, Facebook), small, on a conversation. */
export function ChannelMark({ channel, className }: { channel: string; className?: string }) {
  const group = channelGroup(channel)
  return <span className={cn("inline-block size-4 shrink-0", className)} aria-hidden="true">
    {group === "instagram" || group === "facebook" ? <SourceMark kind={group} /> : group === "whatsapp"
      ? <svg viewBox="0 0 24 24" className="size-full"><circle cx="12" cy="12" r="11" fill="#25d366" /><path fill="#fff" d="M12 5.6a6.3 6.3 0 0 0-5.4 9.6l-.8 2.9 3-.8A6.3 6.3 0 1 0 12 5.6Zm3.6 8.9c-.2.4-.9.8-1.3.9-.3 0-.7.1-2.2-.5a7.4 7.4 0 0 1-3-2.6c-.2-.3-.7-1-.7-1.9s.5-1.3.6-1.5c.2-.2.4-.2.5-.2h.4c.1 0 .3 0 .4.3l.6 1.4c0 .1 0 .2 0 .3l-.3.4-.2.3c-.1.1-.2.2-.1.4.1.2.5.9 1.1 1.4.8.7 1.4.9 1.6 1h.4l.5-.7c.1-.2.3-.2.4-.1l1.3.6c.2.1.3.1.4.2 0 .1 0 .5-.1.9Z" /></svg>
      : <span className="block size-full rounded-full bg-muted-foreground/40" />}
  </span>
}
