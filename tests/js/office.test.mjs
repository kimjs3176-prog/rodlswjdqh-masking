// 사무 도구의 셈법(worknote/web/office.js) 시험. 이름·번호·주소는 모두 지어낸 것이다.
// 혼자 돌리기: node --test tests/js/office.test.mjs (pytest 에서는 test_worknote.py 가 부른다)
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const O = createRequire(import.meta.url)("../../worknote/web/office.js");

test("날짜·기한: 쉬는 날에 걸린 기한은 앞으로 세면 다음 근무일, 거꾸로 세면 앞 근무일", () => {
  const hol = O.HOLIDAYS;
  assert.deepEqual({ ...O.addDays("2026-12-11", 14, "day", hol) }, { date: "2026-12-25", off: true, why: "성탄절", next: "2026-12-28" });
  assert.deepEqual({ ...O.addDays("2026-12-28", -3, "day", hol) }, { date: "2026-12-25", off: true, why: "성탄절", prev: "2026-12-24" });
  assert.equal(O.addDays("2026-12-24", 1, "work", hol).date, "2026-12-28");
  assert.deepEqual({ ...O.between("2026-12-21", "2026-12-28", hol) }, { days: 7, inclusive: 8, work: 5, back: false });
});

test("날짜·기한: 공휴일 자료에 없는 때의 날짜는 알린다", () => {
  assert.equal(O.holGap(O.HOLIDAYS, ["2025-01-01", "2027-12-31"]), null);
  assert.ok(O.holGap(O.HOLIDAYS, ["2024-09-16", "2026-09-18"]));
  assert.deepEqual({ ...O.holGap(O.HOLIDAYS, ["2027-12-01", "2028-01-03"]) }, { first: "2025-01-01", last: "2027-12-31" });
});

test("금액: 숫자와 한글을 함께 적으면 두 금액을 견준다", () => {
  assert.equal(O.readMoney("금30,000원(금삼만원)").same, true);
  assert.equal(O.readMoney("금30,000원(금삼십만원)").same, false);
  assert.equal(O.readMoney("일금 일백이십삼만사천원정").v, 1234000);
  assert.equal(O.readMoney("30,000원(2)").pair, undefined);          // 개수
  assert.equal(O.readMoney("없는 금액"), null);
});

test("날짜·기한: 일·근무일, 끝날이 쉬는 날이면 다음 근무일, 두 날짜 사이", () => {
  const hol = { "2026-12-25": "성탄절" };
  const a = O.addDays("2026-12-11", 14, "day", hol);
  assert.deepEqual([a.date, a.off, a.next], ["2026-12-25", true, "2026-12-28"]);
  assert.equal(O.addDays("2026-11-04", 10, "work", hol).date, "2026-11-18");
  assert.equal(O.addDays("2026-12-28", -3, "work", hol).date, "2026-12-22");         // 거꾸로(성탄절·주말 건너뜀)
  assert.deepEqual({ ...O.between("2026-11-02", "2026-11-13", hol) }, { days: 11, inclusive: 12, work: 10, back: false });
});

test("금액 표기: 숫자 ↔ 한글", () => {
  assert.equal(O.hanToNum("일금 일백이십삼만사천원정"), 1234000);
  assert.equal(O.hanToNum("금3억2천만원"), 320000000);
  assert.equal(O.hanToNum("1,234,000원"), 1234000);
  assert.equal(O.hanToNum("모름"), null);
  assert.deepEqual(O.moneyForms(1234000)[0], ["공문(본문)", "금1,234,000원(금일백이십삼만사천원)"]);
});

test("날짜·기한 D-day: 거꾸로 센 끝날을 앞 근무일로 당겼으면 당긴 날까지로 센다", () => {
  const hol = { "2026-12-25": "성탄절" };
  assert.equal(O.dueTag(O.addDays("2026-12-01", -10, "day", hol, true), "2026-11-07", hol), "앞당긴 기한 D-13 · 근무일 10일 남음");
  assert.equal(O.dueTag(O.addDays("2026-11-16", -9, "day", hol, true), "2026-11-07", hol), "앞당긴 기한 1일 지남");   // 끝날은 오늘(토), 기한은 어제(금)
  // 앞으로 센 기한·근무일인 끝날은 그대로
  assert.equal(O.dueTag(O.addDays("2026-11-11", 10, "day", hol), "2026-11-07", hol), "D-14 · 근무일 10일 남음");
  assert.equal(O.dueTag(O.addDays("2026-11-27", -10, "day", hol, true), "2026-11-07", hol), "D-10 · 근무일 7일 남음");
  assert.equal(O.dueTag(O.addDays("2026-11-04", 3, "day", hol), "2026-11-07", hol), "오늘");
  assert.equal(O.dueTag(null, "2026-11-07", hol), "");
});

test("문자표: 기호마다 이름이 있고 겹치지 않으며, 이름으로 찾는다", () => {
  const all = O.SIGNS.flatMap((g) => g.signs);
  assert.ok(all.every(([s, name]) => s && name && [...s].length === 1), JSON.stringify(all.filter(([s, n]) => !s || !n)));
  assert.equal(new Set(all.map(([s]) => s)).size, all.length);
  assert.ok(O.SIGNS.every((g) => !g.signs.some(([, n]) => /undefined/.test(n))));
  const find = (t) => O.findSigns(t).flatMap((g) => g.signs.map(([s]) => s));
  assert.ok(find("제곱미터").includes("㎡") && find("평방").join() === "㎡" && find("당구장").join() === "※");
  assert.ok(find("화살표").includes("→") && find("주식회사").join() === "㈜" && find("동그라미 3").includes("③"));
  assert.equal(find("없는이름").length, 0);
  assert.equal(find("").length, all.length);
});
