// SPDX-License-Identifier: AGPL-3.0-or-later
// 서무비서 화면. 자료는 켤 때 한 번 모두 받아 와 화면에서 바로 찾고, 고칠 때마다 조금 뒤 자동으로 저장한다.
'use strict';

const TOKEN = document.querySelector('meta[name=token]').content;
const MOBILE = typeof window.LOCAL_API === 'function';      // 휴대폰·태블릿판: 자료를 이 기기 브라우저에 둔다 (local.js)
const $ = (sel, root = document) => root.querySelector(sel);
const main = $('#main');
let S = null;                                   // 받아 온 자료 전체
const V = {                                     // 화면마다 기억할 것 (찾을 말, 고른 태그 등)
  notes: { q: '', tag: '' }, contacts: { q: '' }, meetings: { q: '' }, capture: 'notes', company: { text: '', result: null, running: false },
  files: { text: '', type: '모든 파일', period: '', content: false, sort: 'new', limit: 200, hits: [], deep: [], total: 0, counts: {}, indexed: 0, building: false, note: '', running: false, job: null },
  forms: { tab: 'forms', q: '', group: '', open: null },
  image: { tab: 'image' },
  tools: { tab: 'edit',
    image: { files: [], running: false, job: null, open: null },
    mask: { files: [], kinds: null, running: false, job: null, open: null },
    shrink: { files: [], mode: 'standard', target: 10, skip: true, running: false, job: null, open: null },
    hwp: { files: [], mode: 'standard', target: 10, skip: true, running: false, job: null, open: null },
    bind: { files: [], mode: 'join', every: 1, name: '', made: null, running: false, job: null, open: null },
    photo: { files: [], mode: 'color', output: 'pdf', crop: true, name: '', made: null, running: false, job: null, open: null },
    edit: { files: [], running: false, job: null, open: null } },
};

const ICONS = {
  home: '<path d="M4 11.5 12 5l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5h-5v5H5a1 1 0 0 1-1-1z"/>',
  notes: '<path d="M6 4h9l4 4v11a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/><path d="M9 12h7M9 16h5"/>',
  contacts: '<circle cx="12" cy="9" r="3.5"/><path d="M5 20c.8-3.5 3.6-5 7-5s6.2 1.500 7 5"/>',
  board: '<path d="M5 5h14v9l-5 5H5z"/><path d="M19 14h-5v5"/>',
  company: '<path d="M5 20V5.500A1.500 1.500 0 0 1 6.500 4h7A1.500 1.500 0 0 1 15 5.500V20M15 10h3a1.500 1.500 0 0 1 1.500 1.500V20M3.500 20h17"/><path d="M8.500 8h3M8.500 11.500h3M8.500 15h3"/>',
  write: '<path d="M4.500 6h8M4.500 10.500h6M4.500 15h4"/><path d="M16.500 7v12M14 5.500c1.500 0 2.500.500 2.500 1.500 0-1 1-1.500 2.500-1.500M14 20.500c1.500 0 2.500-.500 2.500-1.500 0 1 1 1.500 2.500 1.500"/>',
  office: '<path d="M5 20h14M7 16.500 16 7.500l2.500 2.500L9.500 19H7z"/><path d="M5 5h7M5 9h4"/>',
  files: '<circle cx="11" cy="11" r="6"/><path d="m16 16 4 4"/>',
  excel: '<rect x="4" y="5" width="16" height="14" rx="1.500"/><path d="M4 9.700h16M4 14.300h16M9.500 5v14"/>',
  forms: '<rect x="5" y="4" width="14" height="16" rx="1.500"/><path d="M8.500 8h7M8.500 11.500h7v5h-7zM12 11.500v5"/>',
  settings: '<path d="M4 7h9M17 7h3M4 12h3M11 12h9M4 17h9M17 17h3"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="12" r="2"/><circle cx="15" cy="17" r="2"/>',
  more: '<circle cx="5.500" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="18.500" cy="12" r="1"/>',
  image: '<rect x="4" y="5" width="16" height="14" rx="1.500"/><circle cx="9" cy="10" r="1.500"/><path d="m5 17.500 4.500-4 3 2.500 3.500-4 3.500 3.500"/>',
  mask: '<path d="M12 3.500 5 6v5.500c0 4.300 2.900 7.300 7 9 4.100-1.700 7-4.700 7-9V6z"/><path d="M8.500 11.500h7"/>',
  tools: '<path d="M6 4h9l4 4v11a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1z"/><path d="M12 9.5v6.500M9.200 13.200 12 16l2.800-2.800"/>',
};
const PAGES = [['home', '홈'], ['notes', '메모'], ['contacts', '연락처'], ['write', '한글 작성'], ['excel', '엑셀'], ['office', MOBILE ? '도구' : '사무 도구'], ['company', '기업조회'],
  ['files', '파일 찾기'], ['forms', '한글 도구'], ['tools', 'PDF 도구'], ['image', '이미지 편집'], ['mask', '개인정보 가리기'], ['settings', '설정']]
  .filter(([key]) => !MOBILE || ['home', 'notes', 'contacts', 'office', 'settings'].includes(key));      // 나머지는 PC 에서만. 산출내역서와 출장 증빙은 사무 도구의 탭이다
const COLORS = ['yellow', 'pink', 'green', 'blue', 'orange', 'lilac'];
const COLOR_NAMES = { yellow: '노랑', pink: '분홍', green: '연두', blue: '하늘', orange: '살구', lilac: '보라' };
const paperOf = (n) => (COLORS.includes(n.color) ? n.color : 'yellow');      // 색을 고르지 않은 메모는 노란 포스트잇
// ====================================================================== 도구

function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else if (k === 'class') el.className = v;
    else if (k === 'value') el.value = v;
    else if (k === 'checked') el.checked = v;
    else if (k === 'html') el.innerHTML = v;                 // 이 파일에 적어 둔 아이콘에만 쓴다
    else el.setAttribute(k, v === true ? '' : v);
  }
  for (const kid of kids.flat(Infinity)) if (kid != null && kid !== false) el.append(kid);
  return el;
}
// 있을 때만 넣을 것(null)이 글자 'null' 로 나오지 않게 걸러 넣는다
const fill = (el, ...kids) => el.replaceChildren(...kids.flat(Infinity).filter((k) => k != null && k !== false));
const icon = (name) => h('span', { html: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">${ICONS[name]}</svg>`, style: 'display:contents' });

const pad = (n) => String(n).padStart(2, '0');
const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const nowStamp = () => { const d = new Date(); return `${ymd(d)} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`; };
const DAYS = '일월화수목금토';
function when(stamp) {                           // 오늘이면 시각, 올해면 'M월 D일', 아니면 연도까지
  if (!stamp) return '';
  const today = ymd(new Date());
  if (stamp.slice(0, 10) === today) return stamp.slice(11, 16) || '오늘';
  const [y, m, d] = stamp.slice(0, 10).split('-').map(Number);
  if (!y || !m || !d) return stamp;
  return y === new Date().getFullYear() ? `${m}월 ${d}일` : `${y}. ${m}. ${d}.`;
}
function dayLabel(stamp) {
  const [y, m, d] = stamp.slice(0, 10).split('-').map(Number);
  if (!y || !m || !d) return stamp || '날짜 없음';
  return `${m}월 ${d}일 (${DAYS[new Date(y, m - 1, d).getDay()]})`;
}
const firstLine = (text, empty = '') => (text.split('\n').find((l) => l.trim()) || empty).trim();
const noteTitle = (n) => n.title.trim() || firstLine(n.body, '제목 없는 메모');
const tagsOf = (n) => [...new Set((`${n.title}\n${n.body}`.match(/#[0-9A-Za-z가-힣_]+/g) || []).map((t) => t.slice(1)))];

const CHO = 'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ';
const chosung = (text) => [...text].map((ch) => { const c = ch.charCodeAt(0) - 0xAC00; return c >= 0 && c < 11172 ? CHO[Math.floor(c / 588)] : ch; }).join('');
const JOINED = { ㄳ: 'ㄱㅅ', ㄵ: 'ㄴㅈ', ㄶ: 'ㄴㅎ', ㄺ: 'ㄹㄱ', ㄻ: 'ㄹㅁ', ㄼ: 'ㄹㅂ', ㄽ: 'ㄹㅅ', ㄾ: 'ㄹㅌ', ㄿ: 'ㄹㅍ', ㅀ: 'ㄹㅎ', ㅄ: 'ㅂㅅ' };
const splitJoined = (w) => { const s = w.replace(/[ㄳㄵㄶㄺㄻㄼㄽㄾㄿㅀㅄ]/g, (c) => JOINED[c]); return [...s].every((ch) => CHO.includes(ch)) ? s : w; };      // 첫소리를 이어 치면 자판이 겹받침으로 붙인다
function matches(text, query) {                  // 띄어 쓴 낱말이 모두 들어 있는지. 첫소리(ㅎㄱㄷ)·줄표 없는 전화번호로도 찾는다
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const low = text.toLowerCase();
  let initials = null, digits = null;
  return words.every((w) => {
    if (low.includes(w)) return true;
    w = splitJoined(w);
    if ([...w].every((ch) => CHO.includes(ch))) { initials ??= chosung(low); if (initials.includes(w)) return true; }
    const num = w.replace(/[\s-]/g, '');
    if (/^\d{3,}$/.test(num)) { digits ??= low.replace(/[\s\-.()]/g, ''); if (digits.includes(num)) return true; }
    return false;
  });
}
const textOf = (rec, keys) => keys.map((k) => rec[k] || '').join(' ');
function formatPhone(text) {
  const raw = text.trim();
  if (!/^[\d\s\-.()]+$/.test(raw)) return raw;
  const d = raw.replace(/\D/g, '');
  const groups = raw.match(/\d+/g) || [];
  if (d.startsWith('050') || (groups.length > 1 && groups.at(-1).length < 4)) return raw;      // 뒤에 내선이 붙은 번호도 그대로
  if (d.startsWith('02') && (d.length === 9 || d.length === 10)) return `02-${d.slice(2, -4)}-${d.slice(-4)}`;
  if (d.startsWith('0') && !d.startsWith('02') && (d.length === 10 || d.length === 11)) return `${d.slice(0, 3)}-${d.slice(3, -4)}-${d.slice(-4)}`;
  if (d.startsWith('1') && d.length === 8) return `${d.slice(0, 4)}-${d.slice(4)}`;
  return raw;
}
function highlight(text, query) {                // 찾은 말을 형광펜으로
  const words = query.toLowerCase().split(/\s+/).map((w) => w.replace(/[*?]/g, '')).filter(Boolean);
  if (!words.length) return [text];
  const low = text.toLowerCase();
  const out = [];
  let i = 0;
  while (i < text.length) {
    let best = -1, len = 0;
    for (const w of words) { const at = low.indexOf(w, i); if (at >= 0 && (best < 0 || at < best)) { best = at; len = w.length; } }
    if (best < 0) break;
    if (best > i) out.push(text.slice(i, best));
    out.push(h('mark', null, text.slice(best, best + len)));
    i = best + len;
  }
  out.push(text.slice(i));
  return out;
}
function autosize(el) { el.style.height = 'auto'; el.style.height = `${el.scrollHeight + 2}px`; }
const growing = (el) => { el.addEventListener('input', () => autosize(el)); requestAnimationFrame(() => autosize(el)); return el; };

// ====================================================================== 서버와 주고받기

const WINDOW = Math.random().toString(36).slice(2);     // 창마다 다른 이름. 창이 둘일 때 하나를 닫아도 프로그램이 끝나지 않게 한다
let keeping = 0;                                 // keepalive 로 보내는 중인 크기
async function api(name, body, raw) {
  if (MOBILE) return window.LOCAL_API(name, body, raw);
  let response;
  const payload = raw || JSON.stringify(body || {}), bytes = raw ? 0 : new Blob([payload]).size, keepalive = !raw && keeping + bytes < 60000;
  if (keepalive) keeping += bytes;
  try {
    response = await fetch(`/api/${name}`, {
      // keepalive 는 창을 닫는 순간에도 저장이 끝나게 해 주지만 함께 보내는 것을 모두 합쳐 64KB 까지만 된다. 넘치면 보통 방식으로 보낸다.
      method: 'POST', keepalive,
      headers: { 'X-Token': TOKEN, 'X-Window': WINDOW, ...(raw ? {} : { 'Content-Type': 'application/json' }) },
      body: payload,
    });
  } catch (e) {
    offline(true);
    e.offline = true;
    throw e;
  } finally { if (keepalive) keeping -= bytes; }
  offline(false);
  let data;
  try { data = await response.json(); } catch { throw new Error('처리하지 못했습니다.'); }
  if (!response.ok) throw new Error(data.error || '처리하지 못했습니다.');
  if (CHANGES.has(name)) windows?.postMessage(1);
  return data;
}
function offline(on) {
  const bar = $('.offline');
  if (on && !bar) document.body.append(h('div', { class: 'offline' }, '프로그램과 연결이 끊겼습니다. 서무비서를 다시 실행해 주세요.'));
  if (!on && bar) bar.remove();
}

const noteAreas = new Set();                     // 같은 메모를 보여 주는 글칸들 (판, 크게 보기, 떠 있는 창). 한쪽에서 고치면 모두 바꾼다
function noteArea(n, { after, ...props }) {
  const el = h('textarea', { value: n.body, ...props, oninput: (e) => { edit('notes', n, { body: e.target.value }); after?.(); } });
  noteAreas.add({ id: n.id, el, seen: false });
  return el;
}
function syncNote(id, body) {
  for (const a of noteAreas) {
    if (a.el.isConnected) { a.seen = true; if (a.id === id && a.el.value !== body) a.el.value = body; } else if (a.seen) noteAreas.delete(a);
  }
}
const pending = new Map();                       // 아직 저장하지 않은 고침
let savedLabel = null;
function edit(table, rec, values) {              // 화면의 자료를 바로 고치고, 조금 뒤 저장한다
  const known = Object.fromEntries(Object.keys(values).map((k) => [k, rec[k]]));      // 고치기 전의 값. 다른 창에서 그사이 고쳤는지 프로그램이 견준다
  Object.assign(rec, values, { updated: nowStamp() });
  if (table === 'notes' && 'body' in values) syncNote(rec.id, values.body);
  const key = `${table}:${rec.id}`;
  const job = pending.get(key) || { table, rec, values: {}, before: {} };
  Object.assign(job.values, values);
  job.before = { ...known, ...job.before };
  clearTimeout(job.timer);
  job.timer = setTimeout(() => flush(key), MOBILE ? 120 : 450);   // 휴대폰은 기기 안에 바로 쓰므로 거의 곧바로 저장한다 (앱을 내리면 곧 멈출 수 있다)
  pending.set(key, job);
  if (savedLabel) savedLabel.textContent = '저장 중…';
  drawNav();
}
const sending = new Map();                       // 지금 보내는 중인 저장 (같은 항목은 차례대로 보내야 옛 값이 새 값을 덮지 않는다)
function flush(key) {
  const job = pending.get(key);
  if (!job) return sending.get(key) || Promise.resolve();
  pending.delete(key);
  clearTimeout(job.timer);
  const run = (sending.get(key) || Promise.resolve()).then(() => send(key, job)).finally(() => { if (sending.get(key) === run) sending.delete(key); });
  sending.set(key, run);
  return run;
}
async function send(key, job) {
  try {
    const { kept } = await api('update', { table: job.table, id: job.rec.id, uid: job.rec.uid, values: job.values, before: job.before });
    if (kept) { S.notes.push(kept); toast('다른 창에서 함께 고친 글이 있어, 그 글을 메모에 따로 남겼습니다', '보기', () => go('notes', kept.id), 12000); }
    if (savedLabel && !pending.size) savedLabel.textContent = '저장됨';
  } catch (e) {
    if (!e.offline) { toast(`저장하지 못했습니다. ${e.message}`); return; }
    const newer = pending.get(key);              // 연결이 끊겼다: 고친 것을 버리지 않고 조금 뒤 다시 보낸다
    if (newer) clearTimeout(newer.timer);
    const again = { table: job.table, rec: job.rec, values: { ...job.values, ...(newer ? newer.values : {}) }, before: { ...(newer ? newer.before : {}), ...job.before } };
    again.timer = setTimeout(() => flush(key), 3000);
    pending.set(key, again);
    if (savedLabel) savedLabel.textContent = '저장하지 못함 · 다시 시도하는 중';
  }
}
// 설정에 적어 두는 초안(산출내역서, 출장 증빙, 글판, 공문)은 조금 모아 저장한다. 창을 닫거나 업데이트할 때는 flushAll 이 바로 보낸다
const settingsDue = new Map();
function settingSoon(key, value, ms) {
  clearTimeout(settingsDue.get(key)?.timer);
  settingsDue.set(key, { value, timer: setTimeout(() => flushSetting(key), ms) });
}
function flushSetting(key) {
  const due = settingsDue.get(key);
  if (!due) return null;
  settingsDue.delete(key);
  clearTimeout(due.timer);
  return setting(key, due.value()).catch(() => {});
}
const flushAll = () => Promise.all([flushInk(), ...[...settingsDue.keys()].map(flushSetting), ...[...new Set([...pending.keys(), ...sending.keys()])].map(flush)]);

// ---- 창이 둘일 때: 다른 창에서 고치면 이 창의 자료도 새로 읽는다 (휴대폰판은 local.js 가 한다)
const CHANGES = new Set(['add', 'update', 'delete', 'untrash', 'empty_trash', 'next_meeting', 'ink_set', 'import_contacts', 'merge', 'restore', 'restore_saved']);
const windows = MOBILE || typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('worknote-pc');
let staleTimer = null, stale = false;
async function refresh() {                       // 적던 것이 있거나 창이 열려 있으면 끝날 때까지 미룬다
  clearTimeout(staleTimer);
  if (!stale || !S.notes) return;
  const typing = document.hasFocus() && document.activeElement?.matches('input, textarea, [contenteditable]');
  if (pending.size || sending.size || typing || $('.scrim') || $('.ink-pad')) { staleTimer = setTimeout(refresh, 1500); return; }
  stale = false;
  let fresh;
  try { fresh = await api('boot'); } catch { return; }
  if (pending.size) { stale = true; staleTimer = setTimeout(refresh, 1500); return; }
  for (const table of ['notes', 'contacts', 'meetings', 'actions', 'ink_pages']) S[table] = fresh[table];
  if (['home', 'notes', 'contacts', 'meetings'].includes(route().page)) render(); else drawNav();
}
if (windows) windows.onmessage = () => { stale = true; clearTimeout(staleTimer); staleTimer = setTimeout(refresh, 400); };

const valuesOf = ({ id, created, updated, uid, ...values }) => values;      // 되돌릴 때 새로 넣을 값 (번호와 때는 새로 붙는다)
async function create(table, values = {}, more = {}) {
  const rec = await api('add', { table, values, ...more });
  S[table].push(rec);
  drawNav();
  return rec;
}
async function bringBack(uid) {                  // 휴지통에서 되살려 화면의 자료에도 넣는다
  const r = await api('untrash', { uid });
  for (const [table, list] of [[r.table, [r.rec]], ['actions', r.actions]]) for (const rec of list) if (!S[table].some((x) => x.id === rec.id)) S[table].push(rec);
  if (r.ink_pages) (S.ink_pages ||= {})[r.rec.id] = r.ink_pages;
  return r;
}
async function openTrash() {                     // 지운 지 30일이 안 된 항목을 되살리거나 완전히 지운다
  await flushAll();
  const KIND = { notes: '메모', contacts: '연락처', meetings: '회의록', actions: '할 일' };
  let items = (await api('trashed')).items, sure = false;
  const box = h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '지운 항목', tabindex: '-1' });
  const name = ({ table, row }) => (table === 'notes' ? noteTitle(row) : table === 'actions' ? row.task : table === 'contacts' ? [row.name || '이름 없음', row.org].filter(Boolean).join(' · ') : row.title || '제목 없는 회의');
  const left = (deleted) => Math.max(0, 30 - Math.floor((Date.now() - new Date(deleted.replace(' ', 'T'))) / 864e5));
  const act = async (button, work) => {
    button.disabled = true;
    try { await work(); } catch (e) { toast(e.message); }
    items = (await api('trashed').catch(() => ({ items }))).items;
    sure = false;
    draw();
    if (!box.isConnected) openScrim(box);      // 되살리고 화면을 다시 그리면 창이 닫힌다
    box.focus();
  };
  function draw() {
    fill(box, h('h2', null, '지운 항목'),
      h('p', { class: 'sub', style: 'margin:0' }, items.length ? '지운 항목을 30일 동안 이 기기에만 둡니다. 그 뒤에는 저절로 없어집니다.' : '비어 있습니다. 지운 메모·연락처·회의록·할 일을 여기서 30일 동안 되살릴 수 있습니다.'),
      items.length ? h('ul', { class: 'trash' }, items.map((x) => h('li', null,
        h('span', { class: 'what' }, h('strong', null, name(x)),
          h('small', null, [KIND[x.table], `${dayLabel(x.deleted)} 지움`, `${left(x.deleted)}일 남음`, x.actions && `할 일 ${x.actions}개 포함`, x.ink && '손글씨 포함'].filter(Boolean).join(' · '))),
        h('button', { class: 'btn', type: 'button', 'aria-label': `${name(x)} 되살리기`, onclick: (e) => act(e.currentTarget, async () => { await bringBack(x.uid); render(); toast(`${KIND[x.table]} ‘${name(x).slice(0, 20)}’ 되살렸습니다`); }) }, '되살리기'),
        h('button', { class: 'quiet', type: 'button', 'aria-label': `${name(x)} 완전히 지우기`, onclick: (e) => act(e.currentTarget, () => api('empty_trash', { uid: x.uid })) }, '완전히 지우기')))) : null,
      sure ? h('p', { role: 'alert', style: 'margin:8px 0 0' }, `${items.length}개를 완전히 지울까요? 되돌릴 수 없습니다.`) : null,
      h('div', { class: 'dialog-foot' },
        !items.length ? null : sure ? h('button', { class: 'btn danger', type: 'button', onclick: (e) => act(e.currentTarget, () => api('empty_trash', {})) }, '모두 지우기')
          : h('button', { class: 'btn', type: 'button', onclick: () => { sure = true; draw(); box.querySelector('.dialog-foot .btn').focus(); } }, '모두 비우기'),
        h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '닫기')));
  }
  draw();
  openScrim(box);
  box.focus();
}
async function remove(table, rec, label) {       // 바로 지우고, 되돌릴 기회를 준다
  await flushAll();
  const actions = table === 'meetings' ? S.actions.filter((a) => a.meeting_id === rec.id) : [];
  await api('delete', { table, id: rec.id });
  if (table === 'meetings') { INK.delete(rec.id); delete S.ink_pages?.[rec.id]; }
  S[table] = S[table].filter((r) => r !== rec);
  S.actions = S.actions.filter((a) => !actions.includes(a));
  render();
  toast(`${label} 지웠습니다`, '되돌리기', async () => {
    let back;
    try { back = (await bringBack(rec.uid)).rec; } catch { back = await create(table, valuesOf(rec)); }      // 빈 항목은 휴지통에 담기지 않는다
    if (['notes', 'contacts', 'meetings'].includes(table) && !(table === 'notes' && noteView() === 'board' && !route().id)) go(table, back.id); else render();
  });
}
function saveBlob(blob, filename) {
  const a = h('a', { href: URL.createObjectURL(blob), download: filename });
  document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
async function download(name) {                  // 고치던 것을 먼저 저장한 뒤 내려받는다
  await flushAll();
  if (MOBILE) {
    const { filename, blob } = window.LOCAL_DOWNLOAD(name);
    saveBlob(blob, filename);
    return;
  }
  const a = h('a', { href: `/download/${name}?t=${TOKEN}` });       // 서버가 붙인 이름(연락처_날짜.csv 등)으로 저장된다
  document.body.append(a); a.click(); a.remove();
}
function setting(key, value) { S.settings[key] = value; return api('setting', { key, value }); }

function toast(message, action, fn, ms) {
  const el = h('div', { class: 'toast' }, message, action && h('button', { type: 'button', onclick: () => { el.remove(); fn(); } }, action));
  $('#toasts').append(el);
  setTimeout(() => el.remove(), ms || (action ? 7000 : 2600));
}
// 여러 개를 처리하는 동안 어디까지 했는지 보여 준다. 금방 끝나면 나오지 않는다
async function eachWithCount(list, doing, fn) {
  const el = h('div', { class: 'toast', role: 'status' }), since = Date.now();
  try {
    for (const [i, x] of list.entries()) {
      if (Date.now() - since > 400) { el.textContent = `${doing} ${i + 1} / ${list.length}`; if (!el.isConnected) $('#toasts').append(el); }
      await fn(x);
    }
  } finally { el.remove(); }
}
// 어디서든 처리하지 못한 실패는 조용히 넘기지 않고 알린다
window.addEventListener('unhandledrejection', (e) => {
  e.preventDefault();
  toast(e.reason?.offline ? '프로그램과 연결이 끊겨 처리하지 못했습니다' : `처리하지 못했습니다. ${e.reason?.message || ''}`.trim());
});
async function toClipboard(text) {
  try { await navigator.clipboard.writeText(text); } catch {
    const t = h('textarea', { value: text }); document.body.append(t); t.select(); document.execCommand('copy'); t.remove();
  }
}
async function copy(text, what = '') {
  await toClipboard(text);
  toast(`${what} 복사했습니다`.trim());
}

// ====================================================================== 길 찾기

function route() {
  let [, page = 'home', id] = location.hash.split('/');
  if (['cost', 'receipt'].includes(page) && OFFICE_TABS[page]) { OFFICE.tab = page; page = 'office'; history.replaceState(null, '', '#/office'); }      // 메뉴에 따로 있던 때의 주소
  return { page: PAGES.some(([p]) => p === page) || (page === 'meetings' && S.meetings.length) ? page : 'home', id: id ? Number(id) : null };
}
function goThen(page, run) {                      // 화면이 바뀐 다음에 한다. 먼저 하면 연 창이 화면과 함께 닫힌다
  if (route().page === page) { run(); return; }
  window.addEventListener('hashchange', () => run(), { once: true });
  go(page);
}
function go(page, id) {
  const hash = `#/${page}${id ? `/${id}` : ''}`;
  if (location.hash === hash) render(); else location.hash = hash;
}
window.addEventListener('hashchange', () => { flushAll(); render(); });

const sorted = {
  notes: () => [...S.notes].sort((a, b) => b.pinned - a.pinned || b.updated.localeCompare(a.updated) || b.id - a.id),
  contacts: () => [...S.contacts].sort((a, b) => b.favorite - a.favorite || a.name.localeCompare(b.name, 'ko') || a.id - b.id),
  meetings: () => [...S.meetings].sort((a, b) => b.date.localeCompare(a.date) || b.id - a.id),
};
const navBusy = (key) => (TOOL_GROUPS[key]?.tabs || [key]).some((k) => V.tools[k]?.running);      // 처리 중인 문서가 있는 메뉴
const openTasks = () => S.actions.filter((a) => !a.done);

const MORE = MOBILE ? [] : ['excel', 'office', 'company', 'forms', 'tools', 'image', 'mask', 'settings'];         // 창이 아주 좁으면 ‘더보기’로 묶는다
function openMore(e) {
  const now = route().page, { dock_ok: dock } = S;
  openMenu(e.currentTarget, [...PAGES.filter(([key]) => MORE.includes(key)).map(([key, label]) => ({ label, hint: key === now ? '보는 중' : key === 'forms' && S.forms?.new.length ? `새 서식 ${S.forms.new.length}` : '', run: () => go(key) })),
    ...['theme', ...(dock ? ['dock'] : [])].map((id) => ({ label: $(`#${id}`).textContent, run: () => $(`#${id}`).click() }))]);
}
function drawNav() {
  const { page } = route();
  const counts = { home: openTasks().length, notes: S.notes.length, contacts: S.contacts.length, forms: S.forms?.new.length };
  fill($('#nav'), ...PAGES.map(([key, label]) => h('a', { href: `#/${key}`, class: MORE.includes(key) ? 'more-page' : null, 'aria-current': key === page ? 'page' : null, title: key === 'home' ? '숫자는 남은 할 일' : key === 'forms' && counts.forms ? '숫자는 새로 들어온 서식' : label },
    icon(key), h('span', { class: 'label' }, label), counts[key] ? h('span', { class: 'count' }, counts[key]) : null, navBusy(key) ? busyDot() : null)),
    MORE.length ? h('button', { type: 'button', class: 'nav-more', 'aria-haspopup': 'menu', 'aria-current': MORE.includes(page) ? 'page' : null, onclick: openMore }, icon('more'), h('span', { class: 'label' }, '더보기')) : null);
}
function render() {
  const { page, id } = route();
  savedLabel = null;
  closeLayer();
  document.body.classList.remove('previewing');   // 다른 화면으로 가면 파일 찾기의 미리보기는 닫는다
  if (page !== 'files') V.files.preview = null;
  if (page !== 'forms') V.forms.open = null;
  if (page !== 'excel') leaveExcel();
  drawNav();
  document.title = `${PAGES.find(([p]) => p === page)?.[1] || '지난 회의록'} · 서무비서`;
  ({ home: homePage, notes: notesPage, contacts: contactsPage, meetings: meetingsPage, write: writePage, excel: excelPage, office: officePage, company: companyPage, settings: settingsPage, files: filesPage, forms: () => (V.forms.tab === 'forms' ? formsPage() : toolsPage('forms')), tools: () => toolsPage('tools'), image: () => toolsPage('image'), mask: () => toolsPage('mask') })[page](id);
}

// 목록 + 편집 화면의 틀
function split({ title, addLabel, onAdd, view, placeholder, head, chips, items, current, empty, detail }) {
  const list = h('div', { class: 'list' });
  const chipBox = chips ? h('div', { class: 'chips' }) : null;
  const draw = () => {
    if (chipBox) fill(chipBox, ...chips());
    const rows = items();
    fill(list, ...(rows.length ? rows : [h('p', { class: 'empty' }, view.q || view.tag ? '찾는 것이 없습니다.' : empty)]));
  };
  const filter = h('input', { class: 'input filter', type: 'search', placeholder, value: view.q, oninput: (e) => { view.q = e.target.value; draw(); },
    onkeydown: (e) => { if (e.key === 'Escape' && view.q) { e.stopPropagation(); view.q = ''; filter.value = ''; draw(); } } });
  // 번호 없이 들어왔으면(#/notes) 지금 보이는 것의 번호를 주소에 적어 둔다. 고정·즐겨찾기로 순서가 바뀌어도 보던 것이 그대로 남는다
  const chosen = route().id != null;              // 좁은 화면(휴대폰)에서는 고른 것이 있을 때만 편집 화면을 보인다
  if (current && route().id !== current.id) history.replaceState(null, '', `#/${route().page}/${current.id}`);
  const hidden = !current && (view.q || view.tag);
  draw();
  fill(main, h('div', { class: `split ${chosen && current ? 'chosen' : ''}` },
    h('section', { class: 'pane' },
      h('div', { class: 'pane-head' }, h('h1', null, h('span', { class: 'hl' }, title)), addLabel ? h('button', { class: 'btn primary', type: 'button', onclick: onAdd }, addLabel) : null),
      ...[head, filter, chipBox, list].filter(Boolean)),
    h('section', { class: 'detail' }, current ? h('a', { class: 'back-link', href: `#/${route().page}` }, `← ${title} 목록`) : null, current ? detail(current, draw)
      : hidden ? h('div', { class: 'empty' }, h('strong', null, '찾는 것이 없습니다'), h('button', { class: 'btn', type: 'button', style: 'margin-top:10px', onclick: () => { view.q = ''; view.tag = ''; render(); } }, '찾을 말 지우기'))
        : h('div', { class: 'empty' }, h('strong', null, empty), '왼쪽 위 버튼으로 새로 만드세요.'))));
  $('.item[aria-current]')?.scrollIntoView({ block: 'nearest' });
  return draw;
}
function sheetBar(...kids) {
  savedLabel = h('span', { class: 'saved' });
  return h('div', { class: 'sheet-bar' }, ...kids.slice(0, -1), h('span', { class: 'grow' }), savedLabel, kids.at(-1));
}
const field = (label, input, cls = '') => h('label', { class: `field ${cls}` }, h('span', null, label), input);

// ====================================================================== 홈

// 휴대폰판 보관 알림: 자료가 이 기기의 브라우저에만 있으니, 오래 PC 로 보내지 않았으면 알린다
const KEEP_DAYS = 7;
function keepNotice() {
  if (!MOBILE) {                                 // PC: 다른 곳에 남기던 백업이 사흘 넘게 끊겼으면 알린다
    const { backup_to: to, backup_to_at: at, backup_to_error: error } = S.settings;
    if (!to || !error || (at && Date.now() - new Date(at.replace(' ', 'T')) < 3 * 864e5)) return null;
    return h('section', { class: 'keep-notice', 'aria-label': '백업 알림' }, h('strong', null, '다른 곳에 남기던 백업이 되지 않고 있습니다'), h('p', null, `${to} · ${error}`),
      h('div', { class: 'keep-foot' }, h('button', { class: 'btn primary', type: 'button', onclick: openBackup }, '확인하기')));
  }
  if ((S.settings.keep_snooze || '') > ymd(new Date())) return null;
  const days = S.settings.unsent_since ? Math.floor((Date.now() - new Date(S.settings.unsent_since.replace(' ', 'T'))) / 864e5) : 0;
  const tab = navigator.standalone === false;    // 아이폰·아이패드의 사파리 탭 (홈 화면 앱이면 true, 다른 기기는 undefined)
  if (days < KEEP_DAYS && !(tab && S.settings.unsent_since)) return null;
  const later = (n) => { const d = new Date(); d.setDate(d.getDate() + n); setting('keep_snooze', ymd(d)); homePage(); };
  return h('section', { class: 'keep-notice', 'aria-label': '자료 보관 알림' },
    h('strong', null, days >= KEEP_DAYS ? `${days}일 동안 PC로 보내지 않은 내용이 있습니다` : '사파리에 적은 자료는 지워질 수 있습니다'),
    h('p', null, tab ? '사파리는 7일 넘게 열지 않은 사이트의 자료를 지웁니다. PC로 보내 두고, 공유 단추의 ‘홈 화면에 추가’로 앱을 만들어 쓰세요. 앱에는 자료가 따로 저장되니 보낸 파일을 앱에서 합치면 됩니다.'
      : '이 기기의 브라우저 데이터를 지우거나 기기를 잃어버리면 자료도 함께 사라집니다. 옮기기 파일을 PC로 보내 두세요.'),
    h('div', { class: 'keep-foot' }, h('button', { class: 'btn primary', type: 'button', onclick: openTransfer }, 'PC로 보내기'),
      h('button', { class: 'btn', type: 'button', onclick: () => later(3) }, '3일 뒤에 다시 알림')));
}

let homeDay = '';                                // 첫 화면을 그린 날. 켜 둔 채 날이 바뀌면 다시 그린다
function newDay() {
  if (route().page === 'home' && homeDay && homeDay !== ymd(new Date()) && !document.activeElement?.closest('.todo-row') && !$('.scrim')) homePage();
}
window.addEventListener('focus', newDay);
document.addEventListener('visibilitychange', () => { if (!document.hidden) newDay(); });
setInterval(newDay, 60000);
function homePage() {
  const now = new Date();
  homeDay = ymd(now);
  const tasks = openTasks().sort((a, b) => (a.due || '9999').localeCompare(b.due || '9999'));
  const today = ymd(now);
  const late = tasks.filter((t) => /^\d{4}-\d\d-\d\d$/.test(t.due) && t.due < today).length;
  const pinned = sorted.notes().filter((n) => n.pinned);
  const notes = (pinned.length ? pinned : sorted.notes()).slice(0, 6);
  const before = $('.capture textarea');         // 다시 그리기 전에 적던 글과 자리
  const keep = before && !before.disabled ? { text: before.value, focus: document.activeElement === before, at: before.selectionStart } : null;
  const wasOpen = !!$('details.done-tasks')?.open;
  const input = h('textarea', { rows: 2, placeholder: V.capture === 'tasks' ? '할 일을 적으세요. ‘금요일까지 보고서’처럼 적으면 기한이, ‘매주 금요일 주간보고’처럼 적으면 반복이 됩니다' : MOBILE ? '떠오른 것을 적고 저장을 누르세요' : '떠오른 것을 적고 Enter. 줄을 바꾸려면 Shift+Enter', 'aria-label': '빠른 메모', value: keep ? keep.text : '' });
  const save = async () => {
    const text = input.value.trim();
    if (!text || input.disabled) return;
    let said = '', undo = null;
    input.disabled = true;                       // 저장되는 동안 Enter 를 또 눌러도 두 번 들어가지 않게
    try {
      if (V.capture === 'tasks') { const t = Repeat.read(text.replace(/\s*\n\s*/g, ' '), ymd(new Date())); const made = await create('actions', { meeting_id: 0, ...t });
        if (t.repeat) said = `${Repeat.label(t.repeat, t.due)} 할 일로 넣었습니다`;
        else if (t.due) { said = `${dayLabel(t.due)}까지로 넣었습니다`; undo = () => { edit('actions', made, { task: text.replace(/\s*\n\s*/g, ' '), due: '' }); if (route().page === 'home') homePage(); }; } }
      else { const [title, ...rest] = text.split('\n'); await create('notes', { title: rest.length ? title : '', body: rest.length ? rest.join('\n') : text }); }
    } catch (e) {
      input.disabled = false; input.focus();     // 적은 글은 그대로 둔다
      toast(e.offline ? '저장하지 못했습니다. 프로그램과 연결이 끊겼습니다' : `저장하지 못했습니다. ${e.message}`);
      return;
    }
    input.value = '';
    toast(said ? said : V.capture === 'tasks' ? '할 일에 넣었습니다' : '메모로 저장했습니다', undo && '적은 그대로 두기', undo);
    if (route().page !== 'home') return;         // 저장하는 사이 다른 메뉴로 갔다
    homePage();
    $('.capture textarea').focus();
  };
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && !MOBILE) { e.preventDefault(); save(); } });      // 휴대폰 자판의 Enter 는 줄바꿈
  const target = (key, label) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(V.capture === key), onclick: () => { V.capture = key; homePage(); $('.capture textarea').focus(); } }, label);
  const summary = tasks.length ? `남은 할 일 ${tasks.length}건${late ? `, 그중 ${late}건은 기한이 지났습니다` : ''}` : '남은 할 일이 없습니다';

  fill(main, h('div', { class: 'page' }, keepNotice(),
    h('div', { class: 'page-head' }, h('div', null,
      h('h1', null, h('span', { class: 'hl' }, `${now.getMonth() + 1}월 ${now.getDate()}일 ${DAYS[now.getDay()]}요일`)),
      h('p', { class: 'sub', style: 'margin:6px 0 0' }, summary))),
    h('div', { class: 'home' },
      h('div', null,
        h('div', { class: 'capture' }, input,
          h('div', { class: 'capture-foot' }, target('notes', '메모로'), target('tasks', '할 일로'), h('span', { class: 'grow' }), h('button', { class: 'btn primary', type: 'button', onclick: save }, '저장'))),
        h('section', { class: 'block' }, h('h2', null, '할 일', S.remind_ok ? h('button', { class: `quiet remind ${S.settings.remind ? 'on' : ''}`, type: 'button', onclick: openRemind }, S.settings.remind ? `기한 알림 ${S.settings.remind}` : '기한 알림 켜기') : null),
          h('div', { class: 'task-tools' }, viewPick(), h('button', { class: 'quiet', type: 'button', id: 'weekly', onclick: openWeekly }, '주간 정리')),
          S.settings.task_view === 'cal' ? calendarBlock(tasks, today) : tasks.length ? tasks.map((t) => (t.meeting_id ? taskLine(t, today) : ownTask(t, today))) : h('p', { class: 'sub' }, '위 칸에서 ‘할 일로’를 고르고 적으면 여기에 모입니다.'),
          doneTasks())),
      h('div', null,
        h('section', { class: 'block', style: 'margin-top:0' }, h('h2', null, pinned.length ? '고정한 메모' : '최근 메모'),
          notes.length ? h('div', { class: `cards notes ${handFont() ? 'hand' : ''}` }, notes.map((n) => h('a', { class: 'card', style: `--paper:var(--sticky-${paperOf(n)})`, href: `#/notes/${n.id}` }, h('div', { class: 't' }, noteTitle(n)), h('div', { class: 'd' }, n.title.trim() ? n.body : n.body.split('\n').slice(1).join('\n')))))
            : h('p', { class: 'sub' }, '아직 메모가 없습니다. 위 칸에 적어 보세요.')),
        favoritesBlock())),
    MOBILE ? h('p', { class: 'device-note' }, `v${S.version} · 자료는 이 기기에만 저장됩니다. ${S.settings.last_sent ? `PC로 보낸 날: ${dayLabel(S.settings.last_sent)}. ` : ''}`,
      h('button', { class: 'linkish', type: 'button', onclick: openTransfer }, 'PC와 주고받기'), ' · ',
      h('button', { class: 'linkish', type: 'button', onclick: () => openTrash().catch((e) => toast(e.message)) }, '지운 항목'), ' · ',
      h('button', { class: 'linkish', type: 'button', onclick: toggleTheme }, '밝게·어둡게')) : null));
  if (wasOpen && $('details.done-tasks')) $('details.done-tasks').open = true;
  if (keep?.focus) { input.focus(); input.setSelectionRange(keep.at, keep.at); }
}
const viewPick = () => h('div', { class: 'view-pick', role: 'group', 'aria-label': '할 일 보기' }, [['', '목록'], ['cal', '달력']].map(([key, label]) =>
  h('button', { class: 'chip', type: 'button', 'aria-pressed': String((S.settings.task_view || '') === key), onclick: () => { setting('task_view', key).catch(() => {}); V.day = V.month = ''; homePage(); } }, label)));
