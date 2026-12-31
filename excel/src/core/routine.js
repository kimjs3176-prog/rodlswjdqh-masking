// SPDX-License-Identifier: AGPL-3.0-or-later
// 작업 순서: 말로 시키기 문장을 차례대로 저장해 두고 새 파일에 다시 적용한다.
import { Book } from './model.js';
import { readTable } from './table.js';
import { understand, explain, execute, scratch } from './say.js';
import { findIn } from './privacy.js';

const colBy = (t, name) => t.headers.find(h => h.name === name)?.c;
/** 저장한 한 줄 { text, picks: {낱말: 열 이름}, known: [{text, col}] } 을 이 시트에서 해석한다 */
export function readLine(line, sheet, opt = {}) {
  const table = readTable(sheet), picks = {}, known = [];
  for (const [k, n] of Object.entries(line.picks || {})) { const c = colBy(table, n); if (c != null) picks[k] = c; }
  for (const x of line.known || []) { const c = colBy(table, x.col); if (c == null) return { plan: null, error: `'${x.col}' 열이 없습니다` }; known.push({ text: x.text, c }); if (!(x.text in picks)) picks[x.text] = c; }
  const plan = understand(line.text, sheet, { ...opt, table, picks, known }), error = plan.open ? '다른 창이 필요한 일이라 순서에 넣을 수 없습니다' : plan.unknown.length ? `이해하지 못한 말: ${plan.unknown.slice(0, 4).join(', ')}` : !plan.steps.length ? plan.notes[0] || '할 일을 찾지 못했습니다' : null;
  return { plan, error };
}
/** 다음 달 자료에 같은 값이 없어도 뜻이 바뀌지 않도록 고른 열과 값을 이름으로 남긴다 */
export const keepLine = plan => ({ text: plan.text, picks: Object.fromEntries(plan.choices.map(c => [c.word, plan.names[c.c]])), known: plan.used.map(u => ({ text: u.text, col: plan.names[u.c] })) });

/** 순서대로 실행한다. 원본은 고치지 않는다. 반환: { sheet, tables, lines: [{ explain, log, rows }] }. 한 줄이라도 모르면 멈춘다 */
export async function runRoutine(lines, sheet, opt = {}) {
  let cur = scratch(sheet), tables = null; const done = [];
  for (const [i, line] of lines.entries()) {
    const stop = m => Object.assign(new Error(`${i + 1}번째 줄 '${line.text}': ${m}`), { line: i, done });
    if (tables?.length > 1) throw stop('시트를 나눈 뒤에는 다른 작업을 이어서 할 수 없습니다. 시트 나누기를 맨 끝으로 옮기세요');
    const { plan, error } = readLine(line, cur, opt); if (error) throw stop(error);
    let r; try { r = await execute(plan, cur); } catch (e) { throw stop(e.message); }
    if (r.tables) { tables = r.tables; const b = new Book(cur.book.name); cur = b.addSheet(tables[0][0], tables[0][1]); b.recalc(null); }
    else { cur.book.recalc(null); tables = null; cur = scratch(cur); }
    done.push({ plan, explain: explain(plan), log: r.log, rows: readTable(cur).rows.length });
  }
  return { sheet: cur, tables, lines: done };
}
/** 저장하는 문장에 개인정보로 보이는 번호가 있는지 */
export const personal = text => findIn({ v: text }).length > 0;
