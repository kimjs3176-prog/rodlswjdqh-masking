// 산출내역서 셈법(worknote/web/costs.js) 시험. 이름과 금액은 모두 지어낸 것이다.
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const C = createRequire(import.meta.url)("../../worknote/web/costs.js");

const model = (type, rows, more = {}) => ({ ...C.blank(type), ...more, rows: Object.fromEntries(C.TYPES[type].groups.map((g) => [g.key, (rows[g.key] || []).map(([unit, qty, dur, pct]) => ({ ...C.blankRow("x", qty, dur, pct), unit: String(unit) }))])) });

test("학술연구용역: 일반관리비 6%, 이윤 10%, 천 원 미만 버림과 부가세", () => {
  const r = C.calc(model("research", { labor: [[3000000, 1, 6, 50]], cost: [["1,234,567", 1, 1, 100]] }, { half: false }));
  assert.equal(r.groups[0].sum, 9000000);
  assert.deepEqual(r.adds.map((a) => a.amount), [614074, 1084864]);
  assert.equal(r.total, 9000000 + 1234567 + 614074 + 1084864);
  assert.equal(r.supply, 11933000);
  assert.equal(r.vat, 1193300);
  assert.equal(r.grand, 13126300);
});

test("일반용역: 이윤에서 재료비를 빼고, 용역 종류마다 일반관리비 상한이 다르다", () => {
  const rows = { material: [[1000000, 1, 1, 100]], labor: [[2000000, 1, 1, 100]], cost: [[1000000, 1, 1, 100]] };
  assert.deepEqual(C.calc(model("service", rows)).adds.map((a) => a.amount), [240000, 324000]);
  const clean = C.calc(model("service", rows, { service: 1 })).adds[0];
  assert.deepEqual([clean.rate, clean.max, clean.warn], [9, 9, ""]);
  assert.match(C.calc(model("service", rows, { rates: { admin: "9" } })).adds[0].warn, /상한 6%/);
});

test("엔지니어링: 제경비는 직접인건비에만, 기술료는 둘의 합에", () => {
  const r = C.calc(model("engineering", { labor: [[400000, 1, 10, 100]], cost: [[500000, 1, 1, 100]] }, { vat: false, cut: 1 }));
  assert.deepEqual(r.adds.map((a) => a.amount), [4400000, 1680000]);
  assert.equal(r.grand, 4000000 + 500000 + 4400000 + 1680000);
  assert.match(C.calc(model("engineering", {}, { rates: { overhead: "100" } })).adds[0].warn, /하한 110%/);
});

test("소수 곱셈의 찌꺼기로 1원이 모자라지 않는다", () => {
  assert.equal(C.amount({ unit: "4995000", qty: "1", dur: "1.4", pct: "100" }), 6993000);
  assert.equal(C.amount({ unit: "3333", qty: "1", dur: "1", pct: "33.3" }), 1109);
});

test("금액 읽기", () => {
  for (const [t, v] of [["5천만", 5e7], ["1억 2천만", 1.2e8], ["2천5백만원", 2.5e7], ["3.5억", 3.5e8], ["50,000,000원", 5e7], ["1억2,345만 6천", 123456000], ["만", 0], ["없음", 0], ["", 0]]) assert.equal(C.parseWon(t), v, t);
});

test("총액 맞추기: 넘지 않고, 천 원 단위에서 딱 맞는다", () => {
  for (const type of Object.keys(C.TYPES)) for (const goal of ["5천만", "33,000,000", "1억 2천만", "7,777,000"]) for (const vat of [true, false]) {
    const r = C.fit({ ...C.blank(type), vat }, goal);
    assert.ok(!r.error, r.error);
    assert.ok(r.left >= 0 && r.left < (r.model.last ? 10000 : 1101), `${type} ${goal} ${vat}: ${r.left}`);
    assert.equal(C.calc(r.model).grand, r.result.grand);
  }
});

