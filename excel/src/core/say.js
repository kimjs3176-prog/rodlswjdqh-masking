// SPDX-License-Identifier: AGPL-3.0-or-later
// 말로 시키기: 정해진 업무 표현을 작업 순서로 바꾼다. 같은 말은 언제나 같은 결과가 나오며, 모르는 말은 넘겨짚지 않고 알린다.
import { Book } from './model.js';
import { readTable, headerKey } from './table.js';
import { plain, display, isDateFmt, parseDate, parseInput, fromSerial, ymd } from './value.js';
import { filterRows, pickRows, OPS } from './extract.js';
import { aggregate, splitTable, cleanCells, CLEANERS, AGG_NAME, numOf } from './tools.js';
import { RECIPES, buildFormula, applyBatch } from './batch.js';
import { variants, unify, mergeSame, applyFill, gather, runs } from './same.js';
import { addr } from './refs.js';
import { scan, hide, PII } from './privacy.js';

// 해석하는 동안 찾은 열·값·숫자·날짜를 한 글자 표시로 바꿔 둔다
const COL = '[\uE000-\uE3FF]', VAL = '[\uE400-\uE7FF]', NUM = '[\uE800-\uEBFF]', DAY = '[\uEC00-\uEFFF]', ANY = '[\uE000-\uEFFF]';
const TAIL = /(보다|끼리|이라는|이거나|이랑|하고|이나|랑|이라고|라고|이면서|으로만|에서만|인것만|이고|이며|으로|에서|에게|까지|부터|별로|별|인|만|은|는|이|가|을|를|와|과|의|에|로|도|순|나)$/;
const YELLOW = { type: 'pattern', pattern: 'solid', fgColor: { argb: 'FFFFF2B3' } };
const AGGW = { 합계: 'sum', 총합: 'sum', 총액: 'sum', 총계: 'sum', 합: 'sum', 평균: 'avg', 최댓값: 'max', 최대값: 'max', 최대: 'max', 최솟값: 'min', 최소값: 'min', 최소: 'min', 건수: 'count', 개수: 'count', 갯수: 'count' };
// 명령에 쓰는 낱말. 자료 값으로 잘못 찾지 않게 한다
const VOCAB = new Set(('합계 총합 총액 총계 합 평균 최대 최소 최댓값 최솟값 최대값 최소값 건수 개수 갯수 상위 하위 정렬 중복 제거 삭제 표시 추출 제외 포함 빈칸 빈 비어 비율 비중 순위 부가세 공백 띄어쓰기 날짜 형식 숫자 전화번호 법인 표기 통일 병합 채우기 개인정보 가명 오류 시트 파일 자료 데이터 행 열 칸 줄 사람 업체 것 곳 건 명 개 값 항목 새 이름 이상 이하 초과 미만 이후 이전 사이 내림차순 오름차순 최신순 가나다순 큰 작은 높은 낮은 많은 적은 오래된 순으로 순서 순서대로 순 그리고 다음 먼저 전체 모두 모든 각각 기준 같은 다른 뽑아 뽑아줘 골라 골라줘 보여 보여줘 알려 알려줘 해줘 내줘 줘 만들어 만들어줘 계산 계산해 나눠 나눠줘 지워 지워줘 빼고 빼줘 말고 아닌 있는 없는 가려 가려줘 바꿔 바꿔줘 곱하기 나누기 더하기 빼기 곱한 나눈 더한 뺀 가장 제일 처음 맨 위 아래 총 몇 얼마 뒤 후 한 수 좀 다 및 또는 해 내 찾아 찾아줘 색칠 노란색 노란색으로 여기서 이 그 중 중에서 가운데 신청 접수 제출 등록').split(' '));
const NOUN = /^(업체|기업|회사|사람|신청자|신청인|기관|농가|자료|건|이름)$/;
// 해석에 쓰이지 않고 남으면 뜻이 달라지는 낱말. 반드시 알린다
const WEIGHTY = /^(합계|총합|총액|총계|합|평균|최대|최소|최댓값|최솟값|최대값|최소값|건수|개수|갯수|상위|하위|정렬|중복|제거|삭제|지워|지워줘|표시|색칠|제외|빼고|빼줘|말고|아닌|없는|없이|빈칸|빈|비어|비율|비중|순위|부가세|통일|병합|채우기|가명|내림차순|오름차순|최신순|가나다순|이상|이하|초과|미만|이후|이전|사이|큰|작은|높은|낮은|많은|적은|오래된|나눠|나눠줘|가려|가려줘|바꿔|바꿔줘|곱하기|나누기|더하기|빼기|곱한|나눈|더한|뺀|또는|가장|제일|남기고|두고|몇|얼마|반올림)$/;
const LATE = ['gather', 'merge', 'hide', 'number', 'total'];
const lower = s => String(s).trim().toLowerCase().replace(/\s+/g, ' ');
const has = (s, ...l) => l.some(x => s.includes(x));
const bat = w => { const c = w.charCodeAt(w.length - 1) - 0xac00; return c >= 0 && c < 11172 ? c % 28 : /[013678]$/.test(w) ? 1 : 0; };
export const josa = (w, a, b) => w + (bat(w) ? a : b);

function indexOf(t) {
  const vals = new Map(), cols = new Map();
  for (const h of t.headers) {
    const set = new Set(); let n = 0, nums = 0, dates = 0;
    for (const r of t.rows) { const x = t.cell(r, h.c); if (x?.v == null || x.v === '') continue; n++; if (typeof x.v === 'number') { if (isDateFmt(x.s?.numFmt)) dates++; else nums++; } else if (typeof x.v === 'string') { if (/^\s*(19|20)\d\d\s*[-./년]/.test(x.v) && parseDate(x.v.trim()) != null) dates++; else if (set.size < 20000) set.add(lower(x.v)); } }
    cols.set(h.c, { n, num: nums > n / 2, date: dates > n / 2, set });
    for (const v of set) if (v.length >= 2 && v.length <= 40) { const l = vals.get(v); l ? l.push(h.c) : vals.set(v, [h.c]); }
  }
  return { vals, cols };
}
const idLike = n => /번호|코드|연번|순번|연도|년도|우편|전화|나이|등급/.test(n);