function calendarBlock(tasks, today) {           // 한 달 달력과, 고른 날의 할 일·회의
  V.day ||= today; V.month ||= V.day.slice(0, 7);
  const cells = Calendar.month(V.month, tasks, S.meetings, today), [y, m] = V.month.split('-').map(Number);
  const show = (day, month, focus) => { V.day = day; V.month = month; homePage(); $(focus)?.focus(); };
  const turn = (n, id) => { const month = Calendar.move(V.month, n); show(month === today.slice(0, 7) ? today : `${month}-01`, month, id); };
  const name = (x) => x.title || '제목 없는 회의';
  const cell = (c) => {
    const lines = [...c.meetings.map((x) => ['meet', name(x)]), ...c.tasks.map((t) => [c.date < today ? 'late' : 'task', t.task]), ...c.coming.map((t) => ['coming', t.task])];
    const said = [dayLabel(c.date), c.holiday, c.meetings.length && `회의 ${c.meetings.length}개`, c.tasks.length && `할 일 ${c.tasks.length}개`, c.coming.length && `돌아올 일 ${c.coming.length}개`].filter(Boolean).join(', ');
    return h('button', { class: `day ${c.inside ? '' : 'outside'} ${c.off ? 'off' : ''} ${c.date === today ? 'today' : ''}`, type: 'button', 'data-day': c.date, 'aria-label': said, 'aria-pressed': String(c.date === V.day), title: c.holiday || null,
      onclick: () => show(c.date, c.date.slice(0, 7), `.day[data-day="${c.date}"]`) },
      h('span', { class: 'n' }, String(+c.date.slice(8))), lines.slice(0, lines.length > 3 ? 2 : 3).map(([kind, text]) => h('span', { class: `ev ${kind}` }, text)),
      lines.length > 3 ? h('span', { class: 'ev more' }, `외 ${lines.length - 2}개`) : null);
  };
  const c = cells.find((x) => x.date === V.day) || cells[0];
  const input = h('input', { class: 'input', type: 'text', placeholder: '이 날까지 할 일을 적고 Enter', 'aria-label': `${dayLabel(c.date)}까지 할 일 넣기`, value: V.dayText || '', oninput: (e) => { V.dayText = e.target.value; } });
  const add = async (e) => {
    e.preventDefault();
    const task = input.value.trim();
    if (!task || input.disabled) return;
    input.disabled = true;
    try { await create('actions', { meeting_id: 0, task, due: c.date }); } catch (err) { input.disabled = false; toast(`저장하지 못했습니다. ${err.message}`); return; }
    V.dayText = '';
    if (route().page !== 'home') return;
    homePage();
    $('.day-list .input')?.focus();
  };
  const late = tasks.filter((t) => /^\d{4}-\d\d-\d\d$/.test(t.due) && t.due < today).length, undated = tasks.filter((t) => !/^\d{4}-\d\d-\d\d$/.test(t.due)).length;
  return h('div', { class: 'calendar' },
    h('div', { class: 'cal-head' }, h('button', { class: 'btn ghost', id: 'cal-prev', type: 'button', 'aria-label': '이전 달', onclick: () => turn(-1, '#cal-prev') }, '‹'),
      h('strong', { 'aria-live': 'polite' }, `${y}년 ${m}월`), h('button', { class: 'btn ghost', id: 'cal-next', type: 'button', 'aria-label': '다음 달', onclick: () => turn(1, '#cal-next') }, '›'),
      V.day === today ? null : h('button', { class: 'quiet', type: 'button', onclick: () => show(today, today.slice(0, 7), `.day[data-day="${today}"]`) }, '오늘로')),
    h('div', { class: 'cal-grid' }, [...DAYS].map((d) => h('span', { class: `dow ${d === '일' ? 'off' : ''}`, 'aria-hidden': 'true' }, d)), cells.map(cell)),
    Calendar.known(V.month) ? null : h('p', { class: 'sub', style: 'margin:6px 0 0' }, `${y}년 공휴일은 아직 들어 있지 않습니다.`),
    h('div', { class: 'day-list' }, h('h3', null, dayLabel(c.date), c.holiday ? h('small', null, c.holiday) : null),
      c.meetings.map((x) => h('a', { class: 'row-link', href: `#/meetings/${x.id}` }, h('span', { class: 'due', style: 'width:52px' }, x.date.slice(11) || '회의'), h('strong', null, name(x)))),
      c.tasks.map((t) => (t.meeting_id ? taskLine(t, today) : ownTask(t, today))),
      c.coming.map((t) => h('p', { class: 'coming' }, t.task, h('small', null, `${Repeat.label(t.repeat, t.due)} · 앞의 것을 끝내면 생깁니다`))),
      h('form', { onsubmit: add }, input)),
    late || undated ? h('p', { class: 'sub', style: 'margin:8px 0 0' }, `${[late && `기한이 지난 일 ${late}건`, undated && `기한이 없는 일 ${undated}건`].filter(Boolean).join(', ')}은 `, h('button', { class: 'linkish', type: 'button', onclick: () => { setting('task_view', '').catch(() => {}); homePage(); } }, '목록에서 보기')) : null);
}
let homeTimer = null;
function homeSoon() {                            // 체크한 일을 잠깐 보여 준 뒤 목록을 다시 그린다. 다른 칸에 적는 중이면 끝날 때까지 미룬다
  clearTimeout(homeTimer);
  homeTimer = setTimeout(function tick() {
    if (route().page !== 'home') return;
    const at = document.activeElement;
    if (at && at.type !== 'checkbox' && (at.closest?.('.todo-row') || (at.closest?.('.day-list form') && at.value.trim()))) { homeTimer = setTimeout(tick, 700); return; }
    homePage();
  }, 350);
}
function taskLine(t, today) {
  const meeting = S.meetings.find((m) => m.id === t.meeting_id);
  const iso = /^\d{4}-\d\d-\d\d$/.test(t.due);
  const box = h('input', { type: 'checkbox', class: 'check', 'aria-label': `${t.task} 완료`, onchange: () => { edit('actions', t, { done: 1 }); toast('완료로 표시했습니다', '되돌리기', () => { edit('actions', t, { done: 0 }); if (route().page === 'home') homePage(); }); homeSoon(); } });
  return h('div', { class: 'task-line' }, box,
    h('div', { class: 'what' }, t.task, t.owner ? h('span', { class: 'sub' }, `  ${t.owner}`) : null,
      meeting ? h('a', { class: 'from', href: `#/meetings/${meeting.id}` }, `${meeting.title || '제목 없는 회의'} · ${when(meeting.date)}`) : null),
    t.due ? h('span', { class: `due ${iso && t.due < today ? 'late' : ''}` }, iso ? `${when(t.due)}까지` : t.due) : null);
}
function ownTask(t, today) {                     // 회의와 상관없이 직접 적은 일: 여기서 바로 고친다
  const late = !t.done && /^\d{4}-\d\d-\d\d$/.test(t.due) && t.due < today;
  let again = t.done ? null : repeatPick(t), rule = t.repeat;       // rule: 기한을 고치기 시작할 때의 반복. 28일을 치는 동안 2일을 거쳐도 말일이 풀리지 않게
  return h('div', { class: `todo-row own ${t.done ? 'done' : ''} ${late ? 'late' : ''}` },
    h('input', { type: 'checkbox', class: 'check', checked: !!t.done, 'aria-label': `${t.task} 완료`, onchange: (e) => finish(t, e.target.checked) }),
    h('input', { type: 'text', class: 'task', value: t.task, 'aria-label': '할 일', oninput: (e) => edit('actions', t, { task: e.target.value }) }),
    h('input', { type: /^(\d{4}-\d\d-\d\d)?$/.test(t.due) ? 'date' : 'text', value: t.due, 'aria-label': '기한', title: '기한', onfocus: () => { rule = t.repeat; }, oninput: (e) => { edit('actions', t, { due: e.target.value, ...(t.repeat ? { repeat: Repeat.follow(rule, e.target.value) } : {}) }); again?.replaceWith(again = repeatPick(t)); } }),
    again,
    h('button', { class: 'del', type: 'button', 'aria-label': `${t.task} 지우기`, onclick: () => remove('actions', t, '할 일을') }, '✕'));
}
function repeatPick(t) {
  return h('select', { class: `repeat ${t.repeat ? 'on' : ''}`, 'aria-label': `${t.task} 반복`, title: '반복. 끝냈다고 표시하면 다음 것이 생깁니다',
    onchange: (e) => { const repeat = e.target.value; edit('actions', t, { repeat, ...(repeat ? { due: Repeat.first(repeat, t.due, ymd(new Date())) } : {}) }); homePage(); } },
    h('option', { value: '' }, '반복 안 함'), Repeat.choices(t.repeat, t.due, ymd(new Date())).map(([v, l]) => h('option', { value: v, selected: v === t.repeat }, l)));
}
const followed = new Map();                      // 끝낸 반복 할 일 → 이어서 생긴 다음 것 (바로 되돌릴 수 있게)
const finishing = new Set();
const taskNow = (t) => JSON.stringify([t.task, t.owner, t.due, t.repeat, t.done]);
async function finish(t, done) {
  if (finishing.has(t.id)) return;
  finishing.add(t.id);
  try { await (done ? endTask(t) : reopenTask(t)); } finally { finishing.delete(t.id); homeSoon(); }
}
async function endTask(t) {
  const repeat = t.repeat;
  if (!repeat) { edit('actions', t, { done: 1 }); return; }
  let next;                                      // 다음 것이 생긴 뒤에 끝냄으로 바꾼다. 도중에 실패해도 반복이 사라지지 않게
  try {
    next = await create('actions', { meeting_id: 0, task: t.task, owner: t.owner, repeat, due: Repeat.next(repeat, t.due, ymd(new Date())) }, { after: t.id });
  } catch (e) { stale = !e.offline && !MOBILE; refresh(); toast(`끝냈다고 표시하지 못했습니다. ${e.offline ? '프로그램과 연결이 끊겼습니다' : e.message}`, null, null, 6000); if (route().page === 'home') homePage(); return; }
  edit('actions', t, { done: 1, repeat: '' });   // 반복은 다음 것이 물려받는다
  flush(`actions:${t.id}`);
  followed.set(t.id, { next, repeat, was: taskNow(next) });
  const off = Office.HOLIDAYS[next.due];
  toast(`끝냈습니다. 다음은 ${dayLabel(next.due)}까지${off ? `입니다. 쉬는 날(${off})이니 기한을 살펴보세요` : ''}`, '되돌리기', () => finish(t, false));
}
async function reopenTask(t) {
  const link = followed.get(t.id);
  followed.delete(t.id);
  if (!S.actions.includes(t)) { toast('이미 지운 할 일이라 되돌리지 않았습니다'); return; }
  // 이어서 생긴 것이 그대로일 때만 거두고 반복을 돌려준다. 고쳤거나 이미 끝냈으면 그대로 두고 이것만 다시 연다
  if (link && S.actions.includes(link.next) && taskNow(link.next) === link.was) {
    await flushAll();
    await api('delete', { table: 'actions', id: link.next.id, keep: false });
    S.actions = S.actions.filter((a) => a !== link.next);
    edit('actions', t, { done: 0, repeat: link.repeat });
  } else edit('actions', t, { done: 0 });
}
function openWeekly() {                          // 한 주에 끝낸 일·회의와 다음 주 할 일을 보고에 붙여 넣을 글로
  const today = ymd(new Date());
  let shift = 0, undated = false, made = '';
  const area = h('textarea', { class: 'input', rows: 16, 'aria-label': '주간 정리 글' });
  const chips = h('div', { class: 'chips', role: 'group', 'aria-label': '어느 주' });
  const draw = (focus) => {
    const mine = area.value;
    const edited = made && mine !== made;
    made = Weekly.text(S, Weekly.week(today, shift).start, today, { undated });
    area.value = made;
    fill(chips, [[0, '이번 주'], [-1, '지난주']].map(([n, label]) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(shift === n), onclick: () => { shift = n; draw(n); } }, label)));
    if (focus != null) chips.children[focus ? 1 : 0].focus();
    if (edited) toast('글을 새로 만들었습니다', '고친 글로 되돌리기', () => { area.value = mine; });
  };
  const extra = h('label', { class: 'check-line' }, h('input', { type: 'checkbox', onchange: (e) => { undated = e.target.checked; draw(); } }), '기한 없는 일도 넣기');
  const keep = async () => {
    const [title, ...rest] = area.value.trim().split('\n');
    try { const n = await create('notes', { title, body: rest.join('\n').trim() }); closeScrim(); go('notes', n.id); toast('메모로 저장했습니다'); } catch (e) { toast(`저장하지 못했습니다. ${e.message}`); }
  };
  openScrim(h('div', { class: 'dialog weekly', role: 'dialog', 'aria-modal': 'true', 'aria-label': '주간 정리' }, h('h2', null, '주간 정리'),
    h('p', { class: 'sub', style: 'margin:0' }, '완료로 표시한 일과 다음 주까지 할 일을 모았습니다. 여기서 고쳐도 할 일은 바뀌지 않습니다.'),
    h('div', { class: 'weekly-pick' }, chips, extra), area,
    h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: keep }, '메모로 저장'), h('span', { class: 'grow' }),
      h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '닫기'), h('button', { class: 'btn primary', type: 'button', onclick: () => copy(area.value, '주간 정리를') }, '복사'))));
  draw();
}
function openRemind() {
  const at = h('input', { type: 'time', class: 'input', value: S.settings.remind || '09:00', 'aria-label': '알릴 시각', style: 'width:auto' });
  const turn = async (value) => {
    let r;
    try { r = await api('remind', { at: value }); } catch (e) { toast(e.message, null, null, 7000); return; }
    S.settings.remind = value;
    closeScrim(); if (route().page === 'home') homePage();
    toast(!value ? '기한 알림을 껐습니다' : !r.daily ? '컴퓨터를 켤 때만 알립니다. 정한 시각의 알림은 이 PC 에서 막혀 있습니다' : !r.logon ? `날마다 ${value} 에 알립니다. 켤 때의 알림은 이 PC 에서 막혀 있습니다` : `컴퓨터를 켤 때와 ${value} 에 확인해 하루 한 번 알립니다`, null, null, 6000);
  };
  openScrim(h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '기한 알림' }, h('h2', null, '기한 알림'),
    h('p', { style: 'margin:0' }, '기한이 지났거나 오늘·내일까지인 할 일이 있으면 화면 오른쪽 아래에 알려 드립니다. 서무비서를 켜지 않아도 됩니다.'),
    h('p', { class: 'sub', style: 'margin:0' }, '컴퓨터를 켤 때와 아래 시각에 잠깐 확인하고, 하루에 한 번만 알립니다. 켜면 Windows 의 시작 프로그램과 작업 스케줄러에 등록되고, 끄면 지워집니다.'),
    h('label', { style: 'display:flex;gap:10px;align-items:center' }, '날마다', at),
    h('div', { class: 'dialog-foot' }, S.settings.remind ? h('button', { class: 'btn danger', type: 'button', onclick: () => turn('') }, '끄기') : null,
      h('button', { class: 'btn ghost', type: 'button', onclick: () => api('remind_test').then(() => toast('오른쪽 아래를 보세요. 나오지 않으면 Windows 설정의 알림과 집중 지원을 확인하세요', null, null, 8000)).catch((e) => toast(e.message)) }, '지금 띄워 보기'),
      h('span', { class: 'grow' }), h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '닫기'),
      h('button', { class: 'btn primary', type: 'button', onclick: () => (at.value ? turn(at.value) : at.focus()) }, S.settings.remind ? '시각 바꾸기' : '켜기'))));
}
function doneTasks() {                           // 직접 적은 일 중 끝낸 것 (회의에서 정한 일은 회의록에 남는다)
  const done = S.actions.filter((a) => a.done && !a.meeting_id);
  if (!done.length) return null;
  const clear = async () => {
    await flushAll();
    for (const a of done) await api('delete', { table: 'actions', id: a.id });
    S.actions = S.actions.filter((a) => !done.includes(a));
    render();
    toast(`끝낸 일 ${done.length}개를 지웠습니다`, '되돌리기', async () => {
      for (const a of done) await bringBack(a.uid).catch(() => create('actions', valuesOf(a)));      // 빈 할 일은 휴지통에 없다
      render();
    });
  };
  return h('details', { class: 'done-tasks' }, h('summary', null, `끝낸 일 ${done.length}개`), done.map((t) => ownTask(t, '')),
    h('button', { class: 'quiet', type: 'button', onclick: clear }, '끝낸 일 모두 지우기'));
}
function favoritesBlock() {
  const people = sorted.contacts().filter((c) => c.favorite).slice(0, 5);
  if (!people.length) return null;
  return h('section', { class: 'block' }, h('h2', null, '즐겨찾는 연락처'), people.map((c) => h('a', { class: 'row-link person', href: `#/contacts/${c.id}` }, avatar(c),
    h('span', { class: 'who' }, h('strong', null, c.name), h('span', { class: 'sub' }, `  ${[c.org, c.position].filter(Boolean).join(' ')}`)), h('span', { class: 'due' }, c.mobile || c.phone))));
}
// ====================================================================== 메모

