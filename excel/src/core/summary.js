// SPDX-License-Identifier: AGPL-3.0-or-later
// 자료 요약: 열마다 어떤 값이 들었는지 정리한다. 개인정보 열은 예를 보이지 않는다.
import { Err, isDateFmt, parseDate, parseNumber, plain, fromSerial } from './value.js';
import { findIn, PII } from './privacy.js';
import { inspect, KINDS } from './inspect.js';

const n2 = v => v.toLocaleString('ko-KR', { maximumFractionDigits: 2 }), day = v => fromSerial(v).toISOString().slice(0, 10);
export function summarize(t) {
  const seen = new Set(); let dup = 0;
  for (const r of t.rows) { const k = t.headers.map(h => plain(t.cell(r, h.c)).trim()).join('\u0001'); if (seen.has(k)) dup++; else seen.add(k); }
  const cols = t.headers.map(h => {
    const l = t.rows.map(r => t.cell(r, h.c)).filter(x => x?.v != null && x.v !== '' && !(x.v instanceof Err)), o = { c: h.c, name: h.name, filled: l.length, blank: t.rows.length - l.length, type: '빈 열', detail: '' }; if (!l.length) return { ...o, uniq: 0 };
    const cnt = new Map(); for (const x of l) { const k = plain(x).trim(); cnt.set(k, (cnt.get(k) || 0) + 1); } o.uniq = cnt.size;
    const head = Object.keys(PII).filter(k => PII[k].head?.test(h.name.trim())), smp = l.slice(0, 300), found = {}; for (const x of smp) for (const f of findIn(x, head)) found[f.kind] = (found[f.kind] || 0) + 1;
    const pii = Object.entries(found).sort((a, b) => b[1] - a[1])[0]; if (pii && pii[1] >= smp.length * 0.3) return { ...o, type: '개인정보', pii: pii[0], detail: `${PII[pii[0]].t} · 서로 다른 값 ${n2(cnt.size)}개` };
    const isD = x => typeof x.v === 'number' && isDateFmt(x.s?.numFmt), dates = l.map(x => isD(x) ? x.v : typeof x.v === 'string' && /^\s*(19|20)\d\d\s*[-./년]/.test(x.v) ? parseDate(x.v.trim()) : null).filter(v => v != null);
    if (dates.length > l.length * 0.7) { let a = Infinity, z = -Infinity; for (const v of dates) { if (v < a) a = v; if (v > z) z = v; } return { ...o, type: '날짜', detail: a === z ? day(a) : `${day(a)} ~ ${day(z)}` }; }
    const id = /번호|코드|연번|순번|연도|년도|우편/.test(h.name), nums = l.map(x => typeof x.v === 'number' && !isD(x) ? x.v : typeof x.v === 'string' ? parseNumber(x.v) : null).filter(v => v != null);
    if (nums.length > l.length * 0.7 && !id) { let s = 0, a = Infinity, z = -Infinity; for (const v of nums) { s += v; if (v < a) a = v; if (v > z) z = v; } return { ...o, type: '숫자', sum: s, detail: `합계 ${n2(s)} · 평균 ${n2(s / nums.length)} · 최소 ${n2(a)} · 최대 ${n2(z)}` }; }
    if (cnt.size === l.length && l.length > 3) return { ...o, type: '글자', detail: '모두 다른 값' };
    const top = [...cnt].sort((a, b) => b[1] - a[1]); return { ...o, type: cnt.size <= 30 ? '분류' : '글자', detail: top.slice(0, 4).map(([k, n]) => `${k.length > 20 ? k.slice(0, 20) + '…' : k} ${n2(n)}`).join(', ') + (top.length > 4 ? ` 외 ${n2(top.length - 4)}가지` : '') };
  });
  return { rows: t.rows.length, dup, cols, issues: inspect(t).filter(x => x.kind !== 'blank').map(x => ({ name: x.name, text: KINDS[x.kind], n: x.rows.length })) };
}
