// 통합 검색의 바로 답하기(worknote/web/quick.js) 시험. 번호는 모두 지어낸 것이다.
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const need = createRequire(import.meta.url), Q = need("../../worknote/web/quick.js"), O = need("../../worknote/web/office.js");
const NOW = "2026-12-30", titles = (q) => Q.answers(q, NOW).map((a) => a.title);

test("날짜", () => {
  for (const [q, want] of [["30일 뒤", "2027. 1. 29.(금)"], ["오늘부터 7일 후", "2027. 1. 6.(수)"], ["3일 전", "2026. 12. 27.(일)"], ["근무일 3일 뒤", "2027. 1. 5.(화)"], ["5영업일 뒤", "2027. 1. 7.(목)"],
    ["2주 뒤", "2027. 1. 13.(수)"], ["2개월 뒤", "2027. 2. 28.(일)"], ["1년 뒤", "2027. 12. 30.(목)"], ["2025-03-01", "2025. 3. 1.(토)"], ["2027.2.7", "2027. 2. 7.(일)"], ["1/15", "2027. 1. 15.(금)"], ["금요일", "2027. 1. 1.(금)"]])
    assert.deepEqual(titles(q), [want], q);
  assert.match(Q.answers("금요일", NOW)[0].desc, /2일 뒤.*신정/);
  assert.match(Q.answers("2031-01-02", NOW)[0].desc, /공휴일 확인 필요/);
  assert.deepEqual(titles("2027-02-30"), []);
});

test("셈과 금액", () => {
  for (const [q, want] of [["1200000*1.1", "1,320,000"], ["(3+4)×2", "14"], ["1,000,000원 / 3", "333,333.333333"], ["500000*10%", "50,000"], ["0.1+0.2", "0.3"], ["-5+2", "-3"]]) assert.deepEqual(titles(q), [want], q);
  for (const q of ["12/24", "2026-12-30", "02-123-4567", "010-1234-5678", "3/0", "3+", "2026", "홍길동", "1.35.0", "12-3", "이만", "천안", "010123"]) assert.equal(Q.calc(q) ?? null, null, q);
  assert.deepEqual(titles("1234000"), ["금1,234,000원(금일백이십삼만사천원)", "일금 일백이십삼만사천원정 (₩1,234,000)"]);
  assert.equal(titles("삼백이십만원")[0], "금3,200,000원(금삼백이십만원)");
  assert.deepEqual(titles("부가세 1100000"), ["공급가액 1,000,000원 + 부가세 100,000원", "합계 1,210,000원"]);
  for (const q of ["2026", "이만", "천안", "조", "만", "01012345678", "홍길동", "억새", "3층", "일정", "보고서 30000"]) assert.deepEqual(titles(q), [], q);
});

test("번호와 넣기", () => {
  assert.equal(Q.answers("124-81-00998", NOW)[0].company, "1248100998");
  assert.match(Q.answers("124-81-00999", NOW)[0].desc, /잘못 적은/);
  assert.equal(Q.answers("1248100998", NOW)[0].company, "1248100998");
  const [t] = Q.answers("할일 1/8까지 견적 받기", NOW);
  assert.deepEqual([t.todo.task, t.todo.due], ["견적 받기", "2027-01-08"]);
  assert.equal(Q.answers("메모 회의실 예약", NOW)[0].note, "회의실 예약");
  assert.deepEqual(titles("할 일"), []);
});

test("공휴일: 대체공휴일 규정과 맞는지", () => {       // 토·일에 걸린 날의 다음 근무일이 쉬는 날이어야 한다. 설날·추석은 일요일에 걸렸을 때만, 신정·현충일은 없다
  for (const y of [2027, 2028, 2029]) for (const [md, name, sat] of [["03-01", "삼일절", 1], ["05-01", "노동절", 1], ["05-05", "어린이날", 1], ["07-17", "제헌절", 1], ["08-15", "광복절", 1], ["10-03", "개천절", 1], ["10-09", "한글날", 1], ["12-25", "성탄절", 1]]) {
    const date = `${y}-${md}`, d = new Date(`${date}T00:00`).getDay();
    assert.match(O.HOLIDAYS[date], new RegExp(name));
    if (d === 0 || d === 6 && sat) { const n = new Date(`${date}T00:00`); n.setDate(n.getDate() + (d === 6 ? 2 : 1)); assert.match(O.HOLIDAYS[O.iso(n)] || "", /대체/, date); }
  }
});

test("시각: 이어진 끝 시각은 앞 시각보다 늦은 쪽으로, 알 수 없으면 사람이 확인", () => {
  const W = need("../../worknote/web/writing.js"), fix = (t) => W.apply(t, W.check(t));
  for (const [q, want] of [["회의: 오후 2시 30분~4시 30분", "회의: 14:30~16:30"], ["오후 1시 30분부터 3시 30분까지", "13:30부터 15:30까지"], ["오전 10시~2시 30분", "10:00~14:30"], ["오후 2:30~4:30", "14:30~16:30"], ["12시 30분", "12:30"], ["09시 30분", "09:30"], ["내일 2시 30분에 시작", "내일 2시 30분에 시작"]]) assert.equal(fix(q), want);
  assert.equal(W.check("내일 2시 30분에 시작")[0].to, null);
});

test("기한: 날짜 뒤에 요일을 함께 적어도 날짜를 따른다", () => {
  const R = need("../../worknote/web/repeat.js");
  assert.deepEqual({ ...R.until("1월 11일 월요일까지 예산 보고", NOW) }, { task: "예산 보고", due: "2027-01-11" });
  assert.deepEqual({ ...R.until("2027-01-15 금요일까지 자료 제출", NOW) }, { task: "자료 제출", due: "2027-01-15" });
  for (const t of ["1월 둘째 주 금요일까지 견적", "다음 달 첫 월요일까지 보고", "마지막 금요일까지 보고"]) assert.equal(R.until(t, NOW).due, "", t);
});