const CAN_FLOAT = 'documentPictureInPicture' in window;
const noteView = () => S.settings.note_view ?? 'board';      // 고른 적이 없으면 포스트잇 판
const handFont = () => S.settings.note_font !== 'plain';
const fontSwitch = () => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(handFont()), title: '끄면 다른 화면과 같은 바른 글씨로 보입니다',
  onclick: () => { S.settings.note_font = handFont() ? 'plain' : 'hand'; setting('note_font', S.settings.note_font).catch(() => {}); render(); } }, '손글씨체');
const colorDots = (n, done) => h('span', { class: 'dots', role: 'group', 'aria-label': '종이 색' }, COLORS.map((c) => h('button', { class: 'dot', type: 'button', title: COLOR_NAMES[c], 'aria-label': COLOR_NAMES[c], 'aria-pressed': String(paperOf(n) === c), style: `background:var(--sticky-${c})`,
  onclick: (e) => { edit('notes', n, { color: c }); for (const b of e.currentTarget.parentNode.children) b.setAttribute('aria-pressed', String(b === e.currentTarget)); done(c); } })));
const noteViews = () => h('div', { class: 'chips', role: 'group', 'aria-label': '보는 방법' }, [['board', '포스트잇'], ['', '목록']].map(([key, label]) => h('button', { class: 'chip', type: 'button',
  'aria-pressed': String(noteView() === key), onclick: () => { S.settings.note_view = key; setting('note_view', key).catch(() => {}); go('notes'); } }, label)));
const noteTags = (view) => {
  const count = new Map();
  S.notes.forEach((n) => tagsOf(n).forEach((t) => count.set(t, (count.get(t) || 0) + 1)));
  if (view.tag && !count.has(view.tag)) view.tag = '';
  return [...count].sort((a, b) => b[1] - a[1]).slice(0, 8).map(([t]) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(view.tag === t), onclick: () => { view.tag = view.tag === t ? '' : t; render(); } }, `#${t}`));
};

// 포스트잇 판: 메모를 붙여 놓고 그 자리에서 고친다. 새 메모는 왼쪽 위 뭉치에서 한 장 떼어 쓴다
const BOARD_STEP = 60;
function noteBoard() {
  const view = V.notes;
  let limit = BOARD_STEP;
  const board = h('div', { class: `board ${handFont() ? 'hand' : ''}` });
  const add = async (color) => {
    view.q = ''; view.tag = '';
    const n = await create('notes', { color });
    if (route().page !== 'notes') return;
    noteBoard();
    const el = $(`.sticky[data-id="${n.id}"]`);
    el?.classList.add('fresh');
    el?.querySelector('textarea').focus();
  };
  const card = (n) => {
    const area = noteArea(n, { placeholder: '적어 두세요', 'aria-label': `${noteTitle(n)} 내용` });
    const el = h('div', { class: `sticky ${n.pinned ? 'pinned' : ''}`, 'data-id': n.id, style: `--paper:var(--sticky-${paperOf(n)});--tilt:${((n.id * 7) % 5 - 2) * 0.45}deg` },
      h('button', { class: 'sticky-pin', type: 'button', 'aria-pressed': String(!!n.pinned), 'aria-label': '맨 앞에 고정', title: n.pinned ? '고정 풀기' : '맨 앞에 고정', onclick: () => { edit('notes', n, { pinned: n.pinned ? 0 : 1 }); draw(); } }),
      n.title.trim() ? h('input', { class: 'sticky-title', value: n.title, 'aria-label': '제목', oninput: (e) => edit('notes', n, { title: e.target.value }) }) : null, area,
      h('div', { class: 'sticky-foot' }, h('span', { class: 'sticky-when' }, when(n.updated)),
        h('div', { class: 'sticky-tools' }, colorDots(n, (c) => el.style.setProperty('--paper', `var(--sticky-${c})`)), h('span', { class: 'grow' }),
          h('button', { class: 'link', type: 'button', title: '제목을 붙이고 넓게 고칩니다', onclick: () => go('notes', n.id) }, '크게'),
          CAN_FLOAT ? h('button', { class: 'link', type: 'button', title: '다른 창 위에 늘 떠 있는 작은 창으로 띄웁니다', onclick: () => floatNote(n) }, '띄우기') : null,
          h('button', { class: 'link', type: 'button', onclick: () => remove('notes', n, '메모를') }, '삭제'))));
    return el;
  };
  const pad = () => h('div', { class: 'sticky-pad' }, h('button', { class: 'sticky new', type: 'button', onclick: () => add('yellow') }, h('b', null, '새 메모'), h('span', null, '눌러서 한 장 떼기')),
    h('div', { class: 'pad-colors', role: 'group', 'aria-label': '다른 색으로 새 메모' }, COLORS.slice(1).map((c) => h('button', { type: 'button', title: `${COLOR_NAMES[c]} 포스트잇`, 'aria-label': `${COLOR_NAMES[c]} 새 메모`, style: `background:var(--sticky-${c})`, onclick: () => add(c) }))));
  // 길이가 다른 종이가 빈자리 없이 붙게 키만큼 칸을 준다
  const fit = new ResizeObserver((list) => { for (const { target } of list) target.style.gridRowEnd = `span ${Math.ceil((target.offsetHeight + 28) / 4)}`; });
  function draw() {
    fit.disconnect();
    const all = sorted.notes().filter((n) => (!view.tag || tagsOf(n).includes(view.tag)) && matches(textOf(n, ['title', 'body']), view.q));
    fill(board, ...[pad(), ...all.slice(0, limit).map(card)]);
    for (const el of board.children) fit.observe(el);
    more.hidden = all.length <= limit;
    more.textContent = `더 보기 (${all.length - limit}개 남음)`;
    none.hidden = !!all.length || !(view.q || view.tag);
  }
  const more = h('button', { class: 'btn', type: 'button', style: 'margin:18px auto 0', onclick: () => { limit += BOARD_STEP; draw(); } });
  const none = h('p', { class: 'empty' }, '찾는 것이 없습니다.');
  fill(main, h('div', { class: 'page', style: 'max-width:none' },
    h('div', { class: 'page-head' }, h('div', null, h('h1', null, h('span', { class: 'hl' }, '메모'))), h('div', { class: 'chips' }, fontSwitch(), noteViews())),
    h('div', { class: 'board-bar' }, h('input', { class: 'input filter', type: 'search', placeholder: '메모에서 찾기', 'aria-label': '메모에서 찾기', value: view.q, oninput: (e) => { view.q = e.target.value; limit = BOARD_STEP; draw(); } }),
      h('div', { class: 'chips' }, noteTags(view))),
    board, none, more));
  draw();
}
async function floatNote(n, done) {     // done: 고칠 때마다 부를 것              // 항상 위에 떠 있는 작은 창 (Edge·Chrome 의 문서 PIP)
  try {
    const win = await window.documentPictureInPicture.requestWindow({ width: 280, height: 240 });
    win.document.head.append(h('link', { rel: 'stylesheet', href: `${location.origin}/app.css` }));
    win.document.documentElement.dataset.theme = document.documentElement.dataset.theme || '';
    win.document.title = noteTitle(n);
    const area = noteArea(n, { placeholder: '적어 두세요', after: done });
    win.document.body.append(h('div', { class: `floating ${handFont() ? 'hand' : ''}`, style: `--paper:var(--sticky-${paperOf(n)})` }, n.title.trim() ? h('strong', null, n.title) : null, area));
    win.document.body.style.margin = '0';
    area.focus();
  } catch { toast('이 창에서는 띄울 수 없습니다'); }
}

function notesPage(id) {
  if (noteView() === 'board' && !id) return noteBoard();
  const view = V.notes;
  const visible = () => sorted.notes().filter((n) => (!view.tag || tagsOf(n).includes(view.tag)) && matches(textOf(n, ['title', 'body']), view.q));
  const current = S.notes.find((n) => n.id === id) || visible()[0];
  split({
    title: '메모', addLabel: '새 메모', view, placeholder: '메모에서 찾기', empty: '아직 메모가 없습니다',
    onAdd: async () => { view.q = ''; view.tag = ''; go('notes', (await create('notes', { color: 'yellow' })).id); requestAnimationFrame(() => $('.title-input')?.focus()); },
    head: h('div', { class: 'chips' }, noteViews(), fontSwitch()), chips: () => noteTags(view),
    items: () => visible().map((n) => h('a', { class: 'item noted', href: `#/notes/${n.id}`, 'aria-current': n === current ? 'true' : null },
      h('span', { class: 'mini', 'aria-hidden': 'true', style: `--paper:var(--sticky-${paperOf(n)})` }),
      h('div', { class: 't' }, h('span', null, highlight(noteTitle(n), view.q)), n.pinned ? h('span', { class: 'pin' }, '고정') : null),
      h('div', { class: 'd' }, n.title.trim() ? firstLine(n.body) : firstLine(n.body.split('\n').slice(1).join('\n'))),
      h('div', { class: 'm' }, when(n.updated)))),
    current,
    detail: (n, draw) => h('div', { class: `sheet note ${handFont() ? 'hand' : ''}`, style: `--paper:var(--sticky-${paperOf(n)})` },
      sheetBar(
        colorDots(n, (c) => { $('.sheet.note').style.setProperty('--paper', `var(--sticky-${c})`); draw(); }),
        h('button', { class: 'btn ghost', type: 'button', 'aria-pressed': String(!!n.pinned), onclick: () => { edit('notes', n, { pinned: n.pinned ? 0 : 1 }); render(); } }, n.pinned ? '고정됨' : '맨 위에 고정'),
        CAN_FLOAT ? h('button', { class: 'btn ghost', type: 'button', title: '다른 창 위에 늘 떠 있는 작은 쪽지로 띄웁니다', onclick: () => floatNote(n, draw) }, '항상 위에') : null,
        h('button', { class: 'btn ghost danger', type: 'button', onclick: () => remove('notes', n, '메모를') }, '삭제')),
      h('input', { class: 'title-input', placeholder: '제목', value: n.title, 'aria-label': '제목', oninput: (e) => { edit('notes', n, { title: e.target.value }); draw(); } }),
      noteArea(n, { class: 'body-input', placeholder: '내용을 적으세요. #태그 를 붙이면 왼쪽에서 모아 볼 수 있습니다.', 'aria-label': '내용', after: draw })),
  });
}

// ====================================================================== 연락처

const AVATAR_COLORS = ['#FFE08A', '#FFC9D4', '#BFEBC4', '#BFDcff', '#DCCBFF', '#FFD2B0'];
function avatar(c, big) {
  let sum = 0;
  for (const ch of c.name || '?') sum += ch.charCodeAt(0);
  return h('span', { class: `avatar ${big ? 'big' : ''}`, style: `background:${AVATAR_COLORS[sum % AVATAR_COLORS.length]}`, 'aria-hidden': 'true' }, (c.name || '?').trim().slice(0, 1) || '?');
}
function contactsPage(id) {
  const view = V.contacts;
  const keys = ['name', 'org', 'dept', 'position', 'mobile', 'phone', 'email', 'memo'];
  const visible = () => sorted.contacts().filter((c) => matches(textOf(c, keys), view.q));
  const current = S.contacts.find((c) => c.id === id) || visible()[0];
  const picker = h('input', { type: 'file', accept: '.csv,.vcf,.txt,text/csv,text/vcard', hidden: true, onchange: async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const data = await file.arrayBuffer();
    e.target.value = '';                         // 같은 파일을 고쳐서 다시 골라도 받도록
    try {
      const r = await api('import_contacts', null, data);
      S.contacts = r.contacts;
      toast(r.added ? `${r.added}명을 넣었습니다${r.skipped ? `. 이미 있는 ${r.skipped}명은 건너뛰었습니다` : ''}` : r.skipped ? `새로 넣을 연락처가 없습니다 (${r.skipped}명 모두 이미 있음)` : '파일에 연락처가 없습니다');
      render();
    } catch (err) { toast(err.message); }
  } });
  split({
    title: '연락처', addLabel: '새 연락처', view, placeholder: '이름·소속·전화번호·첫소리(ㅎㄱㄷ)', empty: '아직 연락처가 없습니다',
    onAdd: async () => { view.q = ''; go('contacts', (await create('contacts')).id); requestAnimationFrame(() => $('.title-input')?.focus()); },
    chips: () => [mergeChip(), mailChip(view.q.trim() ? visible() : [], (n) => `찾은 ${n}명 메일 주소 복사`, 2), h('button', { class: 'chip', type: 'button', title: '명함, 메일 서명, 메신저 글, 엑셀 표를 그대로 붙여 넣으면 나눠 담습니다', onclick: () => pasteContacts() }, '붙여넣기로 추가'),
      MOBILE ? null : h('button', { class: 'chip', type: 'button', title: '엑셀 CSV, 휴대전화·아웃룩·구글에서 내보낸 vCard(.vcf)', onclick: () => picker.click() }, '가져오기'),
      h('button', { class: 'chip', type: 'button', title: '엑셀에서 바로 열립니다', onclick: () => download('contacts.csv') }, '엑셀로 내보내기'),
      MOBILE ? null : h('button', { class: 'chip', type: 'button', title: '서무비서의 엑셀 메뉴에서 바로 엽니다', onclick: () => contactsToExcel().catch((e) => toast(e.message)) }, '엑셀 메뉴에서 열기'),
      h('button', { class: 'chip', type: 'button', title: '휴대전화·아웃룩·구글 주소록에 넣을 수 있는 vCard(.vcf)', onclick: () => download('contacts.vcf') }, '휴대폰 주소록으로 내보내기'), picker],
    items: () => {
      const rows = [];
      let group = null;
      for (const c of visible()) {
        const first = chosung((c.name || '').trim().slice(0, 1)).toUpperCase();
        const g = c.favorite ? '즐겨찾기' : (first || '이름 없음');
        if (g !== group) rows.push(h('div', { class: 'group' }, group = g));
        rows.push(h('a', { class: 'item person', href: `#/contacts/${c.id}`, 'aria-current': c === current ? 'true' : null }, avatar(c),
          h('span', { class: 'who' }, h('div', { class: 't' }, h('span', null, highlight(c.name || '이름 없음', view.q))),
            h('div', { class: 'd', style: '-webkit-line-clamp:1' }, [c.mobile || c.phone, [c.org, c.dept, c.position].filter(Boolean).join(' ')].filter(Boolean).join(' · ') || c.email))));
      }
      return rows;
    },
    current,
    detail: (c, draw) => {
      const text = (key, label, opts = {}) => {
        const input = h('input', { type: opts.type || 'text', value: c[key], autocomplete: 'off', inputmode: opts.inputmode, oninput: (e) => { edit('contacts', c, { [key]: e.target.value }); draw(); } });
        if (opts.phone) input.addEventListener('blur', () => { const f = formatPhone(input.value); if (f !== input.value) { input.value = f; edit('contacts', c, { [key]: f }); draw(); } });
        const wrap = opts.copy ? h('div', { class: 'with-copy' }, input, h('button', { type: 'button', tabindex: -1, onclick: () => (input.value.trim() ? copy(input.value.trim(), label + '를') : toast('비어 있습니다')) }, '복사')) : input;
        return field(label, wrap, opts.cls);
      };
      const head = h('div', { class: 'person' }, avatar(c, true),
        h('input', { class: 'title-input', placeholder: '이름', value: c.name, 'aria-label': '이름', oninput: (e) => { edit('contacts', c, { name: e.target.value }); draw(); head.firstChild.replaceWith(avatar(c, true)); } }));
      return h('div', { class: 'sheet' },
        sheetBar(
          h('button', { class: 'btn ghost', type: 'button', 'aria-pressed': String(!!c.favorite), onclick: () => { edit('contacts', c, { favorite: c.favorite ? 0 : 1 }); render(); } }, c.favorite ? '★ 즐겨찾는 사람' : '☆ 즐겨찾기'),
          h('button', { class: 'btn ghost', type: 'button', onclick: () => (c.email.trim() ? (location.href = `mailto:${c.email.trim()}`) : toast('이메일 주소가 비어 있습니다')) }, '메일 쓰기'),
          h('button', { class: 'btn ghost danger', type: 'button', onclick: () => remove('contacts', c, '연락처를') }, '삭제')),
        head,
        h('div', { class: 'grid2' }, text('org', '소속'), text('dept', '부서'), text('position', '직위'),
          MOBILE ? h('span') : h('div', { class: 'field field-action' }, h('button', { class: 'btn', type: 'button', title: '소속 회사의 휴·폐업 상태와 대표자·주소를 찾습니다', onclick: () => { if (!c.org.trim()) { toast('소속이 비어 있습니다'); return; } V.company.text = c.org.trim(); V.company.result = null; go('company'); } }, '이 회사 조회')),
          text('mobile', '휴대전화', { phone: true, copy: true, inputmode: 'tel' }), text('phone', '사무실 전화', { phone: true, copy: true, inputmode: 'tel' }),
          text('email', '이메일', { copy: true, cls: 'wide', inputmode: 'email' }),
          field('메모', growing(h('textarea', { rows: 3, value: c.memo, placeholder: '만난 자리, 담당 업무, 기억할 것', oninput: (e) => { edit('contacts', c, { memo: e.target.value }); } })), 'wide')));
    },
  });
}

// 여러 사람의 메일 주소를 받는 사람 칸에 붙여 넣기 좋게 (아웃룩·웹메일 모두 ; 로 나눈 주소를 받는다)
function mailChip(people, label, least = 1) {
  const list = [...new Set(people.map(People.mailOf).filter(Boolean))], none = people.filter((c) => !People.mailOf(c)).length;
  return list.length < least ? null : h('button', { class: 'chip', type: 'button', 'data-mails': list.length, title: `메일의 받는 사람 칸에 붙여 넣으세요${none ? `. ${none}명은 메일 주소가 없습니다` : ''}`,
    onclick: () => copy(list.join('; '), `${none ? `주소가 없는 ${none}명을 빼고 ` : ''}${people.filter(People.mailOf).slice(0, 3).map((c) => c.name.trim() || People.mailOf(c)).join(', ')}${list.length > 3 ? ` 외 ${list.length - 3}명` : ''}의 메일 주소를`) }, label(list.length));
}
function mergeChip() {                           // 여러 번 가져와 같은 사람이 겹쳤을 때만 나온다
  const n = People.twins(S.contacts).reduce((sum, g) => sum + g.rest.length, 0);
  return n ? h('button', { class: 'chip', id: 'merge', type: 'button', title: '같은 사람으로 보이는 연락처를 하나로 합칩니다', onclick: () => mergeContacts() }, `겹치는 연락처 ${n}개`) : null;
}
async function mergeContacts() {
  if ($('.scrim')) return;
  await flushAll();
  const groups = People.twins(S.contacts).map((g) => ({ ...g, on: g.sure }));
  if (!groups.length) { toast('겹치는 연락처가 없습니다'); return; }
  groups.sort((a, b) => b.sure - a.sure);
  const labels = Object.fromEntries([...PEOPLE_FIELDS, ['memo', '메모'], ['favorite', '즐겨찾기']]);
  const line = (c) => [[c.org, c.dept, c.position].filter(Boolean).join(' '), c.mobile, c.phone, c.email].filter(Boolean).join(' · ') || firstLine(c.memo || '', '이름만 있음');
  const button = h('button', { class: 'btn primary', type: 'button', onclick: save });
  const count = () => { const n = groups.filter((g) => g.on).length; button.textContent = n ? `${n}명 합치기` : '합칠 사람 없음'; button.disabled = !n; };
  async function save() {
    button.disabled = true;
    const done = [];
    let failed = '';
    try {
      for (const g of groups.filter((x) => x.on)) {
        const step = { g, before: Object.fromEntries(Object.keys(g.values).map((k) => [k, g.keep[k]])), gone: [] };
        done.push(step);
        if (Object.keys(g.values).length) { edit('contacts', g.keep, g.values); await flushAll(); }      // 옮겨 적은 것이 저장된 뒤에 지운다
        for (const c of g.rest) { await api('delete', { table: 'contacts', id: c.id }); step.gone.push(c); S.contacts = S.contacts.filter((x) => x !== c); }
      }
    } catch (e) { failed = e.message || '저장하지 못했습니다.'; }
    closeScrim();
    const n = done.reduce((sum, d) => sum + d.gone.length, 0);
    if (n) go('contacts', done[0].g.keep.id);
    render();
    if (failed) toast(`나머지는 합치지 못했습니다. ${failed}`, null, null, 7000);
    if (n) toast(`${done.filter((d) => d.gone.length).length}명을 하나씩으로 합쳤습니다`, '되돌리기', async () => {
      for (const d of done) { for (const c of d.gone) await bringBack(c.uid).catch(() => create('contacts', valuesOf(c))); if (Object.keys(d.before).length) edit('contacts', d.g.keep, d.before); }
      await flushAll();
      render();
    }, 10000);
  }
  const row = (g) => {
    const more = Object.keys(g.values).map((k) => labels[k]);
    const el = h('li', { class: `people-row merge-row ${g.on ? '' : 'off'}` },
      h('input', { type: 'checkbox', class: 'check', checked: g.on, 'aria-label': `${g.keep.name || '이름 없음'} 합치기`, onchange: (e) => { g.on = e.target.checked; el.classList.toggle('off', !g.on); count(); } }),
      h('div', { class: 'people-body' }, h('strong', null, g.keep.name || '이름 없음'), g.sure ? null : h('span', { class: 'people-tag' }, '이름만 같음'),
        h('div', { class: 'merge-line' }, line(g.keep)), g.rest.map((c) => h('div', { class: 'merge-line from' }, `+ ${line(c)}`)),
        h('div', { class: 'sub' }, more.length ? `${more.join('·')}에 더합니다` : '새로 더할 내용은 없습니다')));
    return el;
  };
  openScrim(h('div', { class: 'palette dialog people-dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '겹치는 연락처 합치기' }, h('h2', null, '겹치는 연락처 합치기'),
    h('p', { class: 'sub' }, '맨 윗줄에 나머지를 합칩니다. 빈 칸만 채우고, 다른 번호나 메일은 메모에 적습니다. 합친 연락처는 30일 동안 ‘지운 항목’에 있습니다.'),
    h('ul', { class: 'people-list' }, groups.map(row)),
    h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '닫기'), button)));
  count();
  (button.disabled ? $('.people-dialog .check') : button).focus();
}

// 붙여 넣은 글에서 연락처를 뽑아 확인하고 넣는다 (읽는 규칙은 people.js)
const PEOPLE_FIELDS = [['name', '이름'], ['org', '소속'], ['dept', '부서'], ['position', '직위'], ['mobile', '휴대전화'], ['phone', '사무실 전화'], ['email', '이메일']];
let pasted = '';                                 // 창을 실수로 닫아도 붙여 넣은 글이 남게 (넣고 나면 지운다)
function pasteContacts() {
  if ($('.scrim')) return;
  let text = pasted;
  const box = h('div', { class: 'palette dialog people-dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '붙여넣기로 연락처 추가', 'data-keep': '1' });      // 바깥을 눌러도 닫지 않는다: 고치던 것이 사라지지 않게
  const foot = (...kids) => h('div', { class: 'dialog-foot' }, ...kids);
  function ask() {
    const area = h('textarea', { class: 'input', rows: 11, 'aria-label': '연락처가 든 글', spellcheck: 'false', oninput: (e) => { pasted = e.target.value; },
      placeholder: '예)\n홍길동 과장 / 한국상사 총무팀 / 010-1234-5678 / hong@example.com\n\n김영희 대리\n대한물산 영업부\nT. 02-123-4567  M. 010-9876-5432',
      onkeydown: (e) => { if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); read(); } } });
    area.value = text;
    const read = () => {
      text = area.value;
      if (!text.trim()) { toast('연락처가 든 글을 붙여 넣으세요'); area.focus(); return; }
      const r = People.parse(text);
      if (!r.people.length) { toast('이름이나 전화번호, 이메일을 찾지 못했습니다'); area.focus(); return; }
      check(r);
    };
    fill(box, h('h2', null, '붙여넣기로 연락처 추가'),
      h('p', { class: 'sub', style: 'margin:0' }, '명함, 메일 서명, 메신저 글, 엑셀 표를 그대로 붙여 넣으세요. 여러 명이어도 됩니다. 글은 이 ', MOBILE ? '기기' : 'PC', ' 밖으로 보내지 않습니다.'),
      area, foot(h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '취소'), h('button', { class: 'btn primary', type: 'button', onclick: read }, '정리하기')));
    area.focus();
  }
  function check({ people, left }) {
    const rows = people.map((p) => {
      const row = { rec: { ...p, mobile: formatPhone(p.mobile), phone: formatPhone(p.phone) }, apart: false, on: true };
      row.state = h('div', { class: 'people-state' });
      row.check = h('input', { type: 'checkbox', class: 'check', 'aria-label': '이 사람 넣기', onchange: () => { row.on = row.check.checked; row.touched = true; row.el.classList.toggle('off', !row.on); count(); } });
      const input = (key, label) => h('label', { class: `people-field f-${key}` }, h('span', null, label),
        h('input', { class: 'input', type: 'text', value: row.rec[key], autocomplete: 'off', oninput: (e) => { row.rec[key] = e.target.value; judge(row); } }));
      const memo = h('textarea', { class: 'input', rows: Math.min(4, (row.rec.memo.match(/\n/g) || []).length + 1), oninput: (e) => { row.rec.memo = e.target.value; judge(row); } });
      memo.value = row.rec.memo;
      row.el = h('li', { class: 'people-row' }, row.check, h('div', { class: 'people-body' }, row.state,
        h('div', { class: 'people-grid' }, PEOPLE_FIELDS.map(([k, label]) => input(k, label)), row.rec.memo ? h('label', { class: 'people-field f-memo' }, h('span', null, '메모'), memo) : null)));
      return row;
    });
    const button = h('button', { class: 'btn primary', type: 'button', onclick: save });
    const count = () => { const n = rows.filter((r) => r.on).length; button.textContent = n ? `${n}명 넣기` : '넣을 사람 없음'; button.disabled = !n; };
    function judge(row) {                        // 이미 있는 사람인지, 무엇이 비었는지 살핀다
      const rec = row.rec, old = row.apart ? null : S.contacts.find((c) => People.samePerson(c, rec));
      row.old = old;
      row.fill = old ? People.fill(old, rec) : null;
      const news = row.fill ? Object.keys(row.fill) : [];
      if (!row.touched) row.on = old ? news.length > 0 : !!(rec.mobile || rec.phone || rec.email || rec.org || rec.dept || rec.position);      // 이름만 있는 것은 골라야 넣는다
      row.check.checked = row.on;
      row.el?.classList.toggle('off', !row.on);
      const labels = Object.fromEntries([...PEOPLE_FIELDS, ['memo', '메모']]);
      fill(row.state, ...[
        old ? h('span', { class: 'people-tag' }, '이미 있음') : null,
        old ? h('span', null, news.length ? `${old.name || '이름 없음'}의 ${news.map((k) => labels[k]).join('·')}에 더합니다. 적혀 있던 것은 바꾸지 않습니다.` : '새로 더할 내용이 없습니다.') : null,
        old ? h('button', { class: 'linkish', type: 'button', onclick: () => { row.apart = true; row.on = true; row.touched = true; judge(row); row.check.focus(); } }, '따로 넣기') : null,
        !old && !rec.name.trim() ? h('span', { class: 'people-warn' }, '이름을 찾지 못했습니다. 적어 주세요.') : null,
      ].filter(Boolean));
      count();
    }
    async function save() {
      button.disabled = true;
      const made = [], filled = [];
      const work = rows.filter((r) => r.on);
      let failed = '';
      try {
        await flushAll();
        for (const r of work) {
          if (r.old) {
            const news = People.fill(r.old, r.rec);      // 앞줄에서 이미 채웠을 수 있어 다시 본다
            const before = Object.fromEntries(Object.keys(news).map((k) => [k, r.old[k]]));
            if (Object.keys(news).length) { edit('contacts', r.old, news); filled.push([r.old, before]); }
          } else made.push(await create('contacts', Object.fromEntries(People.FIELDS.map((k) => [k, (k === 'mobile' || k === 'phone' ? formatPhone(r.rec[k]) : r.rec[k]).trim()]))));
        }
        await flushAll();
      } catch (e) { failed = e.message || '저장하지 못했습니다.'; }
      if (!failed) pasted = '';
      closeScrim();
      V.contacts.q = '';
      const first = made[0] || filled[0]?.[0];
      if (first) go('contacts', first.id);
      render();
      const done = [made.length && `${made.length}명을 넣었습니다`, filled.length && `${filled.length}명의 빈 곳을 채웠습니다`].filter(Boolean).join('. ');
      if (failed) toast(`${done ? `${done}. ` : ''}나머지는 넣지 못했습니다. ${failed}`, null, null, 7000);
      if (!failed || done) toast(failed ? '넣은 것을 되돌릴 수 있습니다' : done, '되돌리기', async () => {
        for (const c of made) await api('delete', { table: 'contacts', id: c.id, keep: false });
        S.contacts = S.contacts.filter((c) => !made.includes(c));
        for (const [c, before] of filled.reverse()) edit('contacts', c, before);
        await flushAll();
        render();
      }, 10000);
    }
    fill(box, ...[h('h2', null, `${people.length}명을 찾았습니다`),
      h('p', { class: 'sub', style: 'margin:0' }, '잘못 나눈 칸은 바로 고칠 수 있습니다. 넣지 않을 사람은 표시를 끄세요.'),
      h('ul', { class: 'people-list' }, rows.map((r) => r.el)),
      left.length ? h('details', { class: 'people-left' }, h('summary', null, `연락처로 보지 않은 글 ${left.length}줄`), h('pre', null, left.join('\n'))) : null,
      foot(h('button', { class: 'btn', type: 'button', onclick: ask }, '돌아가기'), h('span', { class: 'grow' }), button)].filter(Boolean));
    rows.forEach(judge);
    button.disabled ? box.querySelector('input').focus() : button.focus();
  }
  openScrim(box);
  ask();
}

