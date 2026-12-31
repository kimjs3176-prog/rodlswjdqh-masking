// SPDX-License-Identifier: AGPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import ExcelJS from 'exceljs';
import { Book } from '../src/core/model.js';
import { parseInput, ymd } from '../src/core/value.js';
import { readTable } from '../src/core/table.js';
import { RECIPES, buildFormula, compile, preview, applyBatch } from '../src/core/batch.js';
import { suggestKey } from '../src/core/tools.js';
import { inspect, validBiz } from '../src/core/inspect.js';
import { saveXlsx, openFile } from '../src/core/io.js';
import { toFile, fromFile } from '../src/core/refs.js';

const mk = rows => { const b = new Book('t'), s = b.addSheet('자료', rows.map(r => r.map(v => v == null ? undefined : parseInput(String(v))))); b.recalc(null); return s; };
const DATA = [['업체', '수량', '단가(원)', '일자', '코드'], ['가온', 2, 1500, '2024-03-05', '전북-전주-덕진'], ['누리', 3, 1000, '2024-12-31', '전북-익산'], ['가온', null, 700, null, null]];
const run = (id, v, rows = DATA) => { const r = RECIPES.find(x => x.id === id), t = readTable(mk(rows)); return preview(t, buildFormula(r, v)).list.map(x => x.v?.e ?? x.v); };

