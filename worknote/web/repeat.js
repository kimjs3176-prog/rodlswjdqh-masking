// SPDX-License-Identifier: AGPL-3.0-or-later
// 반복하는 할 일: 다음 기한 셈하기와, 적은 글에서 '매주 금요일' 같은 말 알아보기.
// 반복은 'day'(근무일마다), 'week:몇 주', 'month:몇 달:며칠' 로 적는다. 며칠이 31 이면 말일이다.
(function () {
'use strict';
const Office = typeof window !== 'undefined' ? window.Office : require('./office.js');
const DAYS = '일월화수목금토', ISO = /^\d{4}-\d\d-\d\d$/;
const two = (n) => String(n).padStart(2, '0');
const iso = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
const at = (s) => { const [y, m, d] = s.split('-').map(Number); return new Date(y, m - 1, d); };
const lastOf = (y, m) => new Date(y, m + 1, 0).getDate();
const inMonth = (y, m, day) => { const d = new Date(y, m, 1); return iso(new Date(d.getFullYear(), d.getMonth(), Math.min(day, lastOf(d.getFullYear(), d.getMonth())))); };
const plus = (s, n) => { const d = at(s); return iso(new Date(d.getFullYear(), d.getMonth(), d.getDate() + n)); };
const isOff = (s) => [0, 6].includes(at(s).getDay()) || !!Office.HOLIDAYS[s];
const split = (rule) => { const [unit, n, day] = String(rule || '').split(':'); return { unit, n: Math.max(1, +n || 1), day: +day || 0 }; };

// 끝낸 일의 다음 기한. 늦게 끝냈으면 이미 지난 차례는 건너뛰고, 일찍 끝냈으면 이번 기한의 다음으로
function next(rule, due, today) {
  const { unit, n, day } = split(rule), from = ISO.test(due) ? due : today, after = from > today ? from : today;
  let d = from;
  if (unit === 'day') { d = after; do d = plus(d, 1); while (isOff(d)); return d; }
  if (unit === 'week') { do d = plus(d, 7 * n); while (d <= after); return d; }
  if (unit === 'month') { const s = at(from); for (let k = n; ; k += n) { d = inMonth(s.getFullYear(), s.getMonth() + k, day || s.getDate()); if (d > after) return d; } }
  return '';
}
// 기한을 고치면 '매달 며칠'도 따라간다. 말일이던 것은 새 기한도 말일이면 그대로 말일
function follow(rule, due) {
  const { unit, n, day } = split(rule);
  if (unit !== 'month' || !ISO.test(due)) return rule;
  const d = at(due), end = d.getDate() === lastOf(d.getFullYear(), d.getMonth());
  return `month:${n}:${end && day > d.getDate() ? day : d.getDate()}`;
}
function label(rule, due) {
  const { unit, n, day } = split(rule), d = ISO.test(due) ? at(due) : null;
  if (unit === 'day') return '근무일마다';
  if (unit === 'week') return `${n === 1 ? '매주' : `${n}주마다`}${d ? ` ${DAYS[d.getDay()]}요일` : ''}`;
  if (unit !== 'month') return '';
  const when = (day || d?.getDate()) >= 31 ? ' 말일' : day || d ? ` ${day || d.getDate()}일` : '';
  if (n === 12) return `매년${d ? ` ${d.getMonth() + 1}월` : ''}${when}`;
  return `${n === 1 ? '매달' : `${n}달마다`}${when}`;
}
// 고를 수 있는 반복. 기한이 있으면 그 요일과 날짜로 적는다
function choices(rule, due, today) {
  const base = ISO.test(due) ? due : today, d = at(base).getDate();
  const list = ['day', 'week:1', 'week:2', `month:1:${d}`, ...(d < 31 ? ['month:1:31'] : []), `month:3:${d}`, `month:12:${d}`];
  if (rule && !list.includes(rule)) list.push(rule);
  return list.map((r) => [r, label(r, base)]);
}
// 고른 반복에 맞는 첫 기한 (오늘이거나 그 뒤)
function first(rule, due, today) {
  const { unit, day } = split(rule), t = at(today);
  if (unit === 'month' && day === 31) { const base = ISO.test(due) ? at(due) : t; return inMonth(base.getFullYear(), base.getMonth(), 31); }
  if (ISO.test(due)) return due;
  let d = today;
  if (unit === 'day') while (isOff(d)) d = plus(d, 1);
  return d;
}
const monday = (s) => plus(s, -((at(s).getDay() + 6) % 7));
// '금요일까지 보고서', '보고서 12/24까지' → 할 일과 기한. '까지'가 붙은 날만 보며, 지난 날이거나 할 일이 남지 않으면 적은 그대로 둔다
const WEEKDAY = '([월화수목금토일])요일';
const DATES = [
  [/(오늘|내일|모레|글피)/, (m, now) => plus(now, ['오늘', '내일', '모레', '글피'].indexOf(m[1]))],
  [/(\d{1,3})일\s?[뒤후]/, (m, now) => plus(now, +m[1])],
  [new RegExp(`(이번|다음)\\s?주(?:\\s?${WEEKDAY})?`), (m, now) => plus(monday(now), (m[1] === '다음' ? 7 : 0) + (m[2] ? (DAYS.indexOf(m[2]) + 6) % 7 : 4))],
  [/(다음\s?달|이번\s?달|이달)\s?(?:(\d{1,2})일|말일?)/, (m, now) => dated(at(now).getFullYear(), at(now).getMonth() + (m[1][0] === '다' ? 1 : 0), m[2])],
  [/(?:월말|말일)/, (m, now) => dated(at(now).getFullYear(), at(now).getMonth())],
  [/(\d{4}|\d{2}(?=년|\.\s\d{1,2}\.\s\d{1,2}))[-./년]\s?(\d{1,2})[-./월]\s?(\d{1,2})[.일]?/, (m) => (m[2] > 12 ? '' : dated(+m[1] % 2000 + 2000, m[2] - 1, m[3]))],
  [/(?:(올해|내년)도?\s?)?(?!\d\.\d까지)(\d{1,2})(?:월\s?|\/|\.\s?)(\d{1,2})[.일]?/, (m, now) => {       // 연도가 없으면 올해. 두 달 넘게 지난 날이면 내년. '버전 1.2까지' 는 날짜가 아니다
    const [, said, mon, day] = m, y = at(now).getFullYear() + (said === '내년' ? 1 : 0), d = mon > 12 ? '' : dated(y, mon - 1, day);
    return d && !said && d < plus(now, -60) ? dated(y + 1, mon - 1, day) : d;
  }],
  [/(\d{1,2})일/, (m, now) => { const y = at(now).getFullYear(), k = at(now).getMonth(), d = dated(y, k, m[1]); return d && d < now ? dated(y, k + 1, m[1]) : d; }],
  [new RegExp(WEEKDAY), (m, now) => plus(now, (DAYS.indexOf(m[1]) - at(now).getDay() + 7) % 7)],
].map(([rx, f]) => [new RegExp(`(?:^|\\s)~?${rx.source}(?:\\s?(?:\\([월화수목금토일](?:요일)?\\)|[월화수목금토일]요일))?\\s?까지(?=\\s|$)`), f]);
// '다다음 주 금요일', '매월 10일', '지난주 금요일': 앞말까지 읽어야 하는 날은 어림잡지 않는다
const LEAD = /(?:^|\s)(?:(?:다*음|지난|저번|이번|매|격|내|작|올|\d{1,4})\s?(?:주|달|월|년|해)도?|이달|매일|[차담]주|다음(?:\s?다음\s?[주달]?)?|[내재]?후년도?|올|지난|\d\s?분기|[상하]반기|[^\s]*학기|(?:첫|둘|셋|넷|다섯|마지막|\d)(?:번?째)?(?:\s?주)?|\d{1,2}일|\d[./-]\s?\d{1,2}\.?)\s*$/;
function dated(y, m, day) {                      // 없는 날(2월 30일)이면 빈 값. day 가 없으면 말일
  const first = new Date(y, m, 1), end = lastOf(first.getFullYear(), first.getMonth()), d = day ? +day : end;
  return first.getMonth() === ((m % 12) + 12) % 12 && m < 24 && d >= 1 && d <= end ? iso(new Date(first.getFullYear(), first.getMonth(), d)) : '';
}
function until(text, today) {
  for (const [rx, f] of DATES) {
    const m = rx.exec(text);
    if (!m) continue;
    if (LEAD.test(text.slice(0, m.index))) break;
    const due = f(m, today), task = /부터\s*$/.test(text.slice(0, m.index)) ? text : `${text.slice(0, m.index)} ${text.slice(m.index + m[0].length)}`.replace(/\s+/g, ' ').trim();
    return due && due >= today && task ? { task, due } : { task: text, due: '' };
  }
  return { task: text, due: '' };
}
// '매주 금요일 주간보고' → 할 일과 기한과 반복. 반복하는 말로 시작하지 않으면 적은 그대로
function read(text, today) {
  const t = at(today), plain = { ...until(text, today), repeat: '' };
  let m = /^(?:매일|근무일마다)\s+(.+)$/.exec(text);
  if (m) return { task: m[1], due: first('day', '', today), repeat: 'day' };
  m = /^(매주|격주|2주마다)\s*([일월화수목금토])(?:요일)?(?:마다|까지)?\s+(.+)$/.exec(text);
  if (m) return { task: m[3], due: plus(today, (DAYS.indexOf(m[2]) - t.getDay() + 7) % 7), repeat: `week:${m[1] === '매주' ? 1 : 2}` };
  m = /^(?:매달|매월)\s*(?:(\d{1,2})일|(말일|마지막\s*날))(?:마다|까지)?\s+(.+)$/.exec(text);
  if (m) {
    const day = m[2] ? 31 : +m[1];
    if (day < 1 || day > 31) return plain;
    const now = inMonth(t.getFullYear(), t.getMonth(), day);
    return { task: m[3], due: now >= today ? now : inMonth(t.getFullYear(), t.getMonth() + 1, day), repeat: `month:1:${day}` };
  }
  m = /^매년\s*(\d{1,2})월\s*(\d{1,2})일(?:마다|까지)?\s+(.+)$/.exec(text);
  if (m && +m[1] >= 1 && +m[1] <= 12 && +m[2] >= 1 && +m[2] <= 31) {
    const now = inMonth(t.getFullYear(), +m[1] - 1, +m[2]);
    return { task: m[3], due: now >= today ? now : inMonth(t.getFullYear() + 1, +m[1] - 1, +m[2]), repeat: `month:12:${+m[2]}` };
  }
  return plain;
}

const api = { next, follow, label, choices, first, read, until, plus, monday };
if (typeof window !== 'undefined') window.Repeat = api;
if (typeof module !== 'undefined') module.exports = api;
})();
