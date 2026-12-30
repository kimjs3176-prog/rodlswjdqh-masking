// 한글 작성 도우미의 셈(worknote/web/writing.js) 시험. 문장은 모두 지어낸 것이다.
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const W = createRequire(import.meta.url)("../../worknote/web/writing.js");
const fix = (t) => W.apply(t, W.check(t));

test("다듬기: 공문서 표기를 고친다", () => {
  for (const [a, b] of [
    ["일시 : 2026.12.30(수) 오후 2시 30분", "일시: 2026. 12. 30.(수) 14:30"],
    ["2026-01-05까지", "2026. 1. 5.까지"],
    ["’26.1.5", "’26. 1. 5."],
    ["금 113560원", "금113,560원(금일십일만삼천오백육십원)"],
    ["현금 5000원", "현금 5,000원"],
    ["4. 23. ~ 6. 15., 14:00 ~ 16:00", "4. 23.~6. 15., 14:00~16:00"],
    ["권고(안)을 19일(토)는 인공지능(AI)를", "권고(안)를 19일(토)은 인공지능(AI)을"],
    ["제 1회 위원회, 제 3조제 2항", "제1회 위원회, 제3조제2항"],
    ["붙임 : 계획 1부", "붙임  계획 1부.  끝."],
    ["붙임  1. 계획 1부.\n      2. 서식 1부.", "붙임  1. 계획 1부.\n      2. 서식 1부.  끝."],
    ["금일은 쉽니다. 익일을 확인", "오늘은 쉽니다. 다음 날을 확인"],
    ["동 사업의 참석율과 비률", "이 사업의 참석률과 비율"],
    ["할수 있도록 하도록 하겠습니다.", "할 수 있도록 하겠습니다."],
    ["기간 기간 연장", "기간 연장"],
  ]) assert.equal(fix(a), b);
});

test("다듬기: 맞게 쓴 글과 다른 뜻의 글은 두고, 고친 글에는 더 고칠 것이 없다", () => {
  for (const t of ["2026. 1. 5.(월) 14:00~16:00", "버전 1.29.0, 192.168.0.1", "2시간 동안 3시까지", "입금일을 확인, 송금일은", "역삼동 사업, 14시군", "http://a.kr:80/x", "비율 1:2", "02-1234-5678",
    "2026-12-30-001", "금일봉", "붙임  계획 1부.  끝.", "자율과 법률"]) assert.deepEqual(W.check(t), [], t);
  for (const { items } of W.PHRASES) for (const t of items) assert.deepEqual(W.check(t).filter((f) => !f.tail), [], t);      // 넣어 둔 문구도 규칙에 맞는다
  const messy = "일시 : 2026.12.30(화) 오후 2시\n금번 워크샵에 1234000원\n붙임 : 계획 1부";
  assert.deepEqual(W.check(fix(messy)), []);
});

test("다듬기: 사람이 정할 것은 고치지 않고 알리고, 두기로 한 곳은 둔다", () => {
  const [money] = W.check("금30,000원(금삼십만원)"), [day] = W.check("2026.13.40"), [week] = W.check("2026. 12. 30.(화)");
  assert.equal(money.to, null); assert.equal(day.to, null);
  assert.match(week.why, /수요일/); assert.equal(week.to, "2026. 12. 30.(수)");
  assert.deepEqual(W.check("2026년 12월 30일(수)"), []);
  const t = "금번 워크샵", found = W.check(t);
  assert.equal(W.apply(t, found, new Set([found[0].at])), "금번 워크숍");
});

test("줄머리 기호: 있던 기호를 떼고 새로 붙이며 빈 줄과 날짜는 건드리지 않는다", () => {
  assert.equal(W.heads("1. 가격\n\n- 나무\n○ 다리", "가."), "가. 가격\n\n나. 나무\n다. 다리");
  assert.equal(W.heads("가격 인상\n가. 나이", "□"), "□ 가격 인상\n□ 나이");
  assert.equal(W.heads("① 하나\n(2) 둘", "없음"), "하나\n둘");
  assert.equal(W.heads("2026. 1. 5. 회의\n3.5% 인상", "-"), "- 2026. 1. 5. 회의\n- 3.5% 인상");
});