// ====================================================================== 지난 회의록
// 메뉴는 없앴다. 전에 적어 둔 회의록은 통합 검색과 할 일의 링크로 열어 보고, 고치고, 지운다. 새로 만들지는 않는다

function meetingsPage(id) {
  const view = V.meetings;
  const todoOf = (m) => S.actions.filter((a) => a.meeting_id === m.id);
  const visible = () => sorted.meetings().filter((m) => matches(`${textOf(m, ['title', 'date', 'place', 'attendees', 'agenda', 'content', 'decisions'])} ${todoOf(m).map((a) => `${a.task} ${a.owner}`).join(' ')}`, view.q));
  const current = S.meetings.find((m) => m.id === id) || visible()[0];
  split({
    title: '지난 회의록', view, placeholder: '회의 이름·내용·담당자', empty: '남은 회의록이 없습니다',
    items: () => visible().map((m) => {
      const left = todoOf(m).filter((a) => !a.done).length;
      return h('a', { class: 'item', href: `#/meetings/${m.id}`, 'aria-current': m === current ? 'true' : null },
        h('div', { class: 't' }, h('span', null, highlight(m.title || '제목 없는 회의', view.q))),
        h('div', { class: 'm' }, h('span', { class: 'when' }, dayLabel(m.date)), inkPagesOf(m.id) ? h('span', null, `✎ ${inkPagesOf(m.id)}쪽`) : null, left ? h('span', null, `남은 일 ${left}`) : null));
    }),
    current,
    detail: (m, draw) => {
      const area = (key, label, placeholder) => field(label, growing(h('textarea', { rows: 2, value: m[key], placeholder, oninput: (e) => edit('meetings', m, { [key]: e.target.value }) })));
      const todo = h('div', { class: 'todo' });
      const drawTodo = () => {
        fill(todo, ...todoOf(m).map((a) => {
          const row = h('div', { class: `todo-row ${a.done ? 'done' : ''}` },
            h('input', { type: 'checkbox', class: 'check', checked: !!a.done, 'aria-label': '완료', onchange: (e) => { edit('actions', a, { done: e.target.checked ? 1 : 0 }); row.classList.toggle('done', e.target.checked); draw(); } }),
            h('input', { type: 'text', class: 'task', value: a.task, 'aria-label': '할 일', oninput: (e) => edit('actions', a, { task: e.target.value }) }),
            h('input', { type: 'text', value: a.owner, placeholder: '담당', 'aria-label': '담당', list: 'people', oninput: (e) => edit('actions', a, { owner: e.target.value }) }),
            h('input', { type: /^(\d{4}-\d\d-\d\d)?$/.test(a.due) ? 'date' : 'text', value: a.due, 'aria-label': '기한', oninput: (e) => edit('actions', a, { due: e.target.value }) }),
            h('button', { class: 'del', type: 'button', 'aria-label': '할 일 지우기', onclick: () => remove('actions', a, '할 일을') }, '✕'));
          return row;
        }));
      };
      drawTodo();
      const adder = h('input', { class: 'input', placeholder: '할 일을 적고 Enter. ‘12/24까지’처럼 적으면 기한이 됩니다', 'aria-label': '새 할 일', onkeydown: async (e) => {
        if (e.key !== 'Enter' || e.isComposing || !adder.value.trim()) return;
        const task = adder.value.trim();
        if (adder.disabled) return;
        adder.disabled = true;                   // 저장된 뒤에 비운다. 실패하면 적은 글이 남는다
        const t = Repeat.until(task, ymd(new Date()));
        try {
          const made = await create('actions', { meeting_id: m.id, ...t });
          adder.value = '';
          if (t.due) toast(`${dayLabel(t.due)}까지로 넣었습니다`, '적은 그대로 두기', () => { edit('actions', made, { task, due: '' }); drawTodo(); draw(); });
        } finally { adder.disabled = false; adder.focus(); }
        drawTodo(); draw();
      } });
      const mails = h('div', { class: 'attendee-mails' }), drawMails = () => fill(mails, mailChip(People.named(S.contacts, m.attendees), (n) => `참석자 ${n}명 메일 주소 복사`));
      drawMails();
      const local = /^\d{4}-\d\d-\d\d \d\d:\d\d/.test(m.date) ? m.date.slice(0, 16).replace(' ', 'T') : '';
      return h('div', { class: 'sheet' },
        sheetBar(
          h('button', { class: 'btn', type: 'button', title: '적은 글과 손글씨를 안건·결정 사항·할 일로 나눕니다', onclick: () => openOrganize(m) }, '정리하기'),
          h('button', { class: 'btn ghost', type: 'button', onclick: async () => { await flushAll(); copy((await api('meeting_text', { id: m.id })).text, '회의록을'); } }, '글로 복사'),
          h('button', { class: 'btn ghost', type: 'button', title: '인쇄하거나, 인쇄 창에서 ‘PDF로 저장’을 고르면 PDF 파일이 됩니다', onclick: () => printMeeting(m) }, '인쇄·PDF'),
          MOBILE ? null : h('button', { class: 'btn ghost', type: 'button', title: '회의록 서식에 채운 한글(hwpx) 문서를 만들어 엽니다', onclick: (e) => meetingDoc(m, e.currentTarget) }, '한글로 저장'),
          h('button', { class: 'btn ghost danger', type: 'button', onclick: () => remove('meetings', m, '회의록을') }, '삭제')),
        h('input', { class: 'title-input', placeholder: '회의 이름', value: m.title, 'aria-label': '회의 이름', oninput: (e) => { edit('meetings', m, { title: e.target.value }); draw(); } }),
        h('div', { class: 'grid2' },
          field('일시', h('input', { type: 'datetime-local', value: local, oninput: (e) => { edit('meetings', m, { date: e.target.value.replace('T', ' ') }); draw(); } })),
          field('장소', h('input', { type: 'text', value: m.place, oninput: (e) => edit('meetings', m, { place: e.target.value }) })),
          field('참석자', h('input', { type: 'text', value: m.attendees, placeholder: '쉼표로 나눠 적기 (연락처의 이름을 골라 넣을 수 있습니다)', list: 'attendee-picks', autocomplete: 'off',
            oninput: (e) => { edit('meetings', m, { attendees: e.target.value }); attendeePicks(e.target.value); drawMails(); }, onfocus: (e) => attendeePicks(e.target.value) }), 'wide')),
        h('datalist', { id: 'attendee-picks' }), peopleList(), mails,
        h('div', { class: 'section-label' }, '손글씨 메모'), inkStrip(m),
        area('agenda', '안건', '무엇을 이야기하나요'), area('content', '회의 내용', '오간 이야기'), area('decisions', '결정 사항', '정해진 것'),
        h('div', { class: 'section-label' }, '할 일'), todo, adder);
    },
  });
}

// 연락처의 이름 (참석자·담당 칸에서 골라 넣는다)
const peopleNames = () => [...new Set(sorted.contacts().map((c) => c.name.trim()).filter(Boolean))];
const peopleList = () => h('datalist', { id: 'people' }, peopleNames().map((n) => h('option', { value: n })));
function attendeePicks(value) {                  // 쉼표 뒤에 이어 적을 이름을 고를 수 있게, 지금까지 적은 것 + 이름을 후보로 보여 준다
  const box = $('#attendee-picks');
  if (!box) return;
  const parts = value.split(',');
  const done = parts.slice(0, -1).map((p) => p.trim()).filter(Boolean);
  const head = done.length ? `${done.join(', ')}, ` : '';
  fill(box, ...peopleNames().filter((n) => !done.includes(n)).slice(0, 200).map((n) => h('option', { value: head + n })));
}

async function meetingDoc(m, button) {
  button.disabled = true;
  try {
    await flushAll();
    const r = await api('meeting_hwpx', { id: m.id });
    toast(r.opened ? '한글 문서로 저장했습니다. 부서와 작성자·확인자는 한글에서 적으세요' : '한글 문서로 저장했습니다. 여는 프로그램이 없어 열지 못했습니다', '폴더 열기', () => api('reveal', { path: r.path }).catch((e) => toast(e.message)), 8000);
  } catch (e) { toast(e.message, null, null, 6000); } finally { button.disabled = false; }
}
async function printMeeting(m) {                 // 인쇄용 종이 한 장을 따로 만들어 인쇄한다 (화면의 입력 칸은 인쇄하지 않는다)
  await flushAll();
  const inked = inkPagesOf(m.id) ? (await loadInk(m.id)).pages.filter((p) => p.length) : [];
  const section = (label, text) => (text.trim() ? h('section', null, h('h2', null, label), h('div', { class: 'pre' }, text.trim())) : null);
  const meta = [['일시', m.date], ['장소', m.place], ['참석자', m.attendees]].filter(([, v]) => v.trim());
  const todo = S.actions.filter((a) => a.meeting_id === m.id);
  const paper = h('article', { class: 'print-sheet' },
    h('h1', null, m.title || '회의록'),
    meta.length ? h('table', { class: 'meta' }, meta.map(([k, v]) => h('tr', null, h('th', null, k), h('td', null, v)))) : null,
    section('안건', m.agenda), section('회의 내용', m.content), section('결정 사항', m.decisions),
    inked.length ? h('section', { class: 'print-ink' }, h('h2', null, '손글씨 메모'), inked.map((pg) => h('img', { src: pageImage(pg, 1400), alt: '손글씨 쪽' }))) : null,
    todo.length ? h('section', null, h('h2', null, '할 일'), h('table', { class: 'todo-table' },
      h('tr', null, h('th', null, '할 일'), h('th', null, '담당'), h('th', null, '기한'), h('th', null, '완료')),
      todo.map((a) => h('tr', null, h('td', null, a.task), h('td', null, a.owner), h('td', null, a.due), h('td', null, a.done ? '완료' : ''))))) : null);
  $('#print')?.remove();
  document.body.append(h('div', { id: 'print' }, paper));
  const title = document.title;
  document.title = `회의록_${(m.date || '').slice(0, 10)}_${m.title || ''}`.replace(/[\\/:*?"<>|]/g, ' ').trim();     // PDF로 저장할 때 파일 이름이 된다
  window.addEventListener('afterprint', () => { document.title = title; $('#print')?.remove(); }, { once: true });
  await Promise.all([...$('#print').querySelectorAll('img')].map((i) => i.decode().catch(() => {})));
  window.print();
}

let menuCloser = null;
function openMenu(anchor, entries) {
  closeLayer();
  const box = anchor.getBoundingClientRect();
  const menu = h('div', { class: 'menu', role: 'menu', style: `left:${box.left}px;top:${box.bottom + 6}px`, onkeydown: (e) => {
    const step = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (!step) return;
    e.preventDefault();
    const items = [...menu.children];
    items[(items.indexOf(document.activeElement) + step + items.length) % items.length].focus();
  } },
    entries.map((e) => h('button', { type: 'button', role: 'menuitem', onclick: () => { closeLayer(); e.run(); } }, e.label, e.hint ? h('small', null, e.hint) : null)));
  $('#layer').append(menu);
  const room = innerWidth - menu.offsetWidth - 8;              // 좁은 화면에서 오른쪽 끝을 넘지 않게
  if (box.left > room) menu.style.left = `${Math.max(8, room)}px`;
  if (box.bottom + 6 + menu.offsetHeight > innerHeight - 8 && box.top - 6 - menu.offsetHeight > 8) menu.style.top = `${box.top - 6 - menu.offsetHeight}px`;
  menu.firstChild.focus();
  const closer = menuCloser = () => { if (menu.isConnected) { closeLayer(); anchor.focus?.(); } };
  setTimeout(() => { if (menu.isConnected) document.addEventListener('click', closer, { once: true }); });
}
function closeLayer() {
  if (menuCloser) { document.removeEventListener('click', menuCloser); menuCloser = null; }
  $('#layer').replaceChildren();
}
// 화면을 덮는 창(통합 검색, 폴더 고르기, 되살리기): 열면 그 안에서만 Tab 이 돌고, 닫으면 열기 전 자리로 돌아간다
function openScrim(box) {
  const opener = document.activeElement;
  const scrim = h('div', { class: 'scrim', onclick: (e) => { if (e.target === scrim && !box.dataset.keep) closeScrim(); }, onkeydown: (e) => {
    if (e.key !== 'Tab') return;
    const stops = [...scrim.querySelectorAll('button:not([disabled]), input, textarea, select, a[href]')];
    if (!stops.length) return;
    const first = stops[0], last = stops.at(-1);
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  } }, box);
  scrim.opener = opener;
  $('#layer').append(scrim);
  queueMicrotask(() => {                         // 부른 쪽이 고르지 않았으면 첫 자리에 초점을 둔다. 자판만으로도 이어 쓸 수 있게
    if (scrim.isConnected && !scrim.contains(document.activeElement)) scrim.querySelector('input:not([type=file]), textarea, select, button:not([disabled])')?.focus();
  });
  return scrim;
}
function closeScrim() {
  const scrim = [...document.querySelectorAll('.scrim')].at(-1);      // 겹쳐 열렸으면 맨 위의 것
  if (!scrim) return false;
  scrim.remove();
  if (scrim.opener?.isConnected) scrim.opener.focus();
  return true;
}

// ====================================================================== 기업조회 (PC 에서만)

const bizNo = (n) => (n.length === 10 ? `${n.slice(0, 3)}-${n.slice(3, 5)}-${n.slice(5)}` : n);
const corpNo = (n) => (n.length === 13 ? `${n.slice(0, 6)}-${n.slice(6)}` : n);
function companyText(c) {                        // 복사하거나 연락처 메모에 넣을 글
  const state = c.state && `${c.state}${c.closed ? ` (${c.closed})` : ''}`;
  return [['상호', c.name], ['대표자', c.ceo], ['사업자등록번호', bizNo(c.bzno)], ['상태', state && `${state}, ${ymd(new Date())} 조회`], ['과세 유형', c.tax], ['법인등록번호', corpNo(c.crno)],
    ['주소', c.address], ['전화', c.phone], ['홈페이지', c.homepage], ['설립일', c.founded], ['업종', c.business], ['시장', c.market], ['직원 수', c.staff && `${Number(c.staff).toLocaleString()}명`]]
    .filter(([, v]) => v).map(([k, v]) => `${k}: ${v}`).join('\n');
}
async function companySetup(why = '', then = null) {       // why: 조회하다 막혀 뜬 안내. then: 저장한 뒤 이어서 할 일
  const { has_key: has } = await api('company_status');
  const key = h('input', { type: 'password', class: 'input', autocomplete: 'off', placeholder: has ? '저장된 키가 있습니다. 바꾸려면 새로 붙여 넣으세요' : '일반 인증키 붙여 넣기' });
  const save = async (value) => {
    try { const r = await api('company_key', { key: value }); closeScrim(); toast(r.has_key ? '인증키를 저장했습니다' : '인증키를 지웠습니다'); if (r.has_key && then && route().page === 'company') then(); else if (route().page === 'company') companyPage(); } catch (e) { toast(e.message); }
  };
  const page = (which, label) => h('button', { class: 'linkish', type: 'button', onclick: () => api('company_page', { which }) }, label);
  openScrim(h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': why ? '공공데이터포털 인증키 안내' : '기업조회 설정' }, h('h2', null, why ? '공공데이터포털 인증키가 필요합니다' : '기업조회 설정'),
    why ? h('p', { class: 'key-why', role: 'alert' }, why) : null,
    h('p', { class: 'sub', style: 'margin:0' }, '국세청·금융위원회 자료는 공공데이터포털에서 받은 개인 인증키가 있어야 조회됩니다. 무료이고, 키 하나로 두 자료를 쓰며, 처음 한 번만 하면 됩니다.'),
    h('ol', { class: 'company-steps' },
      h('li', null, '공공데이터포털에 가입하고 두 자료에서 ‘활용신청’을 누릅니다: ', page('status', '국세청 사업자 상태조회'), ', ', page('outline', '금융위원회 기업기본정보')),
      h('li', null, '포털의 마이페이지에서 ‘일반 인증키’를 복사합니다. 두 자료의 키는 같습니다.'),
      h('li', null, '아래에 붙여 넣고 저장합니다. 방금 신청한 키는 쓸 수 있을 때까지 시간이 걸릴 수 있습니다.')),
    h('label', { class: 'field' }, h('span', null, '일반 인증키'), key),
    h('p', { class: 'fine', style: 'margin:0' }, '키는 이 PC 에만 따로 저장하며 백업·옮기기 파일에는 들어가지 않습니다.'),
    h('div', { class: 'dialog-foot' }, has ? h('button', { class: 'btn ghost danger', type: 'button', onclick: () => save('') }, '키 지우기') : null, h('span', { class: 'grow' }),
      h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '닫기'),
      h('button', { class: 'btn primary', type: 'button', onclick: () => (key.value.trim() ? save(key.value) : key.focus()) }, then ? '저장하고 조회' : '저장'))));
  key.focus();
}
function companyPage() {
  const view = V.company;
  const input = h('textarea', { rows: 1, value: view.text, placeholder: '상호 또는 사업자등록번호', 'aria-label': '상호 또는 사업자등록번호', oninput: (e) => { view.text = e.target.value; } });
  const go = h('button', { class: 'btn primary', type: 'button', disabled: view.running }, view.running ? '조회하는 중…' : '조회');
  const run = async () => {
    if (view.running) return;
    if (!view.text.trim()) { input.focus(); return; }
    view.running = true; view.error = ''; view.result = null; companyPage();   // 앞 회사의 결과를 새 결과로 잘못 보지 않게
    try { view.result = await api('company_lookup', { text: view.text }); } catch (e) { view.result = null; view.error = e.offline ? '프로그램과 연결이 끊겼습니다' : e.message; }
    view.running = false;
    if (route().page !== 'company') return;
    companyPage();
    const refused = [view.error, ...(view.result?.notes || [])].find((t) => /인증키가 맞지 않/.test(t || ''));
    if (view.result?.need_key) companySetup('저장된 인증키가 없어 조회하지 못했습니다. 아래 순서대로 받아 넣으면 하던 조회를 이어서 합니다.', again).catch((e) => toast(e.message));
    else if (refused) companySetup(refused, again).catch((e) => toast(e.message));
  };
  const again = () => { companyPage(); $('.biz-ask .btn.primary')?.click(); };
  go.addEventListener('click', run);
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); run(); } });
  const toContact = async (c) => {
    const known = S.contacts.find((x) => x.memo.includes(bizNo(c.bzno)) && c.bzno);
    if (known) { toast('이미 연락처에 있습니다', '보기', () => go2(known.id)); return; }
    const rec = await create('contacts', { name: c.ceo || c.name, org: c.name, position: c.ceo ? '대표' : '', phone: c.phone, memo: companyText(c) });
    toast('연락처에 넣었습니다', '보기', () => go2(rec.id));
  };
  const go2 = (id) => { location.hash = `#/contacts/${id}`; };
  const stateOf = (c) => (!c.valid ? h('span', { class: 'biz-state bad' }, '잘못된 번호') : c.state ? h('span', { class: `biz-state ${c.state === '계속사업자' ? 'good' : 'bad'}` }, c.state, c.closed ? ` ${c.closed}` : '') : c.bzno ? h('span', { class: 'biz-state' }, '상태 모름') : null);
  const row = (label, value, what) => (value ? [h('dt', null, label), h('dd', null, value, what ? h('button', { class: 'linkish', type: 'button', 'aria-label': `${label} 복사`, onclick: () => copy(value, what) }, '복사') : null)] : []);
  const card = (c) => h('article', { class: 'biz' },
    h('div', { class: 'biz-head' }, h('h2', null, c.name || bizNo(c.bzno)), stateOf(c)),
    h('dl', null, row('대표자', c.ceo), row('사업자등록번호', bizNo(c.bzno), '사업자등록번호를'), row('과세 유형', c.tax), row('법인등록번호', corpNo(c.crno), '법인등록번호를'), row('주소', c.address, '주소를'), row('전화', c.phone, '전화번호를'),
      row('홈페이지', c.homepage, '홈페이지 주소를'), row('설립일', c.founded), row('업종', c.business), row('시장', c.market), row('직원 수', c.staff && `${Number(c.staff).toLocaleString()}명`)),
    c.valid ? null : h('p', { class: 'sub', style: 'margin:0' }, '사업자등록번호의 검증 숫자가 맞지 않습니다. 잘못 적은 곳이 있는지 확인하세요.'),
    c.valid && !c.name && c.state && c.state !== '미등록' ? h('p', { class: 'sub', style: 'margin:0' }, '개인사업자이거나 기업정보에 없는 법인이라 상호·주소는 나오지 않습니다.') : null,
    h('div', { class: 'biz-foot' }, h('button', { class: 'btn', type: 'button', onclick: () => copy(companyText(c), '기업 정보를') }, '모두 복사'),
      c.name ? h('button', { class: 'btn', type: 'button', onclick: () => toContact(c) }, '연락처에 넣기') : null));
  const table = (items) => h('div', { class: 'biz-table' }, h('table', null, h('thead', null, h('tr', null, ['사업자등록번호', '상태', '과세 유형'].map((t) => h('th', { scope: 'col' }, t)))),
    h('tbody', null, items.map((c) => h('tr', null, h('td', null, bizNo(c.bzno)), h('td', null, stateOf(c)), h('td', null, c.tax))))),
    h('div', { class: 'biz-foot' }, h('button', { class: 'btn', type: 'button', onclick: () => copy(['사업자등록번호\t상태\t폐업일\t과세 유형', ...items.map((c) => [bizNo(c.bzno), c.valid ? c.state || '모름' : '잘못된 번호', c.closed, c.tax].join('\t'))].join('\n'), '표를') }, '표 복사 (엑셀에 붙여 넣기)')));
  const r = view.result, many = r && r.items.length > 1 && r.items.every((c) => !c.name);
  fill(main, h('div', { class: 'page' },
    h('div', { class: 'page-head' }, h('div', null, h('h1', null, h('span', { class: 'hl' }, '기업조회')),
      h('p', { class: 'sub', style: 'margin:6px 0 0' }, '거래처가 영업 중인지, 대표자와 주소가 맞는지 확인합니다. 번호를 여러 개 붙여 넣으면 한꺼번에 조회합니다.')),
      h('button', { class: 'btn ghost', type: 'button', onclick: () => companySetup() }, '설정')),
    h('div', { class: 'capture biz-ask' }, input, go),
    h('div', { 'aria-live': 'polite' },
      view.error ? h('p', { class: 'biz-note' }, view.error) : null,
      r ? [r.notes.map((n) => h('p', { class: 'biz-note' }, n)),
        r.need_key ? h('div', { class: 'keep-notice' }, h('strong', null, '조회하려면 인증키가 필요합니다'),
          h('p', null, r.items.length ? '번호의 짜임은 맞습니다. 영업 상태까지 보려면 공공데이터포털의 무료 인증키를 한 번 등록하세요.' : '공공데이터포털의 무료 인증키를 한 번 등록하면 됩니다.'), h('button', { class: 'btn primary', type: 'button', onclick: () => companySetup('', run) }, '인증키 등록')) : null,
        many ? table(r.items) : r.items.map(card),
        !r.items.length && !r.need_key ? h('p', { class: 'sub' }, '찾은 법인이 없습니다. 개인사업자는 상호로 찾을 수 없으니 사업자등록번호로 조회하세요.') : null] : null),
    h('p', { class: 'device-note' }, '조회를 누르면 적은 상호·번호만 공공데이터포털로 보냅니다. 상태는 국세청, 회사 개요는 금융위원회 자료이며 실제와 시차가 있을 수 있습니다.')));
  if (!view.running && !document.activeElement?.closest?.('.scrim')) { input.focus(); input.setSelectionRange(input.value.length, input.value.length); }
}

// ====================================================================== 파일 찾기

const EXT_KIND = { hwp: 'doc', hwpx: 'doc', doc: 'doc', docx: 'doc', txt: 'doc', md: 'doc', rtf: 'doc', xls: 'sheet', xlsx: 'sheet', xlsm: 'sheet', csv: 'sheet',
  ppt: 'slide', pptx: 'slide', pdf: 'pdf', png: 'img', jpg: 'img', jpeg: 'img', gif: 'img', bmp: 'img', webp: 'img', tif: 'img', tiff: 'img' };
const PERIODS = [['', '전체'], ['today', '오늘'], ['week', '1주일'], ['month', '1달'], ['year', '1년']];
const folders = () => (S.settings.file_folders || '').split('\n').filter(Boolean);
function size(n) { if (n < 1024) return `${n} B`; let v = n / 1024; for (const u of ['KB', 'MB']) { if (v < 1024) return `${v.toFixed(1)} ${u}`; v /= 1024; } return `${v.toFixed(1)} GB`; }

