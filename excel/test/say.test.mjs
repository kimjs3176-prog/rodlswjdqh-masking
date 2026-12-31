// SPDX-License-Identifier: AGPL-3.0-or-later
import test from 'node:test';
import assert from 'node:assert/strict';
import { Book } from '../src/core/model.js';
import { parseInput } from '../src/core/value.js';
import { understand, explain, execute, scratch, examples } from '../src/core/say.js';

const mk = rows => { const b = new Book('t'), s = b.addSheet('신청', rows.map(r => r.map(v => v == null ? undefined : parseInput(String(v))))); b.recalc(null); return s; };
const DATA = [['업체명', '지역', '품목', '신청금액', '지원금액', '신청일', '연락처', '비고'],
  ['가온', '전주', '딸기', 1000, 800, '2024-03-05', '010-1111-2222', null], ['누리', '익산', '토마토', 2000, 1500, '2024-03-20', '010-2222-3333', '재확인'], ['다솜', '전주', '토마토', 3000, 1000, '2024-04-01', null, null], ['라온', '김제', '딸기', 500, 500, '2024-04-15', '010-4444-5555', '보류'], ['가온', '전주', '딸기', 1000, 800, '2024-03-05', '010-1111-2222', null], ['마루', '군산시', '상추', 4000, 3000, '2024-05-01', '010-6666-7777', null]];
const T = new Date(2024, 4, 10);
const go = async (q, picks, data = DATA) => { const s = mk(data), p = understand(q, s, { picks, today: T }); assert.deepEqual(p.unknown, [], q); const r = await execute(p, scratch(s)); return { p, r, rows: r.tables?.[0][1].map(x => Array.from(x, y => y?.v ?? null)), names: r.tables?.[0][1].slice(1).map(x => x[0]?.v) }; };
const names = async (q, l, picks) => assert.deepEqual((await go(q, picks)).names, l, q);

