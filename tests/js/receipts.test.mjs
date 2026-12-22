// 출장 증빙의 읽기 규칙(worknote/web/receipts.js) 시험. 영수증 글은 모두 지어낸 것이다.
import test from "node:test";
import assert from "node:assert/strict";
import { createRequire } from "node:module";
const R = createRequire(import.meta.url)("../../worknote/web/receipts.js");
const TODAY = "2026-11-08";
const p = (t) => R.parse(t, TODAY);
const short = (t) => { const r = p(t); return [r.kind, r.amount, r.date]; };

test("철도 승차권: 낸 금액과 탄 날", () => {
  const r = p("승차권 영수증\nKTX 101 서울 → 대전\n승차일 2026.10.21 07:30\n운임요금 23,700원\n할인금액 2,370원\n영수금액 21,330원\n결제일 2026.10.15 21:10\n승인번호 30012345");
  assert.deepEqual([r.kind, r.amount, r.date, r.sure], ["교통비", 21330, "2026-10-21", true]);
  assert.equal(r.content, "철도 운임 (서울→대전)");
  assert.deepEqual(r.others, [23700]);
});

test("숙박: 부가세·카드번호는 금액이 아니고 체크인·체크아웃을 읽는다", () => {
  const r = p("한빛 비즈니스호텔\n사업자번호123-45-67890\n체크인2026-10-21\n체크아웃2026-10-23\n객실료 75,000\n부가세 7,500\n합계 82,5008\n신용카드1234.****.****-56");
  assert.deepEqual([r.kind, r.amount, r.date, r.end], ["숙박비", 82500, "2026-10-21", "2026-10-23"]);
  assert.deepEqual([p("OO모텔\n입실 2026.10.28 퇴실 2026.10.30\n합계 120,000원")].map((x) => [x.date, x.end])[0], ["2026-10-28", "2026-10-30"]);
  assert.deepEqual([p("호텔 영수증\n체크인/체크아웃 2026.10.28~2026.10.30\n합계 250,000원")].map((x) => [x.date, x.end])[0], ["2026-10-28", "2026-10-30"]);
});

test("글자 인식이 흔히 틀리는 모양", () => {
  assert.deepEqual(short("택시 영수증\n승차2026/10/22 18: 05\n하차2026/10/22 18: 31\n요금12,3008\n합계 12, 3008"), ["교통비", 12300, "2026-10-22"]);
  assert.equal(p("체크인 2026-10-21\n합계 82,5OO원").amount, 82500);
  assert.equal(p("코레일 승차권\n운임 23.700원").amount, 23700);
});

test("날짜 고르기: 쓴 날 > 결제일, 출력·유효기간은 마지막", () => {
  const d = (t) => p(t).date;
  assert.equal(d("코레일 승차권\n결제일 2026.10.14\n2026.10.21 KTX 101\n운임 23,700원"), "2026-10-21");
  assert.equal(d("SRT 승차권\n결제시각 2026-10-20 21:10\n2026.10.28(수)\n결제금액 52,600원"), "2026-10-28");
  assert.equal(d("한끼식당\n승인일시 2026-10-29 12:40\n합계 9,000원\n2026-11-01 09:00"), "2026-10-29");
  assert.equal(d("매출전표\n승인일시 2026-10-29 12:40\n승인금액 20,000원\n출력일시 2026-11-01 09:00"), "2026-10-29");
  assert.equal(d("커피집\n승인일시 2026-10-29 09:10\n합계 4,500\n쿠폰 유효기간 2026-12-31"), "2026-10-29");
  assert.equal(d("택시 영수증\n10월 21일 14:05\n요금 9,500원"), "2026-10-21");
  assert.equal(R.parse("택시 영수증\n12월 30일\n요금 9,500원", "2027-01-05").date, "2026-12-30");
  assert.equal(d("글자가 없는 영수증"), "");
});