const jsonSetting = (key) => { try { const v = JSON.parse(S.settings[key] || '[]'); return Array.isArray(v) ? v : []; } catch { return []; } };
const asFile = (path) => { const cut = Math.max(path.lastIndexOf('\\'), path.lastIndexOf('/')); return { path, name: path.slice(cut + 1), folder: path.slice(0, cut) || path, where: '이름' }; };
let findTimer = null, findSeq = 0;

let closePreview = () => false;                 // 파일 찾기의 미리보기를 닫는다 (열려 있었으면 true)
function filesPage() {
  const view = V.files;
  if (view.dupes) return duplicatesPage();
  const status = h('p', { class: 'status', 'aria-live': 'polite' });
  view.redraw = () => { if (list.isConnected) draw(); };     // 화면을 떠났다 돌아와도 내용 찾기가 지금 화면을 그리도록
  const list = h('div', { class: 'files' });
  const sorts = h('div', { class: 'chips' });
  const types = h('div', { class: 'chips' });
  const button = h('button', { class: 'btn primary', type: 'button' });
  const input = h('input', { class: 'input', type: 'search', placeholder: '파일 이름 (예: 출장 보고서, ㅊㅈㅂㄱㅅ, *.hwp, 보고서 -임시)', value: view.text, 'aria-label': '찾을 말',
    oninput: (e) => { view.text = e.target.value; view.deep = []; view.picked?.clear(); view.limit = 200; clearTimeout(findTimer); findTimer = setTimeout(instant, 130); } });
  const idle = () => !view.text.trim() && view.type === '모든 파일' && !view.period;
  const pins = () => jsonSetting('file_pins');

  const open = (f) => api('open', { path: f.path }).then(() => setting('file_opened', JSON.stringify([f.path, ...jsonSetting('file_opened').filter((p) => p !== f.path)].slice(0, 8)))).catch((e) => toast(e.message));
  const picked = view.picked ||= new Set();
  const left = (fs) => {                         // 지웠거나 옮긴 파일들: 미리보기를 닫고 목록을 새로 그린다
    const gone = new Set(fs.map((f) => f.path));
    if (gone.has(view.preview)) closePreview();
    gone.forEach((p) => picked.delete(p));
    view.deep = view.deep.filter((x) => !gone.has(x.path));
    if (list.isConnected) { draw(); instant(); }
  };
  const renamed = async (f, path) => {
    const now = asFile(path), open = view.preview === f.path;
    for (const x of [...view.hits, ...view.deep]) if (x.path === f.path) Object.assign(x, { path, name: now.name });
    if (picked.delete(f.path)) picked.add(path);
    if (!list.isConnected) return;
    if (open) view.preview = path;
    draw();
    if (open) showPreview({ ...f, ...now });
    list.querySelector(`.file[data-path="${CSS.escape(path)}"]`)?.focus();
    instant();
  };
  const renamedMany = (pairs) => {                // [[전 경로, 새 경로]]
    const to = new Map(pairs), open = to.get(view.preview);
    for (const x of new Set([...view.hits, ...view.deep])) if (to.has(x.path)) { const p = to.get(x.path); Object.assign(x, { path: p, name: asFile(p).name }); }
    const on = [...picked].map((p) => to.get(p) || p);      // 서로 이름을 바꾼 것도 있으니 한꺼번에
    picked.clear(); on.forEach((p) => picked.add(p));
    if (open) closePreview();
    if (list.isConnected) { draw(); instant(); }
  };
  // 고르기: 누르면 하나, Ctrl 은 더하고 빼기, Shift 는 이어서
  const chosen = () => { const seen = new Set(); return (view.shown || []).filter((x) => picked.has(x.path) && !seen.has(x.path) && seen.add(x.path)); };
  function pick(f, e = {}) {
    const files = view.shown || [], from = files.findIndex((x) => x.path === view.anchor), to = files.findIndex((x) => x.path === f.path);
    if (e.shiftKey && from >= 0) { if (!e.ctrlKey) picked.clear(); files.slice(Math.min(from, to), Math.max(from, to) + 1).forEach((x) => picked.add(x.path)); }
    else {
      if (e.ctrlKey || e.metaKey) { if (!picked.delete(f.path)) picked.add(f.path); } else { picked.clear(); picked.add(f.path); }
      view.anchor = f.path;
    }
    mark();
  }
  const together = (f) => { if (!picked.has(f.path)) pick(f); return chosen(); };       // 고른 것 가운데 하나를 잡으면 고른 것 모두
  let slow = null;                               // 고른 파일의 이름을 한 번 더 누르면 (두 번 누르기가 아니면) 이름 바꾸기
  const pin = async (f) => { await setting('file_pins', JSON.stringify(pins().includes(f.path) ? pins().filter((p) => p !== f.path) : [f.path, ...pins()].slice(0, 30))); draw(); };
  const menuFor = (box, f, x, y) => {
    const fs = together(f), one = fs.length === 1;
    fileMenu(x, y, [
      one ? { label: '열기', key: 'Enter', run: () => open(f) } : null, one ? { label: '폴더에서 보기', run: () => api('reveal', { path: f.path }).catch((e) => toast(e.message)) } : null, one ? null : undefined,
      one ? { label: '이름 바꾸기', key: 'F2', run: () => renameFile(box, f, renamed) } : { label: '이름 한꺼번에 바꾸기', key: 'F2', run: () => renameMany(fs, renamedMany) },
      { label: '다른 폴더로 옮기기', run: () => moveFile(fs, left) }, { label: '잘라내기', key: 'Ctrl+X', run: () => toClipboard(fs, left) }, { label: '복사', key: 'Ctrl+C', run: () => toClipboard(fs, left, true) },
      { label: '경로 복사', run: () => copy(fs.map((x) => x.path).join('\n'), '경로를') },
      one ? { label: pins().includes(f.path) ? '고정 풀기' : '자주 쓰는 파일로 고정', run: () => pin(f) } : undefined, null,
      one && fits('mask', f.name) ? { label: '개인정보 가리기', run: () => sendToTool('mask', f.path) } : undefined, fs.every((x) => EXCEL_FILE.test(x.name)) ? { label: '엑셀 메뉴로 열기', run: () => openInExcel(fs.map((x) => x.path)) } : undefined, one && shrinkerOf(f.name) ? { label: '용량 줄이기', run: () => sendToTool(shrinkerOf(f.name), f.path) } : undefined, fs.every((x) => fits('bind', x.name)) ? { label: one ? 'PDF 합치기·나누기' : 'PDF로 합치기', run: () => sendToTool('bind', fs.map((x) => x.path)) } : undefined,
      one && fits('edit', f.name) ? { label: 'PDF 편집', run: () => sendToTool('edit', f.path) } : undefined,
      one && fits('image', f.name) ? { label: '이미지 편집', run: () => sendToTool('image', f.path) } : undefined,
      fs.every((x) => fits('photo', x.name)) ? { label: '스캔본으로 보정', run: () => sendToTool('photo', fs.map((x) => x.path)) } : undefined,
      { label: '휴지통으로', key: 'Delete', danger: true, run: () => trashFile(fs, left) },
    ].filter((it, i, all) => it !== undefined && (it || all.slice(0, i).some(Boolean))), box);
  };
  const row = (f) => {
    const ext = (f.name.includes('.') ? f.name.split('.').pop() : '').toLowerCase();
    const pinned = pins().includes(f.path);
    const star = h('button', { class: 'btn ghost', type: 'button', 'aria-pressed': String(pinned), title: pinned ? '고정 풀기' : '자주 쓰는 파일로 고정', 'aria-label': pinned ? `${f.name} 고정 풀기` : `${f.name} 고정`,
      onclick: () => pin(f) }, pinned ? '★' : '☆');
    const box = h('div', { class: 'file', tabindex: '0', 'data-path': f.path, 'aria-current': view.preview === f.path ? 'true' : null, ondblclick: (e) => { clearTimeout(slow); if (!e.target.closest('button, input')) open(f); },
      onclick: (e) => {
        if (e.target.closest('button, a, input')) return;
        clearTimeout(slow);
        const again = picked.size === 1 && picked.has(f.path) && e.detail === 1 && !e.ctrlKey && !e.shiftKey;
        pick(f, e);
        if (again && e.target.closest('.n')) { slow = setTimeout(() => { if (box.isConnected && picked.has(f.path) && !dragged) renameFile(box, f, renamed); }, 450); return; }
        if (!e.ctrlKey && !e.metaKey && !e.shiftKey) showPreview(f);
      },
      oncontextmenu: (e) => { if (e.target.closest('input')) return; e.preventDefault(); clearTimeout(slow); const at = box.getBoundingClientRect(); menuFor(box, f, e.clientX || at.left + 60, e.clientY || at.top + 30); },
      onkeydown: (e) => {
        if (e.target !== e.currentTarget) return;
        const key = e.key.toLowerCase();
        if (e.key === 'Escape' && !view.preview && picked.size) { picked.clear(); mark(); return; }
        if (e.key === 'F2') { e.preventDefault(); if (picked.size > 1 && picked.has(f.path)) renameMany(chosen(), renamedMany); else { pick(f); renameFile(box, f, renamed); } return; }
        if (e.key === 'Delete') { e.preventDefault(); trashFile(together(f), left); return; }
        if (e.ctrlKey && key === 'a') { e.preventDefault(); (view.shown || []).forEach((x) => picked.add(x.path)); mark(); return; }
        if (e.ctrlKey && (key === 'x' || key === 'c')) { e.preventDefault(); toClipboard(together(f), left, key === 'c'); return; }
        if (e.key === ' ') { e.preventDefault(); view.preview === f.path ? closePreview() : showPreview(f); }
        else if (e.key === 'Enter') { e.preventDefault(); open(f); }
        else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); step(f, e.key === 'ArrowDown' ? 1 : -1, e); }
      } },
      h('span', { class: `ext ${EXT_KIND[ext] || ''}`, 'aria-hidden': 'true' }, ext.slice(0, 5).toUpperCase() || '파일'),
      h('div', { style: 'min-width:0' },
        h('div', { class: 'n' }, highlight(f.name, view.text.replace(/(^|\s)-\S+/g, ' ')), f.where === '내용' ? h('span', { class: 'badge' }, '내용에 있음') : null),
        f.snippet ? h('div', { class: 'snip' }, highlight(f.snippet, view.text)) : null,
        h('div', { class: 'p', title: f.folder }, f.folder),
        f.mtime ? h('div', { class: 'short-meta' }, `${when(stampOf(f.mtime))} · ${size(f.size)}`) : null),
      h('div', { class: 'acts' }, f.mtime ? h('span', { class: 'meta' }, when(stampOf(f.mtime)), h('br'), size(f.size)) : null, star,
        h('button', { class: 'btn', type: 'button', onclick: () => open(f) }, '열기'),
        h('button', { class: 'btn ghost', type: 'button', onclick: () => api('reveal', { path: f.path }).catch((e) => toast(e.message)) }, '폴더'),
        h('button', { class: 'btn ghost', type: 'button', onclick: () => copy(f.path, '경로를') }, '경로 복사'),
        h('button', { class: 'btn ghost', type: 'button', title: '다른 폴더로 옮깁니다', 'aria-label': `${f.name} 옮기기`, onclick: () => moveFile([f], left) }, '옮기기'),
        EXCEL_FILE.test(f.name) ? h('button', { class: 'btn ghost', type: 'button', title: '서무비서의 엑셀 메뉴에서 엽니다', onclick: () => openInExcel([f.path]) }, '엑셀 메뉴') : null,
        fits('mask', f.name) ? h('button', { class: 'btn ghost', type: 'button', title: '이 파일의 개인정보를 가립니다', onclick: () => sendToTool('mask', f.path) }, '가리기') : null,
        shrinkerOf(f.name) ? h('button', { class: 'btn ghost', type: 'button', title: '이 파일의 용량을 줄입니다', onclick: () => sendToTool(shrinkerOf(f.name), f.path) }, '용량 줄이기') : null,
        h('button', { class: 'btn ghost danger', type: 'button', title: 'Windows 휴지통으로 옮깁니다', 'aria-label': `${f.name} 삭제`, onclick: () => trashFile([f], left) }, '삭제'),
        h('button', { class: 'btn ghost more-acts', type: 'button', 'aria-haspopup': 'menu', title: '더 보기', 'aria-label': `${f.name} 더 보기`, onclick: (e) => { const at = e.currentTarget.getBoundingClientRect(); menuFor(box, f, at.right - 220, at.bottom + 4); } }, '⋯')));
    dragFile(box, () => { clearTimeout(slow); return together(f); }, left);
    return box;
  };
  const shelf = (title, paths) => (paths.length ? [h('h2', { style: 'margin:22px 0 8px' }, title), ...paths.map((p) => row(asFile(p)))] : []);
  const choice = (key, value, label, after) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(view[key] === value), onclick: () => { if (key !== 'sort' && view[key] !== value) view.deep = []; view[key] = value; view.limit = 200; after ? after() : filesPage(); } }, label);

  function draw() {
    if (list.querySelector('.rename')) return;       // 이름을 바꾸는 동안에는 줄을 새로 그리지 않는다
    button.textContent = view.running ? '중지' : view.content ? '내용까지 찾기' : '찾기';
    fill(types, ...Object.keys(S.file_types).map((t) => {
      const n = idle() ? 0 : (view.counts[t === '모든 파일' ? '' : t] || 0);
      return choice('type', t, [t.replace(/ \(.*/, ''), n ? h('span', { class: 'n-count' }, n.toLocaleString()) : null], () => { draw(); instant(); });
    }));
    if (idle()) {
      const recent = jsonSetting('file_recent');
      view.shown = [...pins(), ...jsonSetting('file_opened').filter((p) => !pins().includes(p))].map(asFile);
      sorts.replaceChildren();
      status.textContent = view.indexed ? `파일 ${view.indexed.toLocaleString()}개를 바로 찾을 수 있습니다${view.building ? ' (폴더를 훑는 중…)' : ''}` : view.building ? '폴더를 훑는 중…' : '';
      fill(list, ...shelf('고정한 파일', pins()), ...shelf('최근에 연 파일', jsonSetting('file_opened').filter((p) => !pins().includes(p))),
        h('div', { class: 'empty' }, h('strong', null, '이름이 기억나는 만큼만 적어 보세요'),
          '치는 대로 바로 찾습니다. 첫소리(ㅊㅈㅂㄱㅅ)만 적어도 되고, 빼고 싶은 말은 앞에 - 를 붙입니다. ‘내용에서도 찾기’를 켜고 Enter 를 누르면 글·워드·엑셀·파워포인트·한글(hwp·hwpx)' + (S.pdf_ok ? '·PDF' : '') + ' 속 글자까지 찾습니다. 스캔한 PDF 와 암호가 걸린 문서는 읽지 못합니다.',
          recent.length ? h('div', { class: 'chips', style: 'justify-content:center;margin-top:16px' }, recent.map((r) => h('button', { class: 'chip', type: 'button', onclick: () => { view.text = r; input.value = r; instant(); } }, r))) : null));
      mark();
      return;
    }
    const all = [...view.hits, ...view.deep];
    view.shown = all;
    fill(sorts, ...(all.length > 1 ? [choice('sort', 'new', '최근 고친 순', instant), choice('sort', 'name', '이름순', instant), choice('sort', 'size', '큰 파일순', instant)] : []));
    const parts = [];
    if (view.running) parts.push('파일 내용을 읽는 중…');
    parts.push(view.total ? `이름으로 ${view.total.toLocaleString()}개` : '이름으로 찾은 파일이 없습니다');
    if (view.deep.length) parts.push(`내용에서 ${view.deep.length.toLocaleString()}개`);
    if (view.building) parts.push(`폴더를 훑는 중 (${view.indexed.toLocaleString()}개째)`);
    fill(status, ...[parts.join(' · '), view.note ? ` · ${view.note}` : '',
      !view.building && view.indexed ? h('button', { class: 'quiet', type: 'button', style: 'margin-left:6px', title: '새로 생긴 파일이 안 보일 때', onclick: () => instant(true) }, '목록 새로 고침') : null].filter(Boolean));
    const held = document.activeElement?.closest?.('.file')?.dataset.path;     // 다시 그려도 화살표·F2 가 이어지게
    fill(list, ...[...all.map(row),
      view.total > view.hits.length ? h('button', { class: 'btn', type: 'button', style: 'margin:14px auto', onclick: () => { view.limit += 400; instant(); } }, `더 보기 (${(view.total - view.hits.length).toLocaleString()}개 남음)`) : null,
      !all.length && !view.running && !view.building ? h('div', { class: 'empty' }, h('strong', null, '찾은 파일이 없습니다'), view.content ? '낱말을 줄이거나 찾을 곳을 넓혀 보세요.' : '낱말을 줄이거나, ‘내용에서도 찾기’를 켜고 Enter 를 눌러 보세요.') : null].filter(Boolean));
    if (held && !list.contains(document.activeElement)) list.querySelector(`.file[data-path="${CSS.escape(held)}"]`)?.focus({ preventScroll: true });
    mark();
  }

  async function instant(refresh) {              // 색인에서 이름으로 바로 찾기
    const seq = ++findSeq;
    let r;
    try {
      r = await api('find', { folders: folders(), text: idle() ? '\u0000' : view.text, exts: S.file_types[view.type], period: view.period, sort: view.sort, limit: view.limit, refresh: refresh === true });
    } catch (e) { view.hits = []; view.total = 0; view.note = e.message; draw(); return; }
    if (seq !== findSeq || !list.isConnected) return;       // 그사이 더 쳤거나 다른 화면으로 갔다
    Object.assign(view, { hits: idle() ? [] : r.hits, total: idle() ? 0 : r.total, counts: r.counts, indexed: r.indexed, building: r.building, note: '' });
    draw();
    if (r.building) setTimeout(() => { if (seq === findSeq) instant(); }, 400);
  }

  async function deep() {                        // 폴더를 직접 훑으며 내용까지 찾기
    const text = view.text.trim();
    if (!text) { toast('내용에서 찾을 말을 적어 주세요'); input.focus(); return; }
    const asked = () => JSON.stringify([view.text.trim(), view.type, view.period, folders()]), mine = asked();
    view.deep = []; view.running = true; draw();
    let job;
    try {
      ({ job } = await api('search', { folders: folders(), text, exts: S.file_types[view.type], period: view.period, content: true }));
    } catch (e) { view.running = false; view.note = e.message; draw(); return; }
    view.job = job;
    let from = 0;
    while (view.job === job) {
      let r;
      try { r = await api('poll', { job, from }); } catch { break; }
      if (r.stale) break;
      if (view.job === job && asked() !== mine) {       // 찾는 중에 낱말이나 종류를 바꿨다: 옛 결과를 섞지 않는다
        view.deep = []; api('stop').catch(() => {}); break;
      }
      from += r.hits.length;
      view.deep.push(...r.hits.filter((f) => f.where === '내용'));
      if (r.done) { view.running = false; view.note = r.truncated ? `너무 많아 ${r.limit.toLocaleString()}개까지만 살폈습니다` : r.stopped ? '멈췄습니다' : ''; if (r.cloud) view.note = [view.note, `클라우드에만 있는 파일 ${r.cloud.toLocaleString()}개는 내용을 읽지 않았습니다`].filter(Boolean).join(' · '); }
      view.redraw();
      if (r.done) return;
      await new Promise((ok) => setTimeout(ok, 250));
    }
    if (view.job === job) { view.running = false; view.redraw(); }       // 끊겼거나 서버가 이 일을 잊었다
  }
  const submit = () => {
    const text = view.text.trim();
    if (text) setting('file_recent', JSON.stringify([text, ...jsonSetting('file_recent').filter((r) => r !== text)].slice(0, 6)));
    if (view.running) return api('stop').catch(() => {});
    return view.content ? deep() : instant();
  };
  button.addEventListener('click', submit);
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.isComposing) { clearTimeout(findTimer); submit(); } });

  // ------------------------------------------------ 미리보기 (파일을 누르면 오른쪽에 내용을 보여 준다)
  const pane = h('aside', { class: 'preview', 'aria-label': '미리보기', hidden: true, tabindex: '-1',
    onkeydown: (e) => { if (e.key === 'Escape') { e.stopPropagation(); closePreview(); } } });
  let previewSeq = 0;
  const mark = () => { for (const el of list.querySelectorAll('.file[data-path]')) el.setAttribute('aria-current', String(el.dataset.path === view.preview)), el.classList.toggle('picked', picked.has(el.dataset.path)); drawPicks(); };
  const picks = h('div', { class: 'pick-bar', hidden: true });
  function drawPicks() {
    const fs = chosen();
    picks.hidden = fs.length < 2;
    if (fs.length < 2) return;
    fill(picks, h('strong', null, `${fs.length.toLocaleString()}개 고름`), h('span', { class: 'sub grow' }, fs.every((f) => f.size != null) ? size(fs.reduce((s, f) => s + f.size, 0)) : ''),
      h('button', { class: 'btn', type: 'button', onclick: () => moveFile(chosen(), left) }, '옮기기'), h('button', { class: 'btn', type: 'button', onclick: () => renameMany(chosen(), renamedMany) }, '이름 바꾸기'), h('button', { class: 'btn', type: 'button', onclick: () => toClipboard(chosen(), left) }, '잘라내기'),
      h('button', { class: 'btn danger', type: 'button', onclick: () => trashFile(chosen(), left) }, '휴지통으로'), h('button', { class: 'btn ghost', type: 'button', onclick: () => { picked.clear(); mark(); } }, '고르기 풀기'));
  }
  function showPreview(f) {
    view.preview = f.path;
    mark();
    drawPreview(f);
  }
  closePreview = () => {
    if (!view.preview || !pane.isConnected) return false;
    const was = view.preview;
    view.preview = null;
    pane.hidden = true;
    document.body.classList.remove('previewing');
    mark();
    list.querySelector(`.file[data-path="${CSS.escape(was)}"]`)?.focus();
    return true;
  };
  function step(f, by, e = {}) {                         // ↑↓ 로 앞뒤 파일 (미리보기가 열려 있으면 그 파일을 보여 준다)
    const files = view.shown || [];
    const at = files.findIndex((x) => x.path === f.path);
    const next = files[at + by];
    if (!next) return;
    const el = list.querySelector(`.file[data-path="${CSS.escape(next.path)}"]`);
    el?.focus();
    el?.scrollIntoView({ block: 'nearest' });
    pick(next, { shiftKey: e.shiftKey });
    if (view.preview && !e.shiftKey) showPreview(next);
  }
  async function drawPreview(f) {
    const seq = ++previewSeq;
    const ext = (f.name.includes('.') ? f.name.split('.').pop() : '').toLowerCase();
    pane.hidden = false;
    document.body.classList.add('previewing');
    const head = h('div', { class: 'preview-head' },
      h('span', { class: `ext ${EXT_KIND[ext] || ''}`, 'aria-hidden': 'true' }, ext.slice(0, 5).toUpperCase() || '파일'),
      h('div', { style: 'min-width:0' }, h('div', { class: 'n', title: f.name }, f.name), h('div', { class: 'p', title: f.folder }, f.folder)),
      h('button', { class: 'btn', type: 'button', onclick: () => open(f) }, '열기'),
      h('button', { class: 'btn ghost', type: 'button', onclick: () => api('reveal', { path: f.path }).catch((e) => toast(e.message)) }, '폴더'),
      h('button', { class: 'btn ghost close', type: 'button', 'aria-label': '미리보기 닫기', title: '닫기 (Esc)', onclick: closePreview }, '✕'));
    const body = h('div', { class: 'preview-body' }, h('p', { class: 'sub' }, '불러오는 중…'));
    fill(pane, head, body);
    let r;
    try { r = await api('preview', { path: f.path }); } catch (e) { if (seq === previewSeq) fill(body, h('p', { class: 'sub' }, e.message)); return; }
    if (seq !== previewSeq) return;
    const width = Math.min(1600, Math.round((pane.clientWidth || 560) * (window.devicePixelRatio || 1)));
    const img = (page, alt) => h('img', { class: 'preview-img', alt, loading: 'lazy', src: `/preview?t=${TOKEN}&path=${encodeURIComponent(f.path)}&page=${page}&w=${width}`,
      onerror: (e) => e.target.replaceWith(h('p', { class: 'sub' }, '그림을 그리지 못했습니다.')) });
    const words = view.text.replace(/(^|\s)-\S+/g, ' ');
    const parts = [];
    if (r.kind === 'pdf') {
      let shown = 0;
      const pages = h('div', { class: 'preview-pages' });
      const more = h('button', { class: 'btn more-pages', type: 'button' });
      const add = (n) => {
        for (const last = Math.min(r.pages, shown + n); shown < last; shown++) pages.append(h('figure', null, img(shown, `${shown + 1}쪽`), h('figcaption', null, `${shown + 1} / ${r.pages}쪽`)));
        more.hidden = shown >= r.pages;
        more.textContent = `다음 쪽 더 보기 (${r.pages - shown}쪽 남음)`;
      };
      more.addEventListener('click', () => add(5));
      add(3);
      parts.push(pages, more);
    } else if (r.kind === 'image') {
      parts.push(img(0, f.name));
    } else if (r.kind === 'doc' || r.kind === 'text') {
      if (r.thumb) parts.push(h('figure', { class: 'thumb' }, img(0, '문서에 저장된 첫 쪽 그림'), h('figcaption', null, '문서에 저장된 첫 쪽 그림')));
      for (const sheet of r.sheets || []) {
        if (!sheet.rows.length) continue;
        parts.push(h('h3', { class: 'sheet-name' }, sheet.name), h('div', { class: 'sheet-table' }, h('table', null,
          sheet.rows.map((row) => h('tr', null, row.map((c) => h('td', null, highlight(c, words))))))),
        sheet.more ? h('p', { class: 'fine' }, '앞의 200줄까지만 보여 줍니다.') : null);
      }
      if (r.text.trim()) parts.push(h('div', { class: `preview-text ${r.kind === 'text' ? 'mono' : ''}` }, highlight(r.text, words)));
      if (r.cut) parts.push(h('p', { class: 'fine' }, '글이 길어 앞부분만 보여 줍니다. 전체는 ‘열기’로 보세요.'));
    }
    if (r.note) parts.push(h('p', { class: 'sub preview-note' }, r.note));
    const meta = [size(r.size), r.pages ? `${r.pages}쪽` : '', r.mtime ? `${when(stampOf(r.mtime))} 고침` : ''].filter(Boolean).join(' · ');
    const tools = h('div', { class: 'preview-tools' }, h('span', { class: 'fine' }, meta), h('span', { class: 'grow' }),
      h('button', { class: 'btn ghost', type: 'button', onclick: () => copy(f.path, '경로를') }, '경로 복사'),
      h('button', { class: 'btn ghost', type: 'button', title: '다른 폴더로 옮깁니다', onclick: () => moveFile([f], left) }, '옮기기'),
      fits('mask', f.name) ? h('button', { class: 'btn ghost', type: 'button', title: '이 파일의 개인정보를 가립니다', onclick: () => sendToTool('mask', f.path) }, '가리기') : null,
      shrinkerOf(f.name) ? h('button', { class: 'btn ghost', type: 'button', title: '이 파일의 용량을 줄입니다', onclick: () => sendToTool(shrinkerOf(f.name), f.path) }, '용량 줄이기') : null);
    fill(body, tools, ...parts.filter(Boolean));
    body.scrollTop = 0;
    body.querySelector('mark')?.scrollIntoView({ block: 'center' });   // 찾은 말이 있는 곳으로
  }

  fill(main, h('div', { class: 'page' },
    h('div', { class: 'page-head' }, h('h1', null, h('span', { class: 'hl' }, '파일 찾기')), h('button', { class: 'btn', type: 'button', title: '찾을 곳의 폴더에서 내용이 똑같은 파일을 찾아 정리합니다', onclick: () => { view.dupes = true; filesPage(); } }, '중복 파일 정리')),
    h('div', { class: 'finder' }, input, button),
    h('div', { class: 'options' },
      h('div', { class: 'line' }, h('span', null, '찾을 곳'), h('div', { class: 'chips' },
        folders().map((f) => h('span', { class: 'chip', title: f }, f.split(/[\\/]/).filter(Boolean).pop() || f,
          h('button', { class: 'x quiet', type: 'button', style: 'padding:0 2px', 'aria-label': `${f} 빼기`, onclick: async () => { await setting('file_folders', folders().filter((x) => x !== f).join('\n')); filesPage(); } }, '✕'))),
        h('button', { class: 'chip', type: 'button', onclick: () => pickFolder(async (path) => { await setting('file_folders', [...new Set([...folders(), path])].join('\n')); filesPage(); }) }, '+ 폴더 추가'))),
      h('div', { class: 'line' }, h('span', null, '종류'), types),
      h('div', { class: 'line' }, h('span', null, '고친 때'), h('div', { class: 'chips' }, PERIODS.map(([v, l]) => choice('period', v, l)), h('span', { style: 'width:10px' }),
        h('button', { class: 'chip', type: 'button', 'aria-pressed': String(view.content), onclick: () => { view.content = !view.content; if (!view.content) view.deep = []; filesPage(); } }, '내용에서도 찾기')))),
    h('div', { style: 'display:flex;justify-content:space-between;align-items:center;gap:12px' }, status, sorts),
    list, picks, pane));
  document.body.classList.remove('previewing');
  draw();
  const again = view.preview && (view.shown || []).find((x) => x.path === view.preview);
  if (again) drawPreview(again); else view.preview = null;
  instant();
  if (!view.hits.length) input.focus();
}
const stampOf = (sec) => { const d = new Date(sec * 1000); return `${ymd(d)} ${pad(d.getHours())}:${pad(d.getMinutes())}`; };

