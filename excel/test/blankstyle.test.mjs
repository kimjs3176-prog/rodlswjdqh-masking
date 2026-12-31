// SPDX-License-Identifier: AGPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import ExcelJS from 'exceljs';
import { openFile, saveXlsx } from '../src/core/io.js';

test('값 없는 칸의 테두리·표시 형식은 열고 고치고 저장해도 남는다', async () => {
  const w = new ExcelJS.Workbook(), f = w.addWorksheet('a'); f.getCell('A1').value = '성명'; f.getCell('B1').border = { top: { style: 'thin' } }; f.getCell('B1').numFmt = '#,##0'; f.getCell('A5').fill = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFFF0000' } }; f.getCell('A6').value = 1;
  const b = await openFile('a.xlsx', await w.xlsx.writeBuffer()), s = b.sheets[0]; assert.equal(s.get(0, 1)?.s?.numFmt, '#,##0');
  b.insert(s, 'r', 5, 1); const o = new ExcelJS.Workbook(); await o.xlsx.load(await saveXlsx(b)); const g = o.worksheets[0];
  assert.equal(g.getCell('B1').border?.top?.style, 'thin'); assert.equal(g.getCell('A5').fill?.fgColor?.argb, 'FFFF0000'); assert.equal(g.getCell('A7').value, 1); assert.deepEqual(s.used(), { rows: 7, cols: 1 });
});
