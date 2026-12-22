// SPDX-License-Identifier: AGPL-3.0-or-later
// 출장 증빙의 읽기 규칙: 영수증 글에서 금액·날짜·종류 고르기, 이용내역 표 읽기, 출장별로 나누기.
// 화면(receiptpage.js)과 떨어진 순수 함수만 둔다. 고른 값은 어디까지나 후보이고, 화면이 사람에게 확인을 받는다.
(function () {
'use strict';
const p2 = (n) => String(n).padStart(2, '0');
const isoOf = (d) => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
const shift = (iso, n) => { const [y, m, d] = iso.split('-').map(Number); return isoOf(new Date(y, m - 1, d + n)); };
const gapOf = (a, b) => Math.round((new Date(`${b}T00:00:00`) - new Date(`${a}T00:00:00`)) / 864e5);
const real = (y, m, d) => { const x = new Date(y, m - 1, d); return x.getMonth() === m - 1 && x.getDate() === d && y > 1999 && y < 2100 ? isoOf(x) : ''; };

// ---------------------------------------------------------------- 날짜
const DATE = /(?<!\d)(?:(20\d{2}|\d{2})\s?[.\-/년]\s?(1[0-2]|0?[1-9])\s?[.\-/월]\s?(3[01]|[12]\d|0?[1-9])(?!\d)\s?일?|(20\d{2})(0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])(?!\d)|(1[0-2]|0?[1-9])\s?월\s?(3[01]|[12]\d|0?[1-9])\s?일)/g;
function readDate(m, today) {
  let y = m[1] || m[4];
  const mo = +(m[2] || m[5] || m[7]), d = +(m[3] || m[6] || m[8]);
  if (y) return real(+(y.length === 2 ? `20${y}` : y), mo, d);
  y = +today.slice(0, 4);                       // 해가 없으면 올해. 두 달 넘게 뒤의 날이면 지난해다
  const got = real(y, mo, d);
  return got && gapOf(today, got) > 62 ? real(y - 1, mo, d) : got;
}
const USED = /승차|탑승|출발|이용|사용|체크\s?인|입실|투숙|숙박|대여|주차|입차|통행|출항/;
const OUT = /체크\s?아웃|퇴실/;
const PAID = /결제|승인|거래|발권|예매|예약|발행|구매|판매/;
const NEVER = /출력|유효|기한|까지|환불|교환|행사|이벤트|쿠폰/;
function dates(lines, kind, today) {
  const early = ['철도', '버스', '항공', '숙박'].includes(kind);      // 미리 사 두는 것: 이름표 없는 날짜가 결제일보다 쓴 날에 가깝다
  const found = [];
  let label = '';
  for (const line of lines) {
    let from = 0, own = '';
    for (const m of line.matchAll(DATE)) {
      const day = readDate(m, today), before = line.slice(from, m.index), after = line.slice(m.index + m[0].length);
      from = m.index + m[0].length;
      if (!day) continue;
      if (/[가-힣]/.test(before)) own = before;
      const name = own || label, last = [USED, OUT, PAID].map((re) => { let at = -1; for (const x of name.matchAll(new RegExp(re, 'g'))) at = x.index; return at; });
      const top = Math.max(...last);
      let rank = top < 0 ? (/→|➝|->/.test(line) ? 0.5 : early ? 1 : 2) : [0, 5, early ? 2 : 1][last.indexOf(top)];
      if (rank && (NEVER.test(name) || /^[^\d]{0,12}(?:까지|재발행|출력)/.test(after))) rank = 9;
      if (last[0] >= 0 && last[1] >= 0) rank = found.some((f) => f.rank === 0) ? 5 : 0;      // '체크인/체크아웃 10.28~10.30'
      if (rank === 0 && found.some((f) => f.rank === 0 && f.line === line)) rank = 5;        // 한 줄의 둘째 날짜는 끝날
      found.push({ day, rank, line });
    }
    label = !from && /[가-힣]/.test(line) && !/\d/.test(line) ? line : '';
  }
  const best = [...found].sort((a, b) => a.rank - b.rank)[0];
  const end = found.filter((f) => f.rank === 5 && best && f.day > best.day).map((f) => f.day)[0] || '';
  return { date: best ? best.day : '', end: kind === '숙박' ? end : '' };
}

// ---------------------------------------------------------------- 금액
const TIERS = [[/영수\s?금액|결제\s?금액|승인\s?금액|청구\s?금액|받을\s?금액|총\s?결제|이용\s?금액|실\s?결제/, 5], [/합\s?계|총\s?액|총\s?금액|TOTAL/i, 4], [/결제|금액|카드|현금/, 3], [/운임|요금|통행료|숙박료|객실료|주차료/, 2]];
const SKIP = /부가세|부가\s?가치세|V\.?A\.?T|세액|할인|잔액|잔고|포인트|적립|거스름|받은\s?금액|공급\s?가|과세|면세|봉사료|카드\s?번호|승인\s?번호|거래\s?번호|영수증\s?번호|사업자|가맹점\s?번호|전화|TEL|단가|수량|주행|거리|좌석|호차/i;
function amounts(lines) {
  const found = [];
  let label = '';
  for (const raw of lines) {
    const line = raw.replace(DATE, ' ｜ ').replace(/\d{1,2}\s?:\s?\d{2}(?:\s?:\s?\d{2})?/g, ' ').replace(/[\d*xX]{3,4}(?:[-.\s][\d*xX]{2,4}){2,}/g, ' ').replace(/\d{3}-\d{2}-\d{5}|0\d{1,2}-\d{3,4}-\d{4}/g, ' ');
    let from = 0, own = '';
    for (const m of line.matchAll(/([₩\\]\s?)?(?<![\d.,])(\d{1,3}(?:[.,]\s?\d{3})+\d?|\d{3,8})(?![\d.,-])\s?(원)?/g)) {
      const before = line.slice(from, m.index);
      from = m.index + m[0].length;
      if (/[가-힣A-Za-z]/.test(before)) own = before;
      const name = own || label, grouped = /[.,]/.test(m[2]);
      let text = m[2].replace(/\s/g, '');
      if (/[.,]\d{4}$/.test(text)) text = text.slice(0, -1);        // '원'을 숫자(8·0)로 잘못 읽은 것
      const v = +text.replace(/[.,]/g, ''), tier = (TIERS.find(([re]) => re.test(name)) || [0, 0])[1];
      if (v < 100 || v > 99999999 || SKIP.test(name) && !(tier >= 4 && !SKIP.test(name.slice(-8)))) continue;
      if (!grouped && !m[1] && !m[3] && (!tier || /[A-Za-z]\s?$/.test(before))) continue;
      found.push({ v, tier: tier || 1 });
    }
    label = !from && /[가-힣A-Za-z]/.test(line) && line.trim().length < 14 ? line : '';
  }
  const order = [...found].sort((a, b) => b.tier - a.tier), best = order[0];
  const top = new Set(order.filter((x) => best && x.tier === best.tier).map((x) => x.v));
  return { amount: best ? best.v : 0, sure: !!best && best.tier >= 4 && top.size === 1, others: [...new Set(order.map((x) => x.v))].filter((v) => v !== best.v).slice(0, 4) };
}

// ---------------------------------------------------------------- 종류
const KINDS = ['교통비', '유류비', '숙박비', '기타'];
const RULES = [['택시', /택시|TAXI|미터\s?요금/i], ['주차', /주차|입차|출차/], ['통행료', /통행료|하[이미]패스|톨게이트|도로공사|요금소/], ['주유', /주유|휘발유|유류|(?:경유|리터|ℓ).*(?:리터|ℓ|\bL\b)/i], ['숙박', /호텔|모텔|여관|펜션|게스트\s?하우스|리조트|숙박|객실|체크\s?인|투숙|HOTEL/i],
  ['항공', /항공|탑승권|AIRLINE/i], ['식비', /식당|밥상|분식|카페|커피|아메리카노|편의점|GS25|CU\b|세븐일레븐|찌개|국밥|김밥|치킨|베이커리|스타벅스|FOOD/i], ['철도', /코레일|KORAIL|KTX|SRT|ITX|무궁화|새마을|철도|열차/i], ['버스', /고속버스|시외버스|버스|터미널|\bBUS\b/i], ['지하철', /지하철|도시철도/], ['승차권', /승차|하차|운임|승선/]];
const GROUP = { 주유: '유류비', 숙박: '숙박비', 식비: '기타', 기타: '기타' };
const NAMES = { 택시: '택시비', 주차: '주차료', 통행료: '고속도로 통행료', 주유: '주유비', 숙박: '숙박비', 항공: '항공료', 철도: '철도 운임', 버스: '버스 운임', 지하철: '지하철 요금', 승차권: '교통비', 식비: '식비', 기타: '' };
const kindOf = (text) => (RULES.find(([, re]) => re.test(text)) || ['기타'])[0];
const groupOf = (kind) => GROUP[kind] || '교통비';

// 장소: 상호나 가맹점 이름, 없으면 종류를 알려 주는 말이 든 줄. 하이패스는 들어온 곳과 나간 곳
const SHOP = /(?:상\s?호(?:명)?|가맹점\s?명?|매장\s?명?|업체\s?명|업소\s?명|이용처|사용처|판매자|공급자)\s?[:：]?\s*([가-힣A-Za-z(㈜][^\t:：]{1,28})/;
const SIGN = { 숙박: /호텔|모텔|여관|펜션|게스트\s?하우스|리조트|스테이|HOTEL/i, 주유: /주유소|충전소/, 주차: /주차장|주차\s?빌딩/ };
const tidyShop = (t) => t.replace(/\s?(?:사업자|대표|전화|TEL|주소|가맹점\s?번호|\d{3}-\d{2}-\d{5}).*$/i, '').replace(/\s?(?:영수증|매출전표|전표)\s*$/, '').trim().slice(0, 28);
function shopOf(lines, kind) {
  for (const l of lines) { const m = l.match(SHOP); if (m && !/^(?:번호|정보|주소|용|보관)/.test(m[1])) return tidyShop(m[1]); }
  const line = SIGN[kind] && lines.find((l) => SIGN[kind].test(l) && l.length < 30 && !/\d{3,}/.test(l));
  return line ? tidyShop(line) : '';
}
function tollWay(lines) {
  const flat = lines.map((l) => l.replace(/\s/g, '')), find = (re, no) => { for (const l of flat) { const m = !(no && no.test(l)) && l.match(re); if (m) return m[1]; } return ''; };
  const from = find(/입구.{0,2}업소[:;.]*([가-힣]{2,7})/), to = find(/출구영업소[:;.]*([가-힣]{2,7})/) || find(/(?:.*(?:공[사나]|도로|\)))?([가-힣]{2,7}?)[영명]업[소주조]/, /^입구/);
  return from && to ? `${from}→${to}` : to || from;
}
const CITY = /(서울|부산|대구|인천|광주|대전|울산|세종)(?:특별시|광역시|특별자치시|시)|(?:경기도?|강원(?:특별자치)?도?|충청[남북]도|충[남북]|전라[남북]도|전북특별자치도|전[남북]|경상[남북]도|경[남북]|제주(?:특별자치)?도?)\s?([가-힣]{1,4}?)[시군](?=\s|[가-힣]{1,4}[구읍면동로길])/;
const cityOf = (lines) => { for (const l of lines) { const m = l.match(CITY); if (m) return m[1] || m[2]; } return ''; };

function parse(text, today) {
  const t = String(text || '').normalize('NFKC').replace(/(?<=\d[\d,.]*)[Oo]+/g, (o) => '0'.repeat(o.length)).replace(/(?<=\d)[lI|](?=\d)/g, '1');
  const lines = t.split('\n').map((l) => l.trim()).filter(Boolean), kind = kindOf(lines.map((l) => l.replace(/^(?:출발|도착|하차|승차)지?\s.*(?:점|앞)$/, '')).join('\n'));
  const { date, end } = dates(lines, kind, today), money = amounts(lines);
  const way = lines.map((l) => l.match(/([가-힣]{2,8})\s?(?:→|➝|->|~)\s?([가-힣]{2,8})/)).find(Boolean);
  const name = NAMES[kind] || (lines.find((l) => /[가-힣]{2}/.test(l) && !/영수증|전표|매출/.test(l)) || '').slice(0, 30);
  const shop = kind === '기타' || kind === '식비' ? '' : shopOf(lines, kind), toll = kind === '통행료' ? tollWay(lines) : '', clock = t.match(/20\d\d.{0,14}\s([01]?\d|2[0-3])\s?[:시]\s?([0-5]\d)/);
  const region = ['숙박', '식비', '주차'].includes(kind) ? cityOf(lines) : '', time = clock ? `${p2(clock[1])}:${clock[2]}` : '';
  if (toll) return { kind: groupOf(kind), content: `${/하\s?[이미]\s?패스/.test(t) ? '하이패스' : NAMES[kind]} (${toll})`, date, end, time, region, ...money };
  return { time, region, kind: groupOf(kind), content: shop && !way ? `${name} (${shop})` : way && groupOf(kind) === '교통비' ? `${name} (${way[1]}→${way[2]})` : name, date, end, ...money };
}

// ---------------------------------------------------------------- 이용내역 표
function cells(line) {
  if (line.includes('\t')) return line.split('\t').map((c) => c.trim());
  if (/,/.test(line.replace(/\d{1,3}(?:,\d{3})+(?!\d)/g, '')) && !/\s{2,}/.test(line)) return [...line.matchAll(/("(?:[^"]|"")*"|[^,]*)(?:,|$)/g)].map((m) => m[1].replace(/^"|"$/g, '').replace(/""/g, '"').trim()).slice(0, -1);
  const wide = line.trim().split(/\s{2,}/);
  if (wide.length > 1 || !/\s/.test(line.trim())) return wide;
  return Object.assign(line.trim().split(/\s+/), { loose: true });      // 한 칸씩만 띄운 줄: 어느 칸인지는 모르고 날짜와 금액만 고른다
}
const HEADS = { date: [/출구\s?일시|이용\s?일|승차\s?일|사용\s?일|거래\s?일|통행\s?일/, /일자|일시|날짜|승인\s?일|결제\s?일/], amount: [/통행\s?(?:요금|료)|이용\s?금액|승인\s?금액|결제\s?금액|영수\s?금액/, /합계|금액|요금|운임/], state: [/상태|취소|승인\s?구분|매입\s?구분/],
  from: [/입구|출발\s?(?:역|지|터미널)/], to: [/출구(?!\s?일시)|도착\s?(?:역|지|터미널)/], place: [/가맹점\s?명|가맹점|이용처|사용처|상호|내용|적요|이용\s?내역|구간|영업소/] };
const money = (s) => { const m = String(s || '').replace(/\s/g, '').match(/^[₩\\]?(-?\d{1,3}(?:,\d{3})+|-?\d+)원?$/); return m ? +m[1].replace(/,/g, '') : null; };
const dayIn = (s, today) => { for (const m of String(s || '').matchAll(DATE)) { const d = readDate(m, today); if (d) return d; } return ''; };
function readTable(text, today) {
  const rows = String(text || '').split(/\r?\n/).filter((l) => l.trim()).map(cells);
  const pick = (head, key) => { for (const re of HEADS[key]) { const at = head.findIndex((c) => re.test(c) && !/할인|부가|잔액|공급|번호/.test(c)); if (at >= 0) return at; } return -1; };
  let at = rows.findIndex((r) => !r.loose && pick(r, 'date') >= 0 && pick(r, 'amount') >= 0 && r.every((c) => money(c) == null || !c)), col = null, skipped = 0;
  const whole = text.slice(0, 3000), kind0 = /하이패스|통행/.test(whole) ? '통행료' : /열차|KTX|SRT|승차권/.test(whole) ? '철도' : '';
  if (at >= 0) col = Object.fromEntries(Object.keys(HEADS).map((k) => [k, pick(rows[at], k)]));
  const out = [];
  const heads = col;
  for (const r of rows.slice(at + 1)) {
    col = r.loose ? null : heads;
    const joined = r.join(' '), cell = (k) => (col && col[k] >= 0 ? r[col[k]] || '' : '');
    const date = col ? dayIn(cell('date'), today) : dayIn(joined, today);
    const v = col ? money(cell('amount')) : r.filter((c) => !dayIn(c, today)).map(money).filter((n) => n != null && n >= 100).at(-1) ?? null;
    if (!date || v == null || v <= 0 || /취소|반환|환불/.test(col ? cell('state') + cell('place') : joined) || /^(?:합계|소계|총계)/.test(r.find(Boolean) || '')) { skipped++; continue; }
    const way = cell('from') && cell('to') ? `${cell('from')}→${cell('to')}` : '';
    const place = cell('place') || (col ? '' : r.filter((c) => /[가-힣]{2}/.test(c) && !dayIn(c, today)).join(' '));
    const kind = kind0 || kindOf(`${place} ${way}`);
    out.push({ date, amount: v, kind: groupOf(kind), toll: kind === '통행료', content: (way && NAMES[kind] ? `${NAMES[kind]} (${way})` : place || NAMES[kind] || way).slice(0, 60) });
  }
  return { rows: out.sort((a, b) => a.date.localeCompare(b.date)), skipped };
}
function mergeTolls(rows) {                      // 같은 날의 통행료는 한 줄로
  const out = [], byDay = new Map();
  for (const r of rows) {
    const had = r.toll && byDay.get(r.date);
    if (had) { had.amount += r.amount; had.n++; had.content = `고속도로 통행료 (${had.n}건)`; continue; }
    const mine = { ...r, n: 1 };
    if (r.toll) byDay.set(r.date, mine);
    out.push(mine);
  }
  return out;
}

// ---------------------------------------------------------------- 내역과 출장
// 영수증이 이미 적어 둔 줄의 것이면 그 줄 번호. 헷갈리면(둘 이상) -1: 새 줄로 넣는다
function sameRow(rows, got) {
  if (!got.date) return -1;
  const day = rows.map((r, i) => [r, i]).filter(([r]) => r.date === got.date && !r.file);
  const exact = day.filter(([r]) => got.amount && r.amount === got.amount);
  if (exact.length) return exact.length === 1 ? exact[0][1] : -1;
  const open = day.filter(([r]) => !r.amount && r.kind === got.kind);
  return open.length === 1 ? open[0][1] : -1;
}
// 날짜가 이어지는 내역을 한 출장으로. 하루 차이는 전날 묵었을 때만 잇는다. links: {날짜: true 앞과 잇기 / false 여기서 나누기}
function trips(rows, links = {}) {
  const used = rows.filter((r) => r.content || r.amount), dated = used.filter((r) => r.date).sort((a, b) => a.date.localeCompare(b.date)), out = [];
  let cover = '';
  for (const r of dated) {
    const last = out.at(-1), fresh = !last || r.date !== last.end;
    const joins = last && (!fresh || (links[r.date] ?? r.date <= cover));
    if (joins) { last.rows.push(r); last.end = r.date; if (fresh && r.date > cover) last.joined.push(r.date); } else out.push({ start: r.date, end: r.date, rows: [r], joined: [] });
    const until = r.kind === '숙박비' ? (r.end > r.date ? r.end : shift(r.date, 1)) : r.date;
    if (!joins || until > cover) cover = until;
  }
  const loose = used.filter((r) => !r.date);
  if (loose.length) out.push({ start: '', end: '', rows: loose, joined: [] });
  return out.map((t) => ({ ...t, key: t.start || 'none', sums: KINDS.map((k) => t.rows.reduce((s, r) => s + (r.kind === k ? r.amount || 0 : 0), 0)), total: t.rows.reduce((s, r) => s + (r.amount || 0), 0) }));
}
// 한 그림에 여러 건이 들었으면(쪽 나눔 글자로 나뉘어 온다) 건마다 읽어 시간 순서로
function parseAll(text, today) {
  const all = String(text || '').split('\f').map((t) => parse(t, today)), good = all.filter((r) => r.amount);
  return all.length === 1 || !good.length ? all.slice(0, 1) : good.map((r, i) => [r, i]).sort(([a, i], [b, j]) => (a.date + a.time).localeCompare(b.date + b.time) || i - j).map(([r]) => r);
}
const api = { KINDS, parse, parseAll, readTable, mergeTolls, sameRow, trips, kindOf };
if (typeof window !== 'undefined') window.Receipts = api;
if (typeof module !== 'undefined') module.exports = api;
})();
