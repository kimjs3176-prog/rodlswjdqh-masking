// SPDX-License-Identifier: AGPL-3.0-or-later
// 채우기 핸들로 이어 갈 값: 연속 번호·날짜·요일·월, 1차·제2호처럼 숫자가 하나 든 글자
import { isDateFmt, fromSerial, toSerial } from './value.js';
import { clean15 } from './tools.js';

const LISTS = [[...'월화수목금토일'], ['월요일', '화요일', '수요일', '목요일', '금요일', '토요일', '일요일'], ['1분기', '2분기', '3분기', '4분기'], ['상반기', '하반기'], Array.from({ length: 12 }, (_, i) => i + 1 + '월')];
const mod = (a, n) => ((a % n) + n) % n;
/** cells(위→아래 또는 왼→오른쪽)를 잇는 함수 i → 셀. i는 시작 칸이 0이며 음수면 반대 방향. 수식은 다루지 않는다 */
export function series(cells) {
  const n = cells.length, copy = i => cells[mod(i, n)], vals = cells.map(x => x?.v), withV = (i, v) => ({ ...copy(i), v });
  if (vals.some(v => v == null || v === '') || cells.some(x => x.f != null || x.x)) return copy;
  if (vals.every(v => typeof v === 'number')) {
    if (cells.every(x => isDateFmt(x.s?.numFmt)) && vals.every(v => v % 1 === 0)) {
      const d = vals.map(fromSerial), mon = d.map(x => x.getUTCFullYear() * 12 + x.getUTCMonth()), day = d[0].getUTCDate(), step = n > 1 ? mon[1] - mon[0] : 0, last = x => new Date(Date.UTC(x.getUTCFullYear(), x.getUTCMonth() + 1, 0)).getUTCDate() === x.getUTCDate();
      const eom = d.every(last); // 매월 말일 또는 매월 같은 날
      if (step && d.every((x, i) => mon[i] === mon[0] + step * i && (eom || x.getUTCDate() === day))) return i => { const k = mon[0] + step * i, y = Math.floor(k / 12), m = mod(k, 12), end = new Date(Date.UTC(y, m + 1, 0)).getUTCDate(); return withV(i, toSerial(new Date(Date.UTC(y, m, eom ? end : Math.min(day, end))))); };
      if (n === 1) return i => withV(i, vals[0] + i);
    }
    if (n === 1) return copy;
    const step = vals[1] - vals[0]; return vals.every((v, i) => Math.abs(v - vals[0] - step * i) < 1e-9 * Math.max(1, Math.abs(v))) ? i => withV(i, clean15(vals[0] + step * i)) : copy;
  }
  if (!vals.every(v => typeof v === 'string')) return copy;
  for (const l of LISTS) { const at = vals.map(v => l.indexOf(v)); if (at.every(x => x >= 0)) { const step = n > 1 ? mod(at[1] - at[0], l.length) : 1; if (step && at.every((x, i) => x === mod(at[0] + step * i, l.length))) return i => withV(i, l[mod(at[0] + step * i, l.length)]); } }
  // 숫자가 한 군데만 있는 글자만 늘린다. 전화번호·날짜 글자는 그대로 복사한다
  const p = vals.map(v => /^(\D*)(\d{1,9})(\D*)$/.exec(v)); if (p.some(x => !x) || p.some(x => x[1] !== p[0][1] || x[3] !== p[0][3]) || (!p[0][1] && !p[0][3])) return copy;
  const a = p.map(x => +x[2]), step = n > 1 ? a[1] - a[0] : 1, w = p[0][2][0] === '0' ? p[0][2].length : 0; if (!step || a.some((x, i) => x !== a[0] + step * i)) return copy;
  return i => { const k = a[0] + step * i; return k < 0 ? copy(i) : withV(i, p[0][1] + String(k).padStart(w, '0') + p[0][3]); };
}