test("금액 고르기: 이름표 다음 줄의 숫자, 날짜·열차 번호·전화번호는 아니다", () => {
  const a = (t) => p(t).amount;
  assert.equal(a("한빛 호텔\n합계\n82500"), 82500);
  assert.equal(a("승차권\n결제일 2026.10.15 21:10\nKTX 101 서울 → 부산\n운임 59,800원"), 59800);
  assert.equal(a("결제 2026. 10. 21\n합계 12,000원"), 12000);
  assert.equal(a("가게 02-123-4567\n공급가액 19,391 부가세 1,939 합계 21,330"), 21330);
  assert.equal(a("편의점\n합계금액 9,800\n받은금액 10,000\n거스름돈 200"), 9800);
  assert.equal(a("승인번호 30012345"), 0);
  assert.equal(p("합계 10,000원\n합계 12,000원").sure, false);
});

test("종류", () => {
  const k = (t) => p(t).kind;
  assert.equal(k("한빛주유소\n휘발유 30.12L\n합계 50,000원"), "유류비");
  assert.equal(k("한국도로공사\n통행료 4,800원"), "교통비");
  assert.equal(k("한끼식당 부산역점\n된장찌개 9,000\n합계 9,000원"), "기타");
  assert.equal(k("카카오 택시 영수증\n출발 스타벅스 둔산점\n요금 12,300원"), "교통비");
  assert.equal(k("문구 할인마트\n합계 88,000원"), "기타");
});

test("이용내역 표: 하이패스·카드, 취소와 합계 줄은 빼고 같은 날 통행료는 한 줄로", () => {
  const hi = R.readTable("하이패스 이용내역\n번호\t출구일시\t입구영업소\t출구영업소\t통행요금\n1\t2026-10-21 08:10\t서울\t대전\t8,200\n2\t2026-10-21 19:40\t대전\t서울\t8,200\n3\t2026-10-22 09:00\t서울\t수원\t0\n합계\t\t\t\t16,400", TODAY);
  assert.equal(hi.rows.length, 2);
  assert.equal(hi.rows[0].content, "고속도로 통행료 (서울→대전)");
  assert.deepEqual(R.mergeTolls(hi.rows).map((r) => [r.date, r.amount, r.content]), [["2026-10-21", 16400, "고속도로 통행료 (2건)"]]);
  const card = R.readTable("승인일자,가맹점명,승인금액,상태\n2026.10.21,한빛호텔,\"82,500\",승인\n2026.10.21,한빛호텔,\"82,500\",취소\n2026.10.22,개인택시,12300,승인", TODAY);
  assert.deepEqual(card.rows.map((r) => [r.date, r.kind, r.amount, r.content]), [["2026-10-21", "숙박비", 82500, "한빛호텔"], ["2026-10-22", "교통비", 12300, "개인택시"]]);
  assert.equal(card.skipped, 1);
  assert.deepEqual(R.readTable("2026-10-21  택시  12,300원", TODAY).rows.map((r) => [r.date, r.amount]), [["2026-10-21", 12300]]);
});

const row = (date, kind, amount, more) => ({ date, kind, amount, content: kind, ...more });
test("같은 내역이면 새 줄을 만들지 않는다", () => {
  const rows = [row("2026-10-21", "교통비", 23700), row("2026-10-21", "숙박비", 0), row("2026-10-22", "교통비", 0), row("2026-10-22", "교통비", 0)];
  assert.equal(R.sameRow(rows, { date: "2026-10-21", kind: "교통비", amount: 23700 }), 0);
  assert.equal(R.sameRow(rows, { date: "2026-10-21", kind: "숙박비", amount: 82500 }), 1);
  assert.equal(R.sameRow(rows, { date: "2026-10-22", kind: "교통비", amount: 5000 }), -1);
  assert.equal(R.sameRow(rows, { date: "", kind: "교통비", amount: 23700 }), -1);
});

