// 붙여 넣은 글에서 연락처 뽑기(worknote/web/people.js) 시험. 이름·번호·메일은 모두 지어낸 것이다.
// 혼자 돌리기: node --test tests/js/people.test.mjs (pytest 에서는 test_worknote.py 가 부른다)
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const P = createRequire(import.meta.url)("../../worknote/web/people.js");

const short = (text) => P.parse(text).people.map((p) => Object.fromEntries(Object.entries(p).filter(([, v]) => v)));
const is = (text, ...want) => assert.deepEqual(short(text), want);
const hong = { name: "홍길동", position: "과장", mobile: "010-1234-5678", email: "hong@example.com" };

test("한 줄에 한 사람: 띄어쓰기·쉼표·빗금·탭, 붙여 쓴 직위, 순서가 달라도", () => {
  is("홍길동 과장 010-1234-5678 hong@example.com", hong);
  is("010.1234.5678, hong@example.com, 홍길동과장", hong);
  is("1. 홍길동 / 한국상사 총무팀 / 과장 / 01012345678 / hong@example.com", { ...hong, org: "한국상사", dept: "총무팀" });
  is("홍길동\t스타라이트\t과장\t010-1234-5678\thong@example.com", { ...hong, org: "스타라이트" });
  is("홍 길 동 (한국가나기술진흥원 디지털혁신팀 선임) 063-919-1000", { name: "홍길동", org: "한국가나기술진흥원", dept: "디지털혁신팀", position: "선임", phone: "063-919-1000" });
  is("익산시청 농업정책과 이영자 주무관 063-859-0000", { name: "이영자", org: "익산시청", dept: "농업정책과", position: "주무관", phone: "063-859-0000" });
  is("총무팀장 홍길동 010-1234-5678", { name: "홍길동", dept: "총무팀", position: "팀장", mobile: "010-1234-5678" });
});

test("명함·서명: 여러 줄을 한 사람으로, 팩스·주소·홈페이지는 메모로", () => {
  is("(주)가나기술\n연구소 책임연구원\n남궁민수\n\nTel. 031-555-0100  Fax. 031-555-0101\nMobile. +82-10-5555-0101\nE-mail: nam@example.com\n경기도 수원시 영통구 광교로 100, 5층\nwww.example.com",
    { name: "남궁민수", org: "(주)가나기술", dept: "연구소", position: "책임연구원", mobile: "010-5555-0101", phone: "031-555-0100", email: "nam@example.com",
      memo: "팩스: 031-555-0101\n주소: 경기도 수원시 영통구 광교로 100, 5층\n홈페이지: www.example.com" });
  is("이름: 홍길동\n직위: 과장\n휴대폰: 010-1234-5678\n이메일: hong@example.com\n\n성명 김영희\n전화: 02-123-4567 (내선 123)", hong, { name: "김영희", phone: "02-123-4567 (내선 123)" });
  is("John Smith\nSales Manager\nBlue Ocean Inc.\n+82-2-555-1234", { name: "John Smith", org: "Blue Ocean Inc.", position: "Sales Manager", phone: "02-555-1234" });
});

test("여러 사람: 빈 줄 없이 이어진 것, 한 줄에 여럿, 소속 아래 명단, 메일 받는 사람", () => {
  const kim = { name: "김영희", mobile: "010-2222-3333" };
  is("홍길동 과장\n010-1234-5678\nhong@example.com\n김영희\n010-2222-3333", hong, kim);
  is("홍길동 010-1111-2222, 김영희 010-2222-3333", { name: "홍길동", mobile: "010-1111-2222" }, kim);
  is("010-1111-2222 홍길동\n010-2222-3333 김영희", { name: "홍길동", mobile: "010-1111-2222" }, kim);
  is("한국상사\n홍길동 010-1111-2222\n김영희 010-2222-3333\n대한물산\n이서준 010-3333-4444", { name: "홍길동", org: "한국상사", mobile: "010-1111-2222" }, { ...kim, org: "한국상사" }, { name: "이서준", org: "대한물산", mobile: "010-3333-4444" });
  is('"홍길동(한국상사)" <hong@example.com>; 김영희 <kim@example.com>; lee@example.com', { name: "홍길동", org: "한국상사", email: "hong@example.com" }, { name: "김영희", email: "kim@example.com" }, { email: "lee@example.com" });
});

