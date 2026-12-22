// SPDX-License-Identifier: AGPL-3.0-or-later
// 주간 정리: 한 주에 끝낸 일과 회의, 다음 주에 할 일을 모아 보고에 붙여 넣을 글로 만든다.
(function () {
'use strict';
const Repeat = typeof window !== 'undefined' ? window.Repeat : require('./repeat.js');
const ISO = /^\d{4}-\d\d-\d\d$/;
const short = (d) => `${+d.slice(5, 7)}/${+d.slice(8, 10)}`, long = (d) => `${+d.slice(5, 7)}월 ${+d.slice(8, 10)}일`;
const one = (s) => String(s || '').replace(/\s+/g, ' ').trim();

// 월요일부터 일요일까지. shift: 0 이번 주, -1 지난주
function week(today, shift) { const start = Repeat.plus(Repeat.monday(today), 7 * (shift || 0)); return { start, end: Repeat.plus(start, 6), next: Repeat.plus(start, 13) }; }

// 끝낸 때는 따로 적어 두지 않으므로, 끝낸 일을 마지막으로 고친 날을 끝낸 날로 본다
function collect({ actions, meetings }, start, today) {
  const { end, next } = week(start), day = (x) => String(x || '').slice(0, 10), inside = (d, a, b) => ISO.test(d) && d >= a && d <= b;
  const done = new Map(), plan = [], undated = [];
  for (const a of [...actions].sort((x, y) => String(x.updated).localeCompare(String(y.updated)))) {
    const task = one(a.task);
    if (!task || !a.done || !inside(day(a.updated), start, end)) continue;
    const key = JSON.stringify([task, one(a.owner)]), seen = done.get(key);      // 날마다 하는 일은 한 줄로
    if (seen) { seen.count++; seen.last = day(a.updated); } else done.set(key, { task, owner: one(a.owner), first: day(a.updated), last: day(a.updated), count: 1 });
  }
  for (const a of actions) {
    const task = one(a.task), owner = one(a.owner);
    if (!task || a.done) continue;
    if (!ISO.test(a.due)) { undated.push({ task, owner, due: one(a.due) }); continue; }
    if (a.due <= next) plan.push({ task, owner, due: a.due, late: a.due < today });
    else continue;
    if (a.repeat && a.due <= end) {               // 이번 주 것을 끝내면 다음 주에 생길 것. 여러 날이면 처음 하나만
      const due = Repeat.next(a.repeat, a.due, a.due > end ? a.due : end);
      if (due && due <= next) plan.push({ task, owner, due, late: false });
    }
  }
  plan.sort((a, b) => a.due.localeCompare(b.due));
  const met = (a, b) => meetings.filter((m) => inside(day(m.date), a, b) && (one(m.title) || one(m.content) || one(m.agenda))).sort((x, y) => x.date.localeCompare(y.date)).map((m) => ({ title: one(m.title) || '제목 없는 회의', day: day(m.date), place: one(m.place) }));
  return { done: [...done.values()], plan, undated, met: met(start, end), coming: met(Repeat.plus(end, 1), next) };
}
function text(data, start, today, opts) {
  const { end } = week(start), w = collect(data, start, today), who = (x) => (x.owner ? `, ${x.owner}` : '');
  const list = (rows) => (rows.length ? rows : ['없음']).map((r) => ` - ${r}`);
  const done = [...w.done.map((x) => `${x.task} (${x.count > 1 ? `${short(x.first)}~${short(x.last)}, ${x.count}회` : short(x.first)}${who(x)})`),
    ...w.met.filter((m) => m.day <= today).map((m) => `회의: ${m.title} (${short(m.day)}${m.place ? `, ${m.place}` : ''})`)];
  const plan = [...w.plan.map((x) => `${x.task} (~${short(x.due)}${x.late ? ', 기한 지남' : ''}${who(x)})`),
    ...[...w.met.filter((m) => m.day > today), ...w.coming].map((m) => `회의: ${m.title} (${short(m.day)}${m.place ? `, ${m.place}` : ''})`),
    ...(opts?.undated ? w.undated.map((x) => `${x.task}${x.due || x.owner ? ` (${[x.due, x.owner].filter(Boolean).join(', ')})` : ''}`) : [])];
  return [`주간 업무 (${long(start)} ~ ${long(end)})`, '', '1. 한 일', ...list(done), '', '2. 할 일', ...list(plan)].join('\n');
}

const api = { week, collect, text };
if (typeof window !== 'undefined') window.Weekly = api;
if (typeof module !== 'undefined') module.exports = api;
})();