test("출장 나누기: 묵었으면 잇고, 당일 출장이 이어지면 나눈다. 손으로 잇고 나눌 수 있다", () => {
  const keys = (rows, links) => R.trips(rows, links).map((t) => `${t.start}~${t.end}:${t.total}`);
  const stay = [row("2026-10-21", "교통비", 1000), row("2026-10-21", "숙박비", 5000), row("2026-10-22", "교통비", 1000), row("2026-10-23", "교통비", 700)];
  assert.deepEqual(keys(stay), ["2026-10-21~2026-10-22:7000", "2026-10-23~2026-10-23:700"]);
  assert.deepEqual(keys(stay, { "2026-10-23": true }), ["2026-10-21~2026-10-23:7700"]);
  assert.deepEqual(keys(stay, { "2026-10-22": false }), ["2026-10-21~2026-10-21:6000", "2026-10-22~2026-10-22:1000", "2026-10-23~2026-10-23:700"]);
  assert.deepEqual(keys([row("2026-10-21", "숙박비", 5000, { end: "2026-10-24" }), row("2026-10-24", "교통비", 1)]), ["2026-10-21~2026-10-24:5001"]);
  assert.deepEqual(R.trips([row("", "기타", 10)]).map((t) => t.key), ["none"]);
});

test("하이패스: 들어온 곳과 나간 곳, 한 그림의 여러 건은 시간 순서로", () => {
  const one = (i, o, t, v) => `하이패스 통행료 영수증\n입구영업소: ${i}\n출구영업소: ${o}\n통행일시 2026년 10월 21일 ${t}\n영수금액 ${v}원\n하미패스는\n사업자번호: 123-45-67890`;
  const r = R.parseAll([one("나나", "다다", "17:46", "4,100"), one("가가", "나나", "13:04", "1,000")].join("\f"), TODAY);
  assert.deepEqual(r.map((x) => [x.kind, x.content, x.date, x.amount]), [["교통비", "하이패스 (가가→나나)", "2026-10-21", 1000], ["교통비", "하이패스 (나나→다다)", "2026-10-21", 4100]]);
  assert.equal(R.parseAll("하미패스는\n한국도로공사 가가명업소\n입 구명업소 : 나나\n공급가액: 2800 원 부가세:0원\n1종 2,800원(카드)", TODAY)[0].content, "하이패스 (나나→가가)");
  assert.equal(R.parseAll("", TODAY).length, 1);
});

test("장소: 상호와 지역", () => {
  const a = p("영수증\n상호: 한빛 비즈니스호텔\n대전광역시 유성구 가나로 1\n체크인 2026-10-21\n합계 82,500원");
  assert.deepEqual([a.content, a.region], ["숙박비 (한빛 비즈니스호텔)", "대전"]);
  assert.equal(p("가나주유소\n전라북도 전주시 완산구\n휘발유 30.12L\n합계 50,000원").content, "주유비 (가나주유소)");
  assert.equal(p("한끼식당\n경기 수원시 팔달구\n합계 9,000원").region, "수원");
});

test("머리줄 없이 한 칸씩 띄운 줄: 금액의 쉼표를 칸 나눔으로 보지 않는다", () => {
  const { rows } = R.readTable("2026-12-20 택시 12,500원\n2026-12-21 KTX 서울→대전 1,023,700원\n2026-12-22 주차 3000", "2026-12-22");
  assert.deepEqual(rows.map((r) => [r.date, r.amount]), [["2026-12-20", 12500], ["2026-12-21", 1023700], ["2026-12-22", 3000]]);
  const csv = R.readTable('이용일,가맹점명,이용금액\n2026-12-20,가나택시,"12,500"\n2026-12-21,다라주차장,3000', "2026-12-22");
  assert.deepEqual(csv.rows.map((r) => [r.content, r.amount]), [["가나택시", 12500], ["다라주차장", 3000]]);
});