test('바로 쓰는 계산', () => {
  const eq = (id, v, w) => assert.deepEqual(run(id, v), w, id);
  eq('sum', { l: ['수량', '단가(원)'] }, [1502, 1003, 700]); eq('avg', { l: ['수량', '단가(원)'] }, [751, 501.5, 700]);
  eq('two', { a: '수량', o: '*', b: '단가(원)' }, [3000, 3000, '']); eq('const', { a: '단가(원)', o: '*', n: 2 }, [3000, 2000, 1400]);
  eq('rate', { a: '수량', b: '단가(원)' }, [2 / 1500, 0.003, '']); eq('share', { a: '단가(원)' }, [1500 / 3200, 1000 / 3200, 700 / 3200]);
  eq('round', { a: '단가(원)', m: 'ROUND', n: '-3' }, [2000, 1000, 1000]); eq('vat', { a: '단가(원)', m: 'net' }, [1364, 909, 636]); eq('rank', { a: '단가(원)', o: '0' }, [1, 2, 3]);
  eq('join', { l: ['업체', '수량'], s: '/' }, ['가온/2', '누리/3', '가온']); eq('cut', { a: '업체', m: 'RIGHT', s: 1, n: 1 }, ['온', '리', '온']); eq('split', { a: '코드', s: '-', n: 2 }, ['전주', '익산', '']);
  eq('repl', { a: '업체', x: '가', y: '나' }, ['나온', '누리', '나온']); eq('affix', { a: '업체', x: '', y: ' "귀하"' }, ['가온 "귀하"', '누리 "귀하"', '가온 "귀하"']);
  eq('dpart', { a: '일자', m: 'q' }, ['2024년 1분기', '2024년 4분기', '']); eq('dpart', { a: '일자', m: 'w' }, ['화', '화', '']); eq('dadd', { a: '일자', n: 2, m: 'm' }, [ymd(2024, 5, 5), ymd(2025, 2, 28), '']);
  eq('if', { a: '수량', o: '>=', x: '3', y: '많음', n: '적음' }, ['적음', '많음', '']); eq('grade', { a: '단가(원)', l: '0:하, 1500:상,1000:중' }, ['상', '중', '하']); eq('fill', { a: '수량', x: '0' }, [2, 3, 0]);
  eq('gsum', { a: '업체', m: 'sum', b: '단가(원)' }, [2200, 1000, 2200]); eq('gsum', { a: '업체', m: 'cnt', b: '수량' }, [2, 1, 2]); eq('gsum', { a: '업체', m: 'nth', b: '수량' }, [1, 1, 2]);
  assert.deepEqual(run('mask', { a: '이름', n: 1, m: 1 }, [['이름'], ['홍길동'], ['김철'], ['남궁민수'], ['이']]), ['홍*동', '김*', '남**수', '이*']);
  for (const r of RECIPES) { const v = Object.fromEntries(r.a.map(a => [a.k, a.type === 'cols' ? ['수량', '단가(원)'] : a.type === 'col' ? (r.cat === '날짜' ? '일자' : '수량') : a.def])); assert.ok(preview(readTable(mk(DATA)), buildFormula(r, v)).list.every(x => x.v !== undefined), r.id); }
});
test('직접 쓴 식: 따옴표 안은 그대로, 없는 열은 안내', () => {
  const t = readTable(mk(DATA));
  assert.equal(compile('=[수량]*[단가(원)]&"[수량]"', t).at(1), 'B2*C2&"[수량]"'); assert.equal(compile('SUM([수량:전체])', t).at(2), 'SUM($B$2:$B$4)');
  assert.equal(compile('[값:전체]', readTable(mk([['값', '값:전체'], [1, 2]]))).at(1), 'B2');
  assert.throws(() => preview(t, '[없음]+1'), /없는 열입니다: 없음/);
});
test('적용: 새 열은 수식, 자기 열 덮어쓰기는 값, 한 번에 되돌리기', () => {
  const s = mk(DATA), b = s.book; let r = applyBatch(readTable(s), '[수량]*[단가(원)]', { name: '금액', nf: '#,##0' });
  b.edit('일괄 계산', r.changes); assert.equal(s.get(0, 5).v, '금액'); assert.equal(s.get(1, 5).f, 'B2*C2'); assert.equal(s.get(1, 5).v, 3000);
  b.edit('입력', [{ s, r: 1, c: 1, cell: { v: 10 } }]); assert.equal(s.get(1, 5).v, 15000); b.undoOnce(); b.undoOnce(); assert.equal(s.get(1, 5), undefined);
  r = applyBatch(readTable(s), 'ROUND([단가(원)],-3)', { to: 2 }); assert.ok(r.forced); b.edit('일괄 계산', r.changes); assert.equal(s.get(1, 2).v, 2000); assert.equal(s.get(1, 2).f, undefined);
  assert.throws(() => applyBatch(readTable(s), 'OFFSET([수량],0,0)', { asValue: true }), /계산할 수 없는/);
});
test('최신 함수는 접두어를 붙여 저장하고 읽을 때 뗀다', async () => {
  assert.equal(toFile('textjoin(",",TRUE,A1)&"TEXTJOIN("'), '_xlfn.TEXTJOIN(",",TRUE,A1)&"TEXTJOIN("'); assert.equal(fromFile('_xlfn._xlws.SORT(A1:A2)'), 'SORT(A1:A2)');
  const b = new Book('x'); b.addSheet('a', [[{ v: 1 }, { v: null, f: 'IFS(A1=1,"하나")' }]]); b.recalc(null); const buf = await saveXlsx(b), w = new ExcelJS.Workbook(); await w.xlsx.load(buf);
  assert.equal(w.worksheets[0].getCell('B1').formula, '_xlfn.IFS(A1=1,"하나")'); assert.equal((await openFile('x.xlsx', buf)).sheets[0].get(0, 1).f, 'IFS(A1=1,"하나")');
});
test('자료 점검', () => {
  assert.ok(validBiz('220-81-62517')); assert.ok(!validBiz('220-81-62518'));
  const s = mk([['사번', '금액', '일자', '이름'], ['1', 10, '2024-01-01', '가'], ['2', 20, '2024-01-02', '나'], ['2', 30, '미정', '다'], ['4', '없음', '2024-01-04', null], ['5', 50, '2024-01-05', '마']]); s.rows[1][3] = { v: ' 가' }; s.rows[2][1] = { v: '20' };
  assert.deepEqual(inspect(readTable(s)).map(x => [x.kind, x.name, x.rows]), [['mixed', '금액', [4]], ['date', '일자', [3]], ['textnum', '금액', [2]], ['dup', '사번', [2, 3]], ['blank', '이름', [4]], ['space', '이름', [1]]]);
});
test('성능: 3만 행 항목별 합계', () => { const b = new Book('p'), s = b.addSheet('a', [[{ v: '키' }, { v: '값' }], ...Array.from({ length: 30000 }, (_, i) => [{ v: '항목' + i % 5000 }, { v: 1 }])]); const t = Date.now(), r = preview(readTable(s), 'SUMIF([키:전체],[키],[값:전체])'); assert.ok(r.list.every(x => x.v === 6)); assert.ok(Date.now() - t < 5000); });
test('비교 방식 추천: 법인 표기만 다른 자료가 있으면 유사 비교', () => {
  const t = l => readTable(mk([['업체명', '값'], ...l.map((x, i) => [x, i + 1])]));
  assert.equal(suggestKey(t(['가온', '누리']), t(['(주)누리', '가온'])).exact, false); assert.equal(suggestKey(t(['가온', '누리']), t(['누리', '가온'])).exact, true);
});
