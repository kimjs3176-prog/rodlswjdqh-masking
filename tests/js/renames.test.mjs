// 여러 파일 이름 바꾸기(worknote/web/renames.js) 시험. 혼자 돌리기: node --test tests/js/renames.test.mjs
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { test } from "node:test";
const { plan, steps } = createRequire(import.meta.url)("../../worknote/web/renames.js");
const files = (...names) => names.map((name) => ({ name, folder: "C:\\문서", path: `C:\\문서\\${name}` }));
const names = (list) => list.map((x) => x.name);
// 차례대로 정말 바꿔 본다: 있는 이름으로 바꾸면 실패
function run(list) {
  const disk = new Map(list.map((x) => [x.file.name.toLowerCase(), x.file]));
  for (const s of steps(list)) {
    const [now] = [...disk].find(([, f]) => f === s.file);
    assert.ok(now === s.name.toLowerCase() || !disk.has(s.name.toLowerCase()), `${s.name} 덮어씀`);
    disk.delete(now); disk.set(s.name.toLowerCase(), s.file);
  }
  return list.map((x) => [...disk].find(([, f]) => f === x.file)[0]);
}

test("새 이름 짓기", () => {
  const f = files("보고서(초안).hwpx", "사진.2024.jpg", "메모");
  assert.deepEqual(names(plan(f, { find: "(초안)", to: "_최종" })), ["보고서_최종.hwpx", "사진.2024.jpg", "메모"]);
  assert.deepEqual(names(plan(f, { before: "[총무] ", after: "_v2" })), ["[총무] 보고서(초안)_v2.hwpx", "[총무] 사진.2024_v2.jpg", "[총무] 메모_v2"]);
  assert.deepEqual(names(plan(f, { base: "붙임", start: 1 })), ["붙임_01.hwpx", "붙임_02.jpg", "붙임_03"]);
  assert.deepEqual(names(plan(f, { number: "before", start: 9, digits: 3 })), ["009_보고서(초안).hwpx", "010_사진.2024.jpg", "011_메모"]);
  assert.deepEqual(names(plan(f.slice(0, 1), { base: "하나" })), ["하나.hwpx"]);
  assert.deepEqual(plan(f, { find: "사진", to: "$&" }).map((x) => x.same), [true, false, true]);
});
test("쓸 수 없는 이름은 까닭을 단다", () => {
  assert.deepEqual(plan(files("a.txt", "b.txt"), { find: "a", to: "B" }).map((x) => x.why), ["같은 이름이 둘 이상입니다", "같은 이름이 둘 이상입니다"]);
  assert.match(plan(files("a.txt"), { find: "a" })[0].why, /비었/);
  assert.match(plan(files("a.txt"), { after: "?" })[0].why, /쓸 수 없/);
  assert.match(plan(files("a.txt"), { base: "con" })[0].why, /윈도우/);
  assert.equal(steps(plan(files("a.txt"), { after: "?" })).length, 0);
});
test("서로의 이름을 차지해도 덮어쓰지 않는다", () => {
  assert.deepEqual(run(plan(files("1.txt", "2.txt", "3.txt"), { base: "x" }).map((x, i) => ({ ...x, name: ["2.txt", "3.txt", "1.txt"][i] }))), ["2.txt", "3.txt", "1.txt"]);
  assert.deepEqual(run(plan(files("붙임_01.pdf", "붙임_02.pdf", "붙임_03.pdf"), { base: "붙임", start: 2 })), ["붙임_02.pdf", "붙임_03.pdf", "붙임_04.pdf"]);
  assert.deepEqual(run(plan(files("A.txt"), { find: "A", to: "a" })), ["a.txt"]);
});
