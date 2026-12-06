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
