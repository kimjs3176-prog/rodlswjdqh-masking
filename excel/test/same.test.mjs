// SPDX-License-Identifier: AGPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import { Book } from '../src/core/model.js';
import { parseInput, ymd } from '../src/core/value.js';
import { readTable } from '../src/core/table.js';
import { variants, unify, runs, mergeSame, blankSame, applyFill, gather, combine, suggestHow } from '../src/core/same.js';
import { series } from '../src/core/series.js';
import { saveXlsx, openFile } from '../src/core/io.js';

const mk = rows => { const b = new Book('t'), s = b.addSheet('자료', rows.map(r => r.map(v => v == null ? undefined : typeof v === 'object' ? v : parseInput(String(v))))); b.recalc(null); return s; };
const col = (s, c) => s.rows.slice(1).map(r => r?.[c]?.v ?? null);
const D = [['지역', '시군', '업체', '금액'], ['전북', '전주', '가온', 10], ['전북', '전주', '누리', 20], ['전북', '익산', '가온', 30], ['경기', '익산', '다솜', 40], ['전북', '전주', '가온', 50]];

test('표기 통일: 많이 쓴 표기로, 수식 칸은 제외', async () => {
  const s = mk([['업체', '값'], ['(주)가온', 1], ['가온', 2], ['주식회사 가온', 3], ['(주)가온', 4], ['누리', 5], ['="가온"', 6]]), t = readTable(s), g = await variants(t, 0);
  assert.equal(g.length, 1); assert.equal(g[0].to, '(주)가온'); assert.equal(g[0].list.length, 3);
  const r = unify(t, 0, g[0].list.map(x => ({ rows: x.rows, to: g[0].to, like: g[0].list[0].cell }))); assert.equal(r.formulas, 1); s.book.edit('x', r.changes); assert.deepEqual(col(s, 0), ['(주)가온', '(주)가온', '(주)가온', '(주)가온', '누리', '가온']);
  const f = mk([['이름'], ['전라북도청'], ['전라북도청'], ['전라븍도청'], ['경기도청']]); assert.equal((await variants(readTable(f), 0)).length, 0); assert.equal((await variants(readTable(f), 0, { fuzzy: true }))[0].list[1].text, '전라븍도청');
});
test('이어진 같은 값: 왼쪽 열이 바뀌면 끊김', () => {
  assert.deepEqual(runs(readTable(mk(D)), [0, 1]), [{ c: 0, r1: 1, r2: 3 }, { c: 1, r1: 1, r2: 2 }]);
});
test('병합 → 채우기로 원래대로, 저장해도 유지', async () => {
  const s = mk(D); assert.equal(mergeSame(readTable(s), [0, 1]), 2); assert.equal(s.merges.length, 2); assert.deepEqual(col(s, 0), ['전북', null, null, '경기', '전북']); assert.equal(mergeSame(readTable(s), [0, 1]), 2); assert.equal(s.merges.length, 2);
  const o = (await openFile('a.xlsx', await saveXlsx(s.book))).sheets[0]; assert.equal(o.merges.length, 2);
  applyFill(readTable(s), [0, 1]); assert.equal(s.merges.length, 0); assert.deepEqual(col(s, 0), ['전북', '전북', '전북', '경기', '전북']); assert.deepEqual(col(s, 1), ['전주', '전주', '익산', '익산', '전주']);
  s.book.undoOnce(); assert.equal(s.merges.length, 2);
  const w = mk(D); w.merges.push({ r1: 2, r2: 2, c1: 0, c2: 1 }); assert.throws(() => mergeSame(readTable(w), [0]), /여러 열에 걸쳐/); assert.deepEqual(col(w, 0), col(mk(D), 0));
});
test('어긋난 기존 병합은 다시 나눈다', () => { const s = mk([['가', '나'], ['1조', '전주'], ['1조', null], ['2조', null], ['2조', '익산']]); s.merges.push({ r1: 1, r2: 3, c1: 1, c2: 1 }); mergeSame(readTable(s), [0, 1]); assert.deepEqual(s.merges.map(m => [m.r1, m.r2, m.c1]), [[1, 2, 0], [3, 4, 0], [1, 2, 1]]); assert.deepEqual(col(s, 1), ['전주', null, '전주', '익산']); });
test('반복 값 비우기와 다시 채우기', () => { const s = mk(D); s.book.edit('x', blankSame(readTable(s), [0])); assert.deepEqual(col(s, 0), ['전북', null, null, '경기', '전북']); applyFill(readTable(s), [0]); assert.deepEqual(col(s, 0), col(mk(D), 0)); });
test('같은 값끼리 모으기: 수식도 함께 이동, 소계가 있으면 중단', () => {
  const s = mk([['업체', '금액', '두배'], ['가', 1, '=B2*2'], ['나', 2, '=B3*2'], ['가', 3, '=B4*2'], [null, 9, '=B5*2'], ['나', 4, '=B6*2']]); gather(readTable(s), [0]); assert.deepEqual(col(s, 1), [1, 3, 2, 4, 9]); assert.deepEqual(col(s, 2), [2, 6, 4, 8, 18]); assert.equal(s.get(2, 2).f, 'B3*2'); s.book.undoOnce(); assert.deepEqual(col(s, 1), [1, 2, 3, 9, 4]);
  gather(readTable(s), [0], 'asc'); assert.deepEqual(col(s, 1), [1, 3, 2, 4, 9]); assert.equal(gather(readTable(s), [0]), 0);
  const t = mk([['업체', '금액'], ['가', 1], ['나', 2], ['소계', 3], ['가', 4]]); assert.throws(() => gather(readTable(t), [0]), /소계/);
});
test('한 행으로 합치기', () => {
  const t = readTable(mk([...D, [null, '군산', '라', 7], [null, '군산', '마', '없음']])); const r = combine(t, [0], { 1: 'join', 2: 'count', 3: 'sum' });
  assert.deepEqual(r.rows.map(x => x.map(y => y?.v ?? null)), [['지역', '시군', '업체', '금액', '합친 행 수'], ['전북', '전주, 익산', 4, 110, 4], ['경기', '익산', 1, 40, 1], [null, '군산', 1, 7, 1], [null, '군산', 1, '없음', 1]]); assert.equal(r.bad, 1);
  assert.equal(suggestHow(t, 1, '시군'), 'join'); assert.equal(suggestHow(readTable(mk(D)), 3, '금액'), 'sum');
});
test('채우기: 숫자·날짜·요일·글자', () => {
  const go = (l, n = 4) => { const c = l.map(v => typeof v === 'object' ? v : parseInput(v)), f = series(c); return Array.from({ length: n }, (_, i) => f(c.length + i)?.v); };
  assert.deepEqual(go(['1', '3']), [5, 7, 9, 11]); assert.deepEqual(go(['5']), [5, 5, 5, 5]); assert.deepEqual(go(['1', '2', '5'], 3), [1, 2, 5]); assert.deepEqual(go(['0.1', '0.2'], 2), [0.3, 0.4]);
  assert.deepEqual(go(['2024-02-28'], 2), [ymd(2024, 2, 29), ymd(2024, 3, 1)]); assert.deepEqual(go(['2024-01-31', '2024-02-29'], 2), [ymd(2024, 3, 31), ymd(2024, 4, 30)]); assert.deepEqual(go(['2024-01-15', '2024-02-15'], 2), [ymd(2024, 3, 15), ymd(2024, 4, 15)]); assert.deepEqual(go(['2024-01-01', '2024-01-08'], 1), [ymd(2024, 1, 15)]);
  assert.deepEqual(go(['토']), ['일', '월', '화', '수']); assert.deepEqual(go([{ v: '11월' }], 3), ['12월', '1월', '2월']); assert.deepEqual(go([{ v: '제1호' }], 2), ['제2호', '제3호']); assert.deepEqual(go([{ v: 'A009' }], 2), ['A010', 'A011']);
  assert.deepEqual(go([{ v: '010-1234-5678' }], 1), ['010-1234-5678']); assert.deepEqual(go(['가', '나'], 3), ['가', '나', '가']); assert.equal(series([{ v: 3 }, { v: 4 }])(-1).v, 2);
});
test('성능: 5만 행 모으기·합치기', () => { const s = mk([['키', '값']]); s.rows.push(...Array.from({ length: 50000 }, (_, i) => [{ v: 'k' + i % 3000 }, { v: 1 }])); const a = Date.now(); gather(readTable(s), [0]); assert.equal(combine(readTable(s), [0], { 1: 'sum' }).after, 3000); assert.ok(Date.now() - a < 5000); });
