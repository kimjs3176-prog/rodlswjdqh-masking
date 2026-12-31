// SPDX-License-Identifier: AGPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import { moveFormula, shiftFormula, colName, colIndex } from '../src/core/refs.js';
import { parseInput, display, parseDate, ymd, editText } from '../src/core/value.js';
import { Book } from '../src/core/model.js';
import { readTable, detectHeader } from '../src/core/table.js';
import { normKey, prep, similarity } from '../src/core/text.js';
import { suggestKey, match, pickValue, compare, mergeTables, duplicates, aggregate, cleanCells, splitTable, sameValue } from '../src/core/tools.js';
import { parseCSV } from '../src/core/io.js';

const grid = rows => rows.map(r => r.map(v => v == null ? undefined : parseInput(String(v))));
const mk = (...sheets) => { const b = new Book('t'); sheets.forEach((r, i) => b.addSheet('S' + (i + 1), grid(r))); b.recalc(null); return b; };
const F = (f, rows = [[1, 2, 3]]) => { const b = mk([...rows, ['=' + f]]); return b.sheets[0].get(rows.length, 0).v; };
const set = (b, s, r, c, t) => b.edit('입력', [{ s, r, c, cell: parseInput(t, s.get(r, c)) }]);

test('열 이름', () => { for (const c of [0, 25, 26, 701, 702, 16383]) assert.equal(colIndex(colName(c)), c); assert.equal(colName(16383), 'XFD'); });

test('수식 이동과 행 삽입·삭제', () => {
  assert.equal(moveFormula('A1+$B$1&"A1"', 2, 1), 'B3+$B$1&"A1"');
  assert.equal(moveFormula('A1', -1, 0), '#REF!');
  assert.equal(moveFormula('LOG10(A1)', 1, 0), 'LOG10(A2)');
  const s = (f, at, n) => shiftFormula(f, 'S', 'S', 'r', at, n);
  assert.equal(s('SUM(A2:A5)', 2, 1), 'SUM(A2:A6)');
  assert.equal(s('SUM(A2:A5)', 1, -2), 'SUM(A2:A3)');
  assert.equal(s('A3', 2, -1), '#REF!');
  assert.equal(s("다른!A3+S!A3", 0, 1), '다른!A3+S!A4');
  assert.equal(s('SUM(A:A)', 0, 1), 'SUM(A:A)');
});

test('입력 해석', () => {
  assert.equal(parseInput('1,234').v, 1234);
  assert.equal(parseInput('010-1234-5678').v, '010-1234-5678');
  assert.equal(parseInput('00123').v, '00123');
  assert.equal(parseInput('1234567890123456').v, '1234567890123456');
  assert.equal(display(parseInput('2024.1.5')), '2024-01-05');
  assert.equal(parseInput('2024-02-30').v, '2024-02-30');
  assert.equal(parseDate('2024년 3월 1일'), ymd(2024, 3, 1));
  assert.equal(ymd(2024, 1, 1), 45292);
  assert.equal(display(parseInput('12.5%')), '12.50%');
  assert.equal(editText(parseInput('12.5%')), '12.5%');
});

