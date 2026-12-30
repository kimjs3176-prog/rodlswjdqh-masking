// SPDX-License-Identifier: AGPL-3.0-or-later
// 서무비서 휴대폰·태블릿판: PC 프로그램(서버) 대신 이 기기의 브라우저 저장소(IndexedDB)에 자료를 둔다.
// app.js 의 api() 가 window.LOCAL_API 가 있으면 여기로 보낸다. 응답 모양은 worknote/server.py 와 같다.
'use strict';

(() => {
  const VERSION = '__VERSION__';   // tools/build_mobile.py 가 채운다
  const SCHEMA = {
    notes: ['title', 'body', 'pinned', 'color'],
    contacts: ['name', 'org', 'dept', 'position', 'mobile', 'phone', 'email', 'memo', 'favorite'],
    meetings: ['title', 'date', 'place', 'attendees', 'agenda', 'content', 'decisions'],
    actions: ['meeting_id', 'task', 'owner', 'due', 'done', 'repeat'],
    stickies: ['body', 'color'],
  };
  const INT = new Set(['pinned', 'favorite', 'meeting_id', 'done']);
  const NAME = { notes: 'title', contacts: 'name', meetings: 'title', actions: 'task', stickies: 'body' };
  const p2 = (n) => String(n).padStart(2, '0');
  const now = (d = new Date()) => { return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`; };
  // 항목마다 붙이는, 어느 기기에서나 같은 번호 (worknote/store.py new_uid 와 같다)
  const newUid = (old) => (old ? 'old-' : '') + [...crypto.getRandomValues(new Uint8Array(12))].map((b) => b.toString(16).padStart(2, '0')).join('');
  const uidOf = (v) => (typeof v === 'string' && /^(?:ink:)?[0-9a-z-]{1,64}$/.test(v) ? v : '');
  const fail = (message) => { throw new Error(message); };

  // ---------------------------------------------------------------- 저장소
  let dbp = null;
  const D = { settings: {}, inks: {}, inkStamps: {}, gone: {}, trash: {} };          // 메모리에 둔 자료 전체 (작으므로 켤 때 다 읽는다)
  for (const t of Object.keys(SCHEMA)) D[t] = [];
  function open() {
    dbp ||= new Promise((resolve, reject) => {
      const req = indexedDB.open('worknote', 3);
      req.onupgradeneeded = () => {
        const db = req.result;
        const make = (name, options) => { if (!db.objectStoreNames.contains(name)) db.createObjectStore(name, options); };
        for (const t of Object.keys(SCHEMA)) make(t, { keyPath: 'id', autoIncrement: true });
        make('settings', { keyPath: 'key' });
        make('inks', { keyPath: 'meeting_id' });
        make('gone', { keyPath: 'uid' });        // 지운 항목의 번호와 때 (내용은 남기지 않는다)
        make('trash', { keyPath: 'uid' });       // 휴지통: 지운 항목의 내용. 이 기기에만 두고 옮기기 파일에는 넣지 않는다
      };
      req.onsuccess = () => { req.result.onversionchange = () => { req.result.close(); dbp = null; }; resolve(req.result); };      // 다른 탭이 새 판이면 비켜 준다
      req.onblocked = () => reject(new Error('서무비서가 다른 탭에도 열려 있습니다. 그 탭을 닫고 다시 열어 주세요.'));
      req.onerror = () => reject(new Error('이 브라우저에 자료를 저장할 수 없습니다. (비공개 창이거나 저장 공간이 막혀 있습니다)'));
    });
    return dbp;
  }
  async function tx(stores, fn) {                // 한 번에 끝나야 하는 저장 (중간에 실패하면 모두 없던 일로)
    const db = await open();
    return new Promise((resolve, reject) => {
      const t = db.transaction(stores, 'readwrite');
      let out;
      t.oncomplete = () => resolve(out);
      t.onerror = t.onabort = () => reject(new Error(t.error?.name === 'QuotaExceededError' ? '기기의 저장 공간이 모자랍니다.' : '저장하지 못했습니다.'));
      out = fn((name) => t.objectStore(name));
    });
  }
  const req = (r) => new Promise((resolve, reject) => { r.onsuccess = () => resolve(r.result); r.onerror = () => reject(r.error); });
  async function load() {
    const db = await open();
    const t = db.transaction([...Object.keys(SCHEMA), 'settings', 'inks', 'gone', 'trash'], 'readonly');
    for (const name of Object.keys(SCHEMA)) D[name] = await req(t.objectStore(name).getAll());
    D.settings = Object.fromEntries((await req(t.objectStore('settings').getAll())).map((r) => [r.key, r.value]));
    const inks = await req(t.objectStore('inks').getAll());
    D.gone = Object.fromEntries((await req(t.objectStore('gone').getAll())).map((r) => [r.uid, r]));
    D.trash = Object.fromEntries((await req(t.objectStore('trash').getAll())).map((r) => [r.uid, r]));
    D.inks = Object.fromEntries(inks.map((r) => [r.meeting_id, r.data]));
    D.inkStamps = Object.fromEntries(inks.map((r) => [r.meeting_id, r.updated || find('meetings', r.meeting_id)?.updated || '']));
    const bare = Object.keys(SCHEMA).flatMap((name) => D[name].filter((r) => !r.uid).map((r) => [name, r]));      // 번호가 없던 때의 항목
    if (bare.length) await tx(Object.keys(SCHEMA), (s) => { for (const [name, r] of bare) { r.uid = newUid(true); s(name).put(r); } });
    if (D.stickies.length) {                     // 따로 있던 쪽지(1.12 이하)는 메모로 옮긴다
      const moved = D.stickies.filter((r) => (r.body || '').trim() && !D.notes.some((n) => n.uid === r.uid)).map(({ id, ...r }) => ({ title: '', pinned: 0, ...r }));
      await tx(['notes', 'stickies'], (s) => {
        for (const r of moved) { const q = s('notes').add(r); q.onsuccess = () => { r.id = q.result; }; }
        s('stickies').clear();
      });
      D.notes.push(...moved);
      D.stickies = [];
    }
    await expireTrash();
    if (navigator.storage?.persist) navigator.storage.persist().catch(() => {});     // 저장 공간이 모자라도 브라우저가 지우지 않게 부탁한다
  }

  function clean(table, values, partial) {
    const out = {};
    for (const [k, v] of Object.entries(values || {})) {
      if (!SCHEMA[table].includes(k)) fail('알 수 없는 항목입니다.');
      if (INT.has(k) ? !Number.isInteger(v) : typeof v !== 'string') fail('값의 모양이 맞지 않습니다.');
      out[k] = table === 'contacts' && (k === 'mobile' || k === 'phone') ? formatPhone(v) : v;
    }
    if (!partial) for (const c of SCHEMA[table]) if (!(c in out)) out[c] = INT.has(c) ? 0 : '';
    return out;
  }
  const table = (body) => (SCHEMA[body.table] ? body.table : fail('알 수 없는 자료입니다.'));
  const find = (t, id) => D[t].find((r) => r.id === id);
  const copyOf = (r) => (r ? { ...r } : r);

  async function add(t, values, stamps) {
    const stamp = now();
    const rec = { ...clean(t, values), created: stamps?.created || stamp, updated: stamps?.updated || stamp, uid: stamps?.uid || newUid() };
    await tx([t], (s) => { const r = s(t).add(rec); r.onsuccess = () => { rec.id = r.result; }; });
    D[t].push(rec);
    return rec;
  }
  async function put(t, rec) { await tx([t], (s) => s(t).put(rec)); }
  const buried = (uid, t, when) => { const g = { uid, table: t, deleted: D.gone[uid]?.deleted > when ? D.gone[uid].deleted : when }; D.gone[uid] = g; return g; };
  // ---- 휴지통 (worknote/store.py 와 같은 규칙)
  const TRASH_DAYS = 30;
  async function expireTrash() {
    const limit = now(new Date(Date.now() - TRASH_DAYS * 864e5)), old = Object.values(D.trash).filter((r) => r.deleted < limit);
    if (!old.length) return;
    await tx(['trash'], (s) => old.forEach((r) => s('trash').delete(r.uid)));
    for (const r of old) delete D.trash[r.uid];
  }
  function trashOf(t, row) {                     // 지우기 직전의 내용. 아무것도 적지 않은 것은 담지 않는다
    const kept = { uid: row.uid, table: t, deleted: now(), row: { ...row } };
    if (t === 'meetings') Object.assign(kept, { actions: D.actions.filter((a) => a.meeting_id === row.id).map(copyOf), ink: D.inks[row.id] ? { data: D.inks[row.id], updated: D.inkStamps[row.id] } : null });
    else if (t === 'actions' && row.meeting_id) kept.meeting = find('meetings', row.meeting_id)?.uid || '';
    return kept.actions?.length || kept.ink || SCHEMA[t].some((c) => !INT.has(c) && c !== 'color' && c !== 'repeat' && String(row[c] || '').trim()) ? kept : null;
  }
  async function untrash(uid) {
    const kept = D.trash[uid] || fail('지운 항목 목록에 없는 것입니다. 이미 되살렸거나 보관 기간이 지났습니다.');
    const g = D.gone[uid]?.deleted, later = g ? now(new Date(new Date(g.replace(' ', 'T')).getTime() + 1000)) : '';      // 지운 기기의 시계가 빨라도 다시 지워지지 않게
    const stamp = !/^\d{4}-/.test(later) || later < now() ? now() : later;
    const back = [];                             // [표, 새로 넣을 항목]
    const prepare = (t, row, changed) => {
      const here = D[t].find((r) => r.uid === row.uid);
      if (here) return here;                     // 이미 돌아와 있으면 그대로 둔다
      const { id, ...rest } = { ...row, ...changed, updated: stamp };
      back.push([t, rest]);
      return rest;
    };
    const home = kept.table === 'actions' && kept.row.meeting_id ? { meeting_id: D.meetings.find((m) => m.uid === kept.meeting)?.id || 0 } : {};
    const rec = prepare(kept.table, kept.row, home);
    const kids = (kept.actions || []).map((a) => prepare('actions', a, {}));
    await tx([...new Set([kept.table, 'actions', 'inks', 'gone', 'trash'])], (s) => {
      const rest = (id) => {
        for (const a of kids) if (back.some(([, r]) => r === a)) { a.meeting_id = id; const q = s('actions').add(a); q.onsuccess = () => { a.id = q.result; }; }
        if (kept.ink && !D.inks[id]) s('inks').put({ meeting_id: id, ...kept.ink });
      };
      if (rec.id) rest(rec.id);
      else { const q = s(kept.table).add(rec); q.onsuccess = () => { rec.id = q.result; rest(rec.id); }; }
      for (const [, r] of back) s('gone').delete(r.uid);
      s('trash').delete(uid);
    });
    for (const [t, r] of back) { D[t].push(r); delete D.gone[r.uid]; }
    if (kept.ink && !D.inks[rec.id]) { D.inks[rec.id] = kept.ink.data; D.inkStamps[rec.id] = kept.ink.updated; }
    delete D.trash[uid];
    return { table: kept.table, rec };
  }

  async function remove(t, id, when = now(), keep = true) {   // when: 지운 때 (옮기기 파일에서 받은 것이면 저쪽에서 지운 때)
    const gone = D[t].filter((r) => r.id === id);
    const actions = t === 'meetings' ? D.actions.filter((a) => a.meeting_id === id) : [];
    const kept = keep ? gone.map((r) => trashOf(t, r)).filter(Boolean) : [];
    await tx([...new Set([t, 'actions', 'inks', 'gone', 'trash'])], (s) => {
      for (const k of kept) s('trash').put(k);
      for (const r of gone) s('gone').put(buried(r.uid, t, when));      // 딸린 할 일과 손글씨는 회의록을 지운 것에 포함된다
      s(t).delete(id);
      for (const a of actions) s('actions').delete(a.id);
      if (t === 'meetings') s('inks').delete(id);
    });
    for (const k of kept) D.trash[k.uid] = k;
    D[t] = D[t].filter((r) => !gone.includes(r));
    if (actions.length) D.actions = D.actions.filter((a) => !actions.includes(a));
    if (t === 'meetings') { delete D.inks[id]; delete D.inkStamps[id]; }
  }
  async function setInk(id, data, received) {     // received: 옮기기 파일에서 받은 것이면 저쪽에서 쓴 때 (회의록의 고친 때를 바꾸지 않는다. 바꾸면 PC 의 새 내용을 덮는다)
    const when = received || now(), m = find('meetings', id), key = `ink:${m?.uid}`;
    await tx(['inks', 'meetings', 'gone'], (s) => {
      if (data) { s('inks').put({ meeting_id: id, data, updated: when }); s('gone').delete(key); delete D.gone[key]; }
      else { s('inks').delete(id); if (m && D.inks[id]) s('gone').put(buried(key, 'inks', when)); }
      if (data && m && !received) { m.updated = now(); s('meetings').put(m); }
    });
    if (data) { D.inks[id] = data; D.inkStamps[id] = when; } else { delete D.inks[id]; delete D.inkStamps[id]; }
  }
  const inkPages = () => {
    const out = {};
    for (const [id, data] of Object.entries(D.inks)) { try { out[id] = JSON.parse(data).pages.length; } catch { /* 망가진 손글씨는 세지 않는다 */ } }
    return out;
  };

  // ---------------------------------------------------------------- 글 다루기 (worknote/store.py, organize.py 와 같은 규칙)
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
  function meetingText(id) {
    const m = find('meetings', id);
    if (!m) return '';
    const lines = [`[회의록] ${m.title || '(제목 없음)'}`, ''];
    for (const [label, key] of [['일시', 'date'], ['장소', 'place'], ['참석자', 'attendees']]) if ((m[key] || '').trim()) lines.push(`■ ${label}: ${m[key].trim()}`);
    for (const [label, key] of [['안건', 'agenda'], ['회의 내용', 'content'], ['결정 사항', 'decisions']]) if ((m[key] || '').trim()) lines.push('', `■ ${label}`, m[key].trim());
    const pages = inkPages()[id];
    if (pages) lines.push('', `■ 손글씨 메모 ${pages}쪽 (서무비서에 그림으로 있음)`);
    const todo = D.actions.filter((a) => a.meeting_id === id).sort((a, b) => a.id - b.id);
    if (todo.length) {
      lines.push('', '■ 할 일');
      for (const a of todo) {
        const extra = [a.owner, a.due ? `${a.due}까지` : ''].filter(Boolean).join(', ');
        lines.push(`  ${a.done ? '[완료]' : '[ ]'} ${a.task}${extra ? ` (${extra})` : ''}`);
      }
    }
    return `${lines.join('\n')}\n`;
  }
  const BULLET = /^\s*(?:[-*•·○◦▪▶►]|\d{1,2}[.)]|[가-하][.)])\s*/;
  const AGENDA = /^(?:안건|의제)\s*\d*\s*[:：.\-)]\s*|^(?:안건|의제)\s+\d+\s*/;
  const DECISION = /^(?:(?:결정|결론|합의|확정)(?:\s*사항)?\s*[:：\-]\s*|(?:→|=>|⇒|✔|✓)\s*)/;
  const ACTION = /^(?:(?:할\s*일|todo|to-do|조치(?:\s*사항)?|액션|과제)\s*[:：\-]\s*|(?:\[\s?\]|□|☐)\s*)/i;
  const OWNERS = [/@\s*([가-힣A-Za-z]{2,10})/, /담당(?:자)?\s*[:：]\s*([가-힣A-Za-z]{2,10})/, /담당(?:자)?\s+([가-힣A-Za-z]{2,10})\s*(?=$|[,，)])/, /\((?!(?:초안|최종|최종안|수정|수정안|완료|예정|보류|긴급|참고|계속|추가|필수|선택|내부|외부|공유|가안|시안)\))([가-힣]{2,4})\)/];
  // organize.py 의 _DUE 와 같은 규칙
  const DUES = [/~?\s*(?<!\d)(\d{4})(?:\s*[-./]\s*|년\s*)(\d{1,2})(?:\s*[-./]\s*|월\s*)(\d{1,2})(?!\d)[.일]?(?:\s*\([월화수목금토일]\))?\s*(?:까지)?/, /~?\s*(\d{1,2})월\s*(\d{1,2})일(?:\s*\([월화수목금토일]\))?\s*(?:까지)?/,
    /(?:^|~)\s*(?<![\d./])(\d{1,2})\/(\d{1,2})(?![\d./])(?!\s*분기)(?:\s*\([월화수목금토일]\))?\s*(?:까지)?/,
    /\s*(?<![\d./])(\d{1,2})\/(\d{1,2})(?![\d./])(?!\s*분기)(?:\s*\([월화수목금토일]\))?\s*(?:까지|(?=$|[,，()@]|담당))/,
    /~?\s*(?<![\d./])(\d{1,2})\.\s?(\d{1,2})\.?(?:\s*\([월화수목금토일]\))?\s*까지/];
  const iso = (d) => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}`;
  function due(text, today) {
    for (const [n, re] of DUES.entries()) {
      const m = text.match(re);
      if (!m) continue;
      let y = n === 0 ? +m[1] : today.getFullYear();
      const mo = +m[n === 0 ? 2 : 1], d = +m[n === 0 ? 3 : 2];
      let when = new Date(y, mo - 1, d);
      if (when.getMonth() !== mo - 1 || when.getDate() !== d) continue;           // 없는 날짜
      if (n > 0 && when < new Date(today.getFullYear(), today.getMonth(), today.getDate() - 60)) { y += 1; when = new Date(y, mo - 1, d); }
      return [iso(when), `${text.slice(0, m.index)} ${text.slice(m.index + m[0].length)}`.trim()];
    }
    return ['', text];
  }
  function owner(text) {
    for (const re of OWNERS) { const m = text.match(re); if (m) return [m[1], (text.slice(0, m.index) + text.slice(m.index + m[0].length)).trim()]; }
    return ['', text];
  }
  const tidy = (t) => t.replace(/[,，]\s*$|^\s*[,，:：\-]\s*/g, '').replace(/\s{2,}/g, ' ').trim();
  function organize(text) {
    const today = new Date();
    const out = { agenda: [], content: '', decisions: [], actions: [], lines: { agenda: [], decisions: [], actions: [] }, unclear: [], source: 'rules' };
    const rest = [];
    for (const [n, raw] of (text || '').replace(/\r\n/g, '\n').split('\n').entries()) {
      const line = raw.replace(BULLET, '').trim();
      let m;
      const take = (group, item) => { out[group].push(item); out.lines[group].push(n); };
      if ((m = line.match(AGENDA))) { take('agenda', line.slice(m[0].length).trim() || line); continue; }
      if ((m = line.match(DECISION)) && line.slice(m[0].length).trim()) { take('decisions', line.slice(m[0].length).trim()); continue; }
      if ((m = line.match(ACTION))) {
        let [d, task] = due(line.slice(m[0].length), today);
        let o; [o, task] = owner(task);
        if (tidy(task)) { take('actions', { task: tidy(task), owner: o, due: d }); continue; }
      }
      rest.push(raw.trimEnd());                  // 표시가 없거나 '결정:' 처럼 제목만 있는 줄은 남긴다
    }
    out.content = rest.join('\n').replace(/\n{3,}/g, '\n\n').trim();
    return out;
  }
  function contactsCsv() {
    const cols = [['name', '이름'], ['org', '소속'], ['dept', '부서'], ['position', '직위'], ['mobile', '휴대전화'], ['phone', '사무실 전화'], ['email', '이메일'], ['memo', '메모']];
    const q = (v) => (/[",\n\r]/.test(v) ? `"${v.replace(/"/g, '""')}"` : v);
    const rows = [cols.map(([, l]) => l), ...sortedContacts().map((c) => cols.map(([k]) => c[k] || ''))];
    return `\ufeff${rows.map((r) => r.map(q).join(',')).join('\r\n')}\r\n`;
  }
  function contactsVcf() {
    const esc = (t) => t.replace(/\\/g, '\\\\').replace(/\n/g, '\\n').replace(/,/g, '\\,').replace(/;/g, '\\;');
    return sortedContacts().map((c) => {
      const l = ['BEGIN:VCARD', 'VERSION:3.0', `FN:${esc(c.name)}`, `N:${esc(c.name)};;;;`];
      if (c.org || c.dept) l.push(c.dept ? `ORG:${esc(c.org)};${esc(c.dept)}` : `ORG:${esc(c.org)}`);
      if (c.position) l.push(`TITLE:${esc(c.position)}`);
      if (c.mobile) l.push(`TEL;TYPE=CELL:${c.mobile}`);
      if (c.phone) l.push(`TEL;TYPE=WORK:${c.phone}`);
      if (c.email) l.push(`EMAIL;TYPE=INTERNET:${c.email}`);
      if (c.memo) l.push(`NOTE:${esc(c.memo)}`);
      return [...l, 'END:VCARD'].join('\r\n');
    }).join('\r\n') + '\r\n';
  }
  const sortedContacts = () => [...D.contacts].sort((a, b) => b.favorite - a.favorite || a.name.localeCompare(b.name, 'ko') || a.id - b.id);

  // ---------------------------------------------------------------- 옮기기 파일 (PC 와 같은 모양, worknote/store.py merge_data 와 같은 규칙)
  const exportData = () => ({ app: 'worknote', v: 1, exported: now(), tables: Object.fromEntries(Object.keys(SCHEMA).map((t) => [t, D[t]])), inks: { ...D.inks }, ink_stamps: { ...D.inkStamps }, gone: Object.values(D.gone) });
  async function merge(data) {
    if (data?.app === 'worknote' && data.enc) fail('암호가 걸린 옮기기 파일입니다. 암호를 넣어 주세요.');
    if (!data || data.app !== 'worknote' || !data.tables || typeof data.tables !== 'object') fail('서무비서에서 내보낸 옮기기 파일(.json)이 아닙니다.');
    let added = 0, updated = 0, deleted = 0;
    const ids = Object.fromEntries(Object.keys(SCHEMA).map((t) => [t, new Map()]));
    const stampOf = new Map();                   // 받은 회의록마다 고친 때
    const rows = (t) => {
      const got = Array.isArray(data.tables[t]) ? data.tables[t].filter((r) => r && typeof r === 'object') : [];
      return t === 'notes' ? [...got, ...rows('stickies').map((r) => ({ ...r, sticky: true }))] : got;      // 옛 버전의 쪽지는 메모로 받는다
    };
    const legacy = (uid) => !uid || uid.startsWith('old-');
    const later = (a, b) => (a > b ? a : b);
    const latest = new Map();                    // 회의록은 딸린 할 일을 고친 것도 고친 것으로 친다
    for (const a of rows('actions')) latest.set(a.meeting_id, later(latest.get(a.meeting_id) || '', String(a.updated || '')));

    // 1) 저쪽에서 지운 것
    for (const g of Array.isArray(data.gone) ? data.gone : []) {
      const uid = uidOf(g?.uid), when = String(g?.deleted || '');
      if (!uid || !when) continue;
      if (g.table === 'stickies') g.table = 'notes';
      if (g.table === 'inks') {
        const m = D.meetings.find((r) => r.uid === uid.replace(/^ink:/, ''));
        if (m && D.inks[m.id]) {
          if (D.inkStamps[m.id] > when) continue;
          await setInk(m.id, '', when); updated++;
          continue;
        }
      } else if (Object.hasOwn(SCHEMA, g.table)) {
        const here = D[g.table].find((r) => r.uid === uid);
        if (here) {
          let last = here.updated;
          if (g.table === 'meetings') for (const a of D.actions) if (a.meeting_id === here.id) last = later(last, a.updated);
          if (last > when) continue;             // 지운 뒤에 이쪽에서 고쳤다: 남긴다
          await remove(g.table, here.id, when); deleted++;
          continue;
        }
      } else continue;
      await tx(['gone'], (s) => s('gone').put(buried(uid, g.table, when)));
    }

    // 2) 저쪽에 있는 것
    for (const t of ['notes', 'contacts', 'meetings', 'actions']) {
      const mine = new Map(), byUid = new Map();
      for (const r of D[t]) { mine.set(r.created, [...(mine.get(r.created) || []), r]); byUid.set(r.uid, r); }
      const incoming = rows(t);
      const theirs = new Set(incoming.map((r) => uidOf(r.uid)));
      const stamps = new Map();
      for (const r of incoming) { const c = String(r.created || ''); stamps.set(c, (stamps.get(c) || 0) + 1); }
      const used = new Set();                    // 이미 짝을 지은 항목 (하나에 둘을 겹쳐 쓰지 않게)
      for (const r of incoming) {
        const values = {};
        for (const c of SCHEMA[t]) { const v = r[c]; values[c] = INT.has(c) ? (Number.isInteger(+v) ? +v : 0) : (v == null ? '' : String(v)); }
        if (t === 'actions' && values.meeting_id) {
          if (!ids.meetings.has(values.meeting_id)) continue;                 // 회의록을 못 찾은(또는 지운) 할 일
          values.meeting_id = ids.meetings.get(values.meeting_id);
        }
        const created = String(r.created || now()), upd = String(r.updated || now());
        let uid = uidOf(r.uid), old = uid ? byUid.get(uid) : null;
        if (old && used.has(old.id)) { old = null; uid = ''; }                // 한 파일에 같은 번호가 둘: 뒤의 것은 다른 항목으로 본다
        if (!old && uid && D.gone[uid]) {
          if ((t === 'meetings' ? later(upd, latest.get(r.id) || '') : upd) <= D.gone[uid].deleted) continue;      // 이쪽에서 지운 항목
          delete D.gone[uid];                    // 지운 뒤에 저쪽에서 고쳤다: 되살린다
          await tx(['gone'], (s) => s('gone').delete(uid));
        } else if (!old) {
          // 번호로 못 찾으면 옛 항목끼리만: 만든 때와 이름이 같으면 같은 것. 이름이 다르면 그때 만든 것이 양쪽에 하나씩뿐일 때만 같은 것 (헷갈리면 새로 더한다)
          const all = mine.get(created) || [], same = all.filter((o) => !used.has(o.id) && !theirs.has(o.uid) && (legacy(uid) || legacy(o.uid)));
          const named = same.filter((o) => String(o[NAME[t]] || '').trim().slice(0, 40) === String(values[NAME[t]]).trim().slice(0, 40));
          const alone = same.length === 1 && all.length === 1 && stamps.get(created) === 1;
          old = named[0] || (alone ? same[0] : null);
          if (old && uid && uid < old.uid) { old.uid = uid; await put(t, old); }      // 양쪽이 같은 번호를 쓰게 맞춘다
        }
        if (old) {
          if (r.sticky) Object.assign(values, { title: old.title, pinned: old.pinned });      // 쪽지에는 없던 칸은 이쪽 것을 둔다
          if (t === 'actions' && !('repeat' in r)) values.repeat = old.repeat || '';      // 반복을 모르던 버전의 파일
          if (upd > old.updated) {
            if (SCHEMA[t].some((c) => values[c] !== old[c])) updated++;
            Object.assign(old, values, { updated: upd });
            await put(t, old);
          }
        } else {
          old = await add(t, values, { created, updated: upd, uid: uid || newUid(true) });
          mine.set(created, [...(mine.get(created) || []), old]);
          byUid.set(old.uid, old);
          added++;
        }
        used.add(old.id);
        if (Number.isInteger(r.id)) { ids[t].set(r.id, old.id); if (t === 'meetings') stampOf.set(r.id, upd); }
      }
    }

    // 3) 손글씨: 더 늦게 쓴 쪽을 남긴다
    for (const [their, ink] of Object.entries(data.inks || {})) {
      const mid = ids.meetings.get(+their);
      if (!mid || typeof ink !== 'string' || !ink) continue;
      const when = String(data.ink_stamps?.[their] || stampOf.get(+their) || now());
      const here = D.inks[mid], gone = D.gone[`ink:${find('meetings', mid).uid}`];
      if (here == null && gone && when <= gone.deleted) continue;             // 이쪽에서 지운 손글씨
      if (here == null || when > D.inkStamps[mid]) { await setInk(mid, ink, when); if (here != null && here !== ink) updated++; }
    }
    // 4) 저쪽에서 돌아온 항목은 휴지통에서 뺀다. 회의록이면 저쪽에 없던 할 일과 손글씨를 이쪽 휴지통에서 채운다
    for (const kept of Object.values(D.trash)) {
      const here = D[kept.table].find((r) => r.uid === kept.uid);
      if (!here) continue;
      for (const a of kept.actions || []) {
        const old = D.actions.find((x) => x.uid === a.uid);
        if (old && old.updated < a.updated) {      // 저쪽 것보다 나중에 고친 할 일: 이쪽 내용을 살린다
          for (const c of [...SCHEMA.actions, 'updated']) if (c !== 'meeting_id' && a[c] !== undefined) old[c] = a[c];
          await put('actions', old);
        } else if (!old && !D.gone[a.uid]) await add('actions', Object.fromEntries(SCHEMA.actions.map((c) => [c, c === 'meeting_id' ? here.id : a[c] ?? (INT.has(c) ? 0 : '')])), a);
      }
      if (kept.ink && !(D.inks[here.id] && D.inkStamps[here.id] >= kept.ink.updated) && !D.gone[`ink:${here.uid}`]) await setInk(here.id, kept.ink.data, kept.ink.updated);
      await tx(['trash'], (s) => s('trash').delete(kept.uid));
      delete D.trash[kept.uid];
    }
    return { added, updated, deleted };
  }

  // 아직 PC 로 보내지 않은 것이 언제부터 있는지 적어 둔다 (첫 화면의 보관 알림에 쓴다). PC 에서 받아 합친 것은 세지 않는다
  let lastEdit = '';
  async function setSetting(key, value) { D.settings[key] = value; await tx(['settings'], (s) => s('settings').put({ key, value })); }
  // 다른 탭에서 고쳤으면 이 탭으로 돌아올 때 새로 읽는다
  const line = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('worknote');
  let stale = false;
  if (line) line.onmessage = () => { stale = true; };
  document.addEventListener('visibilitychange', () => { if (!document.hidden && stale) location.reload(); });
  async function touched() { line?.postMessage(1); lastEdit = now(); if (!D.settings.unsent_since) await setSetting('unsent_since', lastEdit); }

  // ---------------------------------------------------------------- 기능 (server.py 의 do_* 와 같은 이름)
  const H = {
    async boot() {
      await load();
      if (D.settings.unsent_since === undefined && Object.keys(SCHEMA).some((t) => D[t].length)) await setSetting('unsent_since', now());
      const data = Object.fromEntries(Object.keys(SCHEMA).map((t) => [t, D[t].map(copyOf)]));
      return { ...data, settings: { ...D.settings }, version: VERSION, today: iso(new Date()), file_types: {}, pdf_ok: false, data_path: '', backup_dir: '', notice: '', ink_pages: inkPages(), mobile: true };
    },
    async add(b) { const rec = await add(table(b), b.values); await touched(); return copyOf(rec); },
    async update(b) {
      const t = table(b), rec = find(t, +b.id) || fail('이미 지워진 항목입니다.');
      const values = { ...clean(t, b.values, true), updated: now() };
      let there = true;
      await tx([t], (s) => {                     // 다른 탭에서 고친 것을 덮지 않게, 저장된 것을 다시 읽어 고친 칸만 바꾼다
        const old = s(t).get(rec.id);
        old.onsuccess = () => { if (old.result) s(t).put(Object.assign(rec, old.result, values)); else there = false; };
      });
      if (!there) fail('다른 탭에서 지운 항목입니다.');
      await touched();
      return copyOf(rec);
    },
    async delete(b) { await remove(table(b), +b.id, now(), b.keep !== false); await touched(); return {}; },
    async trashed() {
      await expireTrash();
      return { items: Object.values(D.trash).filter((k) => !D[k.table].some((r) => r.uid === k.uid)).sort((a, b) => (a.deleted < b.deleted ? 1 : a.deleted > b.deleted ? -1 : 0))
        .map((k) => ({ uid: k.uid, table: k.table, deleted: k.deleted, row: copyOf(k.row), actions: k.actions?.length || 0, ink: !!k.ink })) };
    },
    async untrash(b) {
      const { table: t, rec } = await untrash(String(b.uid || ''));
      await touched();
      return { table: t, rec: copyOf(rec), actions: t === 'meetings' ? D.actions.filter((a) => a.meeting_id === rec.id).map(copyOf) : [], ink_pages: t === 'meetings' ? inkPages()[rec.id] || 0 : 0 };
    },
    async empty_trash(b) {
      const uids = b.uid ? [String(b.uid)] : Object.keys(D.trash);
      await tx(['trash'], (s) => uids.forEach((u) => s('trash').delete(u)));
      for (const u of uids) delete D.trash[u];
      return {};
    },
    async setting(b) { await setSetting(String(b.key), String(b.value)); return {}; },
    async sent(b) {                              // 옮기기 파일을 내보냈다. 파일을 만든 뒤에 고친 것이 있으면 그때부터 다시 센다
      await setSetting('last_sent', String(b.at));
      await setSetting('unsent_since', lastEdit > String(b.at) ? lastEdit : '');
      return { settings: { ...D.settings } };
    },
    async next_meeting(b) {
      const m = find('meetings', +b.id) || fail('이미 지워진 회의록입니다.');
      const rec = await add('meetings', { title: m.title, date: String(b.date || ''), place: m.place, attendees: m.attendees });
      const moving = D.actions.filter((a) => a.meeting_id === m.id && !a.done);
      for (const a of moving) Object.assign(a, { meeting_id: rec.id, updated: now() });
      if (moving.length) await tx(['actions'], (s) => moving.forEach((a) => s('actions').put(a)));
      await touched();
      return { meeting: copyOf(rec), actions: D.actions.map(copyOf) };
    },
    async meeting_text(b) { return { text: meetingText(+b.id) }; },
    async organize(b) { return organize(String(b.text || '')); },
    async ink_get(b) { return { data: D.inks[+b.id] || '' }; },
    async ink_set(b) {
      const id = +b.id;
      find('meetings', id) || fail('이미 지워진 회의록입니다.');
      let data = typeof b.data === 'string' ? b.data : '';
      if (data) {
        let pages;
        try { pages = JSON.parse(data).pages; } catch { /* 아래에서 거절 */ }
        if (!Array.isArray(pages)) fail('손글씨를 저장하지 못했습니다.');
        if (!pages.some((p) => p.length)) data = '';
      }
      await setInk(id, data);
      await touched();
      return { pages: inkPages()[id] || 0 };
    },
    async ai_status() { return { sdk: false, has_key: false, mobile: true }; },
    async merge(raw) {
      let data;
      try { data = JSON.parse(new TextDecoder().decode(raw).replace(/^\ufeff/, '')); } catch { fail('서무비서에서 내보낸 옮기기 파일(.json)이 아닙니다.'); }
      return { result: await merge(data) };
    },
    async ping() { return {}; },
    async bye() { return {}; },
  };
  // 파일 이름은 영문으로: 휴대폰 브라우저에 따라 한글 이름을 버리고 'download' 로 저장하는 일이 있다
  const day = () => iso(new Date()).replace(/-/g, '');
  const DOWNLOADS = {
    'move.json': () => [`worknote-move-${day()}.json`, JSON.stringify(exportData()), 'application/json'],
    'contacts.csv': () => [`contacts-${day()}.csv`, contactsCsv(), 'text/csv'],
    'contacts.vcf': () => [`contacts-${day()}.vcf`, contactsVcf(), 'text/vcard'],
  };

  window.LOCAL_API = async (name, body, raw) => {
    const fn = Object.hasOwn(H, name) ? H[name] : null;
    if (!fn) fail('휴대폰판에서는 쓸 수 없는 기능입니다. PC 의 서무비서에서 해 주세요.');
    return fn(raw ? new Uint8Array(raw) : body || {});
  };
  window.LOCAL_DOWNLOAD = (name) => {
    const make = DOWNLOADS[name] || fail('휴대폰판에서는 내려받을 수 없는 파일입니다.');
    const [filename, text, type] = make();
    return { filename, text, blob: new Blob([text], { type }) };
  };
})();
