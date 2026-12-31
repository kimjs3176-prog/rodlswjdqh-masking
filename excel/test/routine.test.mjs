// SPDX-License-Identifier: AGPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import { Book } from '../src/core/model.js';
import { parseInput } from '../src/core/value.js';
import { understand, execute, scratch } from '../src/core/say.js';
import { readLine, keepLine, runRoutine, personal } from '../src/core/routine.js';
import { summarize } from '../src/core/summary.js';
import { readTable } from '../src/core/table.js';

const mk = rows => { const b = new Book('t'), s = b.addSheet('신청', rows.map(r => r.map(v => v == null ? undefined : parseInput(String(v))))); b.recalc(null); return s; };
const H = ['업체명', '지역', '신청금액', '지원금액', '신청일', '비고'], A = [H, ['가온', '전주', 12345, 100, '2024-04-29', '보류'], ['누리', '익산', 20000, 200, '2024-05-07', null], ['다솜', '전주', 30550, 300, '2024-05-10', null]], T = new Date(2024, 4, 10);
const run = async (q, rows = A) => { const s = mk(rows), p = understand(q, s, { today: T }); assert.deepEqual(p.unknown, [], q); const w = p.query ? scratch(s) : s, r = await execute(p, w); return { s, r, p, names: r.tables?.[0][1].slice(1).map(x => x[0]?.v), v: (a, b) => s.get(a, b)?.v ?? null }; };

test('새 표현: 기간', async () => {
  for (const [q, l] of [['이번 주 자료만 뽑아줘', ['누리', '다솜']], ['지난주 자료 뽑아줘', ['가온']], ['오늘 신청한 업체', ['다솜']], ['최근 7일 신청만 뽑아줘', ['누리', '다솜']], ['최근 1개월 자료만', ['가온', '누리', '다솜']], ['4월 말까지 자료 뽑아줘', ['가온']], ['상반기 자료 중 전주만', ['가온', '다솜']], ['2024년 4월 말까지 자료만 뽑아줘', ['가온']]]) assert.deepEqual((await run(q)).names, l, q);
});
test('새 표현: 반올림·배·붙이기·합계 행·연번', async () => {
  let x = await run('신청금액 천원 단위로 반올림해줘'); assert.equal(x.v(0, 6), '신청금액 반올림'); assert.deepEqual([x.v(1, 6), x.v(3, 6)], [12000, 31000]); assert.equal((await run('신청금액을 만원 단위로 절사해줘')).v(3, 6), 30000);
  assert.equal((await run('신청금액 1.1배로 계산해줘')).v(2, 6), 22000); assert.equal((await run('신청금액의 두 배를 상한액 열로 만들어줘')).v(1, 6), 24690);
  x = await run('업체명 앞에 (주) 붙여줘'); assert.equal(x.v(1, 0), '(주)가온'); assert.equal((await run("지역 뒤에 '시' 붙여줘")).v(2, 1), '익산시');
  x = await run('맨 아래에 합계 넣어줘'); assert.equal(x.v(4, 0), '합계'); assert.equal(x.v(4, 2), 62895); assert.equal(x.v(4, 4), null); assert.equal(x.s.get(4, 2).f, 'SUM(C2:C4)'); x = await run('신청금액 합계 행 추가해줘'); assert.equal(x.v(4, 3), null); assert.equal(x.v(4, 2), 62895);
  x = await run('신청금액 합계 구해서 맨 아래에 넣어줘'); assert.equal(x.v(4, 2), 62895); assert.equal(x.v(4, 3), null); x = await run('업체명 뒤에 지역 붙여줘'); assert.equal(x.v(1, 6), '가온 전주'); assert.deepEqual((await run('전주에 신청한 업체')).names, ['가온', '다솜']);
  x = await run('연번 매겨줘'); assert.deepEqual([x.v(0, 0), x.v(3, 0), x.v(3, 1)], ['연번', 3, '다솜']); x.s.book.undoOnce(); assert.equal(x.v(0, 0), '업체명');
  x = await run('전주만 뽑아서 연번 매기고 합계 행 넣어줘'); assert.deepEqual(x.r.tables[0][1].map(r => [r[0]?.v, r[1]?.v, r[3]?.v]), [['연번', '업체명', '신청금액'], [1, '가온', 12345], [2, '다솜', 30550], ['합계', undefined, 42895]]);
  assert.equal(understand('자료 요약해줘', mk(A)).open, 'summary');
});
test('작업 순서: 저장한 뜻대로 다음 자료에 적용', async () => {
  const s = mk(A), lines = []; let cur = s; for (const q of ['보류 제외하고 뽑아줘', '지역별 신청금액 합계 큰 순으로']) { const { plan, error } = readLine({ text: q }, cur); assert.equal(error, null); lines.push(JSON.parse(JSON.stringify(keepLine(plan)))); }
  assert.deepEqual(lines[0].known, [{ text: '보류', col: '비고' }]); const v = r => r.sheet.rows.map(x => Array.from(x, y => y?.v)), before = JSON.stringify(s.rows);
  assert.deepEqual(v(await runRoutine(lines, s)).slice(1), [['전주', 1, 30550], ['익산', 1, 20000]]); assert.equal(JSON.stringify(s.rows), before);
  // 다음 달: 열 순서가 다르고 '보류'가 한 건도 없으며 다른 열에 같은 말이 있다
  const n = mk([['비고', '지역', '업체명', '신청금액'], [null, '보류', '나래', 5], ['완료', '김제', '마루', 7]]); assert.deepEqual(v(await runRoutine(lines, n)).slice(1), [['김제', 1, 7], ['보류', 1, 5]]);
  await assert.rejects(runRoutine(lines, mk([['업체명', '지역', '신청금액'], ['가', '나', 1], ['다', '라', 2]])), /1번째 줄.*'비고' 열이 없습니다/); await assert.rejects(runRoutine([...lines, { text: '적당히 정리해' }], s), /3번째 줄/);
  const sp = await runRoutine([{ text: '중복 제거해줘' }, { text: '지역별로 시트 나눠줘' }], s); assert.deepEqual(sp.tables.map(x => x[0]), ['전주', '익산']); await assert.rejects(runRoutine([{ text: '지역별로 시트 나눠줘' }, { text: '중복 제거해줘' }], s), /맨 끝/);
  assert.ok(personal('010-1234-5678 삭제')); assert.ok(!personal('전주만 뽑아줘'));
});
test('자료 요약: 종류와 값, 개인정보는 예를 보이지 않음', () => {
  const r = summarize(readTable(mk([['성명', '연락처', '지역', '금액', '신청일'], ['홍길동', '010-1111-2222', '전주', 10, '2024-01-02'], ['이두리', '010-3333-4444', '전주', 30, '2024-03-04'], ['이두리', '010-3333-4444', '전주', 30, '2024-03-04'], ['김하나', null, '익산', null, '2024-02-02']])));
  assert.equal(r.rows, 4); assert.equal(r.dup, 1); assert.deepEqual(r.cols.map(c => c.type), ['개인정보', '개인정보', '분류', '숫자', '날짜']); assert.ok(!/홍길동|010/.test(JSON.stringify(r.cols))); assert.equal(r.cols[2].detail, '전주 3, 익산 1'); assert.equal(r.cols[3].sum, 70); assert.equal(r.cols[3].blank, 1); assert.equal(r.cols[4].detail, '2024-01-02 ~ 2024-03-04');
});