test('수식 계산', () => {
  const t = [['가', 10, 'x'], ['나', 20, 'y'], ['다', 30, 'x']];
  const eq = (f, v) => assert.deepEqual(F(f, t), v, f);
  eq('SUM(B1:B3)', 60); eq('-2^2', 4); eq('1+2*3', 7); eq('(1+2)*3%', 0.09); eq('"a"&1+1', 'a2'); eq('2^3^2', 64);
  eq('VLOOKUP("나",A1:C3,2,FALSE)', 20); eq('IFERROR(VLOOKUP("라",A1:C3,2,0),"없음")', '없음');
  eq('INDEX(B1:B3,MATCH("다",A1:A3,0))', 30); eq('XLOOKUP("가",A1:A3,B1:B3)', 10);
  eq('SUMIF(C1:C3,"x",B1:B3)', 40); eq('COUNTIFS(C1:C3,"x",B1:B3,">10")', 1); eq('SUMPRODUCT((C1:C3="x")*B1:B3)', 40);
  eq('ROUND(2.5,0)', 3); eq('ROUND(-2.5,0)', -3); eq('ROUND(1.005,2)', 1.01); eq('ROUND(1234,-2)', 1200); eq('ROUNDUP(1.21,1)', 1.3);
  eq('TEXT(45292,"yyyy-mm-dd")', '2024-01-01'); eq('TEXT(1234.5,"#,##0")', '1,235'); eq('EOMONTH(DATE(2024,1,31),1)', 45351); eq('EDATE(DATE(2024,1,31),1)', 45351);
  eq('DATEDIF(DATE(2020,3,1),DATE(2024,2,29),"Y")', 3); eq('IF(B1>5,"큼","작음")', '큼'); eq('TEXTJOIN(",",TRUE,A1:A3)', '가,나,다');
  eq('SUM(A1:A3)', 0); eq('COUNTA(A1:A3)', 3); eq('MOD(-3,5)', 2); eq('COUNTIF(A1:A3,"*")', 3); eq('D9', 0); eq('LEFT(A1)', '가');
  assert.equal(F('MAXIFS(B1:B2,A1:A2,"x")', [['x', -10], ['x', -5]]), -5); eq('PRODUCT(D1:D3)', 0); eq('AND(TRUE,A1:A3)', true);
  assert.equal(F('AND(D1:D3)', t).e, '#VALUE!'); assert.equal(F('LEFT("abc",-1)').e, '#VALUE!'); assert.equal(F('SUBSTITUTE("abc","a","b",0)').e, '#VALUE!'); assert.equal(F('FIND("a","abc",0)').e, '#VALUE!');
  assert.equal(F('1/0').e, '#DIV/0!'); assert.equal(F('VLOOKUP("z",A1:C1,2,0)').e, '#N/A'); assert.equal(F('A1+"x"').e, '#VALUE!');
});

test('재계산: 의존 셀만 갱신, 순환 감지, 긴 연쇄, 실행 취소', () => {
  const b = mk([[1, '=A1*2', '=B1+1'], ['=SUM(A1:C1)']], [['=S1!C1']]);
  const [s, q] = b.sheets;
  assert.equal(q.get(0, 0).v, 3);
  set(b, s, 0, 0, '5');
  assert.deepEqual([s.get(0, 1).v, s.get(0, 2).v, s.get(1, 0).v, q.get(0, 0).v], [10, 11, 26, 11]);
  b.undoOnce(); assert.equal(q.get(0, 0).v, 3); b.redoOnce(); assert.equal(q.get(0, 0).v, 11);
  set(b, s, 0, 0, '=C1'); assert.match(s.get(0, 2).v.e, /순환/);
  set(b, s, 0, 0, '1'); assert.equal(s.get(0, 2).v, 3);
  const n = 20000, c = new Book('x'), z = c.addSheet('a', [[{ v: 1 }], ...Array.from({ length: n }, (_, i) => [{ v: null, f: `A${i + 1}+1` }])]);
  c.recalc(null); assert.equal(z.get(n, 0).v, n + 1);
  set(c, z, 0, 0, '10'); assert.equal(z.get(n, 0).v, n + 10);
});

test('지원하지 않는 수식은 기존 값을 지키고 표시만 남긴다', () => {
  const b = new Book('x'), s = b.addSheet('a', [[{ v: 1 }, { v: 7, f: 'OFFSET(A1,0,0)' }]]);
  b.recalc(null, true); assert.equal(s.get(0, 1).v, 7); assert.ok(!s.get(0, 1).u);
  b.recalc(null); assert.equal(s.get(0, 1).v, 7); assert.ok(s.get(0, 1).u);
});

test('행 삽입·삭제·정렬이 수식과 병합을 따라가고 되돌려진다', () => {
  const b = mk([['h', 'v'], ['b', 2], ['a', 1], ['c', 3], ['합', '=SUM(B2:B4)']]), s = b.sheets[0];
  s.merges = [{ r1: 4, c1: 2, r2: 5, c2: 3 }];
  b.insert(s, 'r', 2, 2); assert.equal(s.get(6, 1).f, 'SUM(B2:B6)'); assert.equal(s.merges[0].r1, 6);
  b.undoOnce(); assert.equal(s.get(4, 1).f, 'SUM(B2:B4)'); assert.equal(s.merges[0].r1, 4);
  b.remove(s, 'r', [1, 3]); assert.equal(s.get(2, 1).f, 'SUM(B2:B2)'); assert.equal(s.get(2, 1).v, 1);
  b.undoOnce();
  // 필터 머리글 위쪽 행을 삭제해도 필터가 유지되고 좌표만 따라온다
  b.insert(s, 'r', 0, 1); s.filter = { r1: 1, c1: 0, r2: 4, c2: 1, sel: {} };
  b.remove(s, 'r', [0]); assert.deepEqual([s.filter?.r1, s.filter?.r2], [0, 3]);
  b.undoOnce(); b.undoOnce();
  b.sort(s, 1, 3, 0, 1, [{ c: 0 }]); assert.deepEqual([1, 2, 3].map(r => s.get(r, 0).v), ['a', 'b', 'c']);
  b.renameSheet(s, '새 이름'); assert.equal(s.name, '새 이름');
});

