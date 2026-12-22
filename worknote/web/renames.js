// SPDX-License-Identifier: AGPL-3.0-or-later
// 여러 파일 이름 한꺼번에 바꾸기: 새 이름 짓기와, 서로의 이름을 차지한 파일까지 안전하게 바꾸는 차례. 화면은 explorer.js.
(function () {
'use strict';
const BAD = /[<>:"/\\|?*\x00-\x1f]/, KEPT = /^(con|prn|aux|nul|com[0-9]|lpt[0-9])(\..*)?$/i;
const cut = (name) => { const i = name.lastIndexOf('.'); return i > 0 ? [name.slice(0, i), name.slice(i)] : [name, '']; };
const key = (folder, name) => `${folder}\n${name.normalize('NFC')}`.toLowerCase();

// how: { base: 통째로 바꿀 이름, find, to, before, after, number: ''|'before'|'after', start, digits }
// 확장자는 그대로 둔다. 이름을 통째로 바꾸면 겹치지 않게 번호가 꼭 붙는다
function plan(files, how) {
  const base = (how.base || '').trim(), where = how.number || (base && files.length > 1 ? 'after' : ''), start = Math.max(0, Math.floor(+how.start) || 0);
  const wide = Math.max(1, Math.min(6, +how.digits || Math.max(2, String(start + files.length - 1).length)));
  const list = files.map((f, i) => {
    const [stem, ext] = cut(f.name), no = String(start + i).padStart(wide, '0');
    let s = base || stem;
    if (how.find && s.normalize('NFC').includes(how.find.normalize('NFC'))) s = s.normalize('NFC').split(how.find.normalize('NFC')).join(how.to || '');      // 맥에서 온 파일은 자모가 풀려 있다
    s = `${how.before || ''}${s}${how.after || ''}`;
    if (where === 'before') s = `${no}_${s}`;
    if (where === 'after') s = `${s}_${no}`;
    s = s.trim();
    const name = s + ext, why = !s || s === '.' ? '이름이 비었습니다' : BAD.test(name) ? '\\ / : * ? " < > | 는 쓸 수 없습니다' : KEPT.test(name) ? '윈도우가 따로 쓰는 이름입니다' : name.length > 240 ? '이름이 너무 깁니다' : /\.$/.test(name) ? '점으로 끝날 수 없습니다' : '';
    return { file: f, name, why, same: name === f.name };
  });
  const count = new Map();
  for (const x of list) count.set(key(x.file.folder, x.name), (count.get(key(x.file.folder, x.name)) || 0) + 1);
  for (const x of list) if (!x.why && count.get(key(x.file.folder, x.name)) > 1) x.why = '같은 이름이 둘 이상입니다';
  return list;
}
// 바꿀 차례. 새 이름을 아직 다른 파일이 쓰고 있으면 그 파일부터 바꾸고, 서로 맞바꾸는 것은 잠시 다른 이름을 거친다
function steps(list) {
  const left = list.filter((x) => !x.same && !x.why).map((x) => ({ ...x, now: x.file.name })), out = [];
  while (left.length) {
    const held = new Set(left.map((x) => key(x.file.folder, x.now)));
    const ready = left.filter((x) => key(x.file.folder, x.name) === key(x.file.folder, x.now) || !held.has(key(x.file.folder, x.name)));
    if (ready.length) for (const x of ready) { out.push({ file: x.file, name: x.name, last: true }); left.splice(left.indexOf(x), 1); }
    else { const x = left[0], [stem, ext] = cut(x.file.name); x.now = `${stem}~${out.length + 1}~바꾸는중${ext}`; out.push({ file: x.file, name: x.now, last: false }); }
  }
  return out;
}
// 차례대로 바꾼다. todo: [[처음 경로, 새 이름]], now: 처음 경로 → 지금 경로 (고쳐 쓴다). rename(지금 경로, 새 이름) 은 새 경로를 돌려주거나 오류를 던진다.
// 하나가 막혀 다른 파일이 '바꾸는중' 이름으로 남게 되면 이번에 바꾼 것을 모두 물린다. 돌려주는 것: { made: [[처음 경로, 앞 이름]], stuck: [[처음 경로, 까닭]], backed }
const TEMP = /~\d+~바꾸는중(?:\.[^.]*)?$/, last = (p) => p.split(/[\\/]/).pop();
async function walk(todo, now, rename) {
  const made = [], stuck = [], jam = new Set();
  for (const [first, name] of todo) {
    if (jam.has(first)) continue;
    const from = now.get(first);
    try { now.set(first, await rename(from, name)); made.push([first, last(from)]); } catch (e) { stuck.push([first, e.message]); jam.add(first); }
  }
  const temp = () => [...now].filter(([, p]) => TEMP.test(p));
  if (!stuck.length || !temp().length) return { made, stuck, backed: false };
  while (made.length) {
    const [first, name] = made.pop();
    try { now.set(first, await rename(now.get(first), name)); } catch { /* 아래에서 남은 이름만 고친다 */ }
  }
  for (const [first] of temp()) {                // 물리지도 못했으면 알아볼 수 있는 이름으로라도
    const [stem, ext] = cut(last(first));
    for (let n = 1; n < 30; n++) { try { now.set(first, await rename(now.get(first), n > 1 ? `${stem} (${n})${ext}` : last(first))); break; } catch { /* 다음 번호로 */ } }
  }
  return { made, stuck, backed: true };
}
const api = { plan, steps, walk };
if (typeof window !== 'undefined') window.Renames = api;
if (typeof module !== 'undefined') module.exports = api;
})();