test('골라내기 표현', async () => {
  await names('전주 업체만 뽑아줘', ['가온', '다솜', '가온']); await names('지역이 전주인 것만 보여줘', ['가온', '다솜', '가온']); await names('전주랑 익산만 골라줘', ['가온', '누리', '다솜', '가온']); await names('전주, 익산 빼고 뽑아줘', ['라온', '마루']); await names('군산 업체만', ['마루']);
  await names('신청금액 2천원 이상인 업체만 뽑아줘', ['누리', '다솜', '마루']); await names('신청금액이 1000 초과 3000 이하인 것만', ['누리', '다솜']); await names('신청금액 1000~2000 사이만 보여줘', ['가온', '누리', '가온']);
  await names('3월 신청만 뽑아줘', ['가온', '누리', '가온']); await names('4월부터 신청한 업체만 뽑아줘', ['다솜', '라온', '마루']); await names('2024년 3월 10일부터 4월 5일까지 자료 뽑아줘', ['누리', '다솜']); await names('이번 달 자료만 보여줘', ['마루']);
  await names('비고가 비어 있는 것만 뽑아줘', ['가온', '다솜', '가온', '마루']); await names('연락처 없는 업체 알려줘', ['다솜']); await names('전주 딸기 업체만', ['가온', '가온']); await names('비고에 확인 포함된 것만', ['누리']); await names("업체명에 '온' 포함된 것만 뽑아줘", ['가온', '라온', '가온']);
  await names('전주에서 신청금액 2000 이상만', ['다솜']); await names('딸기 말고 뽑아줘', ['누리', '다솜', '마루']);
});
test('집계·정렬·상위', async () => {
  assert.deepEqual((await go('지역별 신청금액 합계 내줘')).rows.slice(0, 3), [['지역', '건수', '신청금액 합계'], ['군산시', 1, 4000], ['김제', 1, 500]]);
  assert.deepEqual((await go('지역별 신청금액 합계 큰 순으로')).rows.slice(1).map(x => [x[0], x[2]]), [['전주', 5000], ['군산시', 4000], ['익산', 2000], ['김제', 500]]);
  assert.deepEqual((await go('전주 업체만 뽑아서 품목별 신청금액 합계와 평균 내줘')).rows, [['품목', '건수', '신청금액 합계', '신청금액 평균'], ['딸기', 2, 2000, 1000], ['토마토', 1, 3000, 3000], ['합계', 3, 5000, 5000 / 3]].map((r, i) => i === 3 ? [...r.slice(0, 3), +(5000 / 3).toPrecision(15)] : r));
  assert.deepEqual((await go('전주 신청금액 합계 얼마야?')).r.answers, [['신청금액 합계', '5,000'], ['건수', '3']].map(x => x[1] === '5,000' ? [x[0], '5,000'] : x)); assert.deepEqual((await go('전주 업체 몇 건이야')).r.answers, [['건수', '3']]);
  await names('신청금액 상위 2개', ['마루', '다솜']); await names('신청금액 큰 순으로 3건만 뽑아줘', ['마루', '다솜', '누리']); await names('신청금액이 가장 큰 업체', ['마루']); assert.deepEqual((await go('지역별 건수 상위 1개')).rows, [['지역', '건수'], ['전주', 3]]);
  const a = await go('지역별 금액 합계'); assert.deepEqual(a.p.choices.map(x => [x.word, x.options.length]), [['금액', 2]]); assert.equal(a.rows[0][2], '신청금액 합계'); assert.equal((await go('지역별 금액 합계', { 금액: 4 })).rows[0][2], '지원금액 합계');
  assert.deepEqual((await go('지역별 업체 수')).rows[0], ['지역', '건수']); assert.deepEqual((await go('지역별 업체명 종류')).rows[0], ['지역', '건수', '업체명 고유 개수']); await names('업체명, 신청금액만 뽑아줘', DATA.slice(1).map(x => x[0])); assert.equal((await go('업체명, 신청금액만 뽑아줘')).rows[0].length, 2); assert.deepEqual((await go('지역별로 시트 나눠줘')).r.tables.map(x => x[0]), ['전주', '익산', '김제', '군산시']);
});
test('원본 고치기: 정렬·중복·표시·삭제·계산·정리, 한 번에 되돌리기', async () => {
  const run = async (q, data = DATA, picks) => { const s = mk(data), p = understand(q, s, { today: T, picks }); assert.deepEqual(p.unknown, [], q); assert.equal(p.query, false, q); const r = await execute(p, s); return { s, r, p, col: c => s.rows.slice(1).map(x => x?.[c]?.v ?? null) }; };
  let x = await run('신청금액 내림차순으로 정렬해줘'); assert.deepEqual(x.col(0), ['마루', '다솜', '누리', '가온', '가온', '라온']); assert.deepEqual((await run('신청일 최신순으로 정렬')).col(0).slice(0, 2), ['마루', '라온']); assert.deepEqual((await run('업체명 가나다순 정렬')).col(0).slice(0, 2), ['가온', '가온']);
  x = await run('중복 제거해줘'); assert.equal(x.col(0).length, 5); x.s.book.undoOnce(); assert.equal(x.col(0).length, 6); assert.equal((await run('지역 중복 제거')).col(1).length, 4); assert.ok((await run('중복 찾아서 표시해줘')).s.get(5, 0).s.fill);
  x = await run('비고가 비어 있는 행 삭제해줘'); assert.deepEqual(x.col(0), ['누리', '라온']); x = await run('신청금액 2000 이상 노란색으로 표시해줘'); assert.ok(x.s.get(2, 0).s.fill); assert.ok(!x.s.get(1, 0).s?.fill); x = await run('비고 열 삭제해줘'); assert.equal(x.s.used().cols, 7);
  x = await run('신청금액 곱하기 1.1 계산해줘'); assert.equal(x.s.get(0, 8).v, '신청금액×1.1'); assert.equal(x.s.get(1, 8).v, 1100); x = await run('신청금액에서 지원금액을 빼서 차액 열로 만들어줘'); assert.equal(x.s.get(0, 8).v, '차액'); assert.equal(x.s.get(2, 8).v, 500); x = await run('신청금액과 지원금액을 더해서 총금액 열에 넣어줘'); assert.equal(x.s.get(1, 8).v, 1800);
  x = await run('중복 제거하고 신청금액 큰 순으로 정렬해줘'); assert.deepEqual(x.col(0), ['마루', '다솜', '누리', '가온', '라온']); assert.equal(x.r.log.length, 2); x.s.book.undoOnce(); assert.deepEqual(x.col(0), DATA.slice(1).map(r => r[0])); assert.equal(x.s.book.undo.length, 0);
  x = await run('개인정보 가려줘'); assert.equal(x.col(6)[0], '010-****-2222'); x = await run('연락처 가려줘'); assert.equal(x.col(6)[0], '010-****-2222'); x = await run('업체명 표기 통일해줘', [['업체명', '값'], ['(주)가온', 1], ['가온', 2], ['(주)가온', 3]]); assert.deepEqual(x.col(0), ['(주)가온', '(주)가온', '(주)가온']); x = await run('지역 빈칸을 위 값으로 채워줘', [['지역', '값'], ['전주', 1], [null, 2]]); assert.deepEqual(x.col(0), ['전주', '전주']);
  x = await run('공백 정리해줘', [['업체', '값'], [' 가온  농산', 1]]); assert.equal(x.col(0)[0], '가온 농산');
});
test('금액·열끼리·그룹별 상위', async () => {
  const s = [['업체', '지역', '신청금액', '지원금액', '비고'], ['가온', '전주', 10000000, 9000000, '보류'], ['누리', '전주', 25000000, 25000000, null], ['다솜', '익산', 150000000, 1000, null], ['라온', '익산', 500, 600, null], ['마루', '익산', 35000000, 0, '보류']], n = async (q, l) => assert.deepEqual((await go(q, {}, s)).names, l, q);
  await n('신청금액 천만원 이상만 뽑아줘', ['가온', '누리', '다솜', '마루']); await n('신청금액 1억 5천만원인 업체', ['다솜']); await n('신청금액 3천5백만원 이상만', ['다솜', '마루']); await n('신청금액 1000~3000만원만 뽑아줘', ['가온', '누리']); await n('신청금액 이천오백만원 초과', ['다솜', '마루']);
  await n('신청금액이 지원금액보다 작은 업체만', ['라온']); await n('신청금액과 지원금액이 같은 업체', ['누리']); await n('지역별 신청금액 상위 1개 뽑아줘', ['다솜', '누리']); await n('신청금액 많은 업체 2곳', ['다솜', '마루']); await n('신청금액 상위 40% 업체', ['다솜', '마루']); await n('비고에 보류라고 적힌 업체만 뽑아줘', ['가온', '마루']);
  await n('전주 업체만 뽑아줘', ['가온', '누리']); assert.equal((await go('전주 업체만 뽑아줘', {}, s)).rows[0].length, 5);
  const x = await go('지원금액 열 빼고 뽑아줘', {}, s); assert.equal(x.rows[0].length, 4); assert.ok(x.p.query); assert.equal((await go('신청금액 대비 지원금액 비율 계산하고 업체, 지원금액 비율 열만 뽑아줘'.replace(' 계산하고 업체, 지원금액 비율 열만 뽑아줘', '을 지원율 열로 만들고 전주만 뽑아줘'), {}, s)).rows[1][5], 0.9);
});
test('또는·평균·월별·바꾸기·비중', async () => {
  await names('지역이 전주이거나 품목이 상추인 업체', ['가온', '다솜', '가온', '마루']); await names('신청금액 4000 이상이거나 비고가 비어있지 않은 업체', ['누리', '라온', '마루']); await names('신청금액이 평균보다 큰 업체만', ['누리', '다솜', '마루']); await names('업체명이 다로 시작하는 것만', ['다솜']);
  assert.deepEqual((await go('월별 신청금액 합계')).rows.slice(0, 3), [['월', '건수', '신청금액 합계'], ['2024-03', 3, 4000], ['2024-04', 2, 3500]]); assert.deepEqual((await go('지역별 신청금액 비중 큰 순으로')).rows[1], ['전주', 3, 5000, +(5000 / 11500).toPrecision(15)]); assert.equal((await go('지역별로 정렬해줘')).p.steps[0].k, 'sort');
  assert.deepEqual((await go('신청금액 합계 4000 이상인 지역만 알려줘')).rows.slice(1), [['군산시', 1, 4000], ['전주', 3, 5000]]); assert.deepEqual((await go('건수 2건 이상인 지역')).rows.slice(1), [['전주', 3]]); await names('전주, 익산 빼고 비고 없는 것만', ['마루']);
  const s = mk(DATA), p = understand('지역에서 전주를 전주시로 바꿔줘', s); assert.deepEqual(p.unknown, []); await execute(p, s); assert.equal(s.get(1, 1).v, '전주시'); assert.equal(s.get(2, 1).v, '익산'); const q = understand('비고를 메모로 바꿔줘', s); await execute(q, s); assert.equal(s.get(0, 7).v, '메모');
});
test('삭제는 거꾸로 읽지 않고, 뜻 있는 말이 남으면 알리기', async () => {
  const left = async q => { const s = mk(DATA), p = understand(q, s, { today: T }); assert.deepEqual(p.unknown, [], q); assert.equal(p.query, false, q); await execute(p, s); return s.rows.slice(1).map(r => r[0].v); };
  assert.deepEqual(await left('전주만 남기고 삭제해줘'), ['가온', '다솜', '가온']); assert.deepEqual(await left('전주만 남기고 나머지는 다 지워줘'), ['가온', '다솜', '가온']); assert.deepEqual(await left('전주 말고 다 지워줘'), ['가온', '다솜', '가온']); assert.deepEqual(await left('전주 업체 삭제해줘'), ['누리', '라온', '마루']); assert.deepEqual(await left('신청금액 2000 이상만 남기고 삭제'), ['누리', '다솜', '마루']); assert.deepEqual(await left('비고 있는 것만 남기고 지워줘'), ['누리', '라온']);
  await names('비고 없는 행 빼고 뽑아줘', ['누리', '라온']); const s = mk(DATA), p = understand('비고 빈칸을 없음으로 채워줘', s); assert.deepEqual(p.unknown, []); await execute(p, s); assert.equal(s.get(1, 7).v, '없음'); assert.equal((await go('업체명과 지역만 가나다순으로 뽑아줘')).rows[1][0], '가온');
  await names('4월 이후 제외하고 뽑아줘', ['가온', '누리', '가온']); await names('3월 자료 빼고 뽑아줘', ['다솜', '라온', '마루']); await names('업체명이 가로 시작하는 것 빼고', ['누리', '다솜', '라온', '마루']); const k = mk(DATA); await execute(understand('업체명, 지역 열만 남기고 다 지워줘', k), k); assert.equal(k.used().cols, 2);
  for (const q of ['전주 업체를 적당히 삭제해줘', '중복 아닌 자료 지워줘']) assert.ok(understand(q, mk(DATA)).unknown.length, q); assert.ok(understand('전주 업체를 적당히 삭제해줘', mk(DATA)).risky);
});
test('계산한 뒤 집계, 가린 뒤 뽑기', async () => {
  const s = [['지역', '수량', '단가', '성명'], ['전주', 2, 10, '홍길동'], ['전주', 3, 10, '이두리'], ['익산', 1, 5, '박세찬']];
  assert.deepEqual((await go('수량 곱하기 단가를 금액 열로 만들고 지역별 금액 합계 내줘', {}, s)).rows.slice(1, 3), [['익산', 1, 5], ['전주', 2, 50]]); assert.deepEqual((await go('전주만 뽑고 개인정보 가려줘', {}, s)).rows.slice(1).map(x => x[3]), ['홍*동', '이*리']);
});
test('모르는 말은 알리고, 다른 도구는 열어 준다', () => {
  const s = mk(DATA), u = q => understand(q, s, { today: T }); assert.deepEqual(u('부산 업체만 뽑아줘').unknown, ['부산']); assert.ok(u('내일 날씨 알려줘').unknown.length); assert.equal(u('안녕').steps.length, 0); assert.equal(u('두 파일 비교해줘').open, 'compare'); assert.equal(u('명단에서 전화번호 가져와줘').open, 'lookup'); assert.equal(u('파일 모두 합쳐줘').open, 'merge'); assert.equal(u('확인서 양식에 채워줘').open, 'form'); assert.equal(u('개인정보 있는지 찾아줘').open, 'privacy'); assert.ok(u('삭제해줘').notes.length);
  for (const q of examples(s)) { const p = u(q); assert.deepEqual(p.unknown, [], q); assert.ok(p.steps.length, q); assert.ok(explain(p).every(Boolean)); }
});