test('머리글 찾기, 병합 채우기, 합계 행 제외', () => {
  const b = mk([['2024년 현황'], [], ['지역', '업체', '금액'], ['서울', '가', 1], [null, '나', 2], ['합계', null, 3]]), s = b.sheets[0];
  s.merges = [{ r1: 3, c1: 0, r2: 4, c2: 0 }];
  assert.equal(detectHeader(s), 2);
  const t = readTable(s);
  assert.deepEqual(t.headers.map(h => h.name), ['지역', '업체', '금액']);
  assert.deepEqual(t.rows, [3, 4]); assert.equal(t.totals, 1); assert.equal(t.cell(4, 0).v, '서울');
});

test('정규화와 유사도', () => {
  const o = { space: true, symbol: true, case: true, corp: true, zero: false }, k = (s, x = o) => normKey({ v: s }, x);
  assert.equal(k('㈜ 한빛 테크'), k('한빛테크 주식회사'));
  assert.equal(k('123-45-67890'), k(1234567890));
  assert.equal(k('1.5'), k(1.5)); assert.notEqual(k('1.5'), k(15));
  assert.notEqual(k('-5'), k('5'));
  assert.equal(k('2024.1.5'), normKey(parseInput('2024-01-05')));
  assert.equal(k('(주)'), '주'); assert.equal(k('  '), '');
  const sim = (a, b) => similarity(prep(a, k(a)), prep(b, k(b)));
  assert.ok(sim('한빛테크', '한빗테크') > 0.85); assert.ok(sim('한빛테크', '대성산업') < 0.5);
  assert.ok(sim('제1공장', '제2공장') < 0.85); assert.ok(sim('서울 농협', '농협 서울') > 0.95);
});

const A = [['업체명', '지역', '금액'], ['(주)한빛테크', '서울', 100], ['대성 산업', '부산', 200], ['미래농엄', '대구', 300], ['없는회사', '광주', 1], [null, '제주', 5], ['중복상사', '서울', 9]];
const B = [['상호', '사업자번호', '매출'], ['한빛테크 주식회사', '111-11-11111', 10], ['대성산업', '222-22-22222', 20], ['미래농업', '333-33-33333', 30], ['중복상사', '444-44-44444', 1], ['중복상사', '555-55-55555', 2]];
test('값 가져오기: 일치·유사·없음·빈칸·중복', async () => {
  const [a, b] = mk(A, B).sheets.map(s => readTable(s));
  const ex = await match(a, b, [{ a: 0, b: 0, mode: 'exact' }]);
  assert.deepEqual(ex.rows.map(x => x.status), ['none', 'same', 'none', 'none', 'empty', 'same']);
  assert.equal(ex.rows[5].dup, 2);
  assert.equal(pickValue(b, ex.rows[5].rows, 2, 'sum').v, 3);
  assert.equal(pickValue(b, ex.rows[5].rows, 1, 'join').v, '444-44-44444, 555-55-55555');
  const fz = await match(a, b, [{ a: 0, b: 0, mode: 'fuzzy' }], { auto: 0.9, review: 0.7 });
  assert.deepEqual(fz.rows.map(x => x.status), ['auto', 'same', 'auto', 'none', 'empty', 'same']);
  assert.equal(pickValue(b, [fz.rows[0].pick], 1, 'first').v, '111-11-11111');
});
test('값 가져오기: 1·2순위가 비슷하면 확인 필요, 일치 조건으로 범위 제한', async () => {
  const [a, b] = mk([['이름', '지역'], ['행복농원', '서울']], [['이름', '지역'], ['행복농완', '부산'], ['행복농온', '서울']]).sheets.map(s => readTable(s));
  assert.equal((await match(a, b, [{ a: 0, b: 0, mode: 'fuzzy' }], { auto: 0.8 })).rows[0].status, 'review');
  const r = (await match(a, b, [{ a: 1, b: 1, mode: 'exact' }, { a: 0, b: 0, mode: 'fuzzy' }], { auto: 0.8 })).rows[0];
  assert.equal(r.status, 'auto'); assert.equal(r.pick, 1);
});