function pickFolder(done, title = '찾을 폴더 고르기', action = '이 폴더에서 찾기') {
  const body = h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': title });
  let seq = 0;
  const show = async (path) => {
    const mine = ++seq;
    let r;
    try { r = await api('dirs', { path }); } catch (e) { if (mine === seq) toast(e.message); return; }
    if (mine !== seq) return;
    fill(body, h('h2', null, title), h('div', { class: 'path' }, r.path || '자주 쓰는 폴더와 드라이브'),
      h('div', { class: 'dirs' }, r.parent != null ? h('button', { type: 'button', onclick: () => show(r.parent) }, '‹ 위 폴더로') : null,
        r.dirs.length ? r.dirs.map((d) => h('button', { type: 'button', onclick: () => show(d.path) }, d.name)) : h('p', { class: 'sub', style: 'margin:8px 10px' }, '하위 폴더가 없습니다.')),
      h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '취소'),
        h('button', { class: 'btn primary', type: 'button', disabled: !r.path, onclick: () => { closeScrim(); done(r.path); } }, action)));
    body.querySelector('button')?.focus();
  };
  openScrim(body);
  show('');
}

// ====================================================================== 서식 (공공기관용 한글 서식 보관함)

const formText = (f) => [f.name, f.kind, f.title, f.desc, f.group, f.source.name].join(' ');
const formImage = (f, page) => `/form?t=${TOKEN}&file=${encodeURIComponent(f.file)}&page=${page}`;

function formsPage() {
  const view = V.forms;
  const all = S.forms.list;
  const groups = [...new Set(all.map((f) => f.group))];
  const shown = () => all.filter((f) => (!view.group || f.group === view.group) && matches(formText(f), view.q));
  const grid = h('div', { class: 'forms' });
  const status = h('p', { class: 'status', 'aria-live': 'polite' });
  const chips = h('div', { class: 'chips' });
  const pane = h('aside', { class: 'preview', 'aria-label': '서식 미리보기', hidden: true, tabindex: '-1' });
  const saveAll = h('button', { class: 'btn', type: 'button', onclick: () => {
    const files = shown().map((f) => f.file);
    pickFolder(async (folder) => {
      try {
        const r = await api('form_save_all', { files, folder });
        toast([`서식 ${r.saved}개를 저장했습니다`, r.skipped ? `이미 있는 ${r.skipped}개는 그대로 두었습니다` : '', r.failed.length ? `${r.failed.length}개는 저장하지 못했습니다` : ''].filter(Boolean).join(' · '),
          '폴더 열기', () => api('open', { path: r.folder }).catch((e) => toast(e.message)));
      } catch (e) { toast(e.message); }
    }, '서식을 저장할 폴더 고르기', '이 폴더에 저장');
  } });
  const mark = () => { for (const el of grid.querySelectorAll('.form-card')) el.setAttribute('aria-current', String(el.dataset.file === view.open)); };

  async function take(f, open) {                 // 사본을 만든다. 보관함의 원본은 그대로다
    try {
      const r = await api('form_copy', { file: f.file, open });
      const name = r.path.split(/[\\/]/).pop();
      toast(open && !r.opened ? `‘${name}’ 을 저장했지만 열지 못했습니다. 한글이 설치되어 있는지 확인해 주세요` : open ? `‘${name}’ 사본을 만들어 엽니다` : `‘${name}’ 을 저장했습니다`,
        '폴더 열기', () => api('reveal', { path: r.path }).catch((e) => toast(e.message)));
    } catch (e) { toast(e.message); }
  }
  function seen(f) {
    if (!S.forms.new.includes(f.file)) return;
    S.forms.new = S.forms.new.filter((x) => x !== f.file);
    setting('seen_forms', JSON.stringify(all.map((x) => x.file).filter((x) => !S.forms.new.includes(x)))).catch(() => {});
    drawNav();
    grid.querySelector(`.form-card[data-file="${CSS.escape(f.file)}"] .new-tag`)?.remove();
  }
  function show(f) {
    view.open = f.file;
    seen(f);
    mark();
    pane.hidden = false;
    document.body.classList.add('previewing');
    const src = f.source;
    fill(pane, 
      h('div', { class: 'preview-head form-head' },
        h('div', { style: 'min-width:0' }, h('div', { class: 'n', title: f.name }, f.name), h('div', { class: 'p' }, `${f.group} · 한글(hwpx)`)),
        h('button', { class: 'btn primary', type: 'button', title: '사본을 만들어 한글로 엽니다', onclick: () => take(f, true) }, '한글로 열기'),
        h('button', { class: 'btn', type: 'button', title: '열지 않고 사본만 저장합니다', onclick: () => take(f, false) }, '저장'),
        h('button', { class: 'btn ghost close', type: 'button', 'aria-label': '미리보기 닫기', title: '닫기 (Esc)', onclick: () => closePreview() }, '✕')),
      h('div', { class: 'preview-body' },
        h('p', { class: 'form-desc' }, f.desc),
        f.previews.map((_, i) => h('figure', null, h('img', { class: 'preview-img', loading: 'lazy', width: 900, height: 1273, alt: `${f.name} ${i + 1}쪽`, src: formImage(f, i) }),
          f.previews.length > 1 ? h('figcaption', null, `${i + 1} / ${f.previews.length}`) : null)),
        f.guide ? [h('h3', { class: 'sheet-name' }, '작성 요령'), h('p', { class: 'preview-text form-guide' }, f.guide)] : null,
        h('p', { class: 'fine form-source' }, '서식 틀 출처: ', src.url ? h('a', { href: src.url, target: '_blank', rel: 'noreferrer' }, src.name) : src.name, ` (${src.license})`)));
  }
  closePreview = () => {
    if (!view.open || !pane.isConnected) return false;
    const was = view.open;
    view.open = null;
    pane.hidden = true;
    document.body.classList.remove('previewing');
    mark();
    grid.querySelector(`.form-card[data-file="${CSS.escape(was)}"]`)?.focus();
    return true;
  };
  function draw() {
    const found = shown();
    fill(chips, ...['', ...groups].map((g) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(view.group === g),
      onclick: () => { view.group = g; draw(); chips.querySelector('[aria-pressed="true"]')?.focus(); } }, `${g || '전체'} ${all.filter((f) => (!g || f.group === g) && matches(formText(f), view.q)).length}`)));
    status.textContent = `서식 ${found.length}개`;
    saveAll.textContent = found.length === all.length ? '모두 저장' : `보이는 ${found.length}개 저장`;
    saveAll.disabled = !found.length;
    fill(grid, ...(found.length ? found.map((f) => h('button', { class: 'form-card', type: 'button', 'data-file': f.file, onclick: () => show(f) },
      h('span', { class: 'form-thumb' }, h('img', { loading: 'lazy', alt: '', src: formImage(f, 0) })),
      h('span', { class: 'form-name' }, highlight(f.name, view.q), S.forms.new.includes(f.file) ? h('span', { class: 'new-tag' }, '새 서식') : null),
      h('span', { class: 'form-sub' }, f.desc))) : [h('div', { class: 'empty' }, h('strong', null, '찾는 서식이 없습니다'), '다른 말로 찾거나 분류를 ‘전체’로 바꿔 보세요.')]));
    mark();
  }
  const input = h('input', { class: 'input filter', type: 'search', placeholder: '서식 찾기 (예: 계획, 신청서, ㅎㅇㄹ)', 'aria-label': '서식 찾기', value: view.q,
    oninput: (e) => { view.q = e.target.value; draw(); },
    onkeydown: (e) => { if (e.key === 'Escape' && view.q) { e.stopPropagation(); view.q = ''; input.value = ''; draw(); } } });
  const folder = h('button', { class: 'quiet', type: 'button', title: S.forms.folder, onclick: () => pickFolder(async (path) => {
    await setting('form_folder', path);
    S.forms.folder = path;
    formsPage();
  }, '사본을 둘 폴더 고르기', '이 폴더에 두기') }, '바꾸기');

  fill(main, h('div', { class: 'page' },
    h('div', { class: 'page-head' }, h('div', null, h('h1', null, h('span', { class: 'hl' }, TOOL_GROUPS.forms.title)),
      h('p', { class: 'sub', style: 'margin:6px 0 0' }, '공공기관용 한글(hwpx) 서식입니다. 사본을 만들어 쓰므로 원본은 바뀌지 않습니다.')), saveAll),
    groupTabs('forms'), h('div', { id: 'tool-panel', role: 'tabpanel', 'aria-labelledby': 'tab-forms' }, input, chips,
    h('div', { class: 'form-bar' }, status, h('p', { class: 'status form-folder' }, `사본을 두는 곳: ${S.forms.folder} `, folder)),
    grid), pane));
  document.body.classList.remove('previewing');
  draw();
  const again = all.find((f) => f.file === view.open);
  if (again) { show(again); grid.querySelector('[aria-current="true"]')?.scrollIntoView({ block: 'center' }); }
}

// ====================================================================== 문서를 다루는 도구 (한글 도구 · PDF 도구 · 이미지 편집 · 개인정보 가리기)

const SHRINK_MODES = [
  ['quality', '화질 우선', '인쇄해도 또렷하게 (300 dpi)'],
  ['standard', '표준', '화면·인쇄 모두 무난하게 (200 dpi)'],
  ['small', '용량 우선', '화면으로 볼 문서 (150 dpi)'],
  ['mail', '메일 첨부용', '10MB 아래가 될 때까지'],
  ['target', '목표 용량', '정한 용량 아래가 될 때까지'],
];
const MASK_EXTS = ['.pdf', '.hwpx', '.xlsx', '.xlsm', '.docx', '.docm', '.pptx', '.pptm'];
const DOC_TOOLS = {
  mask: { title: '개인정보 가리기', exts: MASK_EXTS, word: 'PDF·한글·엑셀·워드·파워포인트',
    intro: '주민등록번호·전화번호·계좌번호 같은 개인정보를 찾아 지웁니다. 가린 글자는 복사·검색으로도 되살릴 수 없습니다.' },
  shrink: { title: 'PDF 용량 줄이기', tab: '용량 줄이기', exts: ['.pdf'], word: 'PDF',
    intro: 'PDF 속 큰 그림을 쪽에 보이는 크기에 맞춰 줄여, 메일로 보내기 쉬운 용량으로 만듭니다.' },
  hwp: { title: '한글 용량 줄이기', tab: '용량 줄이기', exts: ['.hwpx'], word: '한글(hwpx)',
    intro: '한글(hwpx) 문서 속 큰 그림을 문서에 보이는 크기에 맞춰 줄여, 메일로 보내기 쉬운 용량으로 만듭니다.' },
  bind: { title: 'PDF 합치기·나누기', tab: '합치기·나누기', exts: ['.pdf', '.jpg', '.jpeg', '.png', '.bmp', '.tif', '.tiff'], word: 'PDF·사진',
    intro: '여러 PDF와 사진을 하나로 묶고, 필요한 쪽만 뽑거나 여러 파일로 나눕니다.' },
  photo: { title: '사진을 스캔본으로', tab: '사진을 스캔본으로', exts: ['.jpg', '.jpeg', '.png', '.bmp', '.tif', '.tiff', '.webp'], word: '사진(JPG·PNG 등)',
    intro: '휴대전화로 찍은 문서를 반듯하게 펴고 그늘을 걷어 내, 스캔한 것처럼 만듭니다.' },
  image: { title: '이미지 편집', tab: '편집', exts: ['.jpg', '.jpeg', '.png', '.bmp', '.tif', '.tiff', '.webp'], word: '사진·그림(JPG·PNG 등)',
    intro: '사진과 그림을 자르고 돌리고 반듯하게 펴며, 밝기를 맞추고 글·표시·도장을 넣거나 일부를 가립니다.' },
  edit: { title: 'PDF 편집', tab: '편집', exts: ['.pdf'], word: 'PDF',
    intro: '쪽을 옮기고 돌리고 빼며, 글·표시·도장을 넣고 있던 글을 고치거나 지웁니다.' },
};
const TOOL_GROUPS = {                           // 메뉴 하나에 탭으로 모은 도구. forms(서식)만 DOC_TOOLS 밖의 화면이다
  forms: { title: '한글 도구', tabs: ['forms', 'hwp'] },
  tools: { title: 'PDF 도구', tabs: ['edit', 'bind', 'shrink'] },
  image: { title: '이미지 편집', tabs: ['image', 'photo'] },
};
const pct = (before, after) => (before ? Math.round((1 - after / before) * 100) : 0);
const sameFile = (a, b) => a.toLowerCase() === b.toLowerCase();
const extOf = (name) => (name.includes('.') ? name.split('.').pop() : '').toLowerCase();
const fits = (tool, name) => DOC_TOOLS[tool].exts.includes(`.${extOf(name)}`);
const shrinkerOf = (name) => ['shrink', 'hwp'].find((tool) => fits(tool, name));      // 그 파일의 용량을 줄이는 도구
const docRunning = () => Object.values(V.tools).some((t) => t.running);

function oldFormat(names) {                      // 옛 형식이면 새 형식으로 저장하라고 알려 줄 말
  if (names.some((n) => /\.hwp$/i.test(n))) return 'hwp 파일은 한글에서 ‘다른 이름으로 저장 → hwpx’ 로 바꾼 뒤 넣어 주세요';
  if (names.some((n) => /\.(xls|doc|ppt)$/i.test(n))) return '옛 형식(xls·doc·ppt)은 엑셀·워드·파워포인트에서 새 형식(xlsx·docx·pptx)으로 저장한 뒤 넣어 주세요';
  if (names.some((n) => /\.hei[cf]$/i.test(n))) return '아이폰 HEIC 사진은 읽지 못합니다. JPG 로 저장한 뒤 넣어 주세요';
  return '';
}

function addDocs(tool, files, quiet) {
  const view = V.tools[tool];
  let added = 0;
  for (const f of files) {
    if (!f || !fits(tool, f.name) || view.files.some((x) => sameFile(x.path, f.path))) continue;
    view.files.push({ ...f, status: '대기', pct: 0, message: '', result: null, error: '' });
    added++;
  }
  if (!quiet) toast(added ? `파일 ${added}개를 넣었습니다` : `새로 넣은 파일이 없습니다 (이미 있거나 ${DOC_TOOLS[tool].word} 파일이 아닙니다)`);
  return added;
}

async function sendToTool(tool, paths) {          // 파일 찾기에서 도구로 넘긴다
  let r;
  try { r = await api('doc_files', { paths: [].concat(paths), exts: DOC_TOOLS[tool].exts }); } catch (e) { toast(e.message); return; }
  if (!r.files.length) { toast('파일을 찾을 수 없습니다'); return; }
  if (V.tools[tool].running) { toast('처리가 끝난 뒤 넣어 주세요'); return; }
  addDocs(tool, r.files, true);
  openTool(tool);
}
function openTool(tool) {
  const page = Object.keys(TOOL_GROUPS).find((key) => TOOL_GROUPS[key].tabs.includes(tool));
  if (page) V[page].tab = tool;
  go(page || tool);
}

// 맡긴 일을 서버에 보내고, 끝날 때까지 파일마다의 상태를 받아 온다
async function runDocJob(view, tool, options, finished, targets = view.files) {
  const extra = Object.fromEntries(targets.filter((f) => f.password || f.picks || f.pages || f.turn || f.corners).map((f) => [f.path, { password: f.password || '', picks: picksToSend(f), pages: f.pages || '', turn: f.turn || 0, corners: f.corners || null }]));
  let job;
  try { ({ job } = await api('doc_start', { tool, paths: targets.map((f) => f.path), options, files: extra })); } catch (e) { toast(e.message); return; }
  for (const f of targets) Object.assign(f, { status: '대기', pct: 0, message: '', result: null, error: '', locked: false });
  view.running = tool; view.job = job; view.open = null; view.redraw();
  while (view.job === job) {
    let r;
    try { r = await api('doc_poll', { job }); } catch { break; }
    if (r.stale) break;
    for (const item of r.items) {
      const f = view.files.find((x) => x.path === item.path);
      if (f) Object.assign(f, item);
    }
    if (r.done) {
      view.running = false;
      finished(r);
      view.redraw();
      return;
    }
    view.redraw();
    await new Promise((ok) => setTimeout(ok, 300));
  }
  if (view.job === job) { view.running = false; view.redraw(); }
}

const busyDot = () => h('span', { class: 'busy-dot', title: '처리 중' });
function groupTabs(page) {                      // 한 메뉴에 모은 도구들의 탭
  const group = TOOL_GROUPS[page], now = V[page].tab;
  const pick = (key) => { V[page].tab = key; V.forms.open = null; document.body.classList.remove('previewing'); (key === 'forms' ? formsPage : () => toolsPage(page))(); $(`#tab-${key}`)?.focus(); };
  return h('div', { class: 'tool-tabs', role: 'tablist', 'aria-label': group.title }, group.tabs.map((key, i) => h('button', { class: 'tool-tab', type: 'button', role: 'tab', id: `tab-${key}`, 'aria-selected': String(key === now),
    'aria-controls': 'tool-panel', tabindex: key === now ? '0' : '-1', onclick: () => pick(key),
    onkeydown: (e) => { if (['ArrowLeft', 'ArrowRight'].includes(e.key)) pick(group.tabs[(i + (e.key === 'ArrowRight' ? 1 : group.tabs.length - 1)) % group.tabs.length]); } },
  key === 'forms' ? '서식' : DOC_TOOLS[key].tab, V.tools[key]?.running ? busyDot() : null)));
}
function toolsPage(page) {                      // page: 도구를 모은 메뉴(TOOL_GROUPS)이거나, 혼자 한 메뉴인 도구
  const group = TOOL_GROUPS[page], tab = group ? V[page].tab : page;
  const panel = h('div', group ? { id: 'tool-panel', role: 'tabpanel', 'aria-labelledby': `tab-${tab}` } : { id: 'tool-panel' });
  fill(main, h('div', { class: 'page' },
    h('div', { class: 'page-head' }, h('div', null, h('h1', null, h('span', { class: 'hl' }, (group || DOC_TOOLS[page]).title)),
      h('p', { class: 'sub', style: 'margin:6px 0 0' }, DOC_TOOLS[tab].intro))),
    group ? groupTabs(page) : [], panel));
  ({ mask: maskPanel, edit: editPanel, bind: bindPanel, shrink: shrinkPanel, photo: photoPanel, image: imagePanel, hwp: (el) => shrinkPanel(el, 'hwp') })[tab](panel);
}

// 두 도구가 함께 쓰는 틀: 끌어다 놓는 곳, 도구 줄, 파일 목록
function docFrame(tool, panel, { options, buttons, row, summary, empty }) {
  const view = V.tools[tool];
  const cfg = DOC_TOOLS[tool];
  const list = h('div', { class: 'files' });
  const status = h('p', { class: 'status', 'aria-live': 'polite' });
  const clearBtn = h('button', { class: 'btn ghost', type: 'button', onclick: () => { view.files = []; view.open = null; draw(); } }, '목록 비우기');
  const add = (files) => { addDocs(tool, files); draw(); };
  const drop = h('div', { class: 'dropzone', tabindex: '-1' },
  h('strong', null, `${cfg.word} 파일을 여기에 끌어다 놓으세요`),
  h('span', null, '여러 파일을 한꺼번에 놓아도 됩니다. 원본은 그대로 두고 결과를 따로 저장합니다.'),
  h('div', { class: 'chips', style: 'justify-content:center' },
    h('button', { class: 'btn', type: 'button', onclick: () => pickDocs(add, false, tool) }, '파일 고르기'),
    h('button', { class: 'btn ghost', type: 'button', onclick: () => pickDocs(add, true, tool) }, '폴더째 넣기')));
  // 점선 칸뿐 아니라 목록 위에 놓아도 받는다. 목록에서 차례를 바꾸려고 끄는 것(파일이 아님)은 건드리지 않는다
  const hasFiles = (e) => [...e.dataTransfer?.types || []].includes('Files');
  panel.addEventListener('dragover', (e) => { if (hasFiles(e)) { e.preventDefault(); drop.classList.add('over'); } });
  panel.addEventListener('dragleave', (e) => { if (!panel.contains(e.relatedTarget)) drop.classList.remove('over'); });
  panel.addEventListener('drop', async (e) => {
    if (!hasFiles(e)) return;
    e.preventDefault(); drop.classList.remove('over');
    await takeDropped(tool, [...e.dataTransfer.files]);
    if (list.isConnected) draw(); else view.redraw?.();
  });

  function draw() {
    clearBtn.hidden = !!view.running || !view.files.length;
    options.draw?.();
    buttons.draw();
    status.textContent = summary();
    fill(list, ...(view.files.length ? view.files.map((f) => row(f, draw)) : [h('div', { class: 'empty' }, ...empty)]));
  }
  view.redraw = () => { if (list.isConnected) draw(); const dot = $(`#tab-${tool}`); if (dot && !!dot.querySelector('.busy-dot') !== !!view.running) { if (view.running) dot.append(busyDot()); else dot.querySelector('.busy-dot').remove(); } if (document.querySelectorAll('#nav .busy-dot').length !== PAGES.filter(([key]) => navBusy(key)).length) drawNav(); };
  fill(panel, drop, options.el, h('div', { class: 'tool-bar' }, status, h('span', { class: 'grow' }), ...buttons.extra || [], clearBtn, ...buttons.el), list);
  draw();
}

// 파일 한 줄의 공통 모양
function docRow(f, { badge, status, meta, actions, details, warn }) {
  return h('div', { class: `file doc ${f.status === '오류' ? 'bad' : warn ? 'warn' : ''}` },
    h('span', { class: `ext ${EXT_KIND[extOf(f.name)] || ''}`, 'aria-hidden': 'true' }, badge),
    h('div', { style: 'min-width:0' },
      h('div', { class: 'n', title: f.path }, f.name),
      h('div', { class: 'p', title: f.folder }, f.folder),
      h('div', { class: 'doc-status' }, f.status === '처리 중' ? h('progress', f.pct >= 0 ? { max: 100, value: f.pct, 'aria-label': `${f.name} 진행` } : { 'aria-label': `${f.name} 처리 중` }) : null,
        h('span', null, status))),
    h('div', { class: 'acts' }, h('span', { class: 'meta' }, ...meta), ...actions),
    details);
}

const openBtn = (path, label) => h('button', { class: 'btn', type: 'button', onclick: () => api('open', { path }).catch((e) => toast(e.message)) }, label);
const folderBtn = (path) => h('button', { class: 'btn ghost', type: 'button', onclick: () => api('reveal', { path }).catch((e) => toast(e.message)) }, '폴더');
const removeBtn = (view, f, draw) => (view.running ? null
  : h('button', { class: 'btn ghost', type: 'button', 'aria-label': `${f.name} 빼기`, onclick: () => { view.files = view.files.filter((x) => x !== f); draw(); } }, '빼기'));
const toggleBtn = (view, f, label, draw) => h('button', { class: 'btn ghost', type: 'button', 'aria-expanded': String(view.open === f.path),
  onclick: () => { view.open = view.open === f.path ? null : f.path; draw(); } }, label);

// ---------------------------------------------------------------------- 개인정보 가리기

const MASK_SAVED = () => { try { const v = JSON.parse(S.settings.mask_options || '{}'); return v && typeof v === 'object' ? v : {}; } catch { return {}; } };

