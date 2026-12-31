// SPDX-License-Identifier: AGPL-3.0-or-later
// 일괄 계산: 열 이름으로 쓴 식([수량]*[단가])을 모든 행의 수식으로 바꾼다.
import { colName, addr } from './refs.js';
import { Err } from './value.js';

const q = s => `"${String(s).replace(/"/g, '""')}"`;
const c = n => `[${n}]`, all = n => `[${n}:전체]`;
const lit = s => { const t = String(s).trim(); return /^-?\d+(\.\d+)?$/.test(t) && !/^-?0\d/.test(t) ? t : q(s); };
const num = v => { const n = Number(v); return Number.isFinite(n) ? n : 0; };
const ops = [['>=', '이상'], ['<=', '이하'], ['>', '초과'], ['<', '미만'], ['=', '같음'], ['<>', '같지 않음']];
const units = [['0', '1의 자리까지'], ['-1', '10 단위'], ['-2', '100 단위'], ['-3', '1,000 단위'], ['-4', '10,000 단위'], ['-6', '100만 단위'], ['1', '소수 첫째 자리'], ['2', '소수 둘째 자리']];
const A = (k, label, type = 'col', def, list) => ({ k, label, type, def, list });

/** 바로 쓰는 계산. f(값)은 열 이름 식, name(값)은 새 열 이름, blank는 비면 결과도 비우는 열 */
export const RECIPES = [
  { id: 'sum', cat: '숫자', t: '여러 열 더하기', d: '1월 + 2월 + 3월', a: [A('l', '더할 열', 'cols')], f: v => `SUM(${v.l.map(c).join(',')})`, name: () => '합계', nf: '#,##0' },
  { id: 'avg', cat: '숫자', t: '여러 열 평균', d: '평가위원 점수 평균', a: [A('l', '평균 낼 열', 'cols')], f: v => `IFERROR(AVERAGE(${v.l.map(c).join(',')}),"")`, name: () => '평균', nf: '#,##0.00' },
  { id: 'two', cat: '숫자', t: '두 열 계산', d: '수량 × 단가', a: [A('a', '첫 번째 열'), A('o', '계산', 'select', '*', [['*', '× 곱하기'], ['+', '+ 더하기'], ['-', '− 빼기'], ['/', '÷ 나누기']]), A('b', '두 번째 열')], f: v => v.o === '/' ? `IFERROR(${c(v.a)}/${c(v.b)},"")` : c(v.a) + v.o + c(v.b), name: v => ({ '*': '곱', '+': '합', '-': '차이', '/': '나눈 값' })[v.o], blank: v => [v.a, v.b] },
  { id: 'const', cat: '숫자', t: '같은 숫자로 계산', d: '모든 금액 × 1.03', a: [A('a', '열'), A('o', '계산', 'select', '*', [['*', '× 곱하기'], ['+', '+ 더하기'], ['-', '− 빼기'], ['/', '÷ 나누기']]), A('n', '숫자', 'num', 1)], f: v => `${c(v.a)}${v.o}(${num(v.n)})`, name: v => v.a + ' 계산', blank: v => [v.a] },
  { id: 'rate', cat: '숫자', t: '비율(%)', d: '집행액 ÷ 예산액', a: [A('a', '나눠지는 열'), A('b', '기준이 되는 열')], f: v => `IFERROR(${c(v.a)}/${c(v.b)},"")`, name: () => '비율', nf: '0.0%', blank: v => [v.a, v.b] },
  { id: 'share', cat: '숫자', t: '전체에서 차지하는 비중', d: '각 금액 ÷ 총합계', a: [A('a', '열')], f: v => `IFERROR(${c(v.a)}/SUM(${all(v.a)}),"")`, name: () => '비중', nf: '0.0%', blank: v => [v.a] },
  { id: 'round', cat: '숫자', t: '반올림·올림·버림', d: '천 원 단위로 맞추기', a: [A('a', '열'), A('m', '방법', 'select', 'ROUND', [['ROUND', '반올림'], ['ROUNDUP', '올림'], ['ROUNDDOWN', '버림(절사)']]), A('n', '단위', 'select', '-3', units)], f: v => `${v.m}(${c(v.a)},${num(v.n)})`, name: v => v.a + ' 정리', blank: v => [v.a] },
  { id: 'vat', cat: '숫자', t: '부가세 계산', d: '공급가액·세액 나누기 (10%)', a: [A('a', '금액 열'), A('m', '구할 값', 'select', 'add', [['add', '부가세를 더한 금액'], ['net', '부가세를 뺀 공급가액'], ['tax', '부가세 포함 금액의 세액'], ['only', '공급가액의 세액']])], f: v => ({ add: `ROUND(${c(v.a)}*1.1,0)`, net: `ROUND(${c(v.a)}/1.1,0)`, tax: `${c(v.a)}-ROUND(${c(v.a)}/1.1,0)`, only: `ROUND(${c(v.a)}*0.1,0)` })[v.m], name: v => ({ add: '합계금액', net: '공급가액', tax: '세액', only: '세액' })[v.m], nf: '#,##0', blank: v => [v.a] },
  { id: 'rank', cat: '숫자', t: '순위 매기기', d: '점수가 높은 순서', a: [A('a', '열'), A('o', '순서', 'select', '0', [['0', '큰 값이 1위'], ['1', '작은 값이 1위']])], f: v => `RANK(${c(v.a)},${all(v.a)},${v.o})`, name: () => '순위', nf: '0', blank: v => [v.a] },

  { id: 'join', cat: '글자', t: '여러 열 이어 붙이기', d: '시도 + 시군구 + 상세주소', a: [A('l', '이어 붙일 열', 'cols'), A('s', '사이에 넣을 글자', 'text', ' ')], f: v => `TEXTJOIN(${q(v.s)},TRUE,${v.l.map(c).join(',')})`, name: () => '합친 값' },
  { id: 'cut', cat: '글자', t: '일부 글자만 뽑기', d: '앞 2글자, 뒤 4글자', a: [A('a', '열'), A('m', '위치', 'select', 'LEFT', [['LEFT', '앞에서'], ['RIGHT', '뒤에서'], ['MID', '가운데 (시작 위치부터)']]), A('s', '시작 위치 (가운데일 때)', 'num', 1), A('n', '글자 수', 'num', 2)], f: v => v.m === 'MID' ? `MID(${c(v.a)},${Math.max(1, num(v.s))},${Math.max(0, num(v.n))})` : `${v.m}(${c(v.a)},${Math.max(0, num(v.n))})`, name: v => v.a + ' 일부', blank: v => [v.a] },
  { id: 'split', cat: '글자', t: '구분 기호로 나눠 뽑기', d: '전북-전주-덕진의 2번째', a: [A('a', '열'), A('s', '구분 기호', 'text', '-'), A('n', '몇 번째', 'num', 1)], f: v => `TRIM(MID(SUBSTITUTE(${c(v.a)},${q(v.s)},REPT(" ",300)),${(Math.max(1, num(v.n)) - 1) * 300 + 1},300))`, name: v => `${v.a} ${num(v.n)}번째`, blank: v => [v.a] },
  { id: 'repl', cat: '글자', t: '글자 바꾸기', d: '특정 글자를 다른 글자로', a: [A('a', '열'), A('x', '찾을 글자', 'text', ''), A('y', '바꿀 글자', 'text', '')], f: v => `SUBSTITUTE(${c(v.a)},${q(v.x)},${q(v.y)})`, name: v => v.a + ' 수정', blank: v => [v.a] },
  { id: 'affix', cat: '글자', t: '앞뒤에 글자 붙이기', d: '모든 이름 뒤에 귀하', a: [A('a', '열'), A('x', '앞에 붙일 글자', 'text', ''), A('y', '뒤에 붙일 글자', 'text', '')], f: v => [v.x && q(v.x), c(v.a), v.y && q(v.y)].filter(Boolean).join('&') + (v.x || v.y ? '' : '&""'), name: v => v.a + ' 수정', blank: v => [v.a] },
  { id: 'mask', cat: '글자', t: '개인정보 가리기', d: '홍*동, 010********', a: [A('a', '열'), A('n', '앞에 남길 글자 수', 'num', 1), A('m', '뒤에 남길 글자 수', 'num', 1)], f: v => { const x = Math.max(0, num(v.n)), y = Math.max(0, num(v.m)), t = c(v.a); return `IF(LEN(${t})<=${x + y},LEFT(${t},${x})&REPT("*",MAX(1,LEN(${t})-${x})),LEFT(${t},${x})&REPT("*",LEN(${t})-${x + y})&RIGHT(${t},${y}))`; }, name: v => v.a + ' 가림', blank: v => [v.a], value: true },

  { id: 'dpart', cat: '날짜', t: '연·월·분기·요일 뽑기', d: '2024-03-05 → 2024-03', a: [A('a', '날짜 열'), A('m', '뽑을 값', 'select', 'ym', [['ym', '연-월'], ['y', '연도'], ['m', '월'], ['q', '분기'], ['w', '요일']])], f: v => { const t = c(v.a); return ({ ym: `TEXT(${t},"yyyy-mm")`, y: `YEAR(${t})`, m: `MONTH(${t})`, q: `YEAR(${t})&"년 "&ROUNDUP(MONTH(${t})/3,0)&"분기"`, w: `CHOOSE(WEEKDAY(${t}),"일","월","화","수","목","금","토")` })[v.m]; }, name: v => ({ ym: '연월', y: '연도', m: '월', q: '분기', w: '요일' })[v.m], nf: 'General', blank: v => [v.a] },
  { id: 'days', cat: '날짜', t: '두 날짜 사이 일수', d: '접수일부터 처리일까지', a: [A('a', '시작 날짜 열'), A('b', '끝 날짜 열')], f: v => `DAYS(${c(v.b)},${c(v.a)})`, name: () => '일수', nf: '#,##0', blank: v => [v.a, v.b] },
  { id: 'dadd', cat: '날짜', t: '날짜에 기간 더하기', d: '계약일 + 12개월', a: [A('a', '날짜 열'), A('n', '더할 수 (빼려면 −)', 'num', 1), A('m', '단위', 'select', 'm', [['d', '일'], ['m', '개월'], ['y', '년']])], f: v => v.m === 'd' ? `${c(v.a)}+(${num(v.n)})` : `EDATE(${c(v.a)},${num(v.n) * (v.m === 'y' ? 12 : 1)})`, name: v => v.a + ' 이후', nf: 'yyyy-mm-dd', blank: v => [v.a] },
  { id: 'today', cat: '날짜', t: '오늘 기준 계산', d: '남은 일수, 만 나이', a: [A('a', '날짜 열'), A('m', '구할 값', 'select', 'left', [['left', '오늘부터 남은 일수'], ['past', '오늘까지 지난 일수'], ['age', '만 나이·만 연수']])], f: v => ({ left: `DAYS(${c(v.a)},TODAY())`, past: `DAYS(TODAY(),${c(v.a)})`, age: `DATEDIF(${c(v.a)},TODAY(),"Y")` })[v.m], name: v => ({ left: '남은 일수', past: '지난 일수', age: '만 나이' })[v.m], nf: '#,##0', blank: v => [v.a] },

  { id: 'if', cat: '조건', t: '조건에 따라 값 넣기', d: '60점 이상이면 합격', a: [A('a', '열'), A('o', '조건', 'select', '>=', ops), A('x', '기준 값', 'text', '60'), A('y', '맞으면', 'text', '합격'), A('n', '아니면', 'text', '불합격')], f: v => `IF(${c(v.a)}${v.o}${lit(v.x)},${lit(v.y)},${lit(v.n)})`, name: () => '판정', blank: v => [v.a] },
  { id: 'grade', cat: '조건', t: '구간별 등급', d: '90:우수, 80:보통, 0:미흡', a: [A('a', '숫자 열'), A('l', '이상 기준:등급 (쉼표로 구분)', 'text', '90:우수, 80:보통, 0:미흡')], f: v => {
    const g = String(v.l).split(',').map(x => /^\s*(-?[\d.]+)\s*:\s*(.*?)\s*$/.exec(x)); if (!g.length || g.some(x => !x || isNaN(+x[1]))) throw new Error("등급은 '90:우수, 80:보통, 0:미흡'처럼 입력하세요");
    return g.sort((x, y) => +y[1] - +x[1]).reduceRight((r, x) => `IF(${c(v.a)}>=${+x[1]},${q(x[2])},${r})`, '""'); }, name: () => '등급', blank: v => [v.a] },
  { id: 'fill', cat: '조건', t: '빈칸·오류를 다른 값으로', d: '빈칸은 0으로', a: [A('a', '열'), A('x', '넣을 값', 'text', '0')], f: v => `IFERROR(IF(${c(v.a)}="",${lit(v.x)},${c(v.a)}),${lit(v.x)})`, name: v => v.a + ' 보완' },
  { id: 'gsum', cat: '조건', t: '같은 항목끼리 합계·건수', d: '업체별 금액 합계를 행마다', a: [A('a', '같은지 볼 열'), A('m', '구할 값', 'select', 'sum', [['sum', '합계'], ['cnt', '건수'], ['nth', '몇 번째로 나온 자료인지']]), A('b', '더할 열 (합계일 때)')], f: v => ({ sum: `SUMIF(${all(v.a)},${c(v.a)},${all(v.b)})`, cnt: `COUNTIF(${all(v.a)},${c(v.a)})`, nth: `COUNTIF([${v.a}:여기까지],${c(v.a)})` })[v.m], name: v => v.a + ({ sum: '별 합계', cnt: '별 건수', nth: ' 순번' })[v.m], nf: '#,##0', blank: v => [v.a] }
];

