// SPDX-License-Identifier: AGPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { Book } from '../src/core/model.js';
import { parseInput } from '../src/core/value.js';
import { scan, hide, findIn, PII } from '../src/core/privacy.js';
import { openFile, saveXlsx } from '../src/core/io.js';

const mk = rows => { const b = new Book('t.xlsx'), s = b.addSheet('명단', rows.map(r => r.map(v => v == null ? undefined : typeof v === 'object' ? v : parseInput(String(v))))); b.recalc(null); return s; };
const kinds = (v, h) => findIn({ v }, h).map(x => x.kind);
test('개인정보 찾기: 진짜 모양만', () => {
  assert.deepEqual(kinds('홍길동 900101-1234567 / 010-1234-5678, hong@a.co.kr'), ['rrn', 'phone', 'email']); assert.deepEqual(kinds('991301-1234567'), []); assert.deepEqual(kinds('123-45-67890'), []); assert.deepEqual(kinds('2024-03-05'), []); assert.deepEqual(kinds('4111-1111-1111-1111'), ['card']); assert.deepEqual(kinds('4111-1111-1111-1112'), []); assert.deepEqual(kinds('11-12-345678-90'), ['license']); assert.deepEqual(kinds('M12345678'), ['passport']);
  assert.deepEqual(kinds('전북 전주시 덕진구 기린대로 123 4층'), ['address']); assert.deepEqual(kinds('전북 지역 농가'), []); assert.deepEqual(kinds(9001011234567), ['rrn']); assert.deepEqual(kinds(1012345678), []); assert.deepEqual(kinds(1012345678, ['phone']), ['phone']); assert.deepEqual(kinds('063-919-1000'), ['phone']); assert.deepEqual(kinds('1234567890123456789'), []);
  const m = (k, v) => PII[k].mask(v); assert.equal(m('rrn', '9001011234567'), '900101-1******'); assert.equal(m('phone', '010-1234-5678'), '010-****-5678'); assert.equal(m('phone', '02-123-4567'), '02-***-4567'); assert.equal(m('phone', '063-123-4567'), '063-***-4567'); assert.equal(m('email', 'hong@a.kr'), 'ho**@a.kr'); assert.equal(m('name', '홍길동'), '홍*동'); assert.equal(m('name', '김철'), '김*'); assert.equal(m('name', '남궁민수'), '남**수'); assert.equal(m('account', '110-234-567890'), '110-***-****90'); assert.equal(m('card', '4111-1111-1111-1111'), '4111-****-****-1111'); assert.equal(m('address', '전북 전주시 덕진구 기린대로 1'), '전북 전주시 덕진구 ***'); assert.equal(m('birth', '1990-01-02'), '1990-**-**');
});
test('머리글로 찾고 가리기·가명', () => {
  const s = mk([['성 명', '업체명', '계좌번호', '생년월일', '비고', '확인'], ['홍길동', '가온', '110-234-567890', '1990-01-02', '연락 010-1234-5678', '=A2'], ['이두리', '누리', '3521234567890', '1985-05-06', null, '=B3'], ['홍길동', '다솜', null, null, '010 1234 5678로', null]]), r = scan([s]);
  assert.deepEqual(r.groups.map(g => [g.c, g.kind, g.n]), [[0, 'name', 3], [2, 'account', 2], [3, 'birth', 2], [4, 'phone', 2], [5, 'name', 1]]);
  const { changes } = hide(r.cells, { birth: 'erase' }); s.book.edit('x', changes); assert.deepEqual(s.rows.slice(1).map(x => x[0].v), ['홍*동', '이*리', '홍*동']); assert.equal(s.get(1, 5).v, '홍*동'); assert.equal(s.get(1, 1).v, '가온'); assert.equal(s.get(1, 3).v, null); assert.equal(s.get(1, 4).v, '연락 010-****-5678'); s.book.undoOnce(); assert.equal(s.get(1, 0).v, '홍길동');
  const a = hide(scan([s]).cells, { name: 'alias', phone: 'alias', account: 'keep', birth: 'keep' }); s.book.edit('x', a.changes); assert.deepEqual(s.rows.slice(1).map(x => x[0].v), ['사람001', '사람002', '사람001']); assert.equal(s.get(1, 4).v, '연락 연락처001'); assert.equal(s.get(3, 4).v, '연락처001로'); assert.equal(s.get(1, 2).v, '110-234-567890'); assert.deepEqual(a.table[0], ['이름', '홍길동', '사람001']);
  assert.equal(scan([s], ['phone']).cells.length, 0);
});
test('이름이 비고·시트 이름에 섞여 있어도 찾기', () => {
  const s = mk([['성명', '비고'], ['홍길동', '이두리 대신 접수'], ['이두리', '홍길동에게 연락'], ['김철', '김철수산']]), r = scan([s]), h = hide(r.cells, {}, r.names); s.book.edit('x', h.changes);
  assert.deepEqual(s.rows.slice(1).map(x => x[1].v), ['이*리 대신 접수', '홍*동에게 연락', '김철수산']); assert.equal(h.text('홍길동 확인서'), '홍*동 확인서'); assert.ok(r.groups.some(g => g.mixed));
});
test('암호: 걸고 열기, 틀린 암호, 다시 저장해도 유지', async () => {
  const s = mk([['성명'], ['홍길동']]); s.book.password = '비밀1!'; const o = await saveXlsx(s.book); assert.equal(o[0], 0xd0); assert.ok(!Buffer.from(o).includes('홍길동')); await assert.rejects(openFile('a.xlsx', o), e => e.needPassword && !e.wrong); await assert.rejects(openFile('a.xlsx', o, 'x'), e => e.wrong);
  const b = await openFile('a.xlsx', o, '비밀1!'); assert.equal(b.sheets[0].get(1, 0).v, '홍길동'); const o2 = await saveXlsx(b); await assert.rejects(openFile('a.xlsx', o2), e => e.needPassword); b.password = null; assert.equal(new Uint8Array(await saveXlsx(b))[0], 0x50);
});