function maskPanel(panel) {
  const view = V.tools.mask;
  if (!view.kinds) {                             // 가릴 수 있는 항목은 서버(마스킹 엔진)에서 받아 온다
    fill(panel, h('p', { class: 'sub' }, '불러오는 중…'));
    api('mask_kinds').then((r) => {
      if (!r.available) { fill(panel, h('div', { class: 'empty' }, h('strong', null, '이 실행 환경에서는 개인정보 가리기를 쓸 수 없습니다'), 'PDF 를 다루는 구성 요소(PyMuPDF)가 없습니다. WorkNote.exe 로 실행해 주세요.')); return; }
      const own = MASK_SAVED();                  // 따로 있던 PDF-Masker 의 설정은 처음 한 번만 이어받는다
      const saved = own.moved ? own : { ...r.previous, ...Object.fromEntries(Object.entries(own).filter(([, v]) => v !== '')) };
      view.kinds = r.kinds;
      view.on = new Set(Array.isArray(saved.kinds) ? saved.kinds.filter((k) => r.kinds.some(([c]) => c === k)) : r.kinds.filter((k) => k[2]).map((k) => k[0]));
      Object.assign(view, { partial: !!saved.partial, guess: !!saved.guess, meta: saved.clear_metadata !== false, ocr: saved.ocr !== false,
        keywords: saved.keywords || '', exceptions: saved.exceptions || '', outDir: saved.out_dir || '' });
      if (panel.isConnected) maskPanel(panel);
    }).catch((e) => fill(panel, h('p', { class: 'sub' }, e.message)));
    return;
  }
  const save = () => setting('mask_options', JSON.stringify({ kinds: [...view.on], partial: view.partial, guess: view.guess, clear_metadata: view.meta, ocr: view.ocr,
    keywords: view.keywords, exceptions: view.exceptions, out_dir: view.outDir, moved: true })).catch(() => {});
  const words = (text) => text.split(/[,\n]/).map((w) => w.trim()).filter(Boolean);

  const kindChips = h('div', { class: 'chips', role: 'group', 'aria-label': '가릴 항목' });
  const drawKinds = () => fill(kindChips, ...view.kinds.map(([code, label]) => h('button', { class: 'chip', type: 'button', 'aria-pressed': String(view.on.has(code)),
    disabled: !!view.running, onclick: () => { view.on.has(code) ? view.on.delete(code) : view.on.add(code); save(); drawKinds(); } }, label)),
  h('button', { class: 'chip link', type: 'button', disabled: !!view.running, onclick: () => { view.on = new Set(view.kinds.filter((k) => k[2]).map((k) => k[0])); save(); drawKinds(); } }, '기본으로'));
  const check = (key, label, title) => h('label', { class: 'check-line', title }, h('input', { type: 'checkbox', checked: view[key],
    onchange: (e) => { view[key] = e.target.checked; save(); } }), label);
  const text = (key, label, placeholder) => h('input', { class: 'input', type: 'text', value: view[key], placeholder, 'aria-label': label,
    oninput: (e) => { view[key] = e.target.value; }, onchange: save });
  const outLine = h('div', { class: 'checks out-dir' });
  const drawOut = () => fill(outLine, h('span', { class: 'out-path', title: view.outDir }, view.outDir || '원본과 같은 폴더'),
    h('button', { class: 'btn ghost', type: 'button', disabled: !!view.running, onclick: () => pickFolder((path) => { view.outDir = path; save(); drawOut(); }, '결과를 저장할 폴더 고르기', '여기에 저장') }, '바꾸기'),
    view.outDir ? h('button', { class: 'btn ghost', type: 'button', disabled: !!view.running, onclick: () => { view.outDir = ''; save(); drawOut(); } }, '원본과 같은 폴더로') : null);
  const optEl = h('div', { class: 'options' },
    h('div', { class: 'line' }, h('span', null, '항목'), kindChips),
    h('div', { class: 'line' }, h('span', null, '더 가릴 말'), text('keywords', '더 가릴 말', '쉼표로 나눠 적기 (예: 홍길동, 사업 이름)')),
    h('div', { class: 'line' }, h('span', null, '두고 볼 값'), text('exceptions', '가리지 않을 값', '가리지 않을 값 (예: 기관 대표번호 02-1234-5678)')),
    h('div', { class: 'line' }, h('span', null, '방법'), h('div', { class: 'checks' },
      check('partial', '일부만 가리기 (주민번호 뒷자리 등)', '알아볼 수 있게 앞부분은 남기고 나머지만 가립니다'),
      check('guess', '이름인지 알 수 없는 칸도 가리기 (외국인 이름 등)', '표의 ‘성명’ 열에서 이름인지 확실하지 않아 결과에 알리기만 하던 칸도 가립니다. 이름이 아닌 말도 가려질 수 있습니다'),
      check('meta', '작성자 같은 문서 정보도 지우기', '파일 속성의 작성자·마지막 저장한 사람 등을 지웁니다'),
      check('ocr', '스캔한 쪽은 글자 인식으로 찾기', '그림으로만 된 쪽(스캔)의 글자를 인식해서 찾습니다. 시간이 더 걸립니다'))),
    h('div', { class: 'line' }, h('span', null, '저장 위치'), outLine));
  const inputs = () => optEl.querySelectorAll('input');
  const options = { el: optEl, draw: () => { drawKinds(); drawOut(); for (const i of inputs()) i.disabled = !!view.running; } };

  const scanBtn = h('button', { class: 'btn', type: 'button', title: '파일을 바꾸지 않고 무엇이 몇 건 있는지만 봅니다', onclick: () => start('scan') }, '검사만 하기');
  const maskBtn = h('button', { class: 'btn primary', type: 'button', onclick: () => (view.running ? stop() : start('mask')) });
  const ledgerBtn = h('button', { class: 'btn ghost', type: 'button', title: '가린 파일과 건수를 적어 둔 대장 (가린 값은 적지 않습니다)', onclick: () => { download('ledger.xlsx'); toast('처리 대장을 엑셀 파일로 내려받습니다'); } }, '처리 대장');
  const buttons = { el: [scanBtn, maskBtn], extra: [ledgerBtn], draw: () => {
    scanBtn.hidden = !!view.running;
    scanBtn.disabled = maskBtn.disabled = !view.running && !view.files.length;
    maskBtn.textContent = view.running ? '멈추기' : '가리기';
  } };
  const stop = () => { api('doc_stop').catch(() => {}); toast('지금 처리 중인 파일을 마치고 멈춥니다'); };

  function start(tool, targets) {
    if (!view.on.size && !words(view.keywords).length) { toast('가릴 항목을 하나 이상 고르거나 더 가릴 말을 적어 주세요'); return; }
    const options = { kinds: [...view.on], keywords: words(view.keywords), exceptions: words(view.exceptions), partial: view.partial, guess: view.guess, clear_metadata: view.meta, ocr: view.ocr, out_dir: view.outDir };
    runDocJob(view, tool, options, (r) => {
      const done = r.items.filter((i) => i.status === '완료');
      for (const f of view.files) if (f.picks && f.result?.stamp && f.result.stamp !== f.picks.stamp) f.picks = null;     // 파일이 바뀌어 고른 자리가 맞지 않는다
        else if (f.picks) dropPicks(f, f.result?.stale || []);
      const found = done.reduce((s, i) => s + i.result.total, 0);
      const bad = r.items.filter((i) => i.status === '오류').length;
      const check = done.filter((i) => needsLook(i.result)).length;
      const tail = [bad ? `${bad}개는 오류` : '', check ? `${check}개는 직접 확인이 필요합니다` : ''].filter(Boolean).join(', ');
      if (r.stopped) toast('멈췄습니다. 처리하지 않은 파일은 그대로입니다');
      else if (tool === 'scan') toast(`검사를 마쳤습니다. 파일 ${done.length}개에서 ${found}건을 찾았습니다${tail ? ` (${tail})` : ''}`, null, null, tail ? 7000 : 0);
      else toast(`끝났습니다. 파일 ${done.length}개에서 ${found}건을 가려 ‘이름_마스킹’ 파일로 저장했습니다${tail ? ` (${tail})` : ''}`, null, null, 7000);
    }, targets);
  }

  const needsLook = (r) => r.remaining > 0 || r.unsure > 0 || r.image_only_pages.length > 0 || !!r.ocr_error || r.ocr_pages.length > 0;
  const lookNotes = (r) => [
    r.remaining ? `다시 검사했더니 ${r.remaining}건이 남아 있습니다. 결과 파일을 꼭 확인하세요.` : '',
    r.image_only_pages.length ? `글자 정보가 없는 쪽(스캔 그림): ${r.image_only_pages.join(', ')}쪽 — 찾지 못했을 수 있으니 직접 확인하세요.` : '',
    r.ocr_pages.length ? `글자 인식으로 찾은 쪽: ${r.ocr_pages.join(', ')}쪽 — 인식이 틀려 빠졌을 수 있으니 확인하세요.` : '',
    r.ocr_error ? `글자 인식 실패: ${r.ocr_error}` : '',
    ...r.notes].filter(Boolean);
  const row = (f, draw) => {
    const r = f.result;
    const status = f.status === '처리 중' ? f.message
      : f.status === '완료' ? (r.scanned ? (r.total ? `${r.total}건 찾음 (아직 가리지 않음)` : '찾은 개인정보가 없습니다') : (r.total ? `${r.total}건 가림` : '가릴 것이 없어 정리만 했습니다'))
          + (r.remaining ? ` · ${r.remaining}건 남음` : '') + (r.unsure ? ` · 이름인지 알 수 없는 칸 ${r.unsure}곳은 그대로 둠` : !r.remaining && needsLook(r) ? ' · 확인 필요' : '') + (r.scanned ? picksText(f) : r.skipped ? ` · 뺀 ${r.skipped}곳은 가리지 않음` : '')
        : f.status === '오류' ? f.error : f.status;
    const counts = r ? r.counts.slice(0, 3).map(([k, n]) => `${k} ${n}`).join(' · ') + (r.counts.length > 3 ? ` 외 ${r.counts.length - 3}종` : '') : '';
    const open = view.open === f.path;
    return docRow(f, {
      badge: extOf(f.name).slice(0, 4).toUpperCase(), status, warn: r && needsLook(r),
      meta: [counts || size(f.size)],
      actions: [r && r.output ? openBtn(r.output, '결과 열기') : r && r.scanned ? openBtn(f.path, '열기') : null,
        f.locked ? h('button', { class: 'btn', type: 'button', disabled: !!view.running, onclick: () => askPassword(f, () => start('scan', [f])) }, '암호 넣기') : null,
        r?.stamp && r.pages ? h('button', { class: 'btn', type: 'button', disabled: !!view.running, title: '쪽 그림을 보며 가리지 않을 곳을 빼거나, 도장·서명처럼 못 찾은 곳을 더합니다', onclick: () => pickOnPages(f, draw) }, '쪽에서 고르기') : null,
        folderBtn(r?.output || f.path),
        r && (r.total || lookNotes(r).length) ? toggleBtn(view, f, r.scanned ? '찾은 것' : '가린 것', draw) : null,
        removeBtn(view, f, draw)],
      details: open && r ? h('div', { class: 'doc-details' },
        lookNotes(r).map((n) => h('p', { class: 'look' }, n)),
        r.total ? h('table', null, h('tr', null, h('th', null, '위치'), h('th', null, '종류'), h('th', null, '값 (일부만 보임)')),
          r.findings.map((x) => h('tr', null, h('td', null, x.where || '—'), h('td', null, x.kind), h('td', null, x.value)))) : null,
        r.total > r.findings.length ? h('p', { class: 'sub' }, `외 ${r.total - r.findings.length}건은 줄였습니다.`) : null) : null,
    });
  };
  const summary = () => {
    if (!view.files.length) return '';
    const done = view.files.filter((f) => f.status === '완료');
    const bad = view.files.filter((f) => f.status === '오류').length;
    return [view.running ? `${view.running === 'scan' ? '검사' : '가리는'} 중 · ${view.files.filter((f) => ['완료', '오류', '취소됨'].includes(f.status)).length}/${view.files.length}` : `파일 ${view.files.length}개`,
      done.length ? `${done.reduce((s, f) => s + f.result.total, 0)}건 ${done.every((f) => f.result.scanned) ? '찾음' : '처리'}` : '',
      bad ? `오류 ${bad}개` : ''].filter(Boolean).join(' · ');
  };
  docFrame('mask', panel, { options, buttons, row, summary,
    empty: [h('strong', null, '개인정보를 가릴 파일을 넣어 주세요'), '‘검사만 하기’로 무엇이 몇 건 있는지 먼저 보고, ‘가리기’로 ‘이름_마스킹’ 파일을 만듭니다. 결과 파일은 보내기 전에 한 번 열어 확인해 주세요.'] });
}

// 쪽에서 고른 것: picks = { stamp, pages: { 쪽(0부터): { off: { 열쇠: 사각형들 }, add: [[x0, y0, x1, y1] (보이는 쪽에 대한 비율)] } } }
const picksOf = (f, page) => (f.picks?.pages[page] || { off: {}, add: [] });
function picksCount(f) {
  const pages = Object.values(f.picks?.pages || {});
  return { off: pages.reduce((s, p) => s + Object.keys(p.off).length, 0), add: pages.reduce((s, p) => s + p.add.length, 0) };
}
function picksText(f) {
  const { off, add } = picksCount(f);
  return [off ? ` · ${off}곳은 가리지 않음` : '', add ? ` · ${add}곳 직접 더함` : ''].join('');
}
function dropPicks(f, stale) {                  // 설정을 바꿔 다시 검사해, 지금 찾은 자리와 맞지 않게 된 ‘뺀 곳’을 지운다
  if (!stale.length) return;
  const keys = stale.map(([page, i]) => [page, Object.keys(f.picks.pages[page]?.off || {})[i]]);
  for (const [page, key] of keys) delete f.picks.pages[page]?.off[key];
  toast(`검사 결과가 달라져, ${f.name}에서 빼 두었던 ${stale.length}곳은 다시 가립니다`, null, null, 7000);
}
const picksToSend = (f) => (f.picks ? { stamp: f.picks.stamp,
  pages: Object.fromEntries(Object.entries(f.picks.pages).map(([n, p]) => [n, { exclude: Object.values(p.off), add: p.add }])) } : null);

function askPassword(f, done, action = '열어서 검사', note = '암호는 저장하지 않습니다. 가린 결과 파일에는 암호가 걸리지 않습니다.') {                  // 암호는 이 창이 열려 있는 동안만 기억한다
  const input = h('input', { class: 'input', type: 'password', autocomplete: 'off', 'aria-label': 'PDF 암호' });
  openScrim(h('form', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': 'PDF 암호 넣기', onsubmit: (e) => {
    e.preventDefault();
    if (!input.value) { input.focus(); return; }
    f.password = input.value; closeScrim(); done();
  } }, h('h2', null, 'PDF 암호 넣기'), h('p', { class: 'sub' }, f.name), input,
  h('p', { class: 'sub' }, note),
  h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '취소'), h('button', { class: 'btn primary', type: 'submit' }, action))));
  input.focus();
}

function pickOnPages(f, redraw) {
  const stamp = f.result.stamp;
  const title = h('strong', null, ''), info = h('p', { class: 'sub pick-info', 'aria-live': 'polite' });
  const sheet = h('div', { class: 'pick-sheet' });
  const prev = h('button', { class: 'btn', type: 'button', 'aria-label': '앞 쪽', onclick: () => show(now.page - 1) }, '‹');
  const next = h('button', { class: 'btn', type: 'button', 'aria-label': '다음 쪽', onclick: () => show(now.page + 1) }, '›');
  const nextFound = h('button', { class: 'btn ghost', type: 'button', onclick: () => {
    show(now.found_on.find((n) => n > now.page) ?? now.found_on[0]);
  } }, '찾은 것이 있는 다음 쪽');
  const box = h('div', { class: 'dialog pick-dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': `${f.name} 쪽에서 고르기` },
    h('h2', null, f.name),
    h('p', { class: 'sub' }, '노란 상자를 누르면 그곳은 가리지 않습니다. 다시 누르면 되돌립니다. 빈 곳을 끌면 가릴 곳을 더하고, 파란 상자를 누르면 뺍니다.'),
    h('div', { class: 'pick-nav' }, prev, title, next, h('span', { class: 'grow' }), nextFound), sheet, info,
    h('div', { class: 'dialog-foot' }, h('button', { class: 'btn primary', type: 'button', onclick: () => { closeScrim(); redraw(); } }, '다 골랐습니다')));
  let now = null, seq = 0, first = true;

  const edit = (change) => {                     // 이 쪽에서 고른 것을 바꾼다
    f.picks ||= { stamp, pages: {} };
    const p = f.picks.pages[now.page] ||= { off: {}, add: [] };
    change(p);
    if (!Object.keys(p.off).length && !p.add.length) delete f.picks.pages[now.page];
    if (!Object.keys(f.picks.pages).length) f.picks = null;
    redraw();
    draw();
  };
  const place = (r) => `left:${r[0] * 100}%;top:${r[1] * 100}%;width:${(r[2] - r[0]) * 100}%;height:${(r[3] - r[1]) * 100}%`;
  function draw() {
    const picks = picksOf(f, now.page);
    const had = sheet.contains(document.activeElement) ? document.activeElement.dataset.key : null;
    sheet.querySelectorAll('.pick-box').forEach((b) => b.remove());
    now.boxes.forEach((b) => {
      const key = JSON.stringify(b.rects), off = key in picks.off;
      b.view.forEach((r, i) => sheet.append(h('button', { class: `pick-box ${off ? 'off' : ''}`, type: 'button', style: place(r), 'data-key': `${key}${i}`, tabindex: i ? '-1' : '0',
        'aria-pressed': String(!off), 'aria-label': `${b.kind} ${b.value} 가리기`, title: `${b.kind} · ${off ? '가리지 않음' : '가림'}`,
        onclick: () => edit((p) => { if (off) delete p.off[key]; else p.off[key] = b.rects; }) })));
    });
    picks.add.forEach((r, i) => sheet.append(h('button', { class: 'pick-box add', type: 'button', style: place(r), 'data-key': `add${i}`, 'aria-label': `직접 더한 곳 ${i + 1} 빼기`, title: '직접 더한 곳 (누르면 뺍니다)',
      onclick: () => edit((p) => { p.add.splice(i, 1); }) })));
    if (had) [...sheet.querySelectorAll('.pick-box')].find((b) => b.dataset.key === had)?.focus();
    const off = Object.keys(picks.off).length;
    info.textContent = [`이 쪽에서 ${now.boxes.length}곳을 찾았습니다`, off ? `${off}곳은 가리지 않습니다` : '', picks.add.length ? `${picks.add.length}곳을 직접 더했습니다` : ''].filter(Boolean).join(' · ');
  }
  async function show(page) {
    const mine = ++seq;
    let r;
    prev.disabled = next.disabled = nextFound.disabled = true;
    try { r = await api('doc_page', { path: f.path, page, stamp, password: f.password || '', width: Math.round(Math.min(900, innerWidth) * Math.min(2, devicePixelRatio || 1)) }); } catch (e) {
      if (mine === seq) { toast(e.message); if (!now) closeScrim(); else sync(); }
      return;
    }
    if (mine !== seq || !box.isConnected) return;
    now = r;
    if (first) { first = false; if (r.found_on.length && !r.found_on.includes(r.page)) { show(r.found_on[0]); return; } }
    fill(sheet, h('img', { src: r.image, alt: `${r.page + 1}쪽`, draggable: 'false' }));
    sheet.style.aspectRatio = String(1 / r.ratio);
    sheet.parentElement.scrollTop = 0;
    draw();
    sync();
  }
  function sync() {
    title.textContent = `${now.page + 1} / ${now.pages}쪽`;
    prev.disabled = now.page <= 0;
    next.disabled = now.page >= now.pages - 1;
    nextFound.disabled = !now.found_on.some((n) => n !== now.page);
  }

  // 빈 곳을 끌어 가릴 곳을 더한다
  let from = null, ghost = null;
  const at = (e) => { const b = sheet.getBoundingClientRect(); return [(e.clientX - b.left) / b.width, (e.clientY - b.top) / b.height].map((v) => Math.max(0, Math.min(1, v))); };
  const span = (a, b) => [Math.min(a[0], b[0]), Math.min(a[1], b[1]), Math.max(a[0], b[0]), Math.max(a[1], b[1])];
  const drop = () => { from = null; ghost?.remove(); ghost = null; };
  sheet.addEventListener('pointerdown', (e) => {
    if (e.button || !now || e.target.closest('.pick-box')) return;
    e.preventDefault();
    sheet.setPointerCapture(e.pointerId);
    from = at(e); ghost = h('div', { class: 'pick-ghost' }); sheet.append(ghost);
  });
  sheet.addEventListener('pointermove', (e) => { if (from) ghost.style.cssText = place(span(from, at(e))); });
  sheet.addEventListener('pointercancel', drop);
  sheet.addEventListener('pointerup', (e) => {
    if (!from) return;
    const r = span(from, at(e)), b = sheet.getBoundingClientRect();
    drop();
    if ((r[2] - r[0]) * b.width > 4 && (r[3] - r[1]) * b.height > 4) edit((p) => { p.add.push(r); });
  });
  openScrim(box);
  box.querySelector('.dialog-foot button').focus();
  show(0);
}

// ---------------------------------------------------------------------- 용량 줄이기 (한글·PDF)

function shrinkPanel(panel, tool = 'shrink') {   // tool: shrink(PDF) 나 hwp(한글). 줄이는 일은 프로그램이 확장자를 보고 나눈다
  const view = V.tools[tool];
  const modes = h('div', { class: 'chips', role: 'radiogroup', 'aria-label': '줄이는 방식' });
  const targetInput = h('input', { class: 'input mb', type: 'number', min: '0.5', step: '0.5', value: view.target, 'aria-label': '목표 용량 (MB)',
    oninput: (e) => { view.target = e.target.value; } });
  const drawModes = () => fill(modes, ...SHRINK_MODES.map(([key, label, hint]) => h('button', { class: 'chip', type: 'button', role: 'radio', title: hint,
    'aria-checked': String(view.mode === key), 'aria-pressed': String(view.mode === key), disabled: !!view.running,
    onclick: () => { view.mode = key; drawModes(); if (key === 'target') targetInput.focus(); } }, label)),
  view.mode === 'target' ? h('span', { class: 'mb-box' }, targetInput, 'MB') : null,
  h('span', { class: 'mode-hint' }, SHRINK_MODES.find(([k]) => k === view.mode)[2]));
  const skipBox = h('label', { class: 'check-line' }, h('input', { type: 'checkbox', checked: view.skip, onchange: (e) => { view.skip = e.target.checked; } }),
    '이미 작은 그림(150KB·1500픽셀 이하)은 손대지 않기');
  const options = { el: h('div', { class: 'options' }, h('div', { class: 'line' }, h('span', null, '방식'), modes), h('div', { class: 'line' }, h('span', null, '그림'), skipBox)),
    draw: () => { drawModes(); skipBox.firstChild.disabled = !!view.running; } };

  const runBtn = h('button', { class: 'btn primary', type: 'button', onclick: () => (view.running ? api('doc_stop').catch(() => {}) : run()) });
  const buttons = { el: [runBtn], draw: () => { runBtn.textContent = view.running ? '멈추기' : '용량 줄이기'; runBtn.disabled = !view.running && !view.files.length; } };

  function run() {
    const options = view.mode === 'mail' ? { target_mb: 10 } : view.mode === 'target' ? { target_mb: Number(view.target) } : { preset: view.mode };
    if (view.mode === 'target' && !(Number(view.target) > 0)) { toast('목표 용량을 MB 로 적어 주세요'); targetInput.focus(); return; }
    options.skip_small = view.skip;
    runDocJob(view, 'shrink', options, (r) => {
      const ok = r.items.filter((i) => i.result?.output).length, bad = r.items.filter((i) => i.status === '오류').length;
      toast(r.stopped ? '멈췄습니다. 처리 중이던 파일의 원본은 그대로입니다' : `끝났습니다. ${ok}개를 줄였습니다${bad ? `, ${bad}개는 오류` : ''}`);
    });
  }

  const row = (f, draw) => {
    const r = f.result;
    const status = f.status === '처리 중' ? `${f.pct}% · ${f.message}`
      : f.status === '완료' ? (r.output ? (r.target && !r.target_reached ? '완료 (목표 용량에는 못 미침)' : '완료') : '그대로 (줄일 것이 없음)')
        : f.status === '오류' ? f.error : f.status;
    return docRow(f, {
      badge: extOf(f.name).toUpperCase(), status,
      meta: r && r.output ? [size(r.before), ' → ', h('strong', null, size(r.after)), h('span', { class: 'saved-pct' }, ` −${pct(r.before, r.after)}%`)] : [size(f.size)],
      actions: [r && r.output ? openBtn(r.output, '결과 열기') : null, folderBtn(r?.output || f.path),
        r && r.details.length ? toggleBtn(view, f, '그림별 결과', draw) : null, removeBtn(view, f, draw)],
      details: view.open === f.path && r ? h('div', { class: 'doc-details' },
        h('p', null, `그림 ${r.images}개 중 ${r.recoded}개를 줄였습니다${r.removed ? `, 쓰지 않는 그림 ${r.removed}개를 뺐습니다` : ''}.${r.steps > 1 ? ` (${r.steps}단계까지 낮춤)` : ''}`),
        r.notes.length ? h('p', { class: 'sub' }, r.notes.join(' · ')) : null,
        h('table', null, h('tr', null, h('th', null, '그림'), h('th', null, '크기'), h('th', null, '용량'), h('th', null, '')),
          r.details.map((d) => h('tr', { class: d.note ? 'kept' : '' },
            h('td', null, d.name),
            h('td', null, d.size_before ? (d.note ? d.size_before.join('×') : `${d.size_before.join('×')} → ${d.size_after.join('×')}`) : '—'),
            h('td', null, d.note && d.after === d.before ? size(d.before) : `${size(d.before)} → ${size(d.after)}`),
            h('td', null, d.note || `−${pct(d.before, d.after)}%`))))) : null,
    });
  };
  const summary = () => {
    if (!view.files.length) return '';
    const done = view.files.filter((f) => f.result?.output);
    const before = done.reduce((s, f) => s + f.result.before, 0), after = done.reduce((s, f) => s + f.result.after, 0);
    const bad = view.files.filter((f) => f.status === '오류').length;
    return [view.running ? `처리 중 · ${view.files.filter((f) => ['완료', '오류', '취소됨'].includes(f.status)).length}/${view.files.length}` : `파일 ${view.files.length}개`,
      done.length ? `줄인 파일 ${done.length}개: ${size(before)} → ${size(after)} (−${pct(before, after)}%)` : '',
      bad ? `오류 ${bad}개` : ''].filter(Boolean).join(' · ');
  };
  docFrame(tool, panel, { options, buttons, row, summary,
    empty: [h('strong', null, `줄일 ${DOC_TOOLS[tool].word} 파일을 넣어 주세요`), '사진이 많이 들어간 문서일수록 많이 줄어듭니다. 원본은 그대로 두고 ‘이름_용량줄임’ 으로 따로 저장합니다.'] });
}

function pickDocs(done, wholeFolder, tool, one = '') {    // 폴더를 돌아다니며 파일을 골라 넣는다. one: 하나만 고를 때의 제목
  const { exts, word } = DOC_TOOLS[tool];
  const body = h('div', { class: 'dialog wide', role: 'dialog', 'aria-modal': 'true', 'aria-label': wholeFolder ? '넣을 폴더 고르기' : '넣을 파일 고르기' });
  let seq = 0;
  const show = async (path) => {
    const mine = ++seq;                          // 폴더를 빨리 넘길 때 늦게 온 앞 폴더의 답이 지금 화면을 덮지 않게
    let r, files = [];
    try {
      r = await api('dirs', { path });
      if (r.path && !wholeFolder) files = (await api('doc_folder', { path: r.path, exts })).files;
    } catch (e) { if (mine === seq) toast(e.message); return; }
    if (mine !== seq) return;
    const checks = one ? [] : files.map((f) => h('input', { type: 'checkbox', checked: true, 'aria-label': f.name }));
    const addFolder = async () => {
      let res;
      try { res = await api('doc_folder', { path: r.path, exts, recursive: true }); } catch (e) { toast(e.message); return; }
      closeScrim();
      if (!res.files.length) { toast(`이 폴더(하위 폴더 포함)에 ${word} 파일이 없습니다`); return; }
      done(res.files);
      if (res.truncated) toast('파일이 너무 많아 2,000개까지만 넣었습니다');
    };
    fill(body, h('h2', null, one || (wholeFolder ? '넣을 폴더 고르기' : '넣을 파일 고르기')), h('div', { class: 'path' }, r.path || '자주 쓰는 폴더와 드라이브'),
      h('div', { class: 'dirs' }, r.parent != null ? h('button', { type: 'button', onclick: () => show(r.parent) }, '‹ 위 폴더로') : null,
        r.dirs.map((d) => h('button', { class: 'dir', type: 'button', onclick: () => show(d.path) }, d.name)),
        files.map((f, i) => one ? h('button', { type: 'button', onclick: () => { closeScrim(); done([f]); } }, f.name, h('small', { class: 'sub', style: 'float:right' }, size(f.size))) : h('label', { class: 'pick' }, checks[i], h('span', { class: 'grow' }, f.name), h('small', null, size(f.size)))),
        !r.dirs.length && !files.length ? h('p', { class: 'sub', style: 'margin:8px 10px' }, r.path ? `이 폴더에는 하위 폴더도 ${word} 파일도 없습니다.` : '') : null),
      h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '취소'),
        one ? null : wholeFolder ? h('button', { class: 'btn primary', type: 'button', disabled: !r.path, onclick: addFolder }, `이 폴더의 파일 모두 넣기 (하위 폴더 포함)`)
          : h('button', { class: 'btn primary', type: 'button', disabled: !files.length, onclick: () => { const picked = files.filter((_, i) => checks[i].checked); closeScrim(); done(picked); } }, files.length ? '고른 파일 넣기' : '파일이 있는 폴더로 가세요')));
    body.querySelector('button')?.focus();
  };
  openScrim(body);
  show('');
}

// ====================================================================== 새 버전 (업데이트)

