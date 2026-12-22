// 반복하는 할 일(worknote/web/repeat.js) 시험. 혼자 돌리기: node --test tests/js/repeat.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const R = createRequire(import.meta.url)("../../worknote/web/repeat.js");

test("다음 기한", () => {
  assert.equal(R.next("week:1", "2026-12-18", "2026-12-18"), "2026-12-25");
  assert.equal(R.next("week:1", "2026-12-18", "2026-12-15"), "2026-12-25");          // 일찍 끝내도 이번 것의 다음
  assert.equal(R.next("week:1", "2026-12-04", "2026-12-22"), "2026-12-25");          // 늦게 끝내면 지난 차례는 건너뛴다
  assert.equal(R.next("week:2", "2026-12-04", "2026-12-04"), "2026-12-18");
  assert.equal(R.next("day", "2026-12-24", "2026-12-24"), "2026-12-28");             // 성탄절과 주말을 건너뛴다
  assert.equal(R.next("month:1:31", "2027-01-31", "2027-01-31"), "2027-02-28");
  assert.equal(R.next("month:1:31", "2027-02-28", "2027-02-28"), "2027-03-31");      // 짧은 달을 지나도 말일이 밀리지 않는다
  assert.equal(R.next("month:3:25", "2026-12-25", "2026-12-20"), "2027-03-25");
  assert.equal(R.next("month:12:29", "2028-02-29", "2028-03-02"), "2029-02-28");
  assert.equal(R.next("week:1", "", "2026-12-22"), "2026-12-29");
  assert.equal(R.next("", "2026-12-22", "2026-12-22"), "");
});

test("기한을 고치면 며칠인지도 따라간다", () => {
  assert.equal(R.follow("month:1:25", "2026-12-10"), "month:1:10");
  assert.equal(R.follow("month:1:31", "2027-02-28"), "month:1:31");
  assert.equal(R.follow("week:1", "2026-12-10"), "week:1");
});

test("이름과 첫 기한", () => {
  assert.equal(R.label("week:1", "2026-12-25"), "매주 금요일");
  assert.equal(R.label("month:1:31", "2026-12-31"), "매달 말일");
  assert.equal(R.label("month:12:15", "2026-03-15"), "매년 3월 15일");
  assert.equal(R.first("month:1:31", "", "2026-12-22"), "2026-12-31");
  assert.equal(R.first("day", "", "2026-12-26"), "2026-12-28");
  assert.ok(R.choices("month:1:7", "2026-12-22", "2026-12-22").some(([r]) => r === "month:1:7"));
});

test("적은 글에서 알아보기", () => {
  const T = "2026-12-22";                       // 화요일
  assert.deepEqual(R.read("매주 금요일 주간보고", T), { task: "주간보고", due: "2026-12-25", repeat: "week:1" });
  assert.deepEqual(R.read("매주 화 회의실 예약", T), { task: "회의실 예약", due: "2026-12-22", repeat: "week:1" });
  assert.deepEqual(R.read("매월 5일 정산", T), { task: "정산", due: "2027-01-05", repeat: "month:1:5" });
  assert.deepEqual(R.read("매달 말일 근태 확인", T), { task: "근태 확인", due: "2026-12-31", repeat: "month:1:31" });
  assert.deepEqual(R.read("매년 3월 15일 결산", T), { task: "결산", due: "2027-03-15", repeat: "month:12:15" });
  assert.deepEqual(R.read("매일 우편물 확인", T), { task: "우편물 확인", due: "2026-12-22", repeat: "day" });
  for (const text of ["매주 보고 양식 고치기", "매일유업 견적 받기", "매월 40일 정산", "보고서"]) assert.deepEqual(R.read(text, T), { task: text, due: "", repeat: "" });
});

test("날짜 앞말까지 읽어야 하는 기한은 어림잡지 않는다", () => {
  const u = (t) => R.until(t, "2026-12-22");
  assert.deepEqual(u("내년도 12월 30일까지 보고"), { task: "보고", due: "2027-12-30" });
  assert.deepEqual(u("26. 12. 30.까지 보고"), { task: "보고", due: "2026-12-30" });
  assert.deepEqual(u("1월 5일부터 1월 9일까지 휴가"), { task: "1월 5일부터 1월 9일까지 휴가", due: "2027-01-09" });
  for (const t of ["내후년 1월 5일까지 보고", "올 3월 1일까지 정리", "지난 12월 30일까지 자료", "차주 금요일까지 보고", "다음다음 주 금요일까지 보고", "1분기 말일까지 보고"]) assert.deepEqual(u(t), { task: t, due: "" });
});
test("띄어 적은 '다음 다음 주'와 버전 번호", () => {
  for (const t of ["다음 다음 주 금요일까지 보고", "다음 다음 달 10일까지 보고", "버전 27.1.3까지 지원"]) assert.deepEqual(R.until(t, "2026-12-22"), { task: t, due: "" });
  assert.equal(R.until("다음 주 금요일까지 보고", "2026-12-22").due, "2027-01-01");
});
