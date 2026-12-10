import assert from "node:assert/strict";
import { test } from "node:test";
import { channelGroup, replyWindow, windowText } from "../src/lib/inbox-channels.ts";

const now = Date.parse("2026-12-09T15:00:00Z");
const at = (hours) => new Date(now - hours * 3600_000).toISOString();

test("each conversation goes to its channel tab", () => {
  assert.equal(channelGroup("whatsapp_web"), "whatsapp");
  assert.equal(channelGroup("instagram"), "instagram");
  assert.equal(channelGroup("facebook"), "facebook");
  assert.equal(channelGroup("email"), "other");
});

test("Meta's 24 h window: Instagram and Facebook always, WhatsApp only on the official number", () => {
  const fresh = { channel: "instagram", messages: [{ from: "lead", at: at(2) }, { from: "operator", at: at(1) }] };
  const old = { channel: "facebook", messages: [{ from: "lead", at: at(30) }] };
  assert.equal(replyWindow(fresh, false, now).open, true);
  assert.equal(replyWindow(old, false, now).open, false);
  assert.match(windowText(replyWindow(old, false, now), "facebook", now), /Facebook não aceita mais resposta/);
  assert.equal(replyWindow({ channel: "whatsapp", messages: [{ from: "lead", at: at(30) }] }, false, now).applies, false);  // QR Code
  assert.match(windowText(replyWindow({ channel: "whatsapp", messages: [{ from: "lead", at: at(30) }] }, true, now), "whatsapp", now), /modelo aprovado/);
  assert.match(windowText(replyWindow({ channel: "instagram", messages: [{ from: "lead", at: at(22) }] }, false, now), "instagram", now), /responda logo/);
});
