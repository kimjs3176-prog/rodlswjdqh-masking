// SPDX-License-Identifier: AGPL-3.0-or-later
// 홈의 달력: 할 일 기한·회의·공휴일을 한 달씩 보여 준다. 반복하는 일은 앞으로 돌아올 날도 흐리게 보인다.
(function () {
'use strict';
const web = typeof window !== 'undefined';
const Office = web ? window.Office : require('./office.js'), Repeat = web ? window.Repeat : require('./repeat.js');
const two = (n) => String(n).padStart(2, '0');
const iso = (d) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;

// month('2026-12', 할 일, 회의) → 일요일부터 시작하는 칸들 [{date, inside, off, holiday, tasks, meetings, coming}]
function month(ym, tasks, meetings, today) {
  const [y, m] = ym.split('-').map(Number), start = new Date(y, m - 1, 1), days = new Date(y, m, 0).getDate();
  const count = Math.ceil((start.getDay() + days) / 7) * 7, cells = new Map();
  for (let i = 0; i < count; i++) {
    const d = new Date(y, m - 1, 1 - start.getDay() + i), date = iso(d), holiday = Office.HOLIDAYS[date] || '';
    cells.set(date, { date, inside: d.getMonth() === m - 1, off: !!holiday || d.getDay() === 0, holiday, tasks: [], meetings: [], coming: [] });
  }
  const last = [...cells.keys()].pop();
  for (const t of tasks) {
    if (t.done) continue;
    cells.get(t.due)?.tasks.push(t);
    if (t.repeat && /^\d{4}-\d\d-\d\d$/.test(t.due)) {      // 끝낼 때마다 생기는 다음 것들
      for (let due = Repeat.next(t.repeat, t.due, today), n = 0; due && due <= last && n < 800; due = Repeat.next(t.repeat, due, due), n++) cells.get(due)?.coming.push(t);
    }
  }
  for (const x of meetings) cells.get(String(x.date).slice(0, 10))?.meetings.push(x);
  for (const c of cells.values()) c.meetings.sort((a, b) => a.date.localeCompare(b.date));
  return [...cells.values()];
}
const move = (ym, n) => { const [y, m] = ym.split('-').map(Number); return iso(new Date(y, m - 1 + n, 1)).slice(0, 7); };
const known = (ym) => Object.keys(Office.HOLIDAYS).some((d) => d.startsWith(ym.slice(0, 4)));      // 그 해 공휴일 자료가 있는지

const api = { month, move, known };
if (web) window.Calendar = api;
if (typeof module !== 'undefined') module.exports = api;
})();