test("문구 찾기와 날짜 표기", () => {
  assert.ok(W.findPhrases("별도 의견").every((g) => g.items.every((t) => t.includes("의견"))));
  assert.equal(W.findPhrases("없는말임").length, 0);
  assert.deepEqual(W.dateForms("2026-01-05").map(([, t]) => t), ["2026. 1. 5.", "2026. 1. 5.(월)", "1. 5.(월)", "2026. 1. 5.(월)까지", "2026년 1월 5일"]);
  assert.deepEqual(W.dateForms("2026-02-30"), []);
});

test("항목 정리: 섞인 기호를 편람의 차례와 두 타 들여쓰기로 맞춘다", () => {
  const mixed = "□ 배경\nㅇ 하나\n- 가나\n- 다라\nㅇ 둘\n2026. 1. 5. 회의\n□ 계획\n- 셋\n붙임  1. 가 1부.";
  assert.equal(W.outline(mixed), "1. 배경\n  가. 하나\n    1) 가나\n    2) 다라\n  나. 둘\n2026. 1. 5. 회의\n2. 계획\n  가. 셋\n붙임  1. 가 1부.");
  assert.equal(W.outline("1. 가\n1. 나\n 가. 다", "report"), "□ 가\n□ 나\n  ○ 다");
  assert.equal(W.outline(W.outline(mixed)), W.outline(mixed));
});

test("공문: 관련·본문·항목·붙임·끝을 편람의 짜임대로 놓는다", () => {
  const ref = "○○부 ○○과-123(2026. 1. 5., “가 요청”)호";
  assert.equal(W.compose({ refs: ref, text: "다음과 같이 회신합니다.", items: "일시: 가\n장소: 나", files: "계획\n명단 2부" }).body,
    `1. 관련: ${ref}\n2. 다음과 같이 회신합니다.\n  가. 일시: 가\n  나. 장소: 나\n붙임  1. 계획 1부.\n      2. 명단 2부.  끝.`);
  assert.equal(W.compose({ text: "다음과 같이 알립니다.", items: "가\n나" }).body, "다음과 같이 알립니다.\n1. 가\n2. 나  끝.");
  assert.equal(W.compose({ text: "알립니다.", items: "하나뿐" }).body, "알립니다.\n하나뿐  끝.");      // 항목이 하나면 기호를 붙이지 않는다
  assert.equal(W.compose({ to: "내부결재", title: "계획(안)" }).head, "수신  내부결재\n(경유)\n제목  계획(안)");
  for (const k of W.KINDS) assert.deepEqual(W.check(W.compose(k).body), [], k.name);
});

test("표: 나누고, 합계를 내고, 적힌 합계가 틀리면 알린다", () => {
  assert.deepEqual(W.tableOf('가\t"나\n다"\n라'), [["가", "나 다"], ["라", ""]]);
  assert.deepEqual(W.tableOf("| a | b |\n|---|---|\n| 1 | 2 |"), [["a", "b"], ["1", "2"]]);
  assert.deepEqual(W.tableOf("구분,금액\n가,1,200"), [["구분", "금액"], ["가", "1,200"]]);
  const t = W.tidy(W.tableOf("구분\t연도\t금액\t수량\n가\t2026\t1200000\t3\n나\t2027\t△5000\t4"), { sum: true, order: true });
  assert.deepEqual(t.rows, [["연번", "구분", "연도", "금액", "수량"], ["1", "가", "2026", "1,200,000", "3"], ["2", "나", "2027", "△5,000", "4"], ["", "합계", "", "1,195,000", "7"]]);
  assert.deepEqual(t.right, [3, 4]);
  assert.deepEqual(W.tidy(W.tableOf("구분\t값\n가\t0.1\n나\t0.2"), { sum: true }).rows.at(-1), ["합계", "0.3"]);
  assert.match(W.tidy(W.tableOf("구분\t금액\n가\t100\n나\t200\n합계\t400")).notes[0], /300인데 400/);
  assert.deepEqual(W.tidy(W.tableOf("구분\t금액\n가\t100\n나\t200\n합계\t300"), { sum: true }), { rows: [["구분", "금액"], ["가", "100"], ["나", "200"], ["합계", "300"]], right: [1], notes: [] });
  assert.deepEqual(W.tidy(W.tableOf("가\t나\n1\t2"), { across: true, comma: false }).rows, [["가", "나", "합계"], ["1", "2", "3"]]);
  assert.deepEqual(W.tidy([["가", "나"], ["1", "2"]], { flip: true }).rows, [["가", "1"], ["나", "2"]]);
});

