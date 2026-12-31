// SPDX-License-Identifier: AGPL-3.0-or-later
// 글자 정규화와 유사도. 한글은 자모로 풀어 비교하므로 받침 하나 틀린 오타도 높은 점수가 나온다.
import { parseDate, parseNumber, plain, isDateFmt, Err } from './value.js';
import { SSF } from 'xlsx/xlsx.mjs';

export const KEY_OPTS = { space: true, symbol: true, case: true, corp: false, zero: false };
const CORP = /주식회사|유한책임회사|유한회사|합자회사|합명회사|농업회사법인|영농조합법인|영어조합법인|사회적협동조합|협동조합|재단법인|사단법인|학교법인|의료법인|사회복지법인|\((?:주|유|재|사|합|복|학|의|농|영)\)|\b(?:co\.?,?\s*ltd|inc|corp|ltd|llc)\b\.?/gi;

/** 비교용 열쇠 문자열. 빈 값은 '' */
export function normKey(cell, o = KEY_OPTS) {
  const v = cell?.v;
  if (v == null || v instanceof Err) return '';
  if (typeof v === 'number') return isDateFmt(cell.s?.numFmt) ? (v % 1 ? plain(cell) : SSF.format('yyyymmdd', v)) : String(+v.toPrecision(15));
  if (typeof v === 'boolean') return String(v);
  let s = v.normalize('NFKC').trim();
  if (!s) return '';
  const n = parseNumber(s);
  if (n != null) return String(+n.toPrecision(15));
  const d = parseDate(s);
  if (d != null) return SSF.format('yyyymmdd', d);
  if (o.case) s = s.toLowerCase();
  if (o.corp) { const t = s.replace(CORP, ' ').trim(); if (/[\p{L}\p{N}]/u.test(t)) s = t; }
  if (o.symbol) { const t = s.replace(o.space ? /[^\p{L}\p{N}]+/gu : /[^\p{L}\p{N}\s]+/gu, ''); if (t.trim()) s = t; }
  s = o.space ? s.replace(/\s+/g, '') : s.replace(/\s+/g, ' ').trim();
  if (o.zero && /^0+\d+$/.test(s)) s = s.replace(/^0+/, '');
  return s;
}

const CHO = [...'ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ'], JUNG = [...'ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ'], JONG = ['', ...'ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ'];
export function jamo(s) {
  let o = '';
  for (const ch of s) {
    const n = ch.charCodeAt(0) - 0xac00;
    o += n >= 0 && n < 11172 ? CHO[Math.floor(n / 588)] + JUNG[Math.floor(n % 588 / 28)] + JONG[n % 28] : ch;
  }
  return o;
}
let prev = new Uint16Array(256), cur = new Uint16Array(256);
function lev(a, b) {
  if (b.length + 1 > prev.length) { prev = new Uint16Array(b.length * 2 + 1); cur = new Uint16Array(b.length * 2 + 1); }
  for (let j = 0; j <= b.length; j++) prev[j] = j;
  for (let i = 1; i <= a.length; i++) {
    cur[0] = i;
    const x = a.charCodeAt(i - 1);
    for (let j = 1; j <= b.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x === b.charCodeAt(j - 1) ? 0 : 1));
    [prev, cur] = [cur, prev];
  }
  return prev[b.length];
}
export function prep(raw, key) {
  const toks = String(raw).normalize('NFKC').toLowerCase().replace(CORP, ' ').split(/[^\p{L}\p{N}]+/u).filter(Boolean);
  const j = jamo(key), sorted = toks.length > 1 ? jamo(toks.slice().sort().join('')) : null, grams = new Set();
  const p = '^' + j + '$';
  for (let i = 0; i < p.length - 1; i++) grams.add(p.substr(i, 2));
  return { key, j, sorted, digits: (key.match(/\d+/g) || []).join(','), grams };
}
const ratio = (a, b) => { const m = Math.max(a.length, b.length); return m ? 1 - lev(a, b) / m : 1; };
/** 0~1. a, b는 prep() 결과 */
export function similarity(a, b) {
  if (!a.key || !b.key) return 0;
  if (a.key === b.key) return 1;
  let s = ratio(a.j, b.j);
  if (a.sorted || b.sorted) s = Math.max(s, ratio(a.sorted || a.j, b.sorted || b.j) * 0.98); // 어순만 바뀐 경우
  const [x, y] = a.key.length < b.key.length ? [a.key, b.key] : [b.key, a.key];
  if (x.length >= 2 && y.includes(x)) s = Math.max(s, 0.7 + 0.25 * x.length / y.length); // 한쪽이 다른 쪽을 포함
  if (a.digits !== b.digits) s = Math.min(s * 0.85, 0.84); // 제1공장 ↔ 제2공장처럼 숫자가 다르면 기본 기준에서 자동 확정되지 않게 한다
  return Math.min(s, 0.99);
}
/** 자모 두 글자 조각 색인으로 후보를 좁힌다. */
export class GramIndex {
  constructor(items) {
    this.items = items; this.cnt = new Uint16Array(items.length); this.seen = new Int32Array(items.length); this.size = new Uint16Array(items.length);
    const post = new Map();
    items.forEach((p, i) => { if (p?.key) { this.size[i] = p.grams.size; for (const g of p.grams) { let l = post.get(g); if (!l) post.set(g, l = []); l.push(i); } } });
    this.post = new Map([...post].map(([g, l]) => [g, Int32Array.from(l)]));
  }
  search(q, limit, min, allow) {
    const { cnt, seen, size } = this, K = 80, bucket = new Int32Array(101), qn = q.grams.size;
    let n = 0;
    for (const g of q.grams) { const l = this.post.get(g); if (l) for (let j = 0; j < l.length; j++) { const i = l[j]; if (!cnt[i]++) seen[n++] = i; } }
    // 겹치는 조각 비율(0~100)별로 세어 상위 80건 안팎만 정밀 비교한다
    let m = 0;
    for (let j = 0; j < n; j++) {
      const i = seen[j], d = (200 * cnt[i] / (qn + size[i])) | 0;
      cnt[i] = 0;
      if (d < 20 || (allow && !allow(i))) continue;
      cnt[i] = d; bucket[d]++; seen[m++] = i;
    }
    let cut = 100, total = 0;
    for (; cut > 20; cut--) { total += bucket[cut]; if (total >= K) break; }
    const out = [];
    let edge = K * 2; // 경계 점수에 동점이 몰린 경우만 개수를 제한
    for (let j = 0; j < m; j++) {
      const i = seen[j];
      if (cnt[i] > cut || (cnt[i] === cut && edge-- > 0)) out.push({ i, score: similarity(q, this.items[i]) });
      cnt[i] = 0;
    }
    return out.filter(x => x.score >= min).sort((a, b) => b.score - a.score || a.i - b.i).slice(0, limit);
  }
}
