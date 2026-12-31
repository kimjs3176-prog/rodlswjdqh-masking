// SPDX-License-Identifier: AGPL-3.0-or-later
// 개인정보 찾기·가리기. 값의 생김새와 머리글 이름으로 찾는다. 모든 처리는 메모리 안에서만 한다.
import { plain, isDateFmt, fromSerial, Err } from './value.js';
import { readTable } from './table.js';

const okDate = (y, m, d) => m >= 1 && m <= 12 && d >= 1 && d <= 31;
const luhn = s => { let t = 0; [...s].reverse().forEach((c, i) => { let n = +c; if (i % 2) { n *= 2; if (n > 9) n -= 9; } t += n; }); return t % 10 === 0; };
const B = '(?<![\\d-])', E = '(?![\\d-])', SIDO = '(?:서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주|충청[남북]도|전라[남북]도|경상[남북]도)';
const star = n => '*'.repeat(Math.max(1, n));
const tail = (s, keep) => { let n = 0; const d = s.replace(/\D/g, '').length; return s.replace(/\d/g, x => ++n <= keep || n > d ? x : '*'); };
const person = s => { const t = s.trim(); if (/^[가-힣]+$/.test(t)) return t.length <= 1 ? '*' : t.length === 2 ? t[0] + '*' : t[0] + star(t.length - 2) + t[t.length - 1]; return t.replace(/[^\s]+/g, w => w[0] + star(w.length - 1)); };

