// SPDX-License-Identifier: AGPL-3.0-or-later
// 업무수첩 휴대폰·태블릿판: PC 프로그램(서버) 대신 이 기기의 브라우저 저장소(IndexedDB)에 자료를 둔다.
// app.js 의 api() 가 window.LOCAL_API 가 있으면 여기로 보낸다. 응답 모양은 worknote/server.py 와 같다.
'use strict';

(() => {
  const VERSION = '__VERSION__';   // tools/build_mobile.py 가 채운다
  const SCHEMA = {
    notes: ['title', 'body', 'pinned', 'color'],
    contacts: ['name', 'org', 'dept', 'position', 'mobile', 'phone', 'email', 'memo', 'favorite'],
    meetings: ['title', 'date', 'place', 'attendees', 'agenda', 'content', 'decisions'],
    actions: ['meeting_id', 'task', 'owner', 'due', 'done'],
    stickies: ['body', 'color'],
  };
  const INT = new Set(['pinned', 'favorite', 'meeting_id', 'done']);
  const NAME = { notes: 'title', contacts: 'name', meetings: 'title', actions: 'task', stickies: 'body' };
  const p2 = (n) => String(n).padStart(2, '0');
  const now = () => { const d = new Date(); return `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())} ${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}`; };
  const fail = (message) => { throw new Error(message); };

  // ---------------------------------------------------------------- 저장소
  let dbp = null;
  const D = { settings: {}, inks: {} };          // 메모리에 둔 자료 전체 (작으므로 켤 때 다 읽는다)
  for (const t of Object.keys(SCHEMA)) D[t] = [];
  function open() {
    dbp ||= new Promise((resolve, reject) => {
      const req = indexedDB.open('worknote', 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        for (const t of Object.keys(SCHEMA)) db.createObjectStore(t, { keyPath: 'id', autoIncrement: true });
        db.createObjectStore('settings', { keyPath: 'key' });
        db.createObjectStore('inks', { keyPath: 'meeting_id' });
      };
      req.onsuccess = () => resolve(req.result);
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
    const t = db.transaction([...Object.keys(SCHEMA), 'settings', 'inks'], 'readonly');
    for (const name of Object.keys(SCHEMA)) D[name] = await req(t.objectStore(name).getAll());
    D.settings = Object.fromEntries((await req(t.objectStore('settings').getAll())).map((r) => [r.key, r.value]));
    D.inks = Object.fromEntries((await req(t.objectStore('inks').getAll())).map((r) => [r.meeting_id, r.data]));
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
    const rec = { ...clean(t, values), created: stamps?.created || stamp, updated: stamps?.updated || stamp };
    await tx([t], (s) => { const r = s(t).add(rec); r.onsuccess = () => { rec.id = r.result; }; });
    D[t].push(rec);
    return rec;
  }
  async function put(t, rec) { await tx([t], (s) => s(t).put(rec)); }
  async function remove(t, id) {
    const gone = D[t].filter((r) => r.id === id);
    const actions = t === 'meetings' ? D.actions.filter((a) => a.meeting_id === id) : [];
    await tx([t, 'actions', 'inks'], (s) => {
      s(t).delete(id);
      for (const a of actions) s('actions').delete(a.id);
      if (t === 'meetings') s('inks').delete(id);
    });
    D[t] = D[t].filter((r) => !gone.includes(r));
    if (actions.length) D.actions = D.actions.filter((a) => !actions.includes(a));
    if (t === 'meetings') delete D.inks[id];
  }
  async function setInk(id, data, received) {     // received: 옮기기 파일에서 받은 것 (고친 때를 바꾸지 않는다. 바꾸면 PC 의 새 내용을 덮는다)
    await tx(['inks', 'meetings'], (s) => {
      if (data) s('inks').put({ meeting_id: id, data }); else s('inks').delete(id);
      const m = find('meetings', id);
      if (data && m && !received) { m.updated = now(); s('meetings').put(m); }
    });
    if (data) D.inks[id] = data; else delete D.inks[id];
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
    if (d.startsWith('050')) return raw;
    if (d.startsWith('02') && (d.length === 9 || d.length === 10)) return `02-${d.slice(2, -4)}-${d.slice(-4)}`;
    if (d.startsWith('0') && (d.length === 10 || d.length === 11)) return `${d.slice(0, 3)}-${d.slice(3, -4)}-${d.slice(-4)}`;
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
    if (pages) lines.push('', `■ 손글씨 메모 ${pages}쪽 (업무수첩에 그림으로 있음)`);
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
  const OWNERS = [/@\s*([가-힣A-Za-z]{2,10})/, /담당(?:자)?\s*[:：]\s*([가-힣A-Za-z]{2,10})/, /담당(?:자)?\s+([가-힣A-Za-z]{2,10})\s*(?=$|[,，)])/, /\(([가-힣]{2,4})\)/];
  const DUES = [/~?\s*(\d{4})[-./](\d{1,2})[-./](\d{1,2})\.?\s*(?:까지)?/, /~?\s*(\d{1,2})월\s*(\d{1,2})일\s*(?:까지)?/, /~?\s*(?<![\d./])(\d{1,2})\/(\d{1,2})(?![\d./])\s*(?:까지)?/, /~?\s*(?<![\d./])(\d{1,2})\.\s?(\d{1,2})\.?\s*까지/];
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
      return [iso(when), (text.slice(0, m.index) + text.slice(m.index + m[0].length)).trim()];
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
  const exportData = () => ({ app: 'worknote', v: 1, exported: now(), tables: Object.fromEntries(Object.keys(SCHEMA).map((t) => [t, D[t]])), inks: { ...D.inks } });
  async function merge(data) {
    if (!data || data.app !== 'worknote' || !data.tables || typeof data.tables !== 'object') fail('업무수첩에서 내보낸 옮기기 파일(.json)이 아닙니다.');
    let added = 0, updated = 0;
    const ids = Object.fromEntries(Object.keys(SCHEMA).map((t) => [t, new Map()]));
    const newer = new Map();
    for (const t of ['notes', 'contacts', 'meetings', 'stickies', 'actions']) {
      const mine = new Map();
      for (const r of D[t]) mine.set(r.created, [...(mine.get(r.created) || []), r]);
      const incoming = Array.isArray(data.tables[t]) ? data.tables[t] : [];
      const stamps = new Map();
      for (const r of incoming) { const c = String(r?.created || ''); stamps.set(c, (stamps.get(c) || 0) + 1); }
      const used = new Set();                    // 이미 짝을 지은 항목 (하나에 둘을 겹쳐 쓰지 않게)
      for (const r of incoming) {
        if (!r || typeof r !== 'object') continue;
        const values = {};
        for (const c of SCHEMA[t]) { const v = r[c]; values[c] = INT.has(c) ? (Number.isInteger(+v) ? +v : 0) : (v == null ? '' : String(v)); }
        if (t === 'actions' && values.meeting_id) {
          if (!ids.meetings.has(values.meeting_id)) continue;
          values.meeting_id = ids.meetings.get(values.meeting_id);
        }
        const created = String(r.created || now()), upd = String(r.updated || now());
        // 만든 때와 이름이 같으면 같은 것. 이름이 다르면 그때 만든 것이 양쪽에 하나씩뿐일 때만 같은 것 (헷갈리면 새로 더한다)
        const all = mine.get(created) || [], same = all.filter((o) => !used.has(o.id));
        const named = same.filter((o) => String(o[NAME[t]] || '').trim().slice(0, 40) === String(values[NAME[t]]).trim().slice(0, 40));
        const alone = same.length === 1 && all.length === 1 && stamps.get(created) === 1;
        const old = named[0] || (alone ? same[0] : null);
        if (old) {
          used.add(old.id);
          const isNewer = upd > old.updated;
          if (isNewer && SCHEMA[t].some((c) => values[c] !== old[c])) { Object.assign(old, values, { updated: upd }); await put(t, old); updated++; }
          if (Number.isInteger(r.id)) { ids[t].set(r.id, old.id); if (t === 'meetings') newer.set(old.id, isNewer); }
          continue;
        }
        const rec = await add(t, values, { created, updated: upd });
        mine.set(created, [...(mine.get(created) || []), rec]);
        used.add(rec.id);
        if (Number.isInteger(r.id)) { ids[t].set(r.id, rec.id); if (t === 'meetings') newer.set(rec.id, true); }
        added++;
      }
    }
    for (const [their, ink] of Object.entries(data.inks || {})) {
      const mid = ids.meetings.get(+their);
      if (!mid || typeof ink !== 'string' || !ink) continue;
      const here = D.inks[mid];
      if (here == null || (newer.get(mid) && here !== ink)) { await setInk(mid, ink, true); if (here != null) updated++; }
    }
    return { added, updated };
  }

  // ---------------------------------------------------------------- 기능 (server.py 의 do_* 와 같은 이름)
  const H = {
    async boot() {
      await load();
      const data = Object.fromEntries(Object.keys(SCHEMA).map((t) => [t, D[t].map(copyOf)]));
      return { ...data, settings: { ...D.settings }, version: VERSION, today: iso(new Date()), file_types: {}, pdf_ok: false, data_path: '', backup_dir: '', notice: '', ink_pages: inkPages(), mobile: true };
    },
    async add(b) { return copyOf(await add(table(b), b.values)); },
    async update(b) {
      const t = table(b), rec = find(t, +b.id) || fail('이미 지워진 항목입니다.');
      Object.assign(rec, clean(t, b.values, true), { updated: now() });
      await put(t, rec);
      return copyOf(rec);
    },
    async delete(b) { await remove(table(b), +b.id); return {}; },
    async setting(b) { D.settings[String(b.key)] = String(b.value); await tx(['settings'], (s) => s('settings').put({ key: String(b.key), value: String(b.value) })); return {}; },
    async next_meeting(b) {
      const m = find('meetings', +b.id) || fail('이미 지워진 회의록입니다.');
      const rec = await add('meetings', { title: m.title, date: String(b.date || ''), place: m.place, attendees: m.attendees });
      const moving = D.actions.filter((a) => a.meeting_id === m.id && !a.done);
      for (const a of moving) Object.assign(a, { meeting_id: rec.id, updated: now() });
      if (moving.length) await tx(['actions'], (s) => moving.forEach((a) => s('actions').put(a)));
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
      return { pages: inkPages()[id] || 0 };
    },
    async ai_status() { return { sdk: false, has_key: false, mobile: true }; },
    async merge(raw) {
      let data;
      try { data = JSON.parse(new TextDecoder().decode(raw).replace(/^\ufeff/, '')); } catch { fail('업무수첩에서 내보낸 옮기기 파일(.json)이 아닙니다.'); }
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
    if (!fn) fail('휴대폰판에서는 쓸 수 없는 기능입니다. PC 의 업무수첩에서 해 주세요.');
    return fn(raw ? new Uint8Array(raw) : body || {});
  };
  window.LOCAL_DOWNLOAD = (name) => {
    const make = DOWNLOADS[name] || fail('휴대폰판에서는 내려받을 수 없는 파일입니다.');
    const [filename, text, type] = make();
    return { filename, blob: new Blob([text], { type }) };
  };
})();
