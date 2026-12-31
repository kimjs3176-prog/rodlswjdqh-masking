// SPDX-License-Identifier: AGPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import ExcelJS from 'exceljs';
import * as XLSX from 'xlsx/xlsx.mjs';
import { openFile, saveXlsx, toCSV, cssColor } from '../src/core/io.js';
import { parseInput, display, plain } from '../src/core/value.js';
import { Book } from '../src/core/model.js';

async function sample() {
  const wb = new ExcelJS.Workbook(), ws = wb.addWorksheet('자료');
  ws.addRow(['이름', '금액', '일자', '계']);
  ws.addRow(['가', 10, new Date(Date.UTC(2024, 0, 5)), { formula: 'B2*2', result: 20 }]);
  ws.addRow(['나', 20, new Date(Date.UTC(2024, 0, 6)), { sharedFormula: 'D2', result: 40 }]);
  ws.getCell('D4').value = { formula: 'SUM(D2:D3)', result: 60 };
  ws.getCell('A1').font = { bold: true }; ws.getCell('A1').fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFFFFF00' } };
  for (const r of [2, 3]) ws.getCell('C' + r).numFmt = 'yyyy-mm-dd';
  ws.mergeCells('F1:G2'); ws.getCell('F1').value = '병합';
  ws.views = [{ state: 'frozen', ySplit: 1 }]; ws.getColumn(1).width = 20; ws.autoFilter = 'A1:D3';
  ws.getCell('B2').dataValidation = { type: 'whole', operator: 'greaterThan', formulae: [0] };
  ws.addConditionalFormatting({ ref: 'B2:B3', rules: [{ type: 'cellIs', operator: 'greaterThan', priority: 1, formulae: [15], style: { font: { bold: true } } }] });
  const t = wb.addWorksheet('표'); t.addTable({ name: 'T1', ref: 'A1', headerRow: true, columns: [{ name: '코드', filterButton: true }, { name: '값' }], rows: [['a', 1], ['b', 2]] });
  wb.definedNames.add('자료!$B$2:$B$3', '금액범위');
  return wb.xlsx.writeBuffer();
}
const reload = async b => { const wb = new ExcelJS.Workbook(); await wb.xlsx.load(await saveXlsx(b)); return wb; };

test('xlsx 왕복: 서식·수식·병합·유효성 검사 보존', async () => {
  const b = await openFile('a.xlsx', await sample()), s = b.sheets[0];
  assert.equal(s.get(2, 3).f, 'B3*2'); assert.equal(display(s.get(1, 2)), '2024-01-05'); assert.equal(s.freeze.r, 1);
  b.edit('입력', [{ s, r: 1, c: 1, cell: parseInput('15', s.get(1, 1)) }, { s, r: 0, c: 1, cell: { v: '금액2', s: s.get(0, 1)?.s } }]);
  const t = b.sheets[1]; b.edit('입력', [{ s: t, r: 0, c: 1, cell: { v: '새값' } }]);
  let w = (await reload(b)).getWorksheet('자료');
  assert.equal(w.getCell('B2').value, 15); assert.equal(w.getCell('D4').result, 70); assert.equal(w.getCell('D3').formula, 'B3*2');
  assert.equal(w.getCell('A1').font.bold, true); assert.ok(w.getCell('G2').isMerged); assert.equal(+w.getCell('C2').value, Date.UTC(2024, 0, 5));
  assert.ok(w.getCell('B2').dataValidation); assert.equal(w.workbook.getWorksheet('표').getCell('B1').value, '새값');
  b.insert(s, 'r', 1, 1); b.insert(s, 'c', 0, 1);
  w = (await reload(b)).getWorksheet('자료');
  assert.equal(w.getCell('E5').formula, 'SUM(E3:E4)'); assert.equal(w.getCell('E5').result, 70);
  assert.equal(w.conditionalFormattings[0].ref, 'C3:C4'); assert.equal(w.getCell('C3').dataValidation.type, 'whole'); assert.ok(w.getCell('H3').isMerged);
  assert.equal(w.getColumn(2).width, 20); assert.deepEqual(w.workbook.definedNames.model[0].ranges, ["'자료'!$C$3:$C$4"]);
  b.undoOnce(); b.undoOnce(); w = (await reload(b)).getWorksheet('자료'); assert.equal(w.getCell('D4').formula, 'SUM(D2:D3)');
});

test('xls·HTML·CSV(CP949)·암호·손상 파일', async () => {
  const wb = XLSX.utils.book_new(); XLSX.utils.book_append_sheet(wb, XLSX.utils.aoa_to_sheet([['이름', '값'], ['가', 1]]), '시트');
  const x = await openFile('a.xls', XLSX.write(wb, { type: 'array', bookType: 'biff8' })); assert.equal(x.sheets[0].get(1, 0).v, '가');
  const w = await reload(x); assert.equal(w.getWorksheet('시트').getCell('B2').value, 1);
  const h = await openFile('b.xls', new TextEncoder().encode('<html><meta charset="utf-8"><table><tr><td>코드</td><td>금액</td></tr><tr><td>00123</td><td>1,000</td></tr></table></html>'));
  assert.equal(h.sheets[0].get(1, 0).v, '00123'); assert.equal(h.sheets[0].get(1, 1).v, 1000);
  const c = await openFile('c.csv', Uint8Array.from([0xb0, 0xa1, 0x2c, 0x30, 0x31, 0x30])); assert.equal(c.sheets[0].get(0, 0).v, '가'); assert.equal(plain(c.sheets[0].get(0, 1)), '010');
  assert.equal(toCSV(c.sheets[0]), '\ufeff가,010');
  await assert.rejects(openFile('d.xlsx', Uint8Array.from([0x50, 0x4b, 1, 2, 3])), /손상/);
  await assert.rejects(openFile('d.xlsx', Uint8Array.from([1, 0, 1, 2, 3])), /DRM/);
});

test('새 문서 저장, 시트 이름 규칙, 색상', async () => {
  const b = new Book('n'); b.addSheet('a/b:c', [[{ v: '=1+1' }]]); b.addSheet('a b c');
  const w = await reload(b); assert.deepEqual(w.worksheets.map(s => s.name), ['a b c', 'a b c (2)']); assert.equal(w.worksheets[0].getCell('A1').value, '=1+1');
  assert.equal(cssColor({ indexed: 63 }), '#333333'); assert.equal(cssColor({ indexed: 10 }), '#FF0000'); assert.equal(cssColor({ theme: 0, tint: -0.5 }), '#808080');
});
