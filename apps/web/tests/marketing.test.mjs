import assert from "node:assert/strict";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import ts from "typescript";

const source = readFileSync(new URL("../src/lib/marketing.ts", import.meta.url), "utf8");
const m = {};
new Function("exports", ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } }).outputText)(m);

test("money typed the Brazilian way becomes cents", () => {
  assert.equal(m.parseMoney("1.500,00"), 150000);
  assert.equal(m.parseMoney("R$ 1.500"), 150000);
  assert.equal(m.parseMoney("1500,5"), 150050);
  assert.equal(m.parseMoney("1500.50"), 150050);
  assert.equal(m.parseMoney(""), 0);
  assert.equal(m.parseMoney("abc"), null);
  assert.equal(m.parseMoney("1,2,3"), null);
});

test("dates and lateness", () => {
  assert.equal(m.addDays("2026-12-28", 7), "2027-01-04");
  assert.equal(m.formatDate("2026-12-05"), "05/12/2026");
  assert.equal(m.formatDate(null), "Sem data");
  assert.equal(m.isLate({ due_date: "2026-12-04", status: "todo" }, "2026-12-05"), true);
  assert.equal(m.isLate({ due_date: "2026-12-04", status: "published" }, "2026-12-05"), false);
  assert.equal(m.isLate({ due_date: "2026-12-05", status: "review" }, "2026-12-05"), false);
  assert.equal(m.isLate({ due_date: null, status: "todo" }, "2026-12-05"), false);
});

test("approval link helpers", () => {
  assert.equal(m.approvalUrl("https://kiaraleads.com.br/", "abc"), "https://kiaraleads.com.br/aprovar/abc");
  assert.equal(m.whatsappLink("(51) 99999-1234", "Oi & tchau"), "https://wa.me/5551999991234?text=Oi%20%26%20tchau");
  assert.equal(m.whatsappLink("+55 51 99999-1234", "x"), "https://wa.me/5551999991234?text=x");
  assert.equal(m.whatsappLink("", "x"), null);
  assert.equal(m.isImageUrl("https://cdn.site.com/arte.PNG?v=2"), true);
  assert.equal(m.isImageUrl("https://www.canva.com/design/abc/view"), false);
  assert.equal(m.isImageUrl("http://site.com/a.png"), false);
});

test("calendar helpers", () => {
  assert.equal(m.shiftMonth("2026-12", 1), "2027-01");
  assert.equal(m.shiftMonth("2027-01", -1), "2026-12");
  assert.equal(m.monthLabel("2027-01"), "janeiro de 2027");
  const grid = m.monthGrid("2026-12"); // 1 Dec 2026 is a Tuesday
  assert.equal(grid[0][0], null);
  assert.equal(grid[0][1], "2026-12-01");
  assert.equal(grid.flat().filter(Boolean).length, 31);
  assert.ok(grid.every((week) => week.length === 7));
  assert.equal(m.monthGrid("2027-02").length, 4); // Feb 2027 starts on Monday: exactly 4 weeks
});

test("monthly report defaults to last month until the month is nearly over", () => {
  assert.equal(m.defaultReportMonth("2026-12-06"), "2026-11");
  assert.equal(m.defaultReportMonth("2026-01-10"), "2025-12");
  assert.equal(m.defaultReportMonth("2026-12-27"), "2026-12");
  assert.equal(m.RESULT_FIELDS.every((field) => field.key in m.EMPTY_RESULTS), true);
});

test("photos are padded into Instagram's proportions, never cropped", () => {
  assert.deepEqual(m.paddedSize(1000, 1000, "post"), { width: 1000, height: 1000 });
  assert.deepEqual(m.paddedSize(500, 1000, "post"), { width: 800, height: 1000 });
  assert.deepEqual(m.paddedSize(2000, 500, "post"), { width: 2000, height: 1047 });
  assert.deepEqual(m.paddedSize(1080, 1080, "stories"), { width: 1080, height: 1920 });
});

test("publish time goes from the date picker to ISO and back", () => {
  const iso = m.fromLocalInput("2026-12-24T18:30");
  assert.ok(iso.endsWith("Z"));
  assert.equal(m.toLocalInput(iso), "2026-12-24T18:30");
  assert.equal(m.fromLocalInput(""), null);
  assert.equal(m.toLocalInput(null), "");
});