test("엑셀에서 복사한 표: 머리줄로 칸을 알고, 앞 0 이 빠진 번호를 살리고, 모르는 칸은 메모로", () => {
  is("번호\t성명\t소속\t직위\t연락처\t이메일\t담당업무\n1\t홍길동\t한국상사\t과장\t1012345678\thong@example.com\t예산\n2\t김영희\t대한물산\t\t02-123-4567\t\t",
    { ...hong, org: "한국상사", memo: "담당업무: 예산" }, { name: "김영희", org: "대한물산", phone: "02-123-4567" });
  is("| 이름 | 전화 |\n|---|---|\n| 홍길동 | 010-1234-5678 |", { name: "홍길동", mobile: "010-1234-5678" });
});

test("메신저 글: 문장 속 이름과 번호, 인사말·계좌·주민번호는 연락처가 아니다", () => {
  const r = P.parse("안녕하세요. 연락처 보내드립니다.\n담당자는 홍길동 과장이고 번호는 010-1234-5678입니다.\n김영희 대리님 메일은 kim@example.com 입니다.\n감사합니다.");
  assert.deepEqual(r.people.map((p) => [p.name, p.position, p.mobile, p.email]), [["홍길동", "과장", "010-1234-5678", ""], ["김영희", "대리", "", "kim@example.com"]]);
  assert.deepEqual(r.left, ["안녕하세요. 연락처 보내드립니다.", "감사합니다."]);
  is("계좌 301-0123-4567-81 농협\n주민번호 900101-1234567\n회의는 3시입니다.\n김밥 주문");
  is("");
});

test("같은 사람은 하나로 모으고, 다른 사람은 나눠 둔다", () => {
  is("홍길동 과장 010-1234-5678\n홍길동 hong@example.com", hong);
  assert.equal(short("홍길동 010-1111-2222\n홍길동 010-3333-4444").length, 2);              // 같은 이름의 다른 사람
  assert.equal(short("홍길동 info@example.com\n김영희 info@example.com").length, 2);        // 대표 메일을 함께 쓴다
});

test("이미 있는 연락처에는 빈 칸만 채우고, 다른 값은 메모에 적는다", () => {
  const old = { name: "홍길동", org: "한국상사", dept: "", position: "", mobile: "010-1234-5678", phone: "", email: "hong@example.com", memo: "작년 전시회" };
  const [rec] = P.parse("홍길동 과장 (주)한국상사 010 1234 5678 new@example.com").people;
  assert.ok(P.samePerson(old, rec));
  assert.deepEqual(P.fill(old, rec), { position: "과장", memo: "작년 전시회\n이메일: new@example.com" });
  assert.deepEqual(P.fill(old, { ...old }), {});
  assert.ok(!P.samePerson(old, { name: "홍길동", org: "대한물산", mobile: "", email: "" }));
});

test("많거나 이상한 글도 빨리 읽는다", () => {
  const t = Date.now();
  assert.equal(P.parse(Array.from({ length: 3000 }, (_, i) => `홍길동 과장 / 한국상사 / 010-${1000 + i}-5678`).join("\n")).people.length, 3000);
  for (const unit of ["가", "1", "a", "서울 ", "a.", "010 ", " ", "\t", "1-"]) P.parse(unit.repeat(50000) + "x");
  assert.ok(Date.now() - t < 15000, `${Date.now() - t}ms`);
});

test("겹치는 연락처를 묶는다", () => {
  const c = (id, o) => ({ id, name: "", org: "", dept: "", position: "", mobile: "", phone: "", email: "", memo: "", favorite: 0, ...o });
  const list = [
    c(1, { name: "홍길동", mobile: "010-1234-5678" }), c(2, { name: "홍 길동", org: "한국상사", mobile: "01012345678", email: "hong@example.com", memo: "전시회" }), c(3, { name: "홍길동", email: "HONG@example.com", phone: "02-111-2222", favorite: 1 }),
    c(4, { name: "김영희", org: "가" }), c(5, { name: "김영희", mobile: "010-1111-2222" }),
    c(6, { name: "박철수", mobile: "010-3333-4444", org: "가" }), c(7, { name: "박철수", mobile: "010-5555-6666", org: "나" }), c(8, { name: "박철수" }),
    c(9, {}), c(10, {}), c(11, { name: "이하나", email: "info@example.com" }), c(12, { name: "최두리", email: "info@example.com" }),
  ];
  const g = P.twins(list);
  assert.deepEqual(g.map((x) => [x.keep.id, x.rest.map((r) => r.id), x.sure]), [[3, [2, 1], true], [4, [5], false]]);
  assert.deepEqual(g[0].values, { org: "한국상사", mobile: "01012345678", memo: "전시회" });
  const many = Array.from({ length: 6000 }, (_, i) => c(i, { name: `사람${i % 3000}`, mobile: `010-${1000 + (i % 3000)}-0000` })), t = Date.now();
  assert.equal(P.twins(many).length, 3000);
  assert.ok(Date.now() - t < 2000, `${Date.now() - t}ms`);
});