test('기준 열 추천: 이름이 달라도 값이 겹치는 열', () => {
  const [a, b] = mk(A, B).sheets.map(s => readTable(s)), k = suggestKey(a, b);
  assert.deepEqual([k.a, k.b, k.exact], [0, 0, false]);
});

test('교차 검증', async () => {
  const [a, b] = mk([['코드', '금액', '일자'], ['A1', 100, '2024-01-05'], ['A2', 200, null], ['A3', 300, null], ['A5', 1, null], ['A5', 2, null], [null, 7, null]],
    [['코드', '금액', '일자'], ['a1', '100', '2024.1.5'], ['A2', 205, null], ['A4', 9, null], ['A5', 3, null]]).sheets.map(s => readTable(s));
  const o = { t: b, label: 'B', keys: [{ a: 0, b: 0 }], vals: [{ a: 1, b: 1 }, { a: 2, b: 2 }] };
  const { recs, stats: [s] } = await compare(a, [o]);
  assert.deepEqual({ ...s }, { label: 'B', both: 3, same: 1, diff: 2, cells: 2, onlyA: 1, onlyB: 1, dup: 1, empty: 1 });
  assert.equal(recs.find(r => r.type === 'diff').delta, 5);
  assert.equal((await compare(a, [o], { tol: 5, sumDup: true })).stats[0].diff, 0);
  assert.ok(sameValue(null, { v: 0 }, { tol: 0, space: true, zeroBlank: true }).ok); assert.ok(!sameValue(null, { v: 0 }).ok);
});

test('합치기·중복·집계·정리·나누기', async () => {
  const bk = mk([['이름', '금액'], ['가', 1], ['나', 2]], [['금액', '이 름', '비고'], [3, '가', 'x']]), [p, q] = bk.sheets.map(s => readTable(s));
  const m = mergeTables([{ t: p, book: 'f', sheet: 's1' }, { t: q, book: 'f', sheet: 's2' }]);
  assert.deepEqual(m.map(r => Array.from(r, c => c?.v)), [['원본 파일', '원본 시트', '이름', '금액', '비고'], ['f', 's1', '가', 1], ['f', 's1', '나', 2], ['f', 's2', '가', 3, 'x']]);
  const all = readTable(mk(m.map(r => Array.from(r, c => c?.v))).sheets[0]);
  assert.equal((await duplicates(all, [2])).length, 1);
  const g = aggregate(all, [2], [{ c: 3, fn: 'sum' }]).rows;
  assert.deepEqual(g.map(r => r.map(c => c?.v)), [['이름', '건수', '금액 합계'], ['가', 2, 4], ['나', 1, 2], ['합계', 3, 6]]);
  assert.deepEqual(splitTable(all, 2).map(x => [x.name, x.rows.length]), [['가', 3], ['나', 2]]);
  const f = mk([['a']]).sheets[0]; f.rows = [[{ v: '1234567890' }, { v: ' 1,000 ' }, { v: '20240105' }, { v: 1012345678 }, { v: '㈜  한빛' }]];
  const run = (c, ...o) => cleanCells(f, [[0, c]], o)[0]?.cell.v;
  assert.equal(run(0, 'biz'), '123-45-67890'); assert.equal(run(1, 'number'), 1000); assert.equal(run(2, 'date'), 45296); assert.equal(run(3, 'phone'), '010-1234-5678'); assert.equal(run(4, 'corp', 'trim'), '(주)한빛');
  const dz = readTable(mk([['업체'], ['한빛테크'], ['한빗테크'], ['다른곳']]).sheets[0]);
  assert.equal((await duplicates(dz, [0], { fuzzy: true }))[0].rows.length, 2);
});

test('CSV', () => assert.deepEqual(parseCSV('a,"b,""c"""\r\n1,"x\ny"\n'), [['a', 'b,"c"'], ['1', 'x\ny']]));

