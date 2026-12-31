// SPDX-License-Identifier: AGPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import { Book } from '../src/core/model.js';
import { readTable } from '../src/core/table.js';
import { match } from '../src/core/tools.js';

test('성능: 5천 × 2만 유사 매칭', async () => {
  const s1 = '가나다라마바사아자차카타파하', s2 = ['산업', '테크', '농업', '상사', '전자'], nm = i => s1[i % 14] + s1[(i / 14 | 0) % 14] + s1[(i / 196 | 0) % 14] + s1[(i / 2744 | 0) % 14] + s2[i % 5];
  const t = (n, k) => { const b = new Book('p'); b.addSheet('a', [[{ v: '이름' }], ...Array.from({ length: n }, (_, i) => [{ v: nm(i * k) + (k > 1 ? ' ㈜' : '') }])]); return readTable(b.sheets[0]); };
  const t0 = Date.now(), r = await match(t(5000, 3), t(20000, 1), [{ a: 0, b: 0, mode: 'fuzzy' }]);
  assert.ok(r.rows.every(x => x.cands.length)); console.log('유사 매칭', Date.now() - t0, 'ms');
});
