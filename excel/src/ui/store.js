// SPDX-License-Identifier: AGPL-3.0-or-later
// 화면 설정·계산식·지난 설정(열 이름만) 보관. 자료 값은 저장하지 않는다.
const K = 'excel-local:', native = window.native, saved = native?.prefs() || {}; // EXE는 설정 파일, 브라우저는 저장소에 둔다
export const store = {
  get(k, d) { if (native) return saved[k] === undefined ? d : structuredClone(saved[k]); try { return JSON.parse(localStorage.getItem(K + k)) ?? d; } catch { return d; } },
  set(k, v) {
    if (native) { if (JSON.stringify(saved[k]) === JSON.stringify(v)) return; saved[k] = structuredClone(v); native.savePrefs(saved).catch(() => {}); return; }
    try { localStorage.setItem(K + k, JSON.stringify(v)); } catch { /* 저장이 막힌 환경에서는 이번 실행에만 적용 */ }
  }
};
const sig = (...tables) => tables.map(t => t.headers.map(h => h.name).join('|')).join('||');
/** 같은 머리글 구성의 표에 썼던 설정을 기억한다(최근 40개) */
export const recall = (kind, ...tables) => store.get('last', []).find(x => x.kind === kind && x.sig === sig(...tables))?.v ?? null;
export function remember(kind, v, ...tables) { if (store.get('quiet', false)) return; const s = sig(...tables); store.set('last', [{ kind, sig: s, v }, ...store.get('last', []).filter(x => x.kind !== kind || x.sig !== s)].slice(0, 40)); }