/** re: 값에서 찾기, ok: 진짜인지 확인, head: 머리글로 찾기, val: 그 열에서 해당하는 값인지, mask: 가린 모양, name: 가명 앞말 */
export const PII = {
  rrn: { t: '주민·외국인등록번호', re: new RegExp(B + '(\\d{2})(\\d{2})(\\d{2})[-\\s]?([0-9])\\d{6}' + E, 'g'), ok: m => okDate(+m[1], +m[2], +m[3]), mask: s => { const d = s.replace(/\D/g, ''); return `${d.slice(0, 6)}-${d[6]}******`; }, name: '주민번호', words: /주민|외국인등록/ },
  license: { t: '운전면허번호', re: new RegExp(B + '[1-2]\\d-\\d{2}-\\d{6}-\\d{2}' + E, 'g'), mask: s => tail(s, 4), name: '면허', words: /운전면허|면허번호/ },
  passport: { t: '여권번호', re: /(?<![A-Za-z0-9])[MSRODG](?:\d{8}|\d{3}[A-Z]\d{4})(?![A-Za-z0-9])/g, mask: s => s.slice(0, 2) + star(s.length - 2), name: '여권', words: /여권/ },
  card: { t: '카드번호', re: new RegExp(B + '\\d{4}[- ]?\\d{4}[- ]?\\d{4}[- ]?\\d{4}' + E, 'g'), ok: m => luhn(m[0].replace(/\D/g, '')), mask: s => { let n = 0; return s.replace(/\d/g, x => (++n <= 4 || n > 12 ? x : '*')); }, name: '카드', words: /카드/ },
  phone: { t: '전화번호', re: new RegExp(B + '(?:\\+82[- ]?1[016789]|01[016789]|0(?:2|[3-6]\\d|70))[-. )]?\\d{3,4}[-. ]?\\d{4}' + E, 'g'), mask: s => { const d = s.replace(/\D/g, ''), n = d.length, area = /^02/.test(d) ? 2 : /^82/.test(d) ? 4 : n > 8 ? 3 : 0; let i = 0; return s.replace(/\d/g, x => (++i <= area || i > n - 4 ? x : '*')); }, head: /전화|연락처|휴대폰|핸드폰|휴대전화|팩스|tel|phone|mobile/i, val: s => /^\+?[\d\s().-]{8,16}$/.test(s) && s.replace(/\D/g, '').length >= 8, name: '연락처', words: /전화|연락처|휴대폰|핸드폰/ },
  email: { t: '이메일', re: /[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+/g, mask: s => { const i = s.indexOf('@'); return s.slice(0, Math.min(2, i - 1)) + star(i - Math.min(2, i - 1)) + s.slice(i); }, name: '메일', words: /이메일|메일/ },
  account: { t: '계좌번호', head: /계좌/, val: s => /\d/.test(s) && s.replace(/\D/g, '').length >= 9, mask: s => { const d = s.replace(/\D/g, '').length; let n = 0; return s.replace(/\d/g, x => (++n <= 3 || n > d - 2 ? x : '*')); }, name: '계좌', words: /계좌/ },
  birth: { t: '생년월일', head: /생년월일|생일|출생일/, val: s => /\d{2}/.test(s), mask: s => { const m = /^(\d{4})/.exec(s) || /^(\d{2})/.exec(s); return m ? `${m[1]}-**-**` : '****'; }, name: '생일', words: /생년월일|생일/ },
  address: { t: '주소', re: new RegExp('(?<![가-힣])' + SIDO + '[가-힣]*\\s+[가-힣]{1,6}[시군구](?:\\s+[가-힣]{1,5}[구읍면])?\\s+[^,\\n]*?[가-힣\\d]+(?:로|길|동|리|가|읍|면)\\s*\\d+[^\\n]*', 'g'), head: /주소|거주지|소재지/, val: s => s.trim().length > 4, mask: s => { const w = s.trim().split(/\s+/), i = w.findLastIndex((x, k) => k < 4 && /[가-힣](시|군|구|도)$/.test(x)); return i >= 0 && i < w.length - 1 ? w.slice(0, i + 1).join(' ') + ' ***' : w[0] + ' ***'; }, name: '주소', words: /주소/ },
  name: { t: '이름', head: /^(?!.*(업체|기관|회사|상호|품|사업|과제|파일|부서|시트|제품|단체|농장|계정)).*(성\s*명|성함|이름|신청인|신청자|대표자|담당자|수령인|수급자|예금주|보호자|참석자|교육생|작성자|직원|강사)(명|이름|성명)?(\s*\(.*\))?$/, val: s => /^[가-힣]{2,5}$/.test(s.trim().replace(/\s/g, '')) || /^[A-Za-z][A-Za-z .'-]{2,40}$/.test(s.trim()), mask: person, name: '사람', words: /성명|이름|성함/ }
};
export const HOW = { mask: '일부 가리기 (홍*동)', alias: '가명으로 바꾸기 (사람001)', erase: '지우기', keep: '그대로 두기' };
const ORDER = Object.keys(PII);

const textOf = x => { if (x?.v == null || x.v instanceof Err || typeof x.v === 'boolean') return ''; if (typeof x.v === 'number' && isDateFmt(x.s?.numFmt)) { const d = fromSerial(x.v); return d.toISOString().slice(0, 10); } return typeof x.v === 'number' ? (Number.isInteger(x.v) ? String(x.v) : '') : plain(x); };
/** 한 칸에서 찾은 것: [{kind, at, text}] (겹치지 않게, 앞에 정의된 종류 우선) */
export function findIn(x, headKinds = []) {
  let s = textOf(x); if (!s) return [];
  if (typeof x.v === 'number') { if (/^1[016789]\d{7,8}$/.test(s) && headKinds.includes('phone')) s = '0' + s; else if (s.length < 13 && !headKinds.length) return []; else if (s.length < 13 && s.length > 10 && headKinds.includes('rrn')) s = s.padStart(13, '0'); }
  const out = [], free = (a, b) => out.every(o => b <= o.at || a >= o.at + o.text.length);
  for (const kind of ORDER) { const p = PII[kind]; if (p.re) for (const m of s.matchAll(p.re)) if ((!p.ok || p.ok(m)) && free(m.index, m.index + m[0].length)) out.push({ kind, at: m.index, text: m[0] }); }
  if (!out.length) for (const kind of headKinds) if (PII[kind].val?.(s)) { out.push({ kind, at: 0, text: s }); break; }
  out.src = s; return out.sort((a, b) => a.at - b.at);
}
const kindsOf = name => ORDER.filter(k => k === 'rrn' ? /주민|외국인\s*등록/.test(name) : PII[k].head?.test(name.trim()));
const namesIn = (v, names) => { const out = []; for (const m of v.matchAll(/[가-힣]{3,}/g)) for (let i = 0; i < m[0].length - 2;) { let n = 0; for (let k = 5; k >= 3; k--) if (names.has(m[0].slice(i, i + k)) && m[0].length >= i + k) { n = k; break; } if (n) { out.push({ kind: 'name', at: m.index + i, text: m[0].slice(i, i + n) }); i += n; } else i++; } return out; };
/** 책 전체(숨긴 시트·열 포함)에서 찾기. 반환: { cells: [{s,r,c,found}], groups: [{s,c,name,kind,n,sample,formulas}], notes } */
export function scan(sheets, only = null) {
  const cells = [], groups = new Map(); let notes = 0;
  for (const s of sheets) {
    const t = readTable(s), heads = new Map(t.headers.map(h => [h.c, kindsOf(h.name)])), first = t.header + t.count;
    s.rows.forEach((row, r) => row?.forEach((x, c) => {
      if (!x || x.v == null) return; const f = findIn(x, r >= first ? heads.get(c) : []).filter(y => !only || only.includes(y.kind)); if (!f.length) return;
      f.src = findIn(x, r >= first ? heads.get(c) : []).src; cells.push({ s, r, c, x, found: f });
      for (const y of f) { const k = `${s.id}:${c}:${y.kind}`; let g = groups.get(k); if (!g) groups.set(k, g = { s, c, kind: y.kind, name: t.headers.find(h => h.c === c)?.name || '', n: 0, sample: y.text, formulas: 0 }); g.n++; if (x.f != null) g.formulas++; }
    }));
    s.ws?.eachRow?.(row => row.eachCell(cell => { if (cell.note) notes++; }));
  }
  // 명단에서 찾은 이름이 비고 같은 다른 칸의 글에 섞여 있는 것도 찾는다 (두 글자 이름은 흔한 낱말과 겹쳐 뺀다)
  const names = new Set(cells.flatMap(x => x.found.filter(f => f.kind === 'name').map(f => f.text.replace(/\s/g, ''))).filter(n => /^[가-힣]{3,5}$/.test(n)));
  if (names.size) {
    const seen = new Map(cells.map(x => [`${x.s.id}:${x.r}:${x.c}`, x]));
    for (const s of sheets) s.rows.forEach((row, r) => row?.forEach((x, c) => {
      if (typeof x?.v !== 'string') return; const old = seen.get(`${s.id}:${r}:${c}`), l = namesIn(x.v, names).filter(f => !old?.found.some(o => f.at < o.at + o.text.length && f.at + f.text.length > o.at)); if (!l.length) return;
      if (old) { old.found.push(...l); old.found.sort((a, b) => a.at - b.at); } else { l.src = x.v; cells.push({ s, r, c, x, found: l }); }
      const k = `${s.id}:${c}:mixed`; let g = groups.get(k); if (!g) groups.set(k, g = { s, c, kind: 'name', mixed: true, name: readTable(s).headers.find(h => h.c === c)?.name || '', n: 0, sample: x.v.slice(0, 40), formulas: 0 }); g.n += l.length; if (x.f != null) g.formulas++;
    }));
  }
  return { cells, groups: [...groups.values()], notes, names };
}
/** how: {종류: mask|alias|erase|keep}. 같은 값은 언제나 같은 가명이 된다. 반환: { changes, table: [[종류, 원래 값, 가명]] } */
export function hide(cells, how, known = new Set()) {
  const names = new Map(), count = {}, changes = [];
  const alias = (kind, v) => { const k = kind + '\u0001' + v.replace(kind === 'name' ? /\s/g : /[\s-]/g, ''); if (!names.has(k)) { count[kind] = (count[kind] || 0) + 1; names.set(k, [PII[kind].t, v, PII[kind].name + String(count[kind]).padStart(3, '0')]); } return names.get(k)[2]; };
  const swap = (src, found) => { let v = '', at = 0, hit = false; for (const f of found) { const h = how[f.kind] || 'mask'; if (h === 'keep') continue; hit = true; v += src.slice(at, f.at) + (h === 'erase' ? '' : h === 'alias' ? alias(f.kind, f.text) : PII[f.kind].mask(f.text)); at = f.at + f.text.length; } return hit ? v + src.slice(at) : null; };
  for (const { s, r, c, x, found } of cells) {
    const v = swap(found.src, found); if (v == null) continue; const st = x.s?.numFmt ? { ...x.s, numFmt: '@' } : x.s; changes.push({ s, r, c, cell: v.trim() ? { v, ...(st && { s: st }) } : st ? { v: null, s: st } : undefined });
  }
  /** 시트 이름처럼 칸이 아닌 글 */
  const text = t => { const f = findIn({ v: t }); for (const n of namesIn(t, known)) if (!f.some(o => n.at < o.at + o.text.length && n.at + n.text.length > o.at)) f.push(n); return swap(t, f.sort((a, b) => a.at - b.at)) ?? t; };
  return { changes, table: [...names.values()], text };
}