const UPD = { result: null, polling: false };
const autoUpdate = () => S.settings.update_auto !== '0';
function drawAbout() {
  const r = UPD.result;
  fill($('#about'), `v${S.version} · `, r?.state === 'new' ? h('strong', { class: 'new-version' }, `새 버전 ${r.release.version}`) : '이 PC 에만 저장');
}
async function checkUpdate(quiet) {
  let r;
  try { r = await api('update_check'); } catch (e) { if (!quiet) toast(e.message); return null; }
  UPD.result = r;
  drawAbout();
  if (quiet && r.state === 'new') toast(`서무비서 새 버전 ${r.release.version} 이 나왔습니다`, '살펴보기', openUpdate, 12000);
  return r;
}
function openUpdate() {
  const body = h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '서무비서 업데이트' });
  const draw = (busy) => {
    const r = UPD.result, up = UPD.state;
    const lines = [];
    const foot = [h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '닫기')];
    if (up?.state === 'downloading') {
      lines.push(h('p', null, `새 버전 ${up.version} 을 내려받는 중… ${up.pct}%`), h('progress', { max: 100, value: up.pct, style: 'width:100%' }),
        h('p', { class: 'sub' }, '다 받으면 맞는 파일인지 확인한 뒤 서무비서를 다시 엽니다. 적던 글은 저장해 둡니다.'));
      foot.length = 0;
    } else if (up?.state === 'restarting') {
      lines.push(h('p', null, h('strong', null, '새 버전으로 다시 여는 중입니다…')), h('p', { class: 'sub' }, '잠시 뒤 새 창이 열립니다. 이 창은 닫혀도 됩니다.'));
      foot.length = 0;
    } else if (busy) {
      lines.push(h('p', { class: 'sub' }, '새 버전을 확인하는 중…'));
    } else if (!r) {
      lines.push(h('p', null, `지금 버전은 ${S.version} 입니다.`));
    } else if (r.state === 'error') {
      lines.push(h('p', null, '새 버전을 확인하지 못했습니다.'), h('p', { class: 'sub' }, `인터넷이 막혀 있을 수 있습니다. (${r.error})`));
    } else if (r.state === 'latest') {
      lines.push(h('p', null, `지금 버전 ${S.version} 이 가장 새 버전입니다.`));
    } else {
      lines.push(h('p', null, h('strong', null, `새 버전 ${r.release.version}`), ` 이 나왔습니다. (지금 ${S.version})`));
      if (r.release.notes) lines.push(h('pre', { class: 'release-notes' }, r.release.notes));
      if (up?.state === 'error') lines.push(h('p', { class: 'look' }, up.error));
      if (r.self_update && r.release.can_self_update) foot.push(h('button', { class: 'btn primary', type: 'button', onclick: start }, '지금 업데이트'));
      else lines.push(h('p', { class: 'sub' }, r.self_update ? '이 버전은 자동으로 바꿀 수 없습니다. 릴리스 페이지에서 WorkNote.exe 를 받아 바꿔 주세요.' : '파이썬으로 실행 중이라 직접 바꿀 수 없습니다. 저장소를 새로 받아 주세요.'));
      foot.splice(1, 0, h('button', { class: 'btn ghost', type: 'button', onclick: () => api('update_page').catch((e) => toast(e.message)) }, '릴리스 페이지'));
    }
    if (foot.length && !(r?.state === 'new')) foot.push(h('button', { class: 'btn primary', type: 'button', disabled: !!busy, onclick: async () => { draw(true); await checkUpdate(false); draw(); } }, '새 버전 확인'));
    fill(body, h('h2', null, '서무비서 업데이트'), ...lines,
      up?.state === 'downloading' || up?.state === 'restarting' ? null : h('label', { class: 'check-line', style: 'margin:12px 0 0' },
        h('input', { type: 'checkbox', checked: autoUpdate(), onchange: (e) => setting('update_auto', e.target.checked ? '1' : '0') }), '켤 때 새 버전이 있는지 확인하기'),
      h('p', { class: 'fine', style: 'margin-top:10px' }, '버전 번호만 확인하며, 문서나 자료는 보내지 않습니다.'),
      foot.length ? h('div', { class: 'dialog-foot' }, foot) : null);
  };
  async function start() {
    if (excelUnsaved()) { toast('엑셀에 저장하지 않은 표가 있습니다. 저장한 뒤 업데이트해 주세요', null, null, 7000); return; }      // 업데이트하면 프로그램이 다시 켜진다
    await flushAll();
    try { UPD.state = await api('update_start'); } catch (e) { toast(e.message); return; }
    draw();
    while (UPD.state.state === 'downloading') {
      await new Promise((ok) => setTimeout(ok, 400));
      try { UPD.state = await api('update_poll'); } catch { UPD.state = { ...UPD.state, state: UPD.state.pct >= 100 ? 'restarting' : 'error', error: '프로그램과 연결이 끊겼습니다.' }; }
      if (body.isConnected) draw();
    }
    if (UPD.state.state === 'restarting' && !body.isConnected) { openScrim(body); draw(); }
  }
  openScrim(body);
  draw();
  body.querySelector('.btn.primary, .btn')?.focus();
}

// ====================================================================== 통합 검색 (Ctrl+K)

function runQuick(a) {                           // 바로 답하기(quick.js)를 골랐을 때
  const fail = (e) => toast(`넣지 못했습니다. ${e.message}`);
  const redraw = () => { if (route().page === 'home') homePage(); };
  if (a.copy) copy(a.copy, `‘${a.copy}’`).catch((e) => toast(e.message));
  else if (a.company) { Object.assign(V.company, { text: a.company, result: null, error: '' }); go('company'); requestAnimationFrame(() => $('.biz-ask .btn')?.click()); }
  else if (a.todo) create('actions', { meeting_id: 0, ...a.todo }).then(() => { toast('할 일에 넣었습니다'); redraw(); }).catch(fail);
  else if (a.note) create('notes', { title: '', body: a.note }).then(() => { toast('메모로 저장했습니다'); redraw(); }).catch(fail);
}
function openPalette() {
  if ($('.scrim')) return;                       // 다른 창에 적던 것이 있을 수 있다
  flushAll();
  const commands = [
    ...PAGES.map(([key, label]) => ({ kind: '이동', title: label, run: () => go(key) })),
    { kind: '만들기', title: '새 메모', run: async () => { go('notes', (await create('notes', { color: 'yellow' })).id); requestAnimationFrame(() => $('.title-input')?.focus()); } },
    { kind: '만들기', title: '새 연락처', run: async () => { go('contacts', (await create('contacts')).id); requestAnimationFrame(() => $('.title-input')?.focus()); } },
    { kind: '만들기', title: '연락처 붙여넣기로 추가', run: () => goThen('contacts', () => pasteContacts()) },
    { kind: '도구', title: '겹치는 연락처 합치기 (중복 정리)', run: () => goThen('contacts', () => mergeContacts()) },
    { kind: '이동', title: '포스트잇 판', run: () => { S.settings.note_view = 'board'; setting('note_view', 'board').catch(() => {}); go('notes'); } },
    ...(S.meetings.length ? [{ kind: '이동', title: '지난 회의록', run: () => go('meetings') }] : []),
    ...(MOBILE ? [] : [{ kind: '도구', title: '한글 작성 도우미 (빠른 실행, 공문, 표, 글 다듬기, 문구)', words: Quick.WORDS.write, run: () => go('write') }, { kind: '도구', title: '한글 문서 여러 부 만들기 (명단으로 채우기)', words: Quick.WORDS.merge, run: () => { WRITE.tab = 'merge'; go('write'); } }, { kind: '도구', title: '기업조회 (영업 상태, 회사 개요)', words: Quick.WORDS.company, run: () => go('company') }, { kind: '도구', title: '개인정보 가리기 (주민등록번호·전화번호 지우기)', words: Quick.WORDS.mask, run: () => go('mask') }, { kind: '도구', title: '엑셀 (값 가져오기, 교차 검증, 일괄 계산, 골라내기, 합치기·나누기, 집계표)', words: Quick.WORDS.excel, run: () => go('excel') }, { kind: '도구', title: '한글 서식', words: Quick.WORDS.forms, run: () => openTool('forms') }, ...Object.keys(DOC_TOOLS).filter((key) => key !== 'mask').map((key) => ({ kind: '도구', title: DOC_TOOLS[key].title, words: Quick.WORDS[key], run: () => openTool(key) }))]),
    ...(MOBILE ? [] : [{ kind: '도구', title: '중복 파일 정리', words: Quick.WORDS.dupes, run: () => { V.files.dupes = true; go('files'); } }]),
    ...Object.keys(OFFICE_TABS).map((key) => ({ kind: '도구', title: OFFICE_TABS[key].find, words: Quick.WORDS[key], run: () => openOffice(key) })),
    ...(MOBILE ? [] : Object.entries(EXCEL_JOBS).map(([job, [title, words]]) => ({ kind: '엑셀', title, words, run: () => excelJob(job) }))),
    ...(S.autostart_ok ? [{ kind: '설정', title: '윈도우 시작 시 자동 실행', words: '부팅 시작프로그램', run: () => go('settings') }] : []),
    { kind: '도구', title: '주간 정리 (주간 업무 보고 글 만들기)', words: Quick.WORDS.weekly, run: () => openWeekly() },
    ...(S.dock_ok ? [{ kind: '설정', title: '화면에 붙이기 · 투명도 (패널, 항상 위)', words: Quick.WORDS.dock, run: openDock }] : []),
    { kind: '설정', title: '밝은 화면 · 어두운 화면 바꾸기', run: toggleTheme },
    ...(MOBILE ? [] : [
      { kind: '자료', title: '자료 백업 (내려받기, 다른 곳에도 남기기)', words: Quick.WORDS.backup, run: openBackup },
      { kind: '자료', title: '백업에서 되살리기', run: restoreBackup },
      { kind: '설정', title: '새 버전 확인 (업데이트)', words: Quick.WORDS.update, run: openUpdate }]),
    { kind: '자료', title: '지운 항목 되살리기 (휴지통)', words: Quick.WORDS.trash, run: openTrash },
    { kind: '자료', title: MOBILE ? 'PC 와 자료 주고받기' : '휴대폰과 자료 주고받기', words: Quick.WORDS.transfer, run: openTransfer },
    ...(S.meetings.length && !MOBILE ? [{ kind: '설정', title: 'AI 정리 설정 (지난 회의록)', run: () => openAiSettings() }] : []),
  ];
  const find = (q) => {
    if (!q.trim()) return commands;
    const out = commands.filter((c) => matches(`${c.title} ${c.words || ''}`, q));
    for (const n of sorted.notes()) if (matches(textOf(n, ['title', 'body']), q)) out.push({ kind: '메모', title: noteTitle(n), desc: firstLine(n.body), run: () => go('notes', n.id) });
    for (const c of sorted.contacts()) if (matches(textOf(c, ['name', 'org', 'dept', 'position', 'mobile', 'phone', 'email', 'memo']), q)) out.push({ kind: '연락처', title: c.name || '이름 없음', desc: [c.org, c.dept, c.mobile || c.phone].filter(Boolean).join(' · '), run: () => go('contacts', c.id) });
    for (const m of sorted.meetings()) if (matches(textOf(m, ['title', 'date', 'place', 'attendees', 'agenda', 'content', 'decisions']), q)) out.push({ kind: '회의록', title: m.title || '제목 없는 회의', desc: dayLabel(m.date), run: () => go('meetings', m.id) });
    for (const a of S.actions) if (matches(`${a.task} ${a.owner}`, q)) out.push({ kind: '할 일', title: a.task, desc: [a.owner, a.done ? '완료' : ''].filter(Boolean).join(' · '), run: () => (a.meeting_id ? go('meetings', a.meeting_id) : go('home')) });
    const quick = Quick.answers(q, ymd(new Date())).filter((a) => !a.company || !MOBILE).map((a) => ({ ...a, run: () => runQuick(a) }));
    out.sort((x, y) => matches(y.title, q) - matches(x.title, q));      // 이름·제목에 맞는 것을 먼저 (나머지 순서는 그대로)
    for (const f of S.forms?.list || []) if (matches(formText(f), q)) out.push({ kind: '서식', title: f.name, desc: f.desc, run: () => { Object.assign(V.forms, { tab: 'forms', q: '', group: '', open: f.file }); go('forms'); } });
    if (!MOBILE) out.push({ kind: '파일', title: `‘${q.trim()}’ 파일 찾기`, desc: '내 PC 에서', run: () => { Object.assign(V.files, { text: q.trim(), hits: [], deep: [], limit: 200 }); go('files'); } });
    return [...quick, ...out].slice(0, 40);
  };
  let found = [], at = 0;
  const results = h('div', { class: 'results', role: 'listbox', id: 'palette-results', 'aria-label': '찾은 것' });
  const input = h('input', { type: 'text', placeholder: MOBILE ? '찾을 말, 또는 30일 뒤 · 1234000 · 할일 금요일까지 회신' : '찾을 말이나 하려는 일, 또는 30일 뒤 · 1234000 · 할일 금요일까지 회신', 'aria-label': '통합 검색', role: 'combobox', 'aria-expanded': 'true', 'aria-autocomplete': 'list', 'aria-controls': 'palette-results' });
  const close = closeScrim;
  const pick = (i) => { const item = found[i]; if (item) { close(); item.run(); } };
  const draw = () => {
    fill(results, ...found.map((r, i) => h('button', { class: 'result', type: 'button', role: 'option', id: `result-${i}`, tabindex: '-1', 'aria-selected': String(i === at), onclick: () => pick(i), onmousemove: () => { if (at !== i) { at = i; draw(); } } },
      h('span', { class: 'kind' }, r.kind), h('span', { class: 't' }, highlight(r.title, input.value)), h('span', { class: 'd' }, r.desc || ''))));
    results.children[at]?.scrollIntoView({ block: 'nearest' });
    if (found[at]) input.setAttribute('aria-activedescendant', `result-${at}`); else input.removeAttribute('aria-activedescendant');
  };
  input.addEventListener('input', () => { found = find(input.value); at = 0; draw(); });
  input.addEventListener('keydown', (e) => {
    if (e.isComposing) return;
    if (e.key === 'ArrowDown') { at = Math.min(at + 1, found.length - 1); draw(); e.preventDefault(); }
    else if (e.key === 'ArrowUp') { at = Math.max(at - 1, 0); draw(); e.preventDefault(); }
    else if (e.key === 'Enter') pick(at);
  });
  openScrim(h('div', { class: 'palette', role: 'dialog', 'aria-modal': 'true', 'aria-label': '통합 검색' }, input, results));
  found = find('');
  draw();
  input.focus();
}

// ====================================================================== 시작

function applyTheme() {
  const dark = (S.settings.theme || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light')) === 'dark';
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  $('#theme').textContent = dark ? '밝은 화면으로' : '어두운 화면으로';
}
function toggleTheme() { setting('theme', document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark').catch(() => {}); applyTheme(); if (route().page === 'settings') settingsPage(); }

function openBackup() {                          // 지금 내려받기와, 자동 백업을 다른 곳에도 남기기
  const box = h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '자료 백업', tabindex: '-1' });
  const setTo = async (path, button) => {
    if (button) button.disabled = true;
    await flushAll();
    try { Object.assign(S.settings, (await api('backup_to', { path })).settings); } catch (e) { toast(e.message, null, null, 7000); }
    draw();
    if (!box.isConnected) openScrim(box);
    box.focus();
    if (path && S.settings.backup_to === path && !S.settings.backup_to_error) toast('그 폴더에도 백업을 남겼습니다');
  };
  const pick = () => { closeScrim(); pickFolder((path) => setTo(path), '백업을 함께 남길 폴더 고르기', '이 폴더에 남기기'); };
  function draw() {
    const { backup_to: to, backup_to_at: at, backup_to_error: error } = S.settings;
    fill(box, h('h2', null, '자료 백업'),
      h('div', { class: 'organize-option' }, h('div', null, h('strong', null, '지금 파일로 내려받기'), h('p', { class: 'sub' }, '메모·연락처·회의록을 모두 담은 파일(.db)입니다.')),
        h('button', { class: 'btn', type: 'button', onclick: () => { download('backup.db'); toast('백업 파일을 내려받습니다'); } }, '내려받기')),
      h('div', { class: 'organize-option' }, h('div', null, h('strong', null, '자동 백업을 다른 곳에도 남기기'),
        h('p', { class: 'sub' }, to ? '하루에 한 번, 최근 7일치를 남깁니다.' : '자동 백업은 이 PC 안에만 있어 PC가 고장 나면 함께 사라집니다. 네트워크 드라이브나 USB의 폴더를 고르면 하루에 한 번 거기에도 남깁니다.'),
        to ? h('p', { class: 'path' }, to) : null,
        to && error ? h('p', { class: 'bad', role: 'alert' }, `남기지 못했습니다. ${error}${at ? ` 마지막으로 남긴 날은 ${dayLabel(at)}입니다.` : ''}`) : to && at ? h('p', { class: 'sub' }, `마지막으로 남긴 때: ${dayLabel(at)} ${at.slice(11, 16)}`) : null,
        h('p', { class: 'sub' }, '암호가 걸리지 않으니, 그 폴더를 여는 사람은 연락처와 회의록도 볼 수 있습니다.')),
        h('div', { class: 'stack' }, to ? h('button', { class: 'btn', type: 'button', onclick: (e) => setTo(to, e.currentTarget) }, '지금 남기기') : null,
          h('button', { class: `btn ${to ? '' : 'primary'}`, type: 'button', onclick: pick }, to ? '폴더 바꾸기' : '폴더 고르기'),
          to ? h('button', { class: 'quiet', type: 'button', onclick: (e) => setTo('', e.currentTarget) }, '그만 남기기') : null)),
      h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '닫기')));
  }
  draw();
  openScrim(box);
  box.focus();
}
async function restoreBackup() {                 // 자동으로 남긴 백업이나 내려받아 둔 파일로 자료를 통째로 되돌린다
  let saved = [];
  try { saved = (await api('backups')).backups; } catch { /* 목록 없이 파일에서만 고른다 */ }
  const box = h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': '백업에서 되살리기' });
  const done = (counts) => {
    sessionStorage.setItem('notice', `백업에서 되살렸습니다. 메모 ${counts.notes}개, 연락처 ${counts.contacts}명, 회의록 ${counts.meetings}개`);
    location.hash = '#/home';
    location.reload();
  };
  const confirm = (label, restore) => {
    const run = async (e) => {
      e.currentTarget.disabled = true;
      try { await flushAll(); done((await restore()).counts); } catch (err) { closeScrim(); toast(err.message); }
    };
    fill(box, h('h2', null, '백업에서 되살리기'),
      h('p', { style: 'margin:10px 0 4px' }, `지금 있는 메모·연락처·회의록을 모두 ‘${label}’ 의 내용으로 바꿉니다.`),
      h('p', { class: 'sub', style: 'margin:0 0 6px' }, '바꾸기 전의 자료는 자동으로 따로 남겨 둡니다.'),
      h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '취소'),
        h('button', { class: 'btn primary', type: 'button', onclick: run }, '이 백업으로 바꾸기')));
    box.querySelector('.btn').focus();
  };
  const picker = h('input', { type: 'file', accept: '.db', hidden: true, onchange: () => {
    const file = picker.files[0];
    if (file) confirm(file.name, async () => api('restore', null, await file.arrayBuffer()));
  } });
  const label = (b) => `${b.auto ? '자동 백업' : b.name.startsWith('합치기') ? '합치기 전 자료' : '되살리기 전 자료'} · ${dayLabel(stampOf(b.mtime))} ${stampOf(b.mtime).slice(11)}`;
  fill(box, h('h2', null, '백업에서 되살리기'),
    h('p', { class: 'sub', style: 'margin:0' }, saved.length ? '되돌릴 때를 고르세요. 날마다 한 번 자동으로 남기는 백업과, 되살리기 직전에 남겨 둔 자료입니다.' : '아직 자동으로 남긴 백업이 없습니다. 내려받아 둔 백업 파일이 있으면 고르세요.'),
    saved.length ? h('div', { class: 'dirs' }, saved.map((b) => h('button', { type: 'button', onclick: () => confirm(label(b), () => api('restore_saved', { name: b.name })) }, label(b), h('small', { class: 'sub', style: 'float:right' }, size(b.size))))) : null,
    h('div', { class: 'dialog-foot' }, picker, h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '취소'),
      h('button', { class: 'btn', type: 'button', onclick: () => picker.click() }, '백업 파일에서 고르기…')));
  openScrim(box);
  box.querySelector('button').focus();
}

function openTransfer() {                        // 휴대폰판 ↔ PC: 옮기기 파일(.json)로 자료를 주고받아 합친다
  const other = MOBILE ? 'PC' : '휴대폰·태블릿', title = `${other}${MOBILE ? '와' : '과'} 자료 주고받기`;
  const box = h('div', { class: 'dialog', role: 'dialog', 'aria-modal': 'true', 'aria-label': title, tabindex: '-1' });
  const close = () => h('button', { class: 'btn', type: 'button', onclick: closeScrim }, '닫기');
  const busy = async (button, label, work) => {   // 암호를 걸고 푸는 데 1초쯤 걸린다. 그동안 또 누르지 않게
    const text = button.textContent;
    button.disabled = true; button.textContent = label;
    try { await work(); } catch (e) { toast(e.message); } finally { button.disabled = false; button.textContent = text; }
  };

  // ---- 받기
  const mergeFile = async (name, buffer) => {
    const { result: r } = await api('merge', null, buffer);
    const parts = [r.added && `새 항목 ${r.added}개`, r.updated && `고친 항목 ${r.updated}개`, r.deleted && `지운 항목 ${r.deleted}개`].filter(Boolean);
    sessionStorage.setItem('notice', parts.length ? `${name} 을 합쳤습니다. ${parts.join(', ')}` : `${name} 에 새로운 것이 없었습니다`);
    location.reload();
  };
  const askPassword = (name, sealed) => {
    const input = h('input', { type: 'text', class: 'input', autocomplete: 'off', autocapitalize: 'off', spellcheck: false });
    const go = h('button', { class: 'btn primary', type: 'submit' }, '합치기');
    fill(box, h('form', { class: 'move-form', onsubmit: (e) => {
      e.preventDefault();
      if (!input.value.trim()) { input.focus(); return; }
      busy(go, '여는 중…', async () => {
        try { await mergeFile(name, await unsealMove(sealed, input.value)); } catch (err) { input.select(); throw err; }
      });
    } }, h('h2', null, '암호가 걸린 파일입니다'),
      h('label', { class: 'field' }, h('span', null, `${other}에서 파일을 만들 때 정한 암호`), input),
      h('div', { class: 'dialog-foot' }, h('button', { class: 'btn', type: 'button', onclick: main }, '뒤로'), go)));
    input.focus();
  };
  const picker = h('input', { type: 'file', accept: '.json,application/json', hidden: true, onchange: async () => {
    const file = picker.files[0];
    if (!file) return;
    picker.value = '';                           // 같은 파일을 다시 골라도 받도록 (암호를 틀린 뒤 등)
    try {
      await flushAll();
      const buffer = await file.arrayBuffer(), sealed = sealedMove(buffer);
      if (sealed) askPassword(file.name, sealed); else await mergeFile(file.name, buffer);
    } catch (e) { toast(e.message); }
  } });

  // ---- 보내기
  const make = async (password) => {             // → { file, at }: 만든 파일과, 그 안에 담긴 자료의 때
    await flushAll();
    const text = MOBILE ? window.LOCAL_DOWNLOAD('move.json').text : await fetch(`/download/move.json?t=${TOKEN}`).then((r) => { if (!r.ok) throw new Error('파일을 만들지 못했습니다.'); return r.text(); });
    const at = JSON.parse(text).exported;
    return { file: new File([password ? await sealMove(text, password) : text], `worknote-move-${ymd(new Date()).replace(/-/g, '')}.json`, { type: 'application/json' }), at };
  };
  const ready = ({ file, at }, password) => {    // 만든 뒤: 휴대폰은 여기서 눌러야 공유 창이 열린다 (만드는 동안 시간이 지나면 브라우저가 막는다)
    const sent = async () => { if (MOBILE) { S.settings = (await api('sent', { at })).settings; if (location.hash === '#/home' || !location.hash) homePage(); } };
    const save = async () => { saveBlob(file, file.name); await sent(); };
    const share = async () => {
      try { await navigator.share({ files: [file], title: file.name }); } catch (e) { if (e.name !== 'AbortError') await save(); return; }
      await sent();
      toast('옮기기 파일을 보냈습니다');
    };
    const canShare = MOBILE && !!navigator.canShare?.({ files: [file] });
    fill(box, h('h2', null, '옮기기 파일을 만들었습니다'),
      h('p', { class: 'sub', style: 'margin:0' }, `${file.name} (${size(file.size)})`),
      password ? h('div', { class: 'move-pass' }, h('div', null, h('span', { class: 'sub' }, '파일 암호'), h('code', null, password)),
        h('button', { class: 'btn', type: 'button', onclick: async () => { try { await navigator.clipboard.writeText(password); toast('암호를 복사했습니다'); } catch { toast('복사하지 못했습니다. 암호를 적어 두세요'); } } }, '암호 복사')) : null,
      h('p', { class: 'fine', style: 'margin:0' }, password ? `${other}에서 합칠 때 이 암호를 넣어야 합니다. 저장해 두지 않으니 지금 적어 두고, 파일과 같은 메일·메신저에는 적지 마세요. 잊으면 파일을 다시 만들면 됩니다.`
        : '암호가 없어 파일을 가진 사람은 누구나 내용을 볼 수 있습니다. 옮긴 뒤에는 메일·메신저에서 지워 주세요.'),
      h('div', { class: 'dialog-foot' }, close(),
        canShare ? h('button', { class: 'btn', type: 'button', onclick: save }, '이 기기에 저장') : null,
        h('button', { class: 'btn primary', type: 'button', onclick: canShare ? share : save }, canShare ? '보내기' : '파일 저장')));
    box.querySelector('.btn.primary').focus();
  };

  const main = () => {
    const pass = h('input', { type: 'text', class: 'input', autocomplete: 'off', autocapitalize: 'off', spellcheck: false, placeholder: `${VAULT.min}자 이상` });
    const plain = h('input', { type: 'checkbox', onchange: () => { pass.disabled = auto.disabled = plain.checked; } });
    const auto = h('button', { class: 'btn', type: 'button', onclick: () => { pass.value = makePassword(); } }, '암호 만들기');
    const go = h('button', { class: 'btn primary', type: 'submit' }, '옮기기 파일 만들기');
    fill(box, h('h2', null, title),
      h('p', { class: 'sub', style: 'margin:0' }, '메모·연락처·회의록(손글씨 포함)·할 일을 파일 하나로 주고받습니다. 합치면 새 항목은 더하고, 같은 항목은 더 늦게 고친 쪽을 남기고, 한쪽에서 지운 항목은 다른 쪽에서도 지웁니다.'),
      h('form', { class: 'move-form move-box', onsubmit: (e) => {
        e.preventDefault();
        const password = plain.checked ? '' : pass.value.trim();
        if (!plain.checked && password.length < VAULT.min) { toast(`암호를 ${VAULT.min}자 이상 적거나 ‘암호 만들기’를 누르세요`); pass.focus(); return; }
        busy(go, '만드는 중…', async () => ready(await make(password), password));
      } }, h('strong', null, `${other}${MOBILE ? '로' : '으로'} 보내기`),
        h('label', { class: 'field' }, h('span', null, '파일 암호'), h('span', { class: 'move-line' }, pass, auto)),
        h('label', { class: 'check-line' }, plain, '암호 없이 만들기'),
        go),
      h('div', { class: 'organize-option' }, h('div', null, h('strong', null, `${other}에서 받기`), h('p', { class: 'sub' }, `받은 옮기기 파일을 지금 자료에 합칩니다.${MOBILE ? '' : ' 합치기 전 자료는 백업으로 따로 남깁니다.'}`)),
        h('button', { class: 'btn', type: 'button', onclick: () => picker.click() }, '받은 파일 합치기…')),
      h('p', { class: 'fine', style: 'margin:0' }, '설정과 AI 키는 파일에 들어가지 않습니다.'),
      h('div', { class: 'dialog-foot' }, picker, close()));
    if (!MOBILE) pass.focus();
  };
  main();
  openScrim(box);
  (MOBILE ? box : box.querySelector('.input')).focus();      // 휴대폰은 자판이 바로 올라오지 않게 창에만
}

document.addEventListener('keydown', (e) => {
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') { e.preventDefault(); openPalette(); }
  else if (e.key === 'Escape') { if (!closeScrim() && !closeInkPad() && !closePreview()) (menuCloser || closeLayer)(); }
});
$('#palette-open').addEventListener('click', openPalette);
$('#theme').addEventListener('click', toggleTheme);
$('#about').addEventListener('click', () => (MOBILE ? openTransfer() : openUpdate()));
window.addEventListener('beforeunload', (e) => { if (docRunning()) e.preventDefault(); });     // 문서를 처리하는 중일 때 닫으면 묻는다
window.addEventListener('dragover', (e) => { if (!e.target.closest?.('.dropzone')) e.preventDefault(); });    // 창 아무 데나 놓아도 파일이 브라우저로 열리지 않게
for (const id of ['#dock', '#dock-mini']) $(id)?.addEventListener('click', openDock);
if (MOBILE) {
  window.addEventListener('pagehide', () => { flushAll(); });
  document.addEventListener('visibilitychange', () => { if (document.hidden) flushAll(); });     // 휴대폰은 앱을 내릴 때 저장한다
} else {
  window.addEventListener('pagehide', () => { flushAll(); navigator.sendBeacon(`/api/bye?t=${TOKEN}`, JSON.stringify({ window: WINDOW })); });
  setInterval(() => api('ping').catch(() => {}), 20000);
}

(async function boot() {
  try {
    S = await api('boot');
  } catch (e) {
    fill(main, h('div', { class: 'empty' }, h('strong', null, '자료를 불러오지 못했습니다'), '서무비서를 다시 실행해 주세요.'));
    return;
  }
  if (MOBILE) $('#about').textContent = `v${S.version} · 이 기기에만 저장`; else drawAbout();
  applyTheme();
  render();
  startDock();
  const notice = sessionStorage.getItem('notice');
  if (notice) { sessionStorage.removeItem('notice'); toast(notice); }
  if (S.notice) toast(S.notice, '알겠습니다', () => {}, 60000);
  if (!MOBILE && autoUpdate()) setTimeout(() => checkUpdate(true), 4000);       // 켤 때 새 버전 확인 (조용히, 실패해도 알리지 않는다)
})();