test("문서 전체 고치기: 다른 낱말 속의 같은 글은 건드리지 않는다", () => {
  const text = "입금일 확인. 금일 회의\n(금일) 1234000원과 11234000원, 1234000원", ids = new Set(W.check(text).map(W.fixId));
  const { pairs, missed } = W.plan(text, ids);
  const done = pairs.reduce((t, [a, b]) => t.split(a).join(b), text);
  assert.equal(done, "입금일 확인. 오늘 회의\n(오늘) 1,234,000원과 11,234,000원, 1,234,000원"); assert.deepEqual(missed, []);
  assert.deepEqual(W.plan(text, new Set()).pairs, []);
});

test("문서 점검: 빠진 번호, 남은 빈칸, 거꾸로 된 기간, 닫지 않은 괄호", () => {
  const why = (text) => W.audit(text).map((f) => f.from);
  assert.deepEqual(why("1. 배경\n가. 하나\n나. 둘\n라. 넷\n3. 계획\n1) 가\n2) 나\n2) 다"), ["라. 넷", "3. 계획", "2) 다"]);
  assert.match(W.audit("1. 가\n3. 나")[0].why, /다음은 2\./);
  assert.deepEqual(why("1. 가\n 가. 나\n 나. 다\n2. 라\n 가. 마\n□ 바\n1. 사\n붙임  1. 가 1부.\n      2. 나 1부.\n2026. 1. 5.~2027. 1. 4. (공고)"), []);
  assert.deepEqual(why("담당 김○○, 장소 ○○○○, {{이름}}, 서명 ____"), ["○○○○", "{{이름}}", "____"]);
  assert.deepEqual(why("기간: 2026. 5. 1.~4. 30., 16:00~14:00"), ["2026. 5. 1.~4. 30.", "16:00~14:00"]);
  assert.deepEqual(why("회의(총괄\n회의(가(나))\n붙임과 같이 제출"), ["(총괄", "붙임과 같이"]);
  const text = "1. 가\n가 없음\n3. 나", f = W.audit(text)[0], spot = W.locate(text, f);
  assert.ok(text.split(spot).length === 2 && !/[\n^]/.test(spot));
});

test("여러 부: 명단의 줄마다 값과 파일 이름", () => {
  const table = W.tableOf("이름\t금액\t날짜\n가나\t1200000\t2026-01-05\n다라\tx\t");
  const r = W.mergeRows(["이름", "금액:공문", "날짜:요일", "연번", "오늘", "없음"], table, { today: "2026. 1. 1." });
  assert.deepEqual(r.copies[0], { name: "1 가나", values: { 이름: "가나", "금액:공문": "금1,200,000원(금일백이십만원)", "날짜:요일": "2026. 1. 5.(월)", 연번: "1", 오늘: "2026. 1. 1." } });
  assert.deepEqual([r.missing, r.blanks, r.wrong.length, r.copies[1].values["금액:공문"]], [["없음"], 1, 1, "x"]);
  assert.equal(W.mergeRows(["이름"], table, { file: "위촉장_{{이름}}" }).copies[1].name, "위촉장_다라");
});