/** 문장을 해석한다. picks: {낱말: 열 번호} 여러 열로 읽힐 때 고른 것 */
export function understand(input, sheet, { picks = {}, known = [], table = readTable(sheet), today = new Date() } = {}) {
  const t = { ...table, headers: table.headers.slice() }, ix = indexOf(t), out = { steps: [], notes: [], unknown: [], choices: [], open: null, used: [], text: input.trim() };
  // 저장해 둔 순서에서 쓰던 값은 이번 자료에 없어도 같은 열의 값으로 읽는다
  for (const k of known) { const v = lower(k.text), q = ix.cols.get(k.c); if (!q) continue; const l = ix.vals.get(v); if (!l) { if (![...q.set].some(y => y.includes(v))) ix.vals.set(v, [k.c]); } else if (!l.includes(k.c)) l.push(k.c); }
  let w = ' ' + input.normalize('NFC').replace(/[“”]/g, '"').replace(/[‘’]/g, "'").replace(/[.!?]+\s*$/g, '').replace(/\s+/g, ' ').trim() + ' ';
  w = w.replace(/(위|같은)\s+(값|칸)/g, '$1$2').replace(/(^|\s)(두|세|네)\s*배(?=[\s로를])/g, (_, a, n) => `${a}${{ 두: 2, 세: 3, 네: 4 }[n]}배`);
  if (!w.trim()) return out;
  const name = c => t.headers.find(h => h.c === c)?.name ?? '', isNum = c => ix.cols.get(c)?.num, isDate = c => ix.cols.get(c)?.date;
  const take = (re, fn) => { let any = false; w = w.replace(re, (...a) => { const r = fn ? fn(...a) : ' '; if (r === false) return a[0]; any = true; return r ?? ' '; }); return any; };

  /* 다른 창이 필요한 일은 그 도구를 연다 */
  const open = [['split', /(별로|마다)\s*(각각\s*)?(다른\s*)?파일(로|을)?\s*(각각\s*)?(나눠|나누|분리|만들)/], ['lookup', /(가져와|가져오|찾아\s*(서\s*)?(채워|넣어|붙여)|끌어와|매칭)/], ['compare', /(비교|대조|교차\s*검증|(맞는지|다른지|차이).*(확인|찾|봐|알려))/], ['merge', /(파일|시트|표)(들)?\s*(을|를)?\s*(모두|다|하나로|한\s*표로|한\s*파일로)?\s*(합쳐|합치|모아|취합)/], ['form', /(양식|확인서|신청서|통지서|수료증|서식)(에|을|를|에다)?.*(채워|채우|만들|작성|넣어)/], ['reshape', /(가로.*세로|세로.*가로|행.{0,3}열.{0,3}(바꿔|바꾸|전환)|표\s*모양)/], ['summary', /(요약|한눈에|훑어|어떤\s*(자료|파일|내용))/], ['inspect', /(점검|검사|잘못된\s*(자료|데이터|값)|오류.*(찾|확인|있는지))/]].find(x => x[1].test(w));
  if (open) { out.open = open[0]; return out; }

  /* 값 바꾸기, 월별·연도별 */
  const edits = [], headOf = s => t.headers.find(h => headerKey(h.name) === headerKey(s.replace(/["']/g, '')))?.c;
  take(/(?:(\S+?)(?:\s*열)?(?:에서|의|에)\s+)?("[^"]+"|'[^']+'|\S+?)(?:을|를|은|는)?\s+(?:모두\s*|전부\s*|다\s*)?("[^"]+"|'[^']+'|\S+?)(?:으로|로)\s*(?:모두\s*|전부\s*|다\s*|이름(?:을)?\s*)?(?:바꿔|바꾸|변경|고쳐|고치|수정)[가-힣]*(?:\s*줘)?/, (m, c, a, b) => {
    const A = a.replace(/["']/g, ''), Bv = b.replace(/["']/g, ''); if (/^(숫자|날짜|가명|문자|텍스트|글자|대문자|소문자|세로|가로|yyyy.*|노란색|열|행)$/.test(Bv) || /형식|모양$/.test(A)) return false;
    const col = c ? headOf(c) : null, h = headOf(A); if (c && col == null) return false; if (h != null && col == null) { edits.push({ k: 'rename', c: h, to: Bv }); return ' '; } edits.push({ k: 'replace', a: A, b: Bv, cols: col == null ? null : [col] }); return ' ';
  });
  take(/(\S+?)(?:\s*열)?(?:의|에)?\s+(앞|뒤|끝)(?:쪽)?에\s*(?:다가\s*)?("[^"]+"|'[^']+'|\S+?)(?:을|를)?\s*(?:모두\s*)?(?:붙여|붙이|추가|넣어|넣고)[가-힣]*(?:\s*줘)?/, (_, c, at, x) => { const h = headOf(c); if (h == null || /^(열|새|합계)$/.test(x)) return false; const o = headOf(x); if (o != null) { const [a, b] = at === '앞' ? [o, h] : [h, o], A = t.headers.find(y => y.c === a).name, B = t.headers.find(y => y.c === b).name; edits.push({ k: 'calc', f: `[${A}]&" "&[${B}]`, name: `${A} ${B}`, text: `${A} 뒤에 ${B} 이어 붙이기` }); return ' '; } edits.push({ k: 'affix', c: h, front: at === '앞', v: x.replace(/^["']|["']$/g, '') }); return ' '; });
  take(/(?:연번|순번|일련번호)(?:를|을)?\s*(?:열\s*)?(?:새로\s*|다시\s*)?(?:매겨|매기|넣|추가|붙여|만들)[가-힣]*(?:\s*줘)?/, () => { edits.push({ k: 'number' }); });
  let totalRow = take(/(?:맨\s*)?(?:아래|밑|마지막)(?:\s*(?:줄|행))?에\s*합계(?:를|도)?\s*(?:행|줄)?(?:을|를)?\s*(?:넣|추가|만들|붙|내|구)[가-힣]*(?:\s*줘)?|합계(?:를)?\s*(?:구해서?|내서|계산해서?)?\s*(?:맨\s*)?(?:아래|밑|마지막)(?:\s*(?:줄|행))?에\s*(?:넣|추가|만들|붙|적|써)[가-힣]*(?:\s*줘)?|합계\s*(?:행|줄)(?:을|를|도)?\s*(?:맨\s*(?:아래|밑)에\s*)?(?:넣|추가|만들|붙)[가-힣]*(?:\s*줘)?/);
  let period = null; { const d = t.headers.filter(h => ix.cols.get(h.c)?.date); if (d.length) take(/(월|연도|년도|년|분기|연|요일)별(로)?(?=[\s,]|$)/, (_, u) => { u = { 년도: '연도', 년: '연도', 연: '연도' }[u] || u; const c = d.some(h => h.c === picks['날짜']) ? picks['날짜'] : d[0].c; if (d.length > 1) out.choices.push({ word: '날짜', c, options: d.map(h => ({ c: h.c, name: h.name })) }); if (t.headers.some(h => h.name === u)) return false; period = { k: 'period', src: c, u, c: sheet.used().cols }; t.headers.push({ c: period.c, name: u }); ix.cols.set(period.c, { n: 1, num: false, set: new Set() }); return ` ${u}별 `; }); }

  /* 계산해서 새로 만들 열 이름 */
  let made = null; const newName = /([^\s,'"]+)\s*(?:이라는\s*)?(?:새\s*)?(?:열|칸|항목)(?:로|으로|에|을|를)?\s*(?:새로\s*)?(?:넣|만들|추가|계산|써|적)[가-힣]*(?:\s*줘)?/.exec(w);
  if (newName) { const n = newName[1].replace(/(이라는|라는)$/, ''); if (!t.headers.some(h => headerKey(h.name) === headerKey(n)) && n !== '새') { made = { c: sheet.used().cols + (period ? 1 : 0), name: n }; t.headers.push(made); ix.cols.set(made.c, { n: 1, num: true, set: new Set() }); take(newName[0], () => ` ${newName[0].slice(newName[1].length).replace(/^\s*(이라는|라는)?\s*(새\s*)?(열|칸|항목)(로|으로|에|을|를)?\s*(새로\s*)?(넣|만들|추가|계산|써|적)[가-힣]*(\s*줘)?/, ' ')} `); } }

  /* 열·값·따옴표 찾기 */
  const marks = [], put = (base, m) => { marks.push(m); return String.fromCharCode(base + marks.length - 1); }, at = ch => marks[ch.charCodeAt(0) & 0x3ff];
  take(/(["'])([^"']+)\1/g, (_, q, s) => { const c = ix.vals.get(lower(s)); return ' ' + put(0xE400, { text: s, cols: c || null, exact: !!c, quoted: true }); });
  const heads = new Map(t.headers.map(h => [headerKey(h.name), h.c])), words = w.split(/([\s,]+)/);
  const stems = s => { const l = [s]; for (let k = s, i = 0; i < 3; i++) { const m = TAIL.exec(k); if (!m || k.length - m[0].length < 1) break; k = k.slice(0, -m[0].length); l.push(k); } return l; };
  let prevCol = false;
  for (let i = 0; i < words.length; i += 2) {
    if (!words[i] || new RegExp(ANY).test(words[i])) { prevCol = false; continue; }
    let hit = null;
    for (let n = 4; n >= 1 && !hit; n--) {
      const join = words.slice(i, i + n * 2 - 1); if (join.length < n * 2 - 1 || !join[join.length - 1]) continue; const raw = join.join(''); if (n > 1 && raw.includes(',')) continue;
      for (const s of stems(raw)) {
        const k = headerKey(s), rest = raw.slice(s.length); if (!k || s.length <= raw.length - join[join.length - 1].length) continue;
        if (heads.has(k) && !(AGGW[s] && prevCol)) { hit = [put(0xE000, { c: heads.get(k), text: s }) + rest, n]; break; }
        if (s.length >= 2 && !VOCAB.has(s) && ix.vals.has(lower(s))) { hit = [put(0xE400, { text: s, cols: ix.vals.get(lower(s)), exact: true }) + rest, n]; break; }
      }
    }
    if (hit) { words[i] = hit[0]; for (let k = i + 1; k <= i + (hit[1] - 1) * 2; k++) words[k] = ''; }
    prevCol = new RegExp(`^${COL}`).test(words[i]) || (prevCol && !!AGGW[words[i]]);
  }
  w = words.join('');

  /* 날짜 */
  const dcols = t.headers.filter(h => isDate(h.c)).map(h => h.c), ycol = t.headers.find(h => /연도|년도/.test(h.name) && isNum(h.c))?.c;
  const years = () => { const s = new Set(); for (const c of dcols) for (const r of table.rows) { const v = table.cell(r, c)?.v, n = typeof v === 'number' ? v : parseDate(String(v ?? '').trim()); if (n > 366) s.add(fromSerial(n).getUTCFullYear()); } return [...s].sort((a, b) => b - a); };
  const Y = today.getFullYear(), M = today.getMonth() + 1, end = (y, m) => ymd(y, m + 1, 1) - 1, day = (lo, hi, label, month) => ' ' + put(0xEC00, { lo, hi, label, month });
  if (dcols.length) {
    let ys = null; const year = () => (ys ||= years())[0] || Y;
    take(/((?:19|20)\d\d)\s*[-./년]\s*(\d{1,2})\s*(?:[-./]|월)\s*(\d{1,2})\s*일?/g, (_, y, m, d) => day(ymd(+y, +m, +d), ymd(+y, +m, +d), `${y}-${m.padStart(2, '0')}-${d.padStart(2, '0')}`));
    take(/((?:19|20)\d\d)\s*(?:년\s*|[-./])(\d{1,2})\s*월?(?!\d|월|\s*말)/g, (_, y, m) => +m < 1 || +m > 12 ? false : day(ymd(+y, +m, 1), end(+y, +m), `${y}년 ${+m}월`));
    take(/(?:((?:19|20)\d\d)\s*년\s*)?([1-4])\s*분기/g, (_, y, q) => { const a = +(y || year()); return day(ymd(a, q * 3 - 2, 1), end(a, q * 3), `${a}년 ${q}분기`); });
    take(/((?:19|20)\d\d)\s*년도?/g, (_, y) => day(ymd(+y, 1, 1), ymd(+y, 12, 31), `${y}년`));
    take(/(\d{1,2})\s*월\s*(\d{1,2})\s*일/g, (_, m, d) => day(ymd(year(), +m, +d), ymd(year(), +m, +d), `${year()}년 ${+m}월 ${+d}일`));
    take(/(?:((?:19|20)\d\d)\s*년\s*)?(\d{1,2})\s*월\s*(?:말일?|말경)(?=까지|\s)/g, (_, y, m) => +m < 1 || +m > 12 ? false : day(end(+(y || year()), +m), end(+(y || year()), +m), `${y || year()}년 ${+m}월 말일`));
    take(/(\d{1,2})\s*월(?!별)/g, (_, m) => +m < 1 || +m > 12 ? false : day(ymd(year(), +m, 1), end(year(), +m), `${year()}년 ${+m}월`, (ys ||= years()).length > 1 ? +m : null));
    take(/올해|금년/g, () => day(ymd(Y, 1, 1), ymd(Y, 12, 31), `${Y}년`)); take(/작년|지난해/g, () => day(ymd(Y - 1, 1, 1), ymd(Y - 1, 12, 31), `${Y - 1}년`));
    take(/이번\s*달|이달/g, () => day(ymd(Y, M, 1), end(Y, M), `${Y}년 ${M}월`)); take(/지난\s*달|전월/g, () => { const y = M === 1 ? Y - 1 : Y, m = M === 1 ? 12 : M - 1; return day(ymd(y, m, 1), end(y, m), `${y}년 ${m}월`); });
    const D0 = ymd(Y, M, today.getDate()), dow = (today.getDay() + 6) % 7, week = n => D0 - dow + n * 7;
    take(/이번\s*주|금주/g, () => day(week(0), week(1) - 1, '이번 주')); take(/지난\s*주|저번\s*주/g, () => day(week(-1), week(0) - 1, '지난주')); take(/어제/g, () => day(D0 - 1, D0 - 1, '어제')); take(/그저께|그제/g, () => day(D0 - 2, D0 - 2, '그저께'));
    take(/(?:최근|지난)\s*(\d+)\s*(일|주일|주|개월|달|년)(?:간|동안|이내|안)?/g, (_, n, u) => { n = +n; const from = u === '일' ? D0 - n + 1 : /주/.test(u) ? D0 - n * 7 + 1 : u === '년' ? ymd(Y - n, M, today.getDate()) + 1 : ymd(Y, M - n, Math.min(today.getDate(), fromSerial(end(Y, M - n)).getUTCDate())) + 1; return day(from, D0, `최근 ${n}${u}`); });
    take(/(?:((?:19|20)\d\d)\s*년\s*)?(상반기|하반기)/g, (_, y, h) => { const a = +(y || year()); return h === '상반기' ? day(ymd(a, 1, 1), ymd(a, 6, 30), `${a}년 상반기`) : day(ymd(a, 7, 1), ymd(a, 12, 31), `${a}년 하반기`); });
    take(/오늘/g, () => day(ymd(Y, M, today.getDate()), ymd(Y, M, today.getDate()), '오늘'));
  } else if (ycol != null) take(/((?:19|20)\d\d)\s*년도?/g, (_, y) => ' ' + put(0xE400, { text: y, cols: [ycol], exact: true }));

  /* 개수(상위 10개)와 숫자 */
  let top = null; const T = '\uF000', big = '큰|높은|많은|비싼|늦은|최근|작은|낮은|적은|싼|빠른|오래된|이른', who = '업체|자료|것|곳|행|건|사람|데이터|신청';
  const setTop = (n, u, low, first) => { top = u === '%' ? { pct: +n } : { n: +n.replace(/,/g, '') }; Object.assign(top, { low, first }); return ` ${T} `; };
  take(/(상위|하위|위에서|처음|맨\s*위|앞에서|앞)\s*(\d[\d,]*)\s*(?:(%|퍼센트|프로)|개|건|명|곳|행|줄|위|등)?(?:까지|만)?(?![\d가-힣])/, (_, k, n, u) => setTop(n, u && '%', k === '하위', !/상위|하위/.test(k)));
  if (!top) take(new RegExp(`(${big})(\\s*(?:순서대로|순으로|순))?\\s*(?:${who}|${COL})?\\s*(\\d[\\d,]*)\\s*(?:개|건|명|곳|행)(?:만|을|를)?(?![가-힣])`), (_, d, q, n) => { setTop(n, null, /작은|낮은|적은|싼|빠른|오래된|이른/.test(d), false); return `${d}순 ${T} `; });
  if (!top) take(/(\d[\d,]*)\s*(?:개|건|명|곳|행)만/, (_, n) => setTop(n, null, false, true));
  const KD = '일이삼사오육칠팔구', small = q => { let v = 0, m; const re = new RegExp(`([\\d.]+|[${KD}])?(천|백|십)`, 'g'); let end = 0; while ((m = re.exec(q))) { v += (m[1] ? KD.indexOf(m[1]) + 1 || +m[1] : 1) * { 천: 1000, 백: 100, 십: 10 }[m[2]]; end = re.lastIndex; } const r = q.slice(end); return v + (r ? KD.indexOf(r) + 1 || +r : 0); };
  const money = q => { let v = 0; q = q.replace(/[\s,]/g, ''); for (const [u, k] of [['억', 1e8], ['만', 1e4]]) { const i = q.indexOf(u); if (i >= 0) { v += (i ? small(q.slice(0, i)) : 1) * k; q = q.slice(i + 1); } } return +(v + (q ? small(q) : 0)).toPrecision(15); };
  const U = '(?:억|천만|백만|십만|만|천|백)', number = (_, g, q, x) => { const v = money(q.replace('-', '')) * (q[0] === '-' ? -1 : 1); return Number.isFinite(v) ? g + put(0xE800, { v: /%|퍼센트|프로/.test(x || '') ? +(v / 100).toPrecision(15) : v, text: q.trim() + (x || ''), unit: /[억만천백]\s*$/.test(q) ? q.replace(/^[-\d,.\s]+/, '').trim() : '', plain: /^[\d,.]+$/.test(q) && !x }) : false; };
  take(new RegExp(`(^|[^\\d.A-Za-z가-힣-])(-?\\d[\\d,]*(?:\\.\\d+)?(?:\\s?${U})?(?:(?<=[억만천백])\\s?\\d[\\d,]*(?:\\s?${U})?)*)\\s*(원|건|명|개|점|세|회|일|톤|kg|㎡|%|퍼센트|프로|배)?`, 'gi'), number);
  take(new RegExp(`(^|[^가-힣])([${KD}십백천만억]{2,}|[백천만억])(?=\\s?(?:원|이상|이하|초과|미만|넘|부터|까지))\\s?(원)?`, 'g'), number);

  /* 이름 일부만 말한 열, 일부만 같은 값 */
  const parts = w.split(/([\s,]+)/);
  for (let i = 0; i < parts.length; i += 2) {
    const p = parts[i]; if (!p || new RegExp(ANY).test(p) || !/[가-힣A-Za-z]{2}/.test(p)) continue;
    for (const s of stems(p)) {
      if (s.length < 2) continue; if (VOCAB.has(s) && !(s === '날짜' && dcols.length && p !== s) ) break;
      const k = headerKey(s), l = s === '날짜' ? dcols : t.headers.filter(h => headerKey(h.name).includes(k)).map(h => h.c);
      if (l.length) { const c = l.includes(picks[s]) ? picks[s] : l[0]; if (l.length > 1) out.choices.push({ word: s, c, options: l.map(x => ({ c: x, name: name(x) })) }); parts[i] = put(0xE000, { c, text: s }) + p.slice(s.length); break; }
      const v = lower(s), cs = []; for (const [c, q] of ix.cols) for (const y of q.set) if (y.includes(v)) { cs.push(c); break; }
      if (cs.length) { parts[i] = put(0xE400, { text: s, cols: cs, exact: false }) + p.slice(s.length); break; }
    }
  }
  w = parts.join('');
  const colsIn = s => [...s.matchAll(new RegExp(COL, 'g'))].map(m => at(m[0]).c), LIST = `(?:${COL}\\s*(?:열|칸)?\\s*(?:,|와|과|하고|이랑|랑|및)?\\s*)*${COL}`;
  const numCols = () => t.headers.filter(h => isNum(h.c) && !idLike(h.name)).map(h => h.c);
  const guessNum = word => { const l = numCols(); l.sort((a, b) => /금액|액$|비용|합계|매출|수량/.test(name(b)) - /금액|액$|비용|합계|매출|수량/.test(name(a))); if (!l.length) return null; const c = l.includes(picks[word]) ? picks[word] : l[0]; if (l.length > 1) out.choices.push({ word, c, options: l.map(x => ({ c: x, name: name(x) })), guess: true }); return c; };

  /* 정리 */
  const targets = s => { const l = colsIn(s); return l.length ? [...new Set(l)] : null; }, before = `((?:${LIST})\\s*(?:열|칸)?(?:의|에서|에|을|를|이|가)?\\s*)?`;
  const priv = Object.keys(PII).filter(k => PII[k].words && new RegExp(PII[k].words.source).test(input)), hideRe = /(가려|가리|마스킹|숨겨|숨기|비식별|익명)/, alias = /가명/.test(w);
  if (/개인\s*정보/.test(w) && /(찾|있는지|확인)/.test(w) && !hideRe.test(w) && !alias) { out.open = 'privacy'; return out; }
  if (hideRe.test(w) || alias) {
    const l = targets(w); edits.push({ k: 'hide', kinds: /개인\s*정보/.test(w) || !priv.length ? null : priv, how: alias ? 'alias' : 'mask' });
    if (!/개인\s*정보/.test(w) && !priv.length && !l) edits.pop(); else { take(/개인\s*정보(를|을|는)?/g); take(/(모두|전부|다)?\s*(가려|가리|마스킹|숨겨|숨기|비식별|익명)[가-힣]*/g); take(/가명[가-힣]*(\s*(처리|바꿔|바꾸)[가-힣]*)?/g); w = w.replace(new RegExp(COL + '\\s*(을|를|은|는|과|와|이랑|,)?', 'g'), m => { const n = name(at(m[0]).c); return Object.values(PII).some(p => p.words?.test(n) || p.head?.test(n) || p.words?.test(at(m[0]).text)) ? ' ' : m; }); take(/(주민(등록)?번호|전화번호|휴대폰(번호)?|핸드폰|연락처|이메일|메일|계좌(번호)?|카드번호|주소|이름|성명|생년월일|여권번호)(을|를|은|는|과|와|이랑|,)?/g); }
  }
  const clean = (re, ops) => take(new RegExp(before + re, 'g'), (_, a) => { edits.push({ k: 'clean', ops, cols: a ? targets(a) : null }); });
  clean('(?:앞뒤\\s*|쓸데없는\\s*|불필요한\\s*)?(?:공백|띄어쓰기|빈\\s*공간)(?:을|를|은)?\\s*(?:정리|제거|없애|지워|삭제)[가-힣]*', ['trim']);
  clean('(?:날짜)\\s*(?:형식|모양)?(?:을|를)?\\s*(?:통일|맞춰|맞추|정리|바꿔|바꾸)[가-힣]*', ['date']);
  clean('(?:전화번호|연락처)?\\s*(?:에\\s*)?하이픈(?:을|를)?\\s*(?:넣|추가|맞|통일)[가-힣]*', ['phone']); clean('(?:전화번호|연락처)\\s*(?:형식|모양)?(?:을|를)?\\s*(?:통일|맞춰|맞추|정리)[가-힣]*', ['phone']);
  clean('(?:사업자(?:등록)?번호)\\s*(?:형식|모양)?(?:을|를)?\\s*(?:통일|맞춰|맞추|정리)[가-힣]*', ['biz']);
  take(new RegExp(`((?:${LIST}))\\s*(?:열)?(?:의)?\\s*(?:형식|모양)(?:을|를)?\\s*(?:통일|맞춰|맞추|정리)[가-힣]*`, 'g'), (_, a) => { for (const c of targets(a)) edits.push({ k: 'clean', cols: [c], ops: isDate(c) || /일자|날짜|일$/.test(name(c)) ? ['date'] : /전화|연락처|휴대폰/.test(name(c)) ? ['phone'] : /사업자/.test(name(c)) ? ['biz'] : numCols().includes(c) ? ['number'] : ['trim'] }); });
  clean('(?:글자(?:로\\s*된)?\\s*)?숫자(?:로)?\\s*(?:바꿔|바꾸|변환|고쳐)[가-힣]*', ['number']); clean('법인\\s*(?:표기|이름|명)?(?:을|를)?\\s*(?:통일|맞춰|정리)[가-힣]*', ['corp']);
  take(new RegExp(before + '(?:같은\\s*값(?:의)?\\s*)?표기(?:를|가|도)?\\s*(?:다른\\s*(?:것|값)(?:을|를)?\\s*)?(?:통일|맞춰|맞추|정리)[가-힣]*', 'g'), (_, a) => { edits.push({ k: 'unify', cols: a ? targets(a) : null }); });
  take(new RegExp(before + '빈\\s*칸(?:을|를|은)?\\s*(?:바로\\s*)?위(?:쪽|의)?\\s*(?:값|칸|내용)?(?:으로|로|을)?\\s*(?:채워|채우)[가-힣]*', 'g'), (_, a) => { edits.push({ k: 'fill', cols: a ? targets(a) : null }); });
  take(new RegExp(before + '빈\\s*칸(?:을|를|은|에|에는)?\\s*(?:모두\\s*|전부\\s*)?([^\\s,]+?)(?:으로|로|이라고|라고|을|를)?\\s*(?:채워|채우|넣|적)[가-힣]*', 'g'), (_, a, v) => { edits.push({ k: 'fillv', cols: a ? targets(a) : null, v: new RegExp(`^${ANY}$`).test(v) ? at(v).text : v }); });
  take(new RegExp(before + '(?:같은\\s*(?:값|것|칸|내용)(?:끼리|을|를|은)?\\s*)?(?:셀\\s*)?병합[가-힣]*', 'g'), (_, a) => { edits.push({ k: 'merge', cols: a ? targets(a) : null }); });
  take(new RegExp(before + '같은\\s*(?:값|것|행)?\\s*끼리\\s*(?:모아|모으|모이)[가-힣]*(?:\\s*줘)?', 'g'), (_, a) => { edits.push({ k: 'gather', cols: a ? targets(a) : null }); });
  take(new RegExp(`같은\\s*(${LIST})\\s*끼리\\s*(?:모아|모으|모이)[가-힣]*`, 'g'), (_, a) => { edits.push({ k: 'gather', cols: targets(a) }); });
  for (const e of edits) if (['unify', 'fill', 'merge', 'gather'].includes(e.k) && !e.cols) { const l = t.headers.filter(h => e.k === 'fill' ? table.rows.some(r => table.sheet.get(r, h.c)?.v == null) : ix.cols.get(h.c).set.size > 0 && ix.cols.get(h.c).set.size < ix.cols.get(h.c).n); if (!l.length) e.bad = true; else { e.cols = e.k === 'fill' ? l.map(h => h.c) : [l[0].c]; if (e.k !== 'fill' && l.length > 1) { const word = { unify: '표기 통일', merge: '병합', gather: '모으기' }[e.k], c = l.some(h => h.c === picks[word]) ? picks[word] : l[0].c; e.cols = [c]; out.choices.push({ word, c, options: l.map(h => ({ c: h.c, name: h.name })), guess: true }); } } }
  /* 중복 */
  take(new RegExp(`중복(?:된|되는|인)?\\s*(${LIST})(?=\\s*(?:은|는|을|를|만|이|가)?\\s*(?:행\\s*)?(?:제거|삭제|없애|지워|지우|빼|제외|정리|찾|표시|색칠|있는지))`), (_, a) => ` ${a} 중복 `);
  take(new RegExp(`((?:${LIST})\\s*(?:이|가|을|를|은|는|의|기준(?:으로)?|도)?\\s*)?(?:같은\\s*)?중복(?:된|되는|인)?\\s*(자료|데이터|행|값|것|건|업체|사람|신청자)?(?:은|는|을|를|만|이|가)?\\s*(제거|삭제|없애|지워|지우|빼|제외|정리|찾아|찾|표시|색칠|있는지)[가-힣]*(?:\\s*(?:표시|색칠)[가-힣]*)?`, 'g'), (m, a, who2, act) => { const h = a ? null : who2 === '업체' ? t.headers.find(x => /업체|상호|회사|기업/.test(x.name)) : /사람|신청자/.test(who2 || '') ? t.headers.find(x => /성\s*명|이름|신청자|신청인/.test(x.name)) : null; edits.push({ k: 'dedupe', cols: a ? targets(a) : h ? [h.c] : null, mark: /찾|표시|색칠|있는지/.test(act) }); });

  /* 계산 */
  const OPW = [['*', '곱하기|곱해서|곱해|곱한|곱|×|x|X|\\*'], ['/', '나누기|나눠서|나눠|나눈|나누|÷|/'], ['+', '더하기|더해서|더해|더한|\\+|플러스'], ['-', '빼기|빼서|빼기|뺀|빼고|빼|마이너스|-']], item = `(${COL}|${NUM})`;
  const calc = (a, op, b) => { const v = m => at(m)?.c != null ? `[${name(at(m).c)}]` : String(at(m).v), n = m => at(m)?.c != null ? name(at(m).c) : at(m).text, cs = [a, b].filter(m => at(m)?.c != null).map(m => at(m).c); if (!cs.length) return false; const f = `${v(a)}${op}${v(b)}`; edits.push({ k: 'calc', f: `IF(${cs.length > 1 ? `OR(${cs.map(c => `[${name(c)}]=""`).join(',')})` : `[${name(cs[0])}]=""`},"",${op === '/' ? `IFERROR(${f},"")` : f})`, name: made?.name || `${n(a)}${{ '*': '×', '/': '÷' }[op] || op}${n(b)}`, text: `${n(a)} ${{ '*': '×', '/': '÷', '-': '−' }[op] || op} ${n(b)}` }); return ' '; };
  for (const [op, re] of OPW) {
    take(new RegExp(`${item}\\s*(?:열)?\\s*(?:에서|에|을|를)?\\s*(?:${re})\\s*${item}(?:를|을)?(?:\\s*(?:해|계산)[가-힣]*)?`, 'g'), (_, a, b) => calc(a, op, b));
    if (/[가-힣]/.test(re)) take(new RegExp(`${item}\\s*(?:열)?\\s*(?:와|과|에서|에|을|를|이랑|,)\\s*${item}\\s*(?:을|를|으로|로)?\\s*(?:서로\\s*)?(?:${re})(?:서|한|하기|해서|기)?(?:\\s*(?:금액|값|계산)(?:을|를)?)?`, 'g'), (_, a, b) => calc(a, op, b));
  }
  const pair = (b, a, nm) => { edits.push({ k: 'calc', f: `IF(OR([${name(a)}]="",[${name(b)}]=""),"",IFERROR([${name(a)}]/[${name(b)}],""))`, nf: '0.0%', name: made?.name || nm, text: `${name(a)} ÷ ${name(b)}` }); };
  take(new RegExp(`(${COL})\\s*(?:의)?\\s*대비\\s*(${COL})(?:의|이|가)?\\s*(?:비율|비중|퍼센트|율|%)?(?:을|를)?`, 'g'), (_, b, a) => { pair(at(b).c, at(a).c, `${name(at(a).c)} 비율`); });
  take(new RegExp(`(${COL})\\s*(?:열)?\\s*(?:의|에서)\\s*(${NUM})\\s*(?:를|을|만큼)?(?!\\s*(?:이상|이하|초과|미만|넘|까지|부터|보다|~))`, 'g'), (m, a, b) => /%|퍼센트|프로/.test(at(b).text) ? calc(a, '*', b) : false);
  take(new RegExp(`(${COL})\\s*(?:열)?(?:을|를|은|는)?\\s*(?:(${NUM})\\s*(?:단위|자리)?(?:로|에서|까지|미만(?:은|을)?)?|(소수점|정수|원\\s*단위)[가-힣]*)?\\s*(반올림|올림|버림|절사|버리|버려)[가-힣]*`, 'g'), (m, c, u, z, how) => { const v = u ? at(u).v : 1, n = -Math.round(Math.log10(v)), h = how === '반올림' ? 'ROUND' : how === '올림' ? 'ROUNDUP' : 'ROUNDDOWN'; if (!(v > 0) || Math.abs(10 ** -n - v) > 1e-9) return false; const q = name(at(c).c), W = { ROUND: '반올림', ROUNDUP: '올림', ROUNDDOWN: '버림' }[h]; edits.push({ k: 'calc', f: `IF([${q}]="","",${h}([${q}],${n}))`, name: made?.name || `${q} ${W}`, text: `${josa(q, '을', '를')} ${v === 1 ? '1' : v.toLocaleString('ko-KR')} 단위로 ${W}` }); return ' '; });
  take(new RegExp(`(${COL})\\s*(?:열)?(?:을|를|의)?\\s*(${NUM})(?:로|를|을)?(?:\\s*(?:늘려|늘리|올려|계산|해)[가-힣]*)?`, 'g'), (m, a, b) => /배$/.test(at(b).text) ? calc(a, '*', b) : false);
  const rec = (re, id, need) => take(new RegExp(before + re, 'g'), (_, a) => { const c = targets(a || '')?.[0] ?? guessNum(need), r = RECIPES.find(x => x.id === id); if (c == null) return false; const v = Object.fromEntries(r.a.map(x => [x.k, x.def])); v.a = name(c); edits.push({ k: 'calc', f: buildFormula(r, v), nf: r.nf, name: made?.name || r.name(v), ...(id === 'share' && !made && { share: c }), text: `${name(c)}의 ${need}` }); });
  rec('(?:전체에서\\s*(?:차지하는\\s*)?)?(?:비중|비율|구성비)(?:을|를|도)?', 'share', '비중'); rec('(?:순위|등수|석차)(?:를|을|도)?\\s*(?:매겨|매기|계산|추가|넣)[가-힣]*', 'rank', '순위'); rec('부가세(?:를|을)?\\s*(?:포함|계산|더해|추가)?[가-힣]*', 'vat', '부가세');
  if (made && !edits.some(e => e.k === 'calc')) { const x = new RegExp(`(${LIST})\\s*(?:을|를)?\\s*(?:모두|다)?\\s*(?:합계|더해|더하|합친|합)[가-힣]*`).exec(w); if (x) { const l = targets(x[1]).map(name); edits.push({ k: 'calc', f: `SUM(${l.map(n => `[${n}]`).join(',')})`, name: made.name, text: l.join(' + ') }); take(x[0]); } }

  /* 정렬 */
  take(new RegExp(`(${COL})\\s*별(?:로)?\\s*(?=(?:내림차순|오름차순)?\\s*정렬)`), (_, c) => ` ${c} 기준 `);
  let sort = null, atTop = false; const setSort = (c, desc, how) => { sort = { c, desc, how }; };
  if (top) take(new RegExp(`(${COL})\\s*(?:이|가|을|를)?\\s*(?:기준(?:으로)?)?\\s*${T}`), (_, c) => { setSort(at(c).c, !top.low); atTop = true; });
  take(new RegExp(`(${COL})\\s*(?:이|가|은|는|을|를)?\\s*(?:제일\\s*|가장\\s*)?(큰|높은|많은|비싼|늦은|최근|작은|낮은|적은|싼|빠른|오래된|이른)\\s*(?:순서대로|순서|순)(?:으로|대로|로)?`), (_, c, d) => { setSort(at(c).c, /큰|높은|많은|비싼|늦은|최근/.test(d)); });
  if (!sort) take(new RegExp(`(${COL})\\s*(?:을|를|열)?\\s*(?:기준(?:으로)?)?\\s*(내림차순|오름차순|가나다\\s*순|최신\\s*순|최근\\s*순)(?:으로)?`), (_, c, d) => { setSort(at(c).c, /내림|최신|최근/.test(d)); });
  if (!sort) take(new RegExp(`(${COL})\\s*(?:순서대로|순서로|순으로|순(?![가-힣]))`), (_, c) => { setSort(at(c).c, false); });
  if (!sort && dcols.length) take(/(최신|최근|오래된)\s*(?:순서대로|순)(?:으로|대로|로)?/, (_, d) => { setSort(dcols[0], d !== '오래된'); });
  if (!sort) take(/(?:제일\s*|가장\s*)?(큰|높은|많은|작은|낮은|적은)\s*(?:순서대로|순)(?:으로|대로|로)?/, (_, d) => { sort = { c: null, desc: /큰|높은|많은/.test(d), how: d }; });
  if (!sort) take(new RegExp(`(${COL})\\s*(?:이|가|은|는)?\\s*(?:제일|가장)\\s*(큰|높은|많은|비싼|늦은|최근|작은|낮은|적은|빠른|오래된)`), (_, c, d) => { setSort(at(c).c, /큰|높은|많은|비싼|늦은|최근/.test(d)); if (!top) top = { n: 1 }; });
  w = w.replaceAll(T, ' ');
  if (!sort) take(new RegExp(`(${COL})\\s*(?:을|를)?\\s*(?:기준으로|기준)?\\s*(?=정렬)`), (_, c) => { setSort(at(c).c, false); });
  if (!sort) take(/가나다\s*순(서)?(으로|대로)?/, () => { sort = { c: null, desc: false, abc: true }; });
  take(/(내림차순|오름차순)(으로)?/, (_, d) => { if (sort) sort.desc = d === '내림차순'; else sort = { c: null, desc: d === '내림차순' }; }); take(/정렬[가-힣]*/g);

  // 조건을 찾은 자리에 표시를 남겨, 바로 뒤에 '빼고'가 오면 뒤집는다
  const conds = [], mark = x => { conds.push(x); return ` ${String.fromCharCode(0xF100 + conds.length - 1)} `; };
  const CMP = { 이상: 'ge', 이하: 'le', 초과: 'gt', 미만: 'lt', 넘: 'gt', '보다 큰': 'gt', '보다 많은': 'gt', '보다 높은': 'gt', '보다 작은': 'lt', '보다 적은': 'lt', '보다 낮은': 'lt', 부터: 'ge', 까지: 'le', 안되: 'lt', '안 되': 'lt' };
  // 평균과 견주기, 시작하는 말
  take(new RegExp(`(${COL})\\s*(?:이|가|은|는|의)?\\s*(?:전체\\s*)?평균\\s*(?:보다\\s*(큰|많은|높은|작은|적은|낮은)|(이상|이하|초과|미만))(?:\\s*(?:것|자료|업체|행|사람|곳))?(?:만)?`, 'g'), (_, c, d, e) => { return mark({ c: at(c).c, op: 'avg', o: e ? CMP[e] : /큰|많은|높은/.test(d) ? 'gt' : 'lt' }); });
  take(new RegExp(`(${COL})\\s*(?:이|가|은|는)?\\s*(${VAL}|[^\\s\uE000-\uEFFF]+?)(?:으로|로)?\\s*(시작|끝나)[가-힣]*(?:\\s*(?:것|자료|업체|행|사람|곳))?(?:만)?`, 'g'), (_, c, v, k) => { return mark({ c: at(c).c, op: k === '시작' ? 'start' : 'end', a: /[\uE400-\uE7FF]/.test(v) ? at(v).text : v }); });
  let having = null;
  take(new RegExp(`(?:(${COL})\\s*(?:의)?\\s*(합계|총합|총액|평균|최대|최소|합)|(건수|개수|갯수|(?:업체|신청)\\s*수))(?:이|가|은|는)?\\s*(${NUM})\\s*(${Object.keys(CMP).filter(k => /^[가-힣]+$/.test(k) && !/부터|까지/.test(k)).join('|')})(?:는|은|인)?\\s*(${COL})(?:만|은|을|를|는)?`), (_, c, f, n, v, o, g) => { having = { c: c ? at(c).c : null, fn: c ? AGGW[f] : 'count', op: CMP[o], v: at(v).v, by: at(g).c }; return ' '; });
  if (totalRow) { let l = null; take(new RegExp(`(${LIST})\\s*(?:열)?(?:의|은|는|만)?\\s*$`), (_, a) => { l = targets(a).filter(c => isNum(c)); return l.length ? ' ' : false; }); edits.push({ k: 'total', cols: l?.length ? l : null }); }
  /* 묶음 */
  const by = [], split = {}; take(new RegExp(`(${LIST})\\s*(별로|별)`, 'g'), (_, a) => { by.push(...colsIn(a)); }); take(new RegExp(`(${LIST})\\s*마다`, 'g'), (_, a) => { by.push(...colsIn(a)); });
  if (by.length && take(/(각각\s*)?(다른\s*)?시트(로|를|에)?\s*(각각\s*)?(나눠|나누|분리|만들|쪼개)[가-힣]*/)) split.on = true; if (!split.on && by.length && take(/(각각\s*)?(나눠|나누|분리|쪼개)[가-힣]*/)) split.on = true;
  const vals = [], addVal = (c, fn) => { if (!vals.some(v => v.c === c && v.fn === fn)) vals.push({ c, fn }); }; let count = false;
  const AG = Object.keys(AGGW).sort((a, b) => b.length - a.length).join('|');
  take(new RegExp(`(${LIST})\\s*(?:열)?(?:의|을|를|은|는)?\\s*((?:(?:${AG})(?:,|와|과|하고|및|\\s)*)+)(?:을|를|은|는|이|가|도|만)?`, 'g'), (_, a, f) => { for (const c of colsIn(a)) for (const m of f.matchAll(new RegExp(AG, 'g'))) if (AGGW[m[0]] === 'count') count = true; else addVal(c, AGGW[m[0]]); });
  take(new RegExp(`(총|${AG})\\s*(${LIST})(?:을|를|은|는|이|가)?(?!\\s*(?:${AG}|${NUM}))`, 'g'), (m, f, a) => { if (AGGW[f] === 'count') return false; for (const c of colsIn(a)) addVal(c, AGGW[f] || 'sum'); });
  take(new RegExp(`(${COL})\\s*(?:의)?\\s*(?:수|종류|가짓수)(?:를|는|가|도)?(?![가-힣])`, 'g'), (_, c) => { count = true; addVal(at(c).c, 'uniq'); });
  take(/(업체|사람|신청자|기업|농가|자료|데이터)\s*(수|숫자)(를|는|가|도|만)?(?![가-힣])/g, (_, a) => { count = true; if (a !== '자료' && a !== '데이터') out.notes.push(`행 수를 셉니다. 여러 번 나온 ${josa(a, '을', '를')} 한 번만 세려면 열 이름을 써서 '업체명 종류'처럼 적으세요`); });
  take(/(총|전체|모두)?\s*(몇|건수|개수|갯수)\s*(건|개|명|곳|행)?\s*(인지|이야|인가|이나|야|을|를|도|이)?/g, () => { count = true; });
  take(new RegExp(`(?:${AG})(?:을|를|은|는|도|이|가)?`, 'g'), m => { const fn = AGGW[new RegExp(AG).exec(m)[0]]; if (fn === 'count') { count = true; return; } const c = guessNum(Object.keys(AGGW).find(k => m.includes(k))); if (c == null) return false; addVal(c, fn); });
  if (!vals.length && !count && take(new RegExp(`(${LIST})(?:이|가|은|는)?\\s*(?:총|모두|전부)?\\s*얼마[가-힣]*`), (_, a) => { for (const c of colsIn(a)) addVal(c, 'sum'); })) { /* 얼마 */ }

  take(/(총|모두|전부)?\s*얼마[가-힣]*/g);

  /* 조건 */
  const left = pos => { const m = [...w.slice(0, pos).matchAll(new RegExp(COL, 'g'))].pop(); return m && !/[,]|하고|그리고/.test(w.slice(m.index + 1, pos)) && pos - m.index < 14 ? { c: at(m[0]).c, i: m.index } : null; };
  const neg = '\\s*(?:인\\s*(?:것|업체|자료)?|이|가)?\\s*(?:만|은|는|을|를)?\\s*(빼고|빼|제외|말고|아닌|아니|없이)[가-힣]*', eat = []; const add = (x, i) => { conds.push(x); if (i != null) eat.push(i); };
  // 빈칸
  take(new RegExp(`(${LIST})\\s*(?:열|칸)?\\s*(?:이|가|은|는|에)?\\s*(?:값이\\s*)?(비어\\s*있지\\s*않은|비어\\s*있는|비어있는|비어|빈\\s*칸(?:인|이)?|빈|없는|안\\s*적힌|있는|채워진|적힌)(?:\\s*(?:것|행|자료|업체|사람|곳))?(?:만|은|을|는)?(?:\\s*(빼고|빼줘|빼|제외|말고)[가-힣]*)?`, 'g'), (_, a, k, no) => { for (const c of colsIn(a)) conds.push({ c, op: /않은|^있는|^채워|^적힌/.test(k) !== !!no ? 'filled' : 'blank' }); });
  let or = false; for (const m of w.matchAll(new RegExp(`(${VAL})?\\s*(이거나|거나|또는|혹은)\\s*(${VAL})?`, 'g'))) if (!m[1] || !m[3]) or = true; if (or) w = w.replace(/(이)?거나|또는|혹은/g, m => m === '거나' ? '는  ' .slice(0, 2) : ' '.repeat(m.length));
  // 열끼리
  take(new RegExp(`(${COL})\\s*(?:이|가|은|는)?\\s*(${COL})\\s*보다\\s*(큰|많은|높은|비싼|늦은|작은|적은|낮은|싼|빠른|이른)(?:\\s*(?:것|자료|업체|행|사람|곳))?(?:만)?`, 'g'), (_, a, b, d) => { return mark({ c: at(a).c, d: at(b).c, op: 'cols', o: /큰|많은|높은|비싼|늦은/.test(d) ? 'gt' : 'lt' }); });
  take(new RegExp(`(${COL})\\s*(?:과|와|이랑|랑|하고)\\s*(${COL})\\s*(?:이|가|은|는)?\\s*(?:서로\\s*)?(같은|다른|일치하는|일치하지\\s*않는|틀린)(?:\\s*(?:것|자료|업체|행|사람|곳))?(?:만)?`, 'g'), (_, a, b, d) => { return mark({ c: at(a).c, d: at(b).c, op: 'cols', o: /같은|일치하는/.test(d) ? 'eq' : 'ne' }); });
  // 숫자
  const cw = Object.keys(CMP).sort((a, b) => b.length - a.length).join('|').replace(/ /g, '\\s*'), op = s => CMP[s] || CMP[s.replace(/보다\s*/, '보다 ').replace(/안\s*되/, '안되')];
  const colFor = (pos, m) => { const l = left(pos); if (l) { eat.push(l.i); return l.c; } return last ?? guessNum('숫자 조건'); }; let last = null;
  const swap = (re, fn) => { let m; const g = new RegExp(re); while ((m = g.exec(w))) { const n = conds.length, r = fn(m), dot = conds.length > n && conds[n].date; w = w.slice(0, m.index) + (r === false ? m[0].replace(new RegExp(ANY), '?') : dot ? String.fromCharCode(0xF100 + n) + ' '.repeat(m[0].length - 1) : ' '.repeat(m[0].length)) + w.slice(m.index + m[0].length); } };
  swap(`(${NUM})\\s*(?:에서|부터|~|-)\\s*(${NUM})\\s*(?:까지|사이)?(?:인|의)?(?:\\s*(?:것|자료|업체|행))?(?:만)?`, m => { const c = colFor(m.index), a = at(m[1]), b = at(m[2]); if (c == null) return false; add({ c, op: 'between', a: a.plain && b.unit && a.v < b.v ? money(a.text + b.unit) : a.v, b: b.v }); last = c; });
  swap(`(${NUM})\\s*(?:을|를|이|가)?\\s*(${cw})(?:는|은|인|이고|이면서|고|며)?(?:\\s*(?:것|자료|업체|행|사람|곳))?(?:만)?(${neg})?`, m => { const c = colFor(m.index); if (c == null) return false; const o = op(m[2]); add({ c, op: m[4] ? { ge: 'lt', le: 'gt', gt: 'le', lt: 'ge' }[o] : o, a: at(m[1]).v }); last = c; });
  swap(`(${COL})\\s*(?:이|가|은|는|=)?\\s*(${NUM})\\s*(?:인|이고|이면서)(?:\\s*(?:것|자료|업체|행|사람|곳))?(?:만)?(${neg})?`, m => { add({ c: at(m[1]).c, op: m[4] ? 'ne' : 'eq', a: at(m[2]).v }); });
  // 날짜
  const dcol = pos => { const l = left(pos); if (l && isDate(l.c)) { eat.push(l.i); return l.c; } if (dcols.length > 1) { const c = dcols.includes(picks['날짜 조건']) ? picks['날짜 조건'] : dcols[0]; if (!out.choices.some(x => x.word === '날짜 조건')) out.choices.push({ word: '날짜 조건', c, options: dcols.map(x => ({ c: x, name: name(x) })), guess: true }); return c; } return dcols[0]; };
  swap(`(${DAY})\\s*(?:에서|부터|~|-)\\s*(${DAY})\\s*(?:까지|사이)?(?:에|의|인)?(?:만)?`, m => { const a = at(m[1]), b = at(m[2]); add({ c: dcol(m.index), op: 'between', a: a.lo, b: b.hi, label: `${a.label} ~ ${b.label}`, date: true }); });
  swap(`(${DAY})\\s*(부터|이후|까지|이전|전|뒤|후)(?:에|의|인)?(?:만)?`, m => { const a = at(m[1]), up = /부터|이후|뒤|후/.test(m[2]); add({ c: dcol(m.index), op: up ? 'ge' : m[2] === '까지' ? 'le' : 'lt', a: up ? a.lo : m[2] === '까지' ? a.hi : a.lo, label: `${a.label} ${m[2]}`, date: true }); });
  swap(`(${DAY})\\s*(?:에|의|인|치|분)?(?:\\s*(?:것|자료|업체|행|접수|신청)(?![가-힣]))?(?:만)?`, m => { const a = at(m[1]), c = dcol(m.index); add(a.month ? { c, op: 'month', a: a.month, label: `${a.month}월 (모든 연도)`, date: true } : { c, op: 'between', a: a.lo, b: a.hi, label: a.label, date: true }); });
  // 값
  const groups = []; swap(`(?:(${COL})\\s*(?:이|가|은|는|에|에서|중에|중|=)?\\s*)?((?:${VAL}\\s*(?:이거나|이나|나|또는|혹은|,|와|과|하고|이랑|랑|및)?\\s*)*${VAL})\\s*(?:이|가|을|를)?\\s*(포함|들어|시작)?(?:이라고|라고|[가-힣]{0,3}?)(?:\\s*(?:인|의|에\\s*있는|있는|적힌|적혀\\s*있는|쓰인|써진|써\\s*있는|표시된))?(?:\\s*(?:것|자료|업체|행|사람|곳|지역))?(${neg})?`, m => { const vs = [...m[2].matchAll(new RegExp(VAL, 'g'))].map(x => at(x[0])); groups.push({ or: /나|거나|또는|혹은/.test(m[2]), c: m[1] ? at(m[1]).c : null, vs, inc: !!m[3], neg: !!m[5] }); });
  for (const g of groups) {
    const byCol = new Map();
    for (let v of g.vs) {
      if (g.c != null && !(v.cols || []).includes(g.c)) { const set = ix.cols.get(g.c)?.set || new Set(); v = { ...v, cols: [g.c], exact: set.has(lower(v.text)) }; g.vs[0] = v; }
      if (!v.cols) { out.unknown.push(`"${v.text}"`); continue; }
      let c = g.c ?? v.cols[0]; if (g.c == null && v.cols.length > 1) { const both = v.cols.find(x => byCol.has(x)); c = v.cols.includes(picks[v.text]) ? picks[v.text] : both ?? c; if (both == null || picks[v.text] != null) out.choices.push({ word: v.text, c, options: v.cols.map(x => ({ c: x, name: name(x) })) }); }
      out.used.push({ text: v.text, c }); const same = v.exact && (ix.cols.get(c).set.has(lower(v.text)) || ![...ix.cols.get(c).set].some(y => y.includes(lower(v.text)))), k = c + (same && !g.inc ? ':in' : ':has'), l = byCol.get(k); byCol.set(c, 1); l ? l.push(v.text) : byCol.set(k, [v.text]);
    }
    const any = []; for (const [k, l] of byCol) if (Array.isArray(l)) { const [c, o] = k.split(':'); if (o === 'in' && (g.neg || l.some(x => x.includes(',')))) any.push(...l.map(a => ({ c: +c, op: g.neg ? 'ne' : 'eq', a }))); else if (o === 'in') any.push(l.length === 1 ? { c: +c, op: g.neg ? 'ne' : 'eq', a: l[0] } : { c: +c, op: g.neg ? 'nin' : 'in', a: l.join('\n') }); else for (const a of l) any.push({ c: +c, op: g.neg ? 'not' : 'has', a }); }
    // 같은 열에서 여러 값은 '또는', 부정이면 '모두 아님'
    const same = any.length > 1 && (g.or || new Set(any.map(x => x.c)).size === 1) && !g.neg; same ? conds.push({ c: any[0].c, op: 'anyof', list: any }) : conds.push(...any);
  }
  for (const i of eat) w = w.slice(0, i) + ' ' + w.slice(i + 1);

  w = w.replace(new RegExp(`([\uF100-\uF1FF])${neg}`, 'g'), (_, c) => { conds[c.charCodeAt(0) - 0xF100].no = true; return ' '; }).replace(/[\uF100-\uF1FF]/g, ' ');
  if (or && conds.length === 2) conds.splice(0, 2, { c: conds[0].c, op: 'anyof', list: conds.slice() }); else if (or && conds.length !== 1) out.unknown.push('또는(조건이 셋 이상일 때는 나눠서 시켜 주세요)');

  /* 동작과 열 고르기 */
  let onlyKeep = false; take(/(만)?\s*(남기고|남겨\s*두고|두고|제외하고|빼고)\s*(나머지(는|를|행은|행을)?|다른\s*(것|행)(은|들은|을)?|모두|전부|다)?\s*(모두|전부|다)?\s*(삭제|지워|지우|없애)[가-힣]*/, (_, only) => { onlyKeep = true; return `${only || ''} `; });
  let act = 'query', drop = null, sel = null; const pull = /(뽑|골라|보여|추출|새\s*(파일|표|시트))/.test(input);
  if (onlyKeep) act = 'remove';
  take(new RegExp(`(${LIST})\\s*(?:열|칸|항목)(?:은|는|을|를|만)?\\s*(삭제|지워|지우|없애|빼|제외)[가-힣]*`), (_, a) => { drop = [...new Set(colsIn(a))]; });
  take(new RegExp(`(${LIST})\\s*(?:열|칸|항목)?\\s*만(?=\\s|$|[,])`), (m, a) => { const l = [...new Set(colsIn(a))]; if (l.length > 1 || !(conds.length || top) || /열|칸|항목/.test(m) || !NOUN.test(at(a.trim())?.text || '')) sel = l; });
  if (take(/(노란색?|색)?(으로|을)?\s*(표시|색칠|칠해|강조)[가-힣]*/)) act = 'mark'; else if (take(/(행(을|를)?\s*)?(삭제|지워|지우|없애)[가-힣]*/)) act = 'remove';

  /* 남은 말 */
  if (having) { if (!by.length) by.push(having.by); if (having.c == null) count = true; else addVal(having.c, having.fn); }
  const each = by.length && atTop && !vals.length && !count, agg = !each && (by.length && !split.on || vals.length || count);
  const used = new Set([...by, ...vals.map(v => v.c), ...conds.flatMap(x => [x.c, x.d]), sort?.c, ...(sel || []), ...(drop || []), ...edits.flatMap(e => e.cols || [])]), extra = [];
  let rest = w.replace(new RegExp(COL, 'g'), ch => { const m = at(ch); if (used.has(m.c) || NOUN.test(m.text)) return ' '; if (conds.length && !agg && act === 'query') { extra.push(name(m.c)); return ' '; } return ` ‹${m.text}› `; }).replace(new RegExp(ANY, 'g'), ch => ` ‹${at(ch).text ?? at(ch).label}› `);
  if (extra.length) out.notes.push(`${extra.join(', ')}: 결과에 모든 열이 함께 나옵니다. 그 열만 보려면 '${extra[0]}만'이라고 적으세요`);
  rest = rest.replace(/(해|내|만들어|뽑아|골라|보여|알려|계산해|구해|추려|찾아|정리해|바꿔|꺼내|추출해|남겨|처리해|저장해|봐)\s*(서|줘|주세요|주라|줄래|달라|봐|라|고|요|주고)?(?=[\s,]|$)/g, ' ').replace(/(뽑|고르|구하|추리|만들|보고\s*싶|추출|계산|골라내|남기(?!고)|처리)[가-힣]*/g, ' ');
  for (const x of rest.split(/[\s,~]+/)) { const s = x.replace(/[‹›]/g, ''); if (!s) continue; if (x === s && !stems(s).some(k => WEIGHTY.test(k)) && (stems(s).some(k => VOCAB.has(k)) || /^(을|를|이|가|은|는|의|에|에서|로|으로|와|과|도|만|인|별|별로|씩|랑|이랑|하고|이고|이며|면|서|고|며|이|중|안|각|내|못|인데|것만|것은|것을|열|칸|행|치|분|때|날|간)$/.test(s) || /^(하고|해서|하여|한|후에|뒤에|다음에|그다음|에서|으로|부터|까지|주세요|해주세요|자료들|목록|명단|리스트|결과|표|엑셀|새로|그냥|이것|저것|여기|현재|지금|좀|부탁|부탁해|요|업체들|사람들|각|모아서|묶어서|묶어|기준으로|기준|나온|되는|된|중에|보기|정도|이랑|랑|하고싶어|내서|주고|있어|있나|있나요|있는지|어디|어디야|어디인지|누구|누구야|뭐야|나눠서|나누어|뒷자리|앞자리|일부|목록만|명단만|라고|적힌|들|필요한|담당하는|해당하는|신청한|접수한|제출한|등록한|등록된|받은|담당|값으로|따로|나오게|되게|있게)$/.test(s))) continue; out.unknown.push(s); }

  /* 작업 순서 */
  let share = false; if (agg && by.length) { const i = edits.findIndex(e => e.share != null); if (i >= 0) { const e = edits.splice(i, 1)[0]; if (!vals.some(v => v.c === e.share)) vals.push({ c: e.share, fn: 'sum' }); share = true; } }
  if (onlyKeep && sel && !conds.length) { drop = t.headers.filter(h => h !== made && !sel.includes(h.c)).map(h => h.c); sel = null; act = 'query'; }
  const S = out.steps, rank = { affix: 0, total: 11, number: 10, hide: 9, clean: 0, replace: 0, rename: 0, unify: 1, fill: 2, fillv: 2, dedupe: 3, calc: 4, gather: 7, merge: 8 }; edits.sort((a, b) => rank[a.k] - rank[b.k]);
  const query = agg || split.on || (act === 'query' && (conds.length || top || sel || (drop && pull))), pre = edits.filter(e => !LATE.includes(e.k)), post = edits.filter(e => LATE.includes(e.k));
  if (period) S.push(period); S.push(...pre); if (conds.length) S.push({ k: 'filter', conds, act: query ? 'keep' : act, rest: onlyKeep && !query });
  else if (act !== 'query' && !edits.length && !drop) out.notes.push(act === 'mark' ? '무엇을 표시할지 조건이 없습니다. 예: 신청금액 1천만원 이상 표시해줘' : '무엇을 지울지 조건이 없습니다. 예: 비고가 비어 있는 행 삭제해줘');
  if (agg) { if (!vals.length && !count && by.length) count = true; S.push({ k: 'agg', by: [...new Set(by)], vals, share, having }); }
  if (top && !sort && !top.first) sort = { c: agg ? null : guessNum('순위 기준'), desc: !top.low, auto: true }; else if (top?.low && sort) sort.desc = false;
  if (sort && agg && sort.c != null && !by.includes(sort.c) && !vals.some(v => v.c === sort.c) && isNum(sort.c)) vals.push({ c: sort.c, fn: 'sum' });
  if (sort?.abc && !agg) sort.c = sel?.[0] ?? t.headers.find(h => !isNum(h.c) && !isDate(h.c))?.c ?? null;
  if (sort) { if (sort.c == null && !agg) sort.c = guessNum('정렬 기준'); if (sort.c != null || agg) S.push({ k: 'sort', ...sort }); }
  if (top) S.push({ k: 'top', n: top.n, pct: top.pct, by: each ? [...new Set(by)] : null }); if (split.on) S.push({ k: 'split', c: by[0] });
  if (drop) S.push({ k: 'drop', cols: drop }); if (sel) { if (agg) out.notes.push('집계에는 고른 열이 따로 적용되지 않습니다'); else S.push({ k: 'select', cols: sel }); }
  S.push(...post);
  for (const e of S.filter(x => x.bad)) out.notes.push('정리할 열을 찾지 못했습니다'); out.steps = S.filter(x => !x.bad);
  // 고른 결과에 쓰이지 않은 선택지는 뺀다
  out.choices = out.choices.filter((x, i, l) => l.findIndex(y => y.word === x.word) === i); out.query = !!query; out.risky = out.unknown.length > 0 && S.some(x => x.k === 'drop' || (x.k === 'filter' && x.act === 'remove') || (x.k === 'dedupe' && !x.mark)); out.types = Object.fromEntries(t.headers.map(h => [h.c, isDate(h.c) ? 'date' : isNum(h.c) ? 'num' : 'text'])); out.names = Object.fromEntries(t.headers.map(h => [h.c, h.name])); out.unknown = [...new Set(out.unknown)];
  return out;
}

/** 작업 순서를 사람이 읽는 말로 */
export function explain(plan) {
  const n = c => plan.names[c], list = l => l.map(n).join(', '), D = v => { const d = fromSerial(v); return d.toISOString().slice(0, 10); }, val = (x, k) => x.date ? D(x[k]) : typeof x[k] === 'number' ? x[k].toLocaleString('ko-KR', { maximumFractionDigits: 6 }) : `'${x[k]}'`;
  const cond = x => x.no ? `${cond({ ...x, no: false })} 제외` : one(x), one = x => x.op === 'avg' ? `${josa(n(x.c), '이', '가')} 평균 ${{ gt: '초과', lt: '미만', ge: '이상', le: '이하' }[x.o]}` : x.op === 'cols' ? `${josa(n(x.c), '이', '가')} ${n(x.d)}${{ gt: '보다 큼', lt: '보다 작음', eq: '와(과) 같음', ne: '와(과) 다름' }[x.o]}` : x.op === 'anyof' ? x.list.map(cond).join(' 또는 ') : x.op === 'month' ? `${n(x.c)} ${x.label}` : x.op === 'between' ? `${n(x.c)} ${val(x, 'a')} ~ ${val(x, 'b')}` : x.op === 'in' || x.op === 'nin' ? `${n(x.c)}: ${x.a.split('\n').map(s => `'${s}'`).join(', ')} ${x.op === 'in' ? '중 하나' : '모두 아님'}` : OPS[x.op][1] === 0 ? `${josa(n(x.c), '이', '가')} ${x.op === 'blank' ? '빈칸' : '빈칸 아님'}` : x.date ? `${n(x.c)} ${val(x, 'a')} ${{ ge: '부터', le: '까지', lt: '이전(그날 제외)' }[x.op]}` : `${n(x.c)} ${val(x, 'a')} ${OPS[x.op][0].replace(/^\(으\)로/, '(으)로').replace(/(?<=.)\(.*/, '')}`;
  return plan.steps.map(s => ({
    clean: () => `${s.cols ? list(s.cols) + ' 열' : '모든 열'}: ${s.ops.map(o => CLEANERS[o][0]).join(', ')}`, unify: () => `${list(s.cols)} 열에서 띄어쓰기·㈜만 다른 같은 값을 가장 많이 쓴 표기로 통일`, fill: () => `${list(s.cols)} 열의 빈칸을 위 값으로 채우기`, merge: () => `${list(s.cols)} 열에서 이어진 같은 값 병합`, gather: () => `${josa(list(s.cols), '이', '가')} 같은 행끼리 모으기`,
    affix: () => `${n(s.c)} ${s.front ? '앞' : '뒤'}에 '${s.v}' 붙이기`, number: () => '연번 매기기 (연번 열이 없으면 맨 앞에 만듦)', total: () => `맨 아래에 ${s.cols ? list(s.cols) + ' ' : ''}합계 행 넣기`, fillv: () => `${s.cols ? list(s.cols) + ' 열' : '모든 열'}의 빈칸에 '${s.v}' 넣기`, period: () => `${n(s.src)}에서 ${s.u} 뽑기`, replace: () => `${s.cols ? list(s.cols) + ' 열에서' : '모든 열에서'} '${s.a}' → '${s.b}' 바꾸기`, rename: () => `'${n(s.c)}' 열 이름을 '${josa(s.to + "'", '으로', '로')} 바꾸기`,
    dedupe: () => `${s.cols ? josa(list(s.cols), '이', '가') + ' 같은' : '모든 칸이 똑같은'} 행 중 첫 행만 남기고 ${s.mark ? '나머지를 노란색으로 표시' : '삭제'}`, calc: () => `'${s.name}' 열 추가 = ${s.text}`,
    filter: () => `${s.conds.map(cond).join(' 그리고 ')} → ${s.rest ? '해당 행만 남기고 나머지' : '해당 행'}${s.act === 'keep' ? '만 고르기' : s.act === 'mark' ? '을 노란색으로 표시' : ' 삭제'}`,
    agg: () => `${s.by.length ? list(s.by) + '별' : '전체'} ${[...s.vals.map(v => `${n(v.c)} ${AGG_NAME[v.fn]}`), ...(s.vals.length && s.by.length ? [] : ['건수']), ...(s.share ? ['비중'] : [])].join(', ')} 구하기${s.having ? ` (${s.having.c == null ? '건수' : `${n(s.having.c)} ${AGG_NAME[s.having.fn]}`} ${s.having.v.toLocaleString('ko-KR')} ${{ ge: '이상', le: '이하', gt: '초과', lt: '미만' }[s.having.op]}만)` : ''}`,
    sort: () => `${s.c == null ? '구한 값' : n(s.c)} ${{ date: ['오래된 날짜', '최근 날짜'], text: ['가나다 순', '가나다 거꾸로'] }[plan.types[s.c]]?.[+s.desc] || (s.desc ? '큰 값' : '작은 값')}${plan.types[s.c] === 'text' ? '' : '부터'} 정렬`, top: () => `${s.by ? list(s.by) + '마다 ' : ''}위에서 ${s.pct ? s.pct + '%' : s.n.toLocaleString('ko-KR') + '개'}만 남기기`, split: () => `${n(s.c)}마다 시트 나누기`, drop: () => `${list(s.cols)} 열 삭제`, select: () => `${list(s.cols)} 열만 남기기`,
    hide: () => `${s.kinds ? s.kinds.map(k => PII[k].t).join(', ') : '개인정보'} 찾아서 ${s.how === 'alias' ? '가명으로 바꾸기' : '일부 가리기'}`
  })[s.k]());
}

const filterWith = (t, conds) => { let ok = null; for (const x of conds) { if (x.no) { const out = new Set(filterWith(t, [{ ...x, no: false }])); ok = (ok || t.rows).filter(r => !out.has(r)); continue; } const set = new Set(x.op === 'avg' ? (() => { const l = t.rows.map(r => numOf(t.cell(r, x.c))).filter(v => v != null), m = l.reduce((a, v) => a + v, 0) / l.length; return filterRows(t, [{ c: x.c, op: x.o, a: m }]); })() : x.op === 'cols' ? t.rows.filter(r => { const a = t.cell(r, x.c), b = t.cell(r, x.d); if (x.o === 'eq' || x.o === 'ne') { const p = numOf(a), q = numOf(b); return (p != null && q != null ? p === q : plain(a).trim() === plain(b).trim()) === (x.o === 'eq'); } const p = numOf(a), q = numOf(b); return p != null && q != null && (x.o === 'gt' ? p > q : p < q); }) : x.op === 'anyof' ? x.list.flatMap(y => filterRows(t, [y])) : filterRows(t, [x])); ok = ok ? ok.filter(r => set.has(r)) : t.rows.filter(r => set.has(r)); } return ok || t.rows; };
/** 값만 담은 연습용 사본. 원본을 건드리지 않고 미리 해 보는 데 쓴다 */
export function scratch(sheet) { const b = new Book(sheet.book.name), s = b.addSheet(sheet.name, sheet.rows.map(r => r && r.map(x => x && (x.f != null || x.x ? { v: x.v, ...(x.s && { s: x.s }) } : x)))); s.merges = sheet.merges.slice(); s.colW = sheet.colW.slice(); return s; }

/** 작업을 시트에 적용한다. 결과가 새 표면 tables에 담고(시트는 연습용 사본이어야 한다), 아니면 시트를 고친다 */
export async function execute(plan, sheet, opt = {}) {
  const b = sheet.book, log = [], read = () => readTable(sheet, opt), prior = b.undo.slice(), snap = b.snapshot(); let rows = null, cols = null, res = null, answers = null, tables = null; const fmt = n => n.toLocaleString('ko-KR');
  try {
    for (const s of plan.steps) {
      const t = read(), all = () => t.headers.map(h => h.c);
      if (s.k === 'clean') { const ch = cleanCells(sheet, t.rows.flatMap(r => (s.cols || all()).map(c => [r, c])), s.ops); b.edit('정리', ch); log.push(`${fmt(ch.length)}칸 정리`); }
      else if (s.k === 'period') { const l = [{ s: sheet, r: t.header + t.count - 1, c: s.c, cell: { v: s.u } }]; for (const r of t.rows) { const v = t.cell(r, s.src)?.v, d = typeof v === 'number' ? v : v == null ? null : parseDate(String(v).trim()); if (d == null) continue; const D = fromSerial(d), y = D.getUTCFullYear(), m = D.getUTCMonth() + 1; l.push({ s: sheet, r, c: s.c, cell: { v: { 월: `${y}-${String(m).padStart(2, '0')}`, 연도: `${y}년`, 분기: `${y}년 ${Math.ceil(m / 3)}분기`, 요일: '일월화수목금토'[D.getUTCDay()] }[s.u] } }); } b.edit('기간', l); }
      else if (s.k === 'replace') { const l = []; for (const r of t.rows) for (const c of s.cols || all()) { const x = t.cell(r, c); if (x?.f != null || x?.v == null) continue; const p = plain(x); if (typeof x.v === 'string' ? x.v.includes(s.a) : p === s.a) l.push({ s: sheet, r, c, cell: { ...parseInput(p.split(s.a).join(s.b)), ...(x.s && { s: x.s }) } }); } b.edit('바꾸기', l); log.push(`${fmt(l.length)}칸 바꿈`); }
      else if (s.k === 'affix') { const l = []; for (const r of t.rows) { const x = t.cell(r, s.c); if (x?.v == null || x.v === '' || x.f != null) continue; const p = display(x); l.push({ s: sheet, r, c: s.c, cell: { v: s.front ? s.v + p : p + s.v, ...(x.s && { s: x.s }) } }); } b.edit('붙이기', l); log.push(`${fmt(l.length)}칸에 붙임`); }
      else if ((s.k === 'number' || s.k === 'total') && plan.query) { if (!tables) finish(t); for (const x of tables) { if (s.k === 'number') x[1] = x[1].map((r, i) => [i ? /^(합계|총계)$/.test(String(r[0]?.v ?? '')) ? null : { v: i } : { v: '연번' }, ...r]); else if (!/^(합계|총계)$/.test(String(x[1][x[1].length - 1][0]?.v ?? ''))) x[1].push(totals(x[1], s.cols?.map(c => plan.names[c]))); } }
      else if (s.k === 'number') { let c = t.headers.find(h => /^(연번|순번|일련번호|no\.?)$/i.test(h.name))?.c; if (c == null) { b.insert(sheet, 'c', 0, 1); c = 0; } b.edit('연번', [...(t.headers.some(h => h.c === c && /^(연번|순번|일련번호|no\.?)$/i.test(h.name)) ? [] : [{ s: sheet, r: t.header + t.count - 1, c, cell: { v: '연번', ...(sheet.get(t.header + t.count - 1, c + 1)?.s && { s: sheet.get(t.header + t.count - 1, c + 1).s }) } }]), ...t.rows.map((r, i) => ({ s: sheet, r, c, cell: { ...sheet.get(r, c), f: undefined, v: i + 1 } }))]); log.push(`연번 ${fmt(t.rows.length)}개`); }
      else if (s.k === 'total') { const F = t.rows[0], Z = t.rows[t.rows.length - 1]; if (F != null) { if (t.totals) throw new Error('이미 합계 행이 있습니다'); const l = s.cols || autoSum(t), first = t.headers.find(h => !l.includes(h.c))?.c, at = Z + 1; if (!l.length) throw new Error('합계를 낼 숫자 열이 없습니다'); b.edit('합계 행', [...(first == null ? [] : [{ s: sheet, r: at, c: first, cell: { v: '합계', s: { font: { bold: true } } } }]), ...l.map(c => ({ s: sheet, r: at, c, cell: { v: null, f: `SUM(${addr(F, c)}:${addr(Z, c)})`, s: { ...(t.cell(Z, c)?.s?.numFmt && { numFmt: t.cell(Z, c).s.numFmt }), font: { bold: true } } } }))]); log.push(`${fmt(l.length)}개 열의 합계 행 추가`); } }
      else if (s.k === 'fillv') { const l = []; for (const r of t.rows) for (const c of s.cols || all()) { const x = t.cell(r, c); if (x?.f == null && (x?.v == null || String(x.v).trim() === '')) l.push({ s: sheet, r, c, cell: { ...parseInput(s.v), ...(x?.s && { s: x.s }) } }); } b.edit('빈칸 채우기', l); log.push(`빈칸 ${fmt(l.length)}칸 채움`); }
      else if (s.k === 'rename') { const x = sheet.get(t.header + t.count - 1, s.c); b.edit('열 이름', [{ s: sheet, r: t.header + t.count - 1, c: s.c, cell: { ...x, v: s.to } }]); log.push(`열 이름을 '${s.to}'(으)로`); }
      else if (s.k === 'unify') { let n = 0; for (const c of s.cols) { const g = await variants(t, c), r = unify(t, c, g.flatMap(x => x.list.map(y => ({ rows: y.rows, to: x.to, like: x.list[0].cell })))); b.edit('표기 통일', r.changes); n += r.changes.length; } log.push(`${fmt(n)}칸의 표기 통일`); }
      else if (s.k === 'fill') log.push(`빈칸 ${fmt(applyFill(t, s.cols))}칸 채움`);
      else if (s.k === 'merge') log.push(`${fmt(runs(t, s.cols).length && mergeSame(t, s.cols))}묶음 병합`);
      else if (s.k === 'gather') log.push(`${fmt(gather(t, s.cols, 'first'))}행의 자리 이동`);
      else if (s.k === 'dedupe') { const seen = new Set(), l = []; for (const r of t.rows) { const p = (s.cols || all()).map(c => plain(t.cell(r, c)).trim()), k = p.join('\u0001'); if (s.cols && !p.some(Boolean)) continue; if (seen.has(k)) l.push(r); else seen.add(k); } if (l.length) { if (s.mark) b.edit('중복 표시', l.flatMap(r => all().map(c => paint(sheet, r, c)))); else b.remove(sheet, 'r', l); } log.push(`중복 ${fmt(l.length)}행 ${s.mark ? '표시' : '삭제'}`); }
      else if (s.k === 'calc') { const r = applyBatch(t, s.f, { name: s.name, nf: s.nf || null }); b.edit('계산', r.changes); log.push(`'${s.name}' ${fmt(r.rows)}행 계산${r.errors ? ` (오류 ${fmt(r.errors)}칸)` : ''}`); }
      else if (s.k === 'hide') { if (tables) { for (const x of tables) { const tmp = new Book('x'), q = tmp.addSheet('x', x[1]); hide(scan([q], s.kinds).cells, how(s)).changes.forEach(y => { x[1][y.r][y.c] = y.cell; }); } } else if (rows || res) { finish(t); const q = new Book('x').addSheet('x', tables[0][1]); const h = hide(scan([q], s.kinds).cells, how(s)).changes; h.forEach(y => { tables[0][1][y.r][y.c] = y.cell; }); log.push(`개인정보 ${fmt(h.length)}칸 가림`); } else { const h = hide(scan([sheet], s.kinds).cells, how(s)).changes; b.edit('개인정보 가리기', h); log.push(`개인정보 ${fmt(h.length)}칸 가림`); } }
      else if (s.k === 'filter') { let l = filterWith(t, s.conds); if (s.rest) { const keep = new Set(l); l = t.rows.filter(r => !keep.has(r)); } if (s.act === 'keep') { rows = l; log.push(`${fmt(l.length)}행이 조건에 맞음`); } else { if (l.length) { if (s.act === 'mark') b.edit('조건 표시', l.flatMap(r => all().map(c => paint(sheet, r, c)))); else b.remove(sheet, 'r', l); } log.push(`${fmt(l.length)}행 ${s.act === 'mark' ? '표시' : '삭제'}`); } }
      else if (s.k === 'agg') { const last = plan.steps.some(x => x.k === 'sort' || x.k === 'top'), v = { ...t, rows: rows || t.rows }, r = aggregate(v, s.by, s.vals, { total: !last && !s.having }); if (s.having) { const h = s.having, i = h.c == null ? s.by.length : s.by.length + 1 + s.vals.findIndex(q => q.c === h.c && q.fn === h.fn), f = { ge: a => a >= h.v, le: a => a <= h.v, gt: a => a > h.v, lt: a => a < h.v }[h.op]; r.rows = [r.rows[0], ...r.rows.slice(1).filter(q => q[i]?.v != null && f(q[i].v))]; } if (!s.by.length) { const line = aggregate({ ...v }, [], s.vals, { total: false }).rows[1] || [{ v: 0 }]; answers = [...s.vals.map((q, i) => [`${plan.names[q.c]} ${AGG_NAME[q.fn]}`, display(line[i + 1]) || '없음']), ['건수', fmt(v.rows.length)]]; } if (s.share) { const i = s.by.length + 1, tot = v.rows.reduce((a, q) => a + (numOf(t.cell(q, s.vals[0].c)) || 0), 0); r.rows = r.rows.map((q, k) => [...q, k ? { v: tot ? +((q[i]?.v || 0) / tot).toPrecision(15) : null, s: { ...q[i]?.s, numFmt: '0.0%' } } : { ...q[i], v: '비중' }]); } res = { rows: r.rows, by: s.by, vals: s.vals }; if (r.bad) log.push(`숫자가 아닌 값 ${fmt(r.bad)}개는 계산에서 빠짐`); }
      else if (s.k === 'sort') {
        const cmp = sorter(s.desc);
        if (res) { const i = s.c == null ? (res.vals.length ? res.by.length + 1 : res.by.length) : res.by.includes(s.c) ? res.by.indexOf(s.c) : res.vals.findIndex(v => v.c === s.c) + res.by.length + 1; res.rows = [res.rows[0], ...res.rows.slice(1).sort((a, b) => cmp(a[i]?.v, b[i]?.v))]; }
        else if (plan.query) rows = (rows || t.rows).slice().sort((a, b) => cmp(t.cell(a, s.c)?.v, t.cell(b, s.c)?.v)); else { b.sort(sheet, t.rows, null, 0, Math.max(0, sheet.maxC - 1), [{ c: s.c, desc: s.desc }]); log.push(`${fmt(t.rows.length)}행 정렬`); }
      }
      else if (s.k === 'top') { const cut = l => l.slice(0, s.pct ? Math.max(1, Math.ceil(l.length * s.pct / 100)) : s.n); if (res) res.rows = [res.rows[0], ...cut(res.rows.slice(1))]; else if (s.by) { const g = new Map(); for (const r of rows || t.rows) { const k = s.by.map(c => plain(t.cell(r, c)).trim()).join('\u0001'); g.has(k) ? g.get(k).push(r) : g.set(k, [r]); } rows = [...g.values()].flatMap(cut); } else rows = cut(rows || t.rows); }
      else if (s.k === 'split') { const l = splitTable({ ...t, rows: rows || t.rows }, s.c); if (l.length > 300) throw new Error(`${fmt(l.length)}개 시트는 너무 많습니다. 300개 이하로 나뉘는 열을 쓰세요`); tables = l.map(p => [p.name, p.rows]); log.push(`시트 ${fmt(l.length)}개`); }
      else if (s.k === 'drop') { if (plan.query) cols = (cols || all()).filter(c => !s.cols.includes(c)); else { b.remove(sheet, 'c', s.cols); log.push(`${s.cols.length}개 열 삭제`); } }
      else if (s.k === 'select') cols = s.cols;
    }
    if (plan.query && !tables) finish(read());
  } catch (e) { b._restore(snap); b.undo = prior; b.recalc(null); throw e; }
  // 여러 단계라도 Ctrl+Z 한 번으로 되돌린다
  if (b.undo[b.undo.length - 1] !== prior[prior.length - 1]) { b.undo = prior; b._push({ label: '말로 시키기', before: snap, after: null }); for (const s of b.sheets) s.rewrite = true; }
  function finish(t) { tables = [['결과', res ? res.rows : pickRows({ ...t, headers: cols ? cols.map(c => t.headers.find(h => h.c === c)).filter(Boolean) : t.headers }, rows || t.rows)]]; }
  return { log, tables, answers };
}
const how = s => Object.fromEntries(Object.keys(PII).map(k => [k, s.how])), paint = (s, r, c) => { const x = s.get(r, c) || { v: null }; return { s, r, c, cell: { ...x, s: { ...x.s, fill: YELLOW } } }; };
const sorter = desc => { const col = new Intl.Collator('ko', { numeric: true }), no = v => v == null || v === ''; return (a, b) => no(a) || no(b) ? no(a) - no(b) : (desc ? -1 : 1) * (typeof a === 'number' && typeof b === 'number' ? a - b : typeof a === 'number' ? -1 : typeof b === 'number' ? 1 : col.compare(String(a), String(b))); };

const autoSum = t => t.headers.filter(h => !idLike(h.name) && (l => l.length && l.every(x => typeof x.v === 'number' && !isDateFmt(x.s?.numFmt)))(t.rows.map(r => t.cell(r, h.c)).filter(x => x?.v != null && x.v !== ''))).map(h => h.c);
const totals = (rows, names) => { const w = rows[0].length, out = Array.from({ length: w }, (_, i) => { const nm = String(rows[0][i]?.v ?? ''), l = rows.slice(1).map(r => r[i]).filter(x => x?.v != null && x.v !== ''); return (names ? names.includes(nm) : !idLike(nm) && !/평균|비중|비율|율$/.test(nm)) && l.length && l.every(x => typeof x.v === 'number' && !isDateFmt(x.s?.numFmt)) ? { v: +l.reduce((a, x) => a + x.v, 0).toPrecision(15), s: { ...l[0].s, font: { bold: true } } } : undefined; }), i = out.findIndex(x => !x); if (i >= 0) out[i] = { v: '합계', s: { font: { bold: true } } }; return out; };

/** 지금 표에 맞는 예시 문장 */
export function examples(sheet) {
  const t = readTable(sheet), ix = indexOf(t), cat = t.headers.filter(h => { const q = ix.cols.get(h.c); return !q.num && !q.date && q.set.size > 1 && q.set.size <= Math.max(3, q.n * 0.7); }).sort((a, b) => ix.cols.get(a.c).set.size - ix.cols.get(b.c).set.size)[0], num = t.headers.find(h => ix.cols.get(h.c).num && !idLike(h.name)), date = t.headers.find(h => ix.cols.get(h.c).date), out = [];
  if (cat && num) { const v = t.rows.map(r => t.cell(r, cat.c)?.v).find(x => typeof x === 'string' && x.trim().length > 1); out.push(`${cat.name}별 ${num.name} 합계 큰 순으로`); if (v) out.push(`${cat.name}이 ${v.trim()}인 것만 뽑아줘`.replace(/^(.*?)이 /, (_, n) => josa(n, '이', '가') + ' ')); }
  if (num) out.push(`${num.name} 상위 5개 보여줘`); if (date) out.push(`${date.name} 최신순으로 정렬`); out.push('중복 제거해줘', '개인정보 가려줘'); return out.slice(0, 6);
}
