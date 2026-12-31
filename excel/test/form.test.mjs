// SPDX-License-Identifier: AGPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import ExcelJS from 'exceljs';
import { Book } from '../src/core/model.js';
import { parseInput, ymd, display } from '../src/core/value.js';
import { readTable } from '../src/core/table.js';
import { tokens, suggestTargets, fillForm, addForm, fileNames } from '../src/core/form.js';
import { filterRows, toList } from '../src/core/extract.js';
import { unpivot, pivot, transpose, splitCells, guessSep } from '../src/core/reshape.js';
import { saveXlsx, openFile } from '../src/core/io.js';

const cell = v => v == null ? undefined : typeof v === 'object' ? v : parseInput(String(v));
const mk = rows => { const b = new Book('t'), s = b.addSheet('자료', rows.map(r => r.map(cell))); b.recalc(null); return s; };
const vals = rows => rows.map(r => Array.from(r, x => x?.v ?? null));
const PNG = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==', 'base64');

test('양식 채우기: 이름표 옆 빈칸과 {{표시}}, 서식·인쇄 설정·그림 유지', async () => {
  const w = new ExcelJS.Workbook(), f = w.addWorksheet('확인서'), other = w.addWorksheet('기준'); other.getCell('A1').value = 5;
  f.pageSetup.orientation = 'landscape'; f.pageSetup.printArea = 'A1:D9'; f.headerFooter = { oddFooter: '&P' }; f.mergeCells('A1:D1'); f.getCell('A1').value = '{{업체}} 귀하 ({{신청일}})'; f.getCell('A1').font = { bold: true, size: 20 };
  f.getCell('A2').value = '성 명'; f.mergeCells('B2:C2'); f.getCell('B2').border = { top: { style: 'thin' } }; f.getCell('A3').value = '신청금액(원)'; f.getCell('B3').numFmt = '#,##0'; f.getCell('A4').value = '{{신청일}}'; f.getCell('A5').value = { formula: 'B3*2', result: 0 }; f.getCell('A6').value = { formula: '기준!A1', result: 5 }; f.getCell('A7').value = '{{없는 열}}'; f.getCell('A8').value = '전화'; f.getCell('B8').value = '(기재)';
  f.addImage(w.addImage({ buffer: PNG, extension: 'png' }), 'D2:D3');
  const src = (await openFile('양식.xlsx', await w.xlsx.writeBuffer())).sheets[0], t = readTable(mk([['성명', '업체', '신청금액', '신청일', '전화'], ['김하나', '가온', 1500, '2024-03-05', '010'], ['이두리', '누리', 2500, '2024-04-01', '011']]));
  assert.deepEqual(tokens(src).map(x => x.names.join()), ['업체,신청일', '신청일', '없는 열']);
  const g = suggestTargets(src, t); assert.deepEqual(g.map(x => x.at && [x.at.r, x.at.c]), [[1, 1], null, [2, 1], null, null]); assert.equal(g[1].token, true);
  const b = new Book('결과.xlsx'); t.rows.forEach(r => addForm(b, src, t.cell(r, 0).v, fillForm(src, t, r, g))); b.recalc(null);
  const z = b.sheets[1]; assert.equal(z.name, '이두리'); assert.equal(z.get(0, 0).v, '누리 귀하 (2024-04-01)'); assert.equal(z.get(0, 0).s.font.size, 20); assert.equal(z.get(1, 1).v, '이두리'); assert.equal(z.get(2, 1).v, 2500); assert.equal(display(z.get(2, 1)), '2,500'); assert.equal(display(z.get(3, 0)), '2024-04-01'); assert.equal(z.get(4, 0).v, 5000); assert.equal(z.get(5, 0).f, undefined); assert.equal(z.get(5, 0).v, 5); assert.equal(z.get(6, 0).v, '{{없는 열}}');
  assert.equal(src.get(1, 1)?.v ?? null, null);
  const o = new ExcelJS.Workbook(); await o.xlsx.load(await saveXlsx(b)); const s = o.worksheets[0]; assert.equal(s.pageSetup.orientation, 'landscape'); assert.equal(s.pageSetup.printArea, 'A1:D9'); assert.equal(s.headerFooter.oddFooter, '&P'); assert.equal(s.getImages().length, 1); assert.equal(o.worksheets[1].getImages()[0].range.tl.nativeCol, 3); assert.ok(s.getCell('C2').isMerged); assert.equal(s.getCell('B2').border.top.style, 'thin'); assert.equal(s.getCell('B2').value, '김하나');
  await saveXlsx(b); // 다시 저장해도 그림이 늘지 않는다
  const o2 = new ExcelJS.Workbook(); await o2.xlsx.load(await saveXlsx(b)); assert.equal(o2.worksheets[0].getImages().length, 1);
  assert.deepEqual(fileNames(['가/나', '가_나', '', 'A.', 'a']), ['가_나', '가_나 (2)', '_', 'A', 'a (2)']);
});
test('조건으로 골라내기', () => {
  const t = readTable(mk([['업체', '금액', '일자', '비고'], ['(주)가온', 100, '2024-01-05', null], ['누리', 200, '2024-02-10', '확인'], ['다솜', { v: '1,500원' }, { v: '2024.3.1' }, ' '], ['라온', null, '2024-12-31', '재확인']])), go = (l, o) => filterRows(t, l, o).map(r => t.cell(r, 0).v);
  assert.deepEqual(go([{ c: 1, op: 'ge', a: '200' }]), ['누리', '다솜']); assert.deepEqual(go([{ c: 1, op: 'between', a: '1,500', b: '150' }]), ['누리', '다솜']); assert.deepEqual(go([{ c: 2, op: 'between', a: '2024-02-01', b: '2024-03-31' }]), ['누리', '다솜']); assert.deepEqual(go([{ c: 2, op: 'eq', a: '2024-02-10' }]), ['누리']);
  assert.deepEqual(go([{ c: 3, op: 'has', a: '확인' }]), ['누리', '라온']); assert.deepEqual(go([{ c: 3, op: 'eq', a: '확인' }]), ['누리']); assert.deepEqual(go([{ c: 3, op: 'blank' }]), ['(주)가온', '다솜']); assert.deepEqual(go([{ c: 1, op: 'lt', a: 150 }]), ['(주)가온']); assert.deepEqual(go([{ c: 1, op: 'eq', a: '1500' }]), []);
  assert.deepEqual(go([{ c: 0, op: 'in', a: '가온\n누리' }]), ['누리']); assert.deepEqual(go([{ c: 0, op: 'in', a: '가온\n누리' }], { loose: true }), ['(주)가온', '누리']); assert.deepEqual(go([{ c: 0, op: 'nin', a: '가온, 누리' }], { loose: true }), ['다솜', '라온']);
  assert.deepEqual(go([{ c: 1, op: 'ge', a: '200' }, { c: 3, op: 'has', a: '확인' }]), ['누리']); assert.deepEqual(go([{ c: 1, op: 'le', a: '100' }, { c: 3, op: 'has', a: '재' }], { any: true }), ['(주)가온', '라온']); assert.throws(() => go([{ c: 1, op: 'ge', a: '가' }]), /숫자나 날짜/); assert.throws(() => go([{ c: 1, op: 'has', a: ' ' }]), /찾을 값/);
  assert.deepEqual(toList('가, 나\n1,500\n\n다'), ['가', '나', '1,500', '다']);
});
test('표 모양 바꾸기', () => {
  const t = readTable(mk([['업체', '1월', '2월', '10월'], ['가온', 1, 2, null], ['누리', 3, null, 4]])), u = unpivot(t, [0], { name: '월', value: '금액' });
  assert.deepEqual(vals(u.rows), [['업체', '월', '금액'], ['가온', '1월', 1], ['가온', '2월', 2], ['누리', '1월', 3], ['누리', '10월', 4]]); assert.equal(unpivot(t, [0], { blanks: true }).rows.length, 7); assert.throws(() => unpivot(t, [0, 1, 2, 3]), /열이 없습니다/);
  const back = readTable(mk(vals(u.rows).concat([['누리', '10월', 6], ['누리', '2월', '없음']]))), p = pivot(back, [0], 1, 2); assert.deepEqual(vals(p.rows), [['업체', '1월', '2월', '10월'], ['가온', 1, 2, null], ['누리', 3, null, 10]]); assert.equal(p.bad, 1); assert.deepEqual(vals(pivot(back, [0], 1, 2, 'count').rows)[2], ['누리', 1, 1, 2]);
  assert.deepEqual(vals(transpose(t).rows), [['업체', '가온', '누리'], ['1월', 1, 3], ['2월', 2, null], ['10월', null, 4]]);
  const s = readTable(mk([['사업', '업체', '값'], ['A', '가, 나,다', 1], ['B', '라', 2], ['C', null, 3]])); assert.deepEqual(guessSep(s, 1), [',', 1]);
  assert.deepEqual(vals(splitCells(s, 1, ',').rows), [['사업', '업체', '값'], ['A', '가', 1], ['A', '나', 1], ['A', '다', 1], ['B', '라', 2], ['C', null, 3]]); assert.deepEqual(vals(splitCells(s, 1, ',', 'cols').rows), [['사업', '업체 1', '업체 2', '업체 3', '값'], ['A', '가', '나', '다', 1], ['B', '라', null, null, 2], ['C', null, null, null, 3]]);
});
