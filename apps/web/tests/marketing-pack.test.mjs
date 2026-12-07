import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import ts from "typescript";

function load(file) {
  const source = readFileSync(new URL(`../src/lib/${file}`, import.meta.url), "utf8");
  const module = {};
  new Function("exports", ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText)(module);
  return module;
}
const pack = load("marketing-pack.ts");
const zip = load("zip.ts");

const post = (over) => ({ id: "x", client_id: "c", title: "Post", kind: "post", channel: "Instagram", due_date: "2026-12-10", status: "todo", owner: "Kiara", notes: "",
  preview_url: "", caption: "Legenda", media: [{ url: "https://s.supabase.co/storage/v1/object/public/m/a.png", type: "image" }], publish_at: null,
  publish_targets: [], publish_status: "none", publish_error: "", published_links: {}, published_at: null, ...over });

test("the month pack keeps this month's social posts in date order, numbered, with Brasília times", () => {
  const items = [
    post({ id: "late", due_date: "2026-12-20" }),
    post({ id: "early", due_date: null, publish_at: "2026-12-05T21:30:00Z" }),  // 18:30 in Brasília
    post({ id: "carousel", due_date: "2026-12-12", media: [{ url: "https://h/x/1.jpg", type: "image" }, { url: "https://h/x/2.jpg", type: "image" }] }),
    post({ id: "next-month", due_date: "2027-01-02" }),
    post({ id: "done", status: "published" }),
    post({ id: "blog", kind: "blog" }),
    post({ id: "empty", caption: "", media: [] }),
  ];
  const result = pack.buildMonthPack(items, "2026-12", { requireApproval: false, defaultTime: "09:00" });
  assert.deepEqual(result.posts.map((item) => item.item.id), ["early", "carousel", "late"]);
  assert.equal(result.posts[0].time, "18:30");
  assert.equal(result.posts[0].files[0].name, "01 - 05-12 18h30 - Instagram.png");
  assert.deepEqual(result.posts[1].files.map((file) => file.name), ["02 - 12-12 09h00 - Instagram (1).jpg", "02 - 12-12 09h00 - Instagram (2).jpg"]);
  assert.match(result.text, /Business Suite/);
  assert.match(result.text, /01 · sáb 05\/12 às 18:30 · Instagram \(post\)/);
  assert.equal(result.waiting, 0);
});

test("with review turned on, only approved posts go in the pack; the rest are counted", () => {
  const result = pack.buildMonthPack([post({ id: "a", status: "approved" }), post({ id: "b", status: "review" })], "2026-12", { requireApproval: true });
  assert.deepEqual(result.posts.map((item) => item.item.id), ["a"]);
  assert.equal(result.waiting, 1);
  assert.equal(result.posts[0].time, "18:00");
});

test("a post already scheduled in Business Suite is flagged and keeps the time from its note", () => {
  const note = pack.scheduledNote("2026-12-10", "10:15");
  const result = pack.buildMonthPack([post({ id: "s", status: "approved", notes: `obs
${note}` }), post({ id: "n", due_date: "2026-12-11" })], "2026-12", { requireApproval: false });
  assert.deepEqual(result.posts.map((item) => [item.item.id, item.time, item.scheduled]), [["s", "10:15", true], ["n", "18:00", false]]);
});

test("zip: standard CRC-32 and a well-formed archive", () => {
  assert.equal(zip.crc32(new TextEncoder().encode("123456789")), 0xcbf43926);
  const bytes = zip.zipBytes([{ name: "01 - legenda.txt", data: new TextEncoder().encode("olá") }, { name: "02.bin", data: new Uint8Array([1, 2, 3]) }]);
  const view = new DataView(bytes.buffer);
  assert.equal(view.getUint32(0, true), 0x04034b50);
  const end = bytes.length - 22;
  assert.equal(view.getUint32(end, true), 0x06054b50);
  assert.equal(view.getUint16(end + 10, true), 2);
  assert.equal(view.getUint32(view.getUint32(end + 16, true), true), 0x02014b50);
});