test("총액 맞추기: 적어 둔 인건비 단가는 그대로 두고 나머지로 맞춘다", () => {
  const m = model("research", { labor: [[3000000, 1, 6, 25]], cost: [["", 1, 1, 100], ["", 1, 1, 100]] });
  const r = C.fit(m, "2천만", true);
  assert.equal(r.model.rows.labor[0].unit, "3000000");
  assert.ok(r.left >= 0 && r.left < 1101);
  assert.match(C.fit(m, "5백만", true).error, /금액만으로/);
  assert.equal(m.rows.cost[0].unit, "");            // 받은 자료는 바꾸지 않는다
});

test("복사할 표", () => {
  const t = C.table(model("research", { labor: [[3000000, 2, 6, 50]] }, { half: false }));
  assert.deepEqual(t[1], ["인건비", "x", "3,000,000원 × 2명 × 6개월 × 50%", "18,000,000"]);
  assert.equal(t.at(-1)[0], "총액");
});

test("기준단가는 참여율 50% 기준: 50%면 그대로, 100%면 두 배", () => {
  const m = model("film", { labor: [[3783728, 1, 1, 50], [2901312, 1, 1, 100]] });
  assert.deepEqual(C.calc(m).groups[0].amounts, [3783728, 5802624]);
  assert.deepEqual(["책임연구원(총괄)", "연구원", "연구보조원", "보조원", "사회자"].map(C.wageOf), [3783728, 2901312, 1939429, 1454621, 0]);
  assert.match(C.table(m)[2][2], /참여율 100% ÷ 50%/);
});

test("부가세까지 더한 뒤 버리기", () => {
  const m = model("film", { labor: [[3783728, 1, 1, 50], [2901312, 1, 1, 50]], cost: [[7220000, 1, 1, 100]] }, { rates: { admin: "3", profit: "1.6" } });
  const r = C.calc(m);
  assert.deepEqual([r.total, r.vat, r.full, r.grand], [14551346, 1455134, 16006480, 16000000]);
  assert.equal(C.calc({ ...m, last: false }).grand, 16005000);
});

test("총액 맞추기: 인건비는 기준단가에 참여율로, 경비는 똑같이 나누지 않고 딱 떨어지게", () => {
  for (const [type, goal] of [["research", 33000000], ["event", 55000000], ["film", 16000000]]) {
    const r = C.fit(C.blank(type), String(goal)), { labor, cost } = r.model.rows;
    assert.equal(r.result.grand, goal, type);
    assert.deepEqual(labor.map((x) => +x.unit), labor.map((x) => C.wageOf(x.name)), type);
    assert.ok(labor.every((x) => +x.pct >= 1 && +x.pct <= 100 && Number.isInteger(+x.pct)));
    assert.ok(new Set(cost.map((x) => x.unit)).size >= cost.length - 1, `${type}: ${cost.map((x) => x.unit)}`);
    assert.ok(cost.filter((x) => +x.unit % 10000 === 0).length >= cost.length - 1, `${type}: ${cost.map((x) => x.unit)}`);
    assert.deepEqual(C.fit(r.model, String(goal)).model.rows, r.model.rows);       // 다시 눌러도 같다
    assert.equal(C.fit(r.model, String(goal * 2)).result.grand, goal * 2);
  }
});

test("총액 맞추기: 적어 둔 경비는 그대로, 예전에 똑같이 나눈 값은 새로 채운다", () => {
  const m = C.blank("research");
  m.rows.cost[1].unit = "2,000,000";
  const r = C.fit(m, "33,000,000");
  assert.equal(r.model.rows.cost[1].unit, "2,000,000");
  assert.equal(r.result.grand, 33000000);
  const old = C.blank("research");
  for (const x of old.rows.cost) x.unit = "1929739";
  assert.ok(new Set(C.fit(old, "33,000,000").model.rows.cost.map((x) => x.unit)).size === 4);
  assert.match(C.fit({ ...m, rows: { ...m.rows, cost: [{ ...m.rows.cost[0], unit: "90000000" }, m.rows.cost[2]] } }, "33,000,000").error, /경비/);
});