/** 비면 결과도 비우는 조건을 식에 씌운다 */
export function buildFormula(r, v, keepBlank = true) {
  const f = r.f(v), b = keepBlank && r.blank ? [...new Set(r.blank(v))] : [];
  return b.length ? `IF(${b.length > 1 ? `OR(${b.map(x => c(x) + '=""').join(',')})` : c(b[0]) + '=""'},"",${f})` : f;
}
/** 식에 나온 열 이름을 찾는다. 이름에 괄호가 있어도 실제 머리글과 가장 길게 맞는 것을 고른다. */
export function compile(src, table) {
  const heads = [...table.headers].sort((a, b) => b.name.length - a.name.length), parts = [], refs = new Set(), missing = [];
  src = src.trim().replace(/^=/, '');
  if (!src) throw new Error('계산식을 입력하세요');
  let buf = '';
  for (let i = 0; i < src.length;) {
    if (src[i] === '"') { let j = i + 1; while (j < src.length && (src[j] !== '"' || src[j + 1] === '"')) j += src[j] === '"' ? 2 : 1; buf += src.slice(i, j + 1); i = j + 1; continue; }
    if (src[i] !== '[') { buf += src[i++]; continue; }
    let hit = null;
    for (const x of heads) { for (const m of ['', ':전체', ':여기까지']) if (src.startsWith(x.name + m + ']', i + 1)) { hit = { c: x.c, m, n: x.name.length + m.length + 2 }; break; } if (hit) break; }
    if (hit) { parts.push(buf, hit); buf = ''; refs.add(hit.c); i += hit.n; }
    else { const e = src.indexOf(']', i); if (e < 0) throw new Error('열 이름의 ]가 빠졌습니다'); missing.push(src.slice(i + 1, e).replace(/:(전체|여기까지)$/, '')); buf += '#REF!'; i = e + 1; }
  }
  parts.push(buf);
  const lo = table.header + table.count, hi = Math.max(lo, table.rows[table.rows.length - 1] ?? lo);
  return { refs, missing: [...new Set(missing)], at: r => parts.map(p => typeof p === 'string' ? p : p.m ? `$${colName(p.c)}$${lo + 1}:$${colName(p.c)}$${(p.m === ':전체' ? hi : r) + 1}` : addr(r, p.c)).join('') };
}
/** 저장하지 않고 결과만 계산한다. 반환: [{r, f, v}] (계산 불가면 v는 undefined) */
export function preview(table, src, rows = table.rows) {
  const k = compile(src, table);
  if (k.missing.length) throw new Error(`없는 열입니다: ${k.missing.join(', ')}`);
  const fs = rows.map(r => ({ r, f: k.at(r) })), vals = table.sheet.book.evalFormulas(table.sheet, fs);
  return { refs: k.refs, list: fs.map((x, i) => ({ ...x, v: vals.values[i] })), why: vals.why };
}
/** 결과 표시 형식: 정해진 것이 없으면 계산에 쓴 열의 형식을 따른다 */
export const resultFormat = (table, refs, nf) => nf === 'General' ? null : nf || [...refs].map(c => table.rows.map(r => table.sheet.get(r, c)).find(x => typeof x?.v === 'number')?.s?.numFmt).find(Boolean) || null;
/** 표 하나에 적용할 변경 목록. to: null이면 끝에 새 열, 아니면 열 번호 */
export function applyBatch(table, src, { to = null, name = '계산 결과', nf = null, asValue = false, col } = {}) {
  const s = table.sheet, res = preview(table, src), target = to ?? col ?? s.used().cols, value = asValue || res.refs.has(target);
  if (value && res.why) throw new Error(`이 프로그램에서 계산할 수 없는 함수라 값으로 넣을 수 없습니다: ${res.why}`);
  const fmt = resultFormat(table, res.refs, nf), out = [];
  if (to == null) out.push({ s, r: table.header + table.count - 1, c: target, cell: { v: name, s: s.get(table.header, table.headers[table.headers.length - 1]?.c ?? 0)?.s } });
  let errors = 0;
  for (const x of res.list) {
    if (x.v instanceof Err) errors++;
    const old = s.get(x.r, target)?.s, st = (typeof x.v === 'number' || !value) && fmt ? { ...old, numFmt: fmt } : old;
    out.push({ s, r: x.r, c: target, cell: value ? (x.v === '' || x.v == null ? (old ? { v: null, s: old } : undefined) : { v: x.v, ...(st && { s: st }) }) : { v: null, f: x.f, ...(st && { s: st }) } });
  }
  return { changes: out, target, errors, value, forced: value && !asValue, rows: res.list.length };
}