test("참석자에 맞는 연락처 (같은 이름이면 소속으로)", () => {
  const list = [["김가람", "한빛상사", "총무팀"], ["김가람", "대한물산", "영업팀"], ["이나래", "", ""], ["박 다온", "", ""], ["", "", ""]].map(([name, org, dept], id) => ({ id, name, org, dept }));
  const ids = (t) => P.named(list, t).map((c) => c.id);
  assert.deepEqual(ids("이나래 과장, 박다온님, 최마루"), [2, 3]);
  assert.deepEqual(ids("김가람"), []);
  assert.deepEqual(ids("김가람(영업팀), 이나래; 이나래"), [1, 2]);
  assert.deepEqual(ids(""), []);
});

test("이름 없는 연락처가 여러 사람과 맞으면 합치지 않고, 메모는 줄째로 견준다", () => {
  const email = "team@example.com";
  assert.deepEqual(P.twins([{ id: 1, org: "갑", dept: "을", phone: "02-111-2222", email }, { id: 2, name: "이나래", email }, { id: 3, name: "김가람", email }]), []);
  assert.equal(P.fill({ memo: "12층 자리" }, { memo: "2층" }).memo, "12층 자리\n2층");
});

test("적은 소속이 연락처와 다르면 이름이 같아도 고르지 않는다", () => {
  const list = [["이나래", "다온", "인사팀"], ["김가람", "한빛", ""], ["김가람", "김가람디자인", ""], ["오새벽", "새길대학교", ""], ["오새벽", "지방공정위원회", ""], ["남궁 라온", "한빛", ""], ["Alex Kim", "", ""], ["박다온", "", ""]]
    .map(([name, org, dept], id) => ({ id, name, org, dept }));
  const ids = (t) => P.named(list, t).map((c) => c.id);
  assert.deepEqual([ids("새길물산 이나래"), ids("이나래(누리상사)"), ids("총무팀 이나래")], [[], [], []]);
  assert.deepEqual([ids("이나래 과장"), ids("다온 이나래"), ids("인사팀 이나래 팀장 참석")], [[0], [0], [0]]);
  assert.deepEqual([ids("김가람"), ids("김가람 과장"), ids("오새벽 위원"), ids("김가람(한빛)")], [[], [], [], [1]]);
  assert.deepEqual(ids("남궁 라온, alex kim, 새길물산 박다온"), [5, 6, 7]);
  assert.deepEqual(["최마루 <maru@example.com>", "a@example.com; b@example.com", "없음", ""].map((email) => P.mailOf({ email })), ["maru@example.com", "a@example.com", "", ""]);
});

test("소속이 하나라도 다르면, 이름의 일부만 같으면 고르지 않는다", () => {
  const list = [["김가람", "한빛상사", "총무팀"], ["김가람", "한빛상사", "영업팀"], ["박다온", "서울특별시", "주택과"], ["최마루", "한빛상사", "1팀"], ["하나", "", ""], ["나래", "", ""], ["이나래", "대한", ""]].map(([name, org, dept], id) => ({ id, name, org, dept }));
  const ids = (t) => P.named(list, t).map((c) => c.id);
  for (const t of ["대한물산 총무팀 김가람", "대한물산 영업팀 김가람", "부산 주택과 박다온", "박다온(서울특별시교육청)", "최마루/대한물산", "최마루(3팀)", "최마루(3M)", "이나래(대한항공)", "정 하나"]) assert.deepEqual(ids(t), [], t);
  assert.deepEqual([ids("총무팀 김가람"), ids("최마루(1팀) 과장"), ids("이 나래 과장"), ids("최마루/박다온"), ids("최마루 박다온"), ids("최마루 외 3명")], [[0], [3], [6], [3, 2], [3, 2], [3]]);
  assert.deepEqual(["a@b.kr/c@d.kr", "mailto:a@b.kr", "'a@b.kr'", "가@나"].map((email) => P.mailOf({ email })), ["a@b.kr", "a@b.kr", "a@b.kr", ""]);
});
