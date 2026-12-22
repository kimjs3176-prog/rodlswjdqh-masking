// 홈의 달력(worknote/web/calendar.js) 시험. 혼자 돌리기: node --test tests/js/calendar.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const C = createRequire(import.meta.url)("../../worknote/web/calendar.js");
const on = (cells, kind) => cells.filter((c) => c[kind].length).map((c) => c.date.slice(5));

test("칸과 공휴일", () => {
  const cells = C.month("2026-12", [], [], "2026-12-22");
  assert.equal(cells.length, 35);
  assert.deepEqual([cells[0].date, cells[34].date], ["2026-11-29", "2027-01-02"]);
  assert.equal(cells.find((c) => c.date === "2026-12-25").holiday, "성탄절");
  assert.equal(C.month("2026-02", [], [], "2026-12-22").length, 28);          // 일요일에 시작하는 28일
  assert.deepEqual([C.move("2026-12", 1), C.move("2026-01", -1)], ["2027-01", "2025-12"]);
  assert.deepEqual([C.known("2026-12"), C.known("2040-01")], [true, false]);
});
test("할 일·회의·앞으로 돌아올 반복", () => {
  const tasks = [
    { task: "주간보고", due: "2026-12-04", repeat: "week:1", done: 0 },       // 밀린 것: 다음은 오늘 뒤의 금요일
    { task: "월말 정리", due: "2026-11-30", repeat: "month:1:31", done: 0 },
    { task: "끝낸 일", due: "2026-12-10", repeat: "", done: 1 },
    { task: "기한이 글", due: "연말", repeat: "", done: 0 },
  ];
  const cells = C.month("2026-12", tasks, [{ date: "2026-12-14 15:00" }, { date: "2026-12-14 09:00" }, { date: "" }], "2026-12-22");
  assert.deepEqual(on(cells, "tasks"), ["11-30", "12-04"]);
  assert.deepEqual(on(cells, "coming"), ["12-25", "12-31", "01-01"]);
  assert.deepEqual(cells.find((c) => c.meetings.length).meetings.map((x) => x.date.slice(11)), ["09:00", "15:00"]);
  assert.deepEqual(on(C.month("2027-02", tasks, [], "2026-12-22"), "coming"), ["01-31", "02-05", "02-12", "02-19", "02-26", "02-28", "03-05"]);
});
