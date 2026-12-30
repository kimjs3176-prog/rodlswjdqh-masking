# SPDX-License-Identifier: AGPL-3.0-or-later
"""개인정보 패턴 탐지.

한 줄의 텍스트에서 개인정보를 찾아 (종류, 전체 범위, 마스킹 범위)를 돌려준다.
마스킹 범위는 "부분 마스킹" 모드에서 가릴 구간이다 (예: 주민등록번호 뒷자리).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable

HY = r"[-‐‑‒–—―−－﹣ㅡ─]"  # 하이픈으로 쓰이는 여러 문자 (전각 하이픈, 한글 'ㅡ', 선 그리기 문자 포함)
_SEP = rf"\s?{HY}\s?"     # 줄이 바뀌거나 한 칸 띄운 하이픈

# 종류 코드 -> 화면 표시 이름 (탐지 우선순위 순서)
KINDS: dict[str, str] = {
    "rrn": "주민등록번호·외국인등록번호",
    "mobile": "휴대전화번호",
    "phone": "일반전화번호",
    "email": "이메일 주소",
    "card": "신용카드번호",
    "driver": "운전면허번호",
    "passport": "여권번호",
    "account": "계좌번호",
    "name": "이름 (성명·대표자 등 뒤)",
    "address": "주소",
    "birth": "생년월일",
    "car": "차량번호",
    "ip": "IP 주소",
    "biz": "사업자등록번호",
    "corp": "법인등록번호",
}
# 기본으로 꺼 두는 항목 (회사 정보라 대개 개인정보가 아님. 개인사업자 문서 등에서 켠다)
DEFAULT_OFF = {"biz", "corp"}
CUSTOM_KIND = "custom"
CUSTOM_LABEL = "사용자 지정"
MANUAL_KIND = "manual"
MANUAL_LABEL = "직접 지정한 영역"


def kind_label(kind: str) -> str:
    return KINDS.get(kind) or {CUSTOM_KIND: CUSTOM_LABEL, MANUAL_KIND: MANUAL_LABEL}.get(kind, kind)

_PHY = HY
# 국가번호(+82, (+82), +82(0)) 또는 0
_CC = rf"(?:(?:\+\s?|\(\+?)82\)?\s?{_PHY}?\s?(?:\(0\)\s?)?|\(?0)"
# 지역번호: 02, 031~064, 070, 050·0505 (안심번호)
_AREA = r"(?:2|3[1-3]|4[1-4]|5[1-5]|6[1-4]|70|50[2-8]?)"
# '전화', '연락처' 이름표 뒤의 지역번호 없는 번호 (1588 같은 대표번호는 제외)
_PHONE_LABELED = re.compile(
    r"(?:전화|연락처|휴대폰|핸드폰|휴대전화|자택|직통|팩스|Tel|Phone|H\.?P|Fax|☎|📞)\s*(?:번호)?\s*[.:：)]?\s*"
    rf"(?<!\d)(?!1[5-9]\d\d)(?P<m>\d{{3,4}})\s?{_PHY}\s?\d{{4}}(?![\d\-])",
    re.IGNORECASE,
)

# 하이픈 앞뒤를 띄운 계좌번호. 연도·규격의 범위(2024 - 2025 - 2026)와 모양이 같아 이름표가 있을 때만 본다
_ACCOUNT_LABELED = re.compile(
    rf"(?:계좌|은행|예금|입금|송금)[^\n\d]{{0,20}}(?P<m>(?<!\d)\d{{2,6}}{_SEP}\d{{2,6}}{_SEP}\d{{2,8}}(?:{_SEP}\d{{1,3}})?)(?![\d\-])"
    r"|계좌\s?번호[^\n\d]{0,20}(?P<m2>(?<!\d)\d{10,16})(?![\d\-])")                    # 붙여 쓴 것은 '계좌번호' 뒤에 있을 때만
_CARD_LABELED = re.compile(r"카드\s?번호[^\n\d]{0,12}(?P<m>(?<!\d)\d{15,16})(?!\d)")

_PATTERNS: dict[str, re.Pattern[str]] = {
    "rrn": re.compile(
        rf"(?<!\d)(?<!\d{HY})(?P<a>\d{{6}})\s?{HY}?\s?(?P<m>[1-8]\d{{6}})(?!\d)(?!{HY}\d)"
    ),
    "mobile": re.compile(
        rf"(?<![\d+]){_CC}1[016789](?:\)\s?|[\s.]?{_PHY}?[\s.]?)(?P<m>\d{{3,4}})[\s.]?{_PHY}?[\s.]?\d{{4}}(?!\d)"
    ),
    "phone": re.compile(
        rf"(?<![\d+]){_CC}{_AREA}\)?\s?(?:{_PHY}|\.|\s)?\s?(?P<m>\d{{3,4}})\s?(?:{_PHY}|\.|\s)\s?\d{{4}}(?!\d)"
        rf"|(?<![\d+.\-])0{_AREA}(?P<m2>\d{{3,4}})\d{{4}}(?![\d.\-])"          # 붙여 쓴 번호: 0212345678
    ),
    "email": re.compile(
        r"(?P<m>[A-Za-z0-9._%+\-]+)\s?@\s?[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}"
    ),
    "card": re.compile(
        rf"(?<!\d)\d{{4}}(?:{_SEP}|\s)(?P<m>\d{{4}}(?:{_SEP}|\s)\d{{4}})(?:{_SEP}|\s)\d{{4}}(?!\d)"
    ),
    "driver": re.compile(
        rf"(?<!\d)\d{{2}}{_SEP}\d{{2}}{_SEP}(?P<m>\d{{6}}){_SEP}\d{{2}}(?!\d)"
    ),
    "passport": re.compile(
        r"(?<![A-Za-z0-9])(?P<m>[MSRODG](?:\d{8}|\d{3}[A-Z]\d{4}))(?![A-Za-z0-9])"
    ),
    "account": re.compile(
        rf"(?<![\d\-])(?P<m>\d{{2,6}}{HY}\d{{2,6}}{HY}\d{{2,8}}(?:{HY}\d{{1,3}})?)(?![\d\-])"
    ),
}

# ---- 이름: '성명', '대표자' 같은 이름표 바로 뒤의 한글 2~4자 ----
_GAP = r"[ \t\u3000\xa0]{0,8}"                 # 양식에서 폭을 맞추려고 벌려 적은 사이 ('성    명')
_NAME_LABEL = (
    rf"(?:성{_GAP}명|이{_GAP}름|대표자(?:\s?성명|명)?|대{_GAP}표|담당자(?:\s?성명|명)?|신청인|작성자|보호자|수령인|수취인"
    r"|예금주|피보험자|계약자|연구책임자|책임자|발명자|출원인|양도인|양수인|본인|위임인|수임인|참석자|면담자)"
)
# 이름표에 붙는 말('성명(한글)', '신청인(대표자)')과 앞의 번호('1. 성명', '① 성명'). '담당자(홍길동)' 은 붙는 말이 아니다
_LABEL_NOTE = r"(?:\s*[(\[]\s*(?:한글|한자|국문|영문|한글\s?성명|실명|본명|성명|대표자|대표|본인|보호자|법정\s?대리인|법인명|기관명|단체명|상호|업체명|직위|소속|서명|날인|인|자필|필수|선택|공동)\s*[)\]])?"
_LABEL_NO = r"(?:(?:\d{1,2}\s?[.)]|\(\d{1,2}\)|[가-하][.)]|[①-⑳○●□■◦◯·ㆍ•▪*※-])\s*)?"
# 이름표 뒤에 와도 이름이 아닌 말
_NOT_NAMES = set("""
지급액 지급일 강의료 강의비 주소지 고향
연락처 전화 전화번호 휴대폰 휴대전화 주소 이메일 소속 직위 직급 부서 서명 확인 정보 성명 기재 날짜 일자 번호
생년월일 명의 본인 귀하 외 등 및 또는 성별 나이 국적 기관 기관명 회사 회사명 업체 업체명 상호 직책 자필 인 서명란
날인 내용 사항 구분 비고 합계 계 기타 해당 없음 미기재 입력 작성 제출 신청 주민등록번호 연구 과제 대표 이름 확인란
지정 회의 변경 교체 교육 선정 승인 결재 검토 협의 보고 미정 추후 명단 명부 목록
금액 수량 단가 예산 은행 계좌 계좌번호 연번 순번 연령 직업 직종 학과 학년 급여 등급 점수 팩스 학력 경력 학교 전공 사유 목적 장소 시간 기간
""".split())
# 이름표와 이름 사이에 오는 직위·직급 ('담당자: 주무관 홍길동', '대표 이사 김철수')
_TITLES = sorted(set("""
주무관 사무관 서기관 부이사관 이사관 주사 주사보 서기 계장 과장 팀장 부장 차장 대리 주임 사원 이사 대표 대표이사
실장 국장 원장 책임 선임 수석 연구원 책임연구원 선임연구원 전임연구원 수석연구원 본부장 센터장 소장 처장 단장
부원장 원장 위원 위원장 회장 부회장 사장 부사장 전무 상무 감사 직원 교수 부교수 조교수 박사 연구위원 전문위원
매니저 프로 담임 교사 간사 총무
""".split()), key=len, reverse=True)
_TITLE = "(?:" + "|".join(_TITLES) + ")"
_NOT_NAMES |= set(_TITLES)
_NAME = re.compile(
    rf"(?<![가-힣]){_NAME_LABEL}(?:\s*{_NAME_LABEL})*{_LABEL_NOTE}(?:\s*{_TITLE})?\s*(?:[:：]\s*|\s+)(?:{_TITLE}\s+)?"
    # 이름: 붙여 쓴 2~4자, 또는 한 글자씩 띄어 쓴 3~4자 ('홍 길 동')
    r"(?P<m>[가-힣]{2,4}|[가-힣](?: [가-힣]){2,3})(?![가-힣])"
)
_LABEL_ONLY = re.compile(rf"^\s*{_LABEL_NO}{_NAME_LABEL}(?:\s*{_NAME_LABEL})*{_LABEL_NOTE}\s*[:：]?\s*$")
_NAME_ONLY = re.compile(rf"^\s*(?:{_TITLE}\s+)?(?P<m>[가-힣]{{2,4}}|[가-힣](?: {{1,3}}[가-힣]){{1,3}}|[김이박최정강조윤장임한오서신권황안송류유홍전고문양손배백허남심노하곽성차주우구민진] {{1,2}}[가-힣]{{2}}|(?:남궁|황보|제갈|사공|선우|독고|서문) {{1,2}}[가-힣]{{1,2}})\s*(?:{_TITLE}\s*)?$")

# ---- 주소: 시·도 + 시·군·구 + 도로명/동 + 번지 ----
_SIDO = (
    r"(?:서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주"
    r"|충청북|충청남|전라북|전라남|경상북|경상남)"
    r"(?:특별자치시|특별자치도|특별시|광역시|도|시)?"
)
_ROAD = (
    r"(?:[가-힣0-9]{1,10}[읍면동]\s?)?"
    r"(?:[가-힣A-Za-z0-9.·]{1,15}(?:로|길)(?:\s?\d+(?:번)?길)?\s?(?:지하\s?)?\d+(?:-\d+)?"    # 테헤란로 152, 마곡중앙8로 7길 22, 중앙로 1275번길 38-10
    r"|[가-힣0-9]{1,10}[동리가]\s?(?:산\s?)?\d+(?:-\d+)?(?:\s?번지)?)"                        # 역삼동 737-1번지, 양근리 산 12
    r"(?!\d)"
)
# 번지 뒤의 상세주소: 건물명, 동·호·층, 괄호 안의 동 이름 (최대 4 덩어리)
_BUILDING = (
    r"아파트|빌딩|타워|빌라|맨션|오피스텔|센터|하이츠|캐슬|팰리스|자이|힐스테이트|푸르지오|래미안|e편한세상"
    r"|프라자|플라자|상가|타운|마을|단지|주택|연립|대학교|학교|병원|회관|관"
)
_UNIT = r"(?:지하\s?)?[A-Za-z0-9가-힣]{0,10}\d+\s?(?:동|호실|호|층)(?!\d)"      # 101동, 1203호, 3층, B1층
_DETAIL_PART = (
    r"(?:\([^()\n]{1,20}\)"
    rf"|{_UNIT}"
    rf"|[가-힣A-Za-z0-9]{{1,15}}(?:{_BUILDING})\d*(?![가-힣0-9])"
    r"|[A-Za-z]\s?동(?![가-힣0-9])"
    rf"|(?:[가-힣A-Za-z0-9]{{1,15}}\s){{1,3}}{_UNIT})"      # 한양대 공학관 B동 201호
)
_DETAIL = rf"(?:\s?,?\s?{_DETAIL_PART}){{0,4}}"
_ADDRESS = re.compile(
    rf"(?<![가-힣]){_SIDO}\s?(?:[가-힣]{{1,6}}[시군구]\s?){{1,2}}(?P<m>{_ROAD}{_DETAIL})"
)
# '주소' 이름표 뒤에는 시·도가 없어도 주소로 본다 (주소: 강남구 테헤란로 152)
_ADDRESS_LABEL = (
    rf"(?:주{_GAP}소|도로명\s?주소|지번\s?주소|현\s?주소|자택\s?주소|거주지|주거지|실거주지|본{_GAP}적|등록기준지|Address)"
    r"(?:\s*[(\[][^)\]\n]{0,12}[)\]])?"
)
_ADDR_BODY = rf"(?:{_SIDO}\s?)?(?:[가-힣]{{1,6}}[시군구]\s?){{0,2}}(?P<m>{_ROAD}{_DETAIL})"
_ADDRESS_LABELED = re.compile(rf"(?<![가-힣]){_ADDRESS_LABEL}\s*[:：]?\s*(?P<a>{_ADDR_BODY})", re.IGNORECASE)
_ADDRESS_LABEL_ONLY = re.compile(rf"^\s*{_LABEL_NO}{_ADDRESS_LABEL}\s*[:：]?\s*$", re.IGNORECASE)
_ADDRESS_ONLY = re.compile(rf"^\s*(?P<a>{_ADDR_BODY})")

# ---- 생년월일: '생년월일', '생일', '출생' 이름표 앞뒤나 표의 옆 칸에 있는 날짜 ----
_BIRTH_LABEL = (
    rf"(?:생{_GAP}년{_GAP}월{_GAP}일|생{_GAP}일|출\s?생(?:\s?년\s?월\s?일|\s?일)?|Date\s?of\s?Birth|Birth\s?date|DOB)"
    r"(?:\s*[(\[][^)\]\n]{0,12}[)\]]|\s*/\s*[가-힣A-Za-z]{1,6})?"      # '생년월일(만 나이)', '생년월일/성별'
)
_DATE = (
    r"(?P<all>"
    r"(?P<y>'?\d{2}|(?:19|20)\d{2})\s{0,3}[.\-/년]\s{0,3}(?P<md>\d{1,2}\s{0,3}[.\-/월]\s{0,3}\d{1,2}\s?일?\.?)"   # 1990.01.01, 1990년 1월 1일
    r"|(?P<y8>(?:19|20)\d{2})(?P<md8>[01]\d[0-3]\d)"                                     # 19900101
    r"|(?P<y6>\d{2})(?P<md6>[01]\d[0-3]\d)"                                               # 900101
    r"|(?P<md2>\d{1,2}\s?월\s?\d{1,2}\s?일)"                                              # 1월 1일 (생일)
    r")(?![\d])"
)
_BIRTH = re.compile(rf"(?<![가-힣]){_BIRTH_LABEL}\s*[:：]?\s*{_DATE}", re.IGNORECASE)
_BIRTH_AFTER = re.compile(rf"(?<![\d]){_DATE}\s*[(\[]\s*(?:생년월일|생일|출생)\s*[)\]]")   # 1990.01.01 (생년월일)
_BIRTH_LABEL_ONLY = re.compile(rf"^\s*{_LABEL_NO}{_BIRTH_LABEL}\s*[:：]?\s*$", re.IGNORECASE)
_BIRTH_ONLY = re.compile(rf"^\s*{_DATE}\s*$")


def _birth_part(m: re.Match) -> tuple[int, int] | None:
    """일부만 가릴 때 가릴 부분 (월·일). 월·일이 날짜로 맞지 않으면 None."""
    for name in ("md", "md8", "md6", "md2"):
        if m.group(name):
            digits = re.findall(r"\d+", m.group(name))
            month, day = (int(digits[0]), int(digits[1])) if len(digits) >= 2 else (int(m.group(name)[:2]), int(m.group(name)[2:]))
            if not (1 <= month <= 12 and 1 <= day <= 31):
                return None
            return m.start(name), m.end(name)
    return None


# ---- 표의 열 머리글: '성명' 열 아래에 이어진 이름, '생년월일' 열 아래의 날짜 ----
# 바로 옆에 이름표가 있을 때보다 틀리기 쉬우므로, 이름은 흔한 성으로 시작하고 부서 이름처럼 끝나지 않는 것만 본다
_SURNAMES = set("김이박최정강조윤장임한오서신권황안송류유전홍고문양손배백허남심노하곽성차주우구나민진지엄채원천방공현함변염여추도석선설마길연위표명기반왕금옥육인맹제모탁국어은편용")
_LONG_SURNAMES = ("남궁", "황보", "제갈", "사공", "선우", "독고", "서문")
_NOT_COLUMN_NAMES = set("""
주민번호 우편번호 고객번호 전자우편 최종학력 지원분야 정규직 계약직 임시직 전임 신규 기존 유료 무료 이상 이하 전체 공통 공석 미정 변동 유지
지급 지원 신입 경력직 남자 여자 남성 여성 유무 여부 가능 불가 정상 완료 진행 진행중 예정 이용 이용자 고객 손님 원장 선택 필수 인원 인원수 정원 현원 명칭 품명 규격
서울 인천 강원 전북 전남 제주 고양 안양 성남 하남 원주 안산 안성 여주 천안 공주 전주 남원 나주 여수 경기 구미 안동 문경 진주 양산
한국 미국 중국 국내 국외 해외 오전 오후 주간 야간 연차 반차 조퇴 지각 이월 정산 이체 현금 전액 신용 신용카드 이전 이후 현재 양호 우수
가족 강사 강사진 경비 경비원 고구마 고령농 고장 고추 공가 공구 공무직 공사 공용 공정 공휴일 교감 교사 교수 교장 구간 구매 구매자 구성 구역 구입 국내산 국민 국산 금년 금색 기간 기간제 기계 기관 기능직 기록 기사 기술 기업 기준 기차 기혼 기획 나머지 내국인
노동 노랑 노무 노선 노인 노조 노트북 도급 도로 도매 도민 도서 도시 도착 마감 마늘 마케팅 맹지 명예 명절 모니터 모두 모집 모친 문구 문서 문의 문제 문화 문화재 미화 미화원 민간 민감 민방위 민속 민원 민원인 반납 반려 반일 반장 반환 방문 방법 방송 방역 방재
방제 방호 방호원 배송 배수 배우자 배정 배추 배치 배포 백색 백신 변경 변호사 보험 본인 부교수 부모 부원장 부친 상담 상담사 상담원 상무 서기 서기관 서기보 서류 서무 서식 석사 석유 선거 선박 선임자 설계 설비 설치 성능 성별 성인 소매 소방 소속 손님 손익 손해
송금 송달 송무 수료자 수혜자 신고 신규자 신문 신분 신청자 신축 신협 심사 심의 안건 안내 안내원 안전 양계 양돈 양성 양식 양파 어린이 어업인 어촌 엄격 엄수 여권 여비 여성농 여유 여행사 연가 연구 연구관 연구사 연구소 연구자 연금 연락 연봉 연수 연장 연중
예비군 오류 오전반 오후반 옥상 옥수수 옥외 왕복 왕복표 외국인 용도 용량 용수 용역 용인 용지 우대 우편 운전 운전원 원가 원료 원본 원산지 원생 원청 위생 위탁 위험 유가족 유기농 유류비 유아 유족 유통 육성 육아 은색 은퇴 은행원 응시자 이관 이관중 이메일 이번
이사 이사관 이사장 이상 이수자 이용 이자 이장 이첩 이하 인계자 인권 인력 인사 인쇄 인수자 인턴 임금 임대 임시 임야 임업인 임원 임직원 임차 자녀 자매 장관 장비 장소 장애 장학 전공 전공의 전기 전년 전달 전담 전략 전략기획 전무 전문 전문가 전반기 전산 전산망
전세 전시 전원 전임자 전입 전자 전체 전출 전화기 정기 정보화 정비 정수 정수기 정책 제외 제작 제조 제한 조경 조교 조교수 조달 조리 조리사 조립 조무사 조사 조장 조직 주관 주말 주무 주무관 주문 주민 주사 주사보 주소 주주 주차 주차비 주최 주황 지급 지난 지도
지도관 지도사 지부 지사 지역 지역본부 지원자 지출 지회 진단 진료 진행자 진흥 차관 차기 차단 차량 차액 채권 채소 채용 천막 천연 천장 최고 최대 최소 최저 최종 최초 추가 추진 추천 탁구 탁송 편도 편성 편집 표본 표시 표준 표지 하늘 하도급 하반기 하수도 하역
하자 하천 하청 학부모 학생 한글 한식 한우 함정 허가 허브 허용 현장 현황판 형제 홍보 홍삼 황사 황색 황토 후임 후임자
우체국 경쟁률 사용률 가동률 성공률 진척률 노출률 명중률 하락률 이탈률 연구직 기술직 사무직 권역 비목 주제
업무 사업 과제 단체 기관 회사 업체 품목 제품 문서 서류 자료 내용 목록 일정 회의 행사 교육 박람회 반찬 배터리 손잡이 어묵 우산 은행잎 이재민 조율 공책 연필 지게차 서예반 인문학 심전도 주소록 주소지 고향 현주소 강서 김포 진도 지급액 지급일 강의료 강의비
강남 강당 강동구 강릉 강릉시 강북 강사료 강서 강서구 강수량 강의명 강좌 강좌명 고객명 고객사 고도 고모 고무 고사리 고성군 고시원 고흥 고흥군 공고 공급 공급자 공무원 공사명 공제 공제액 교육 구로 구로구 구청 국수 금속 금일 금천구 기관장 기록물 기본급 기부 기수
기온 기장 기준일 김제 김천 김포 김포시 김해 김해시 남구 남동생 남문 남편 남해 노부모 노약자 노원구 도라지 도면 도봉구 도자기 마을 마포구 명일 반기 반원 방수 방식 방학 배송 배송비 배송지 배점 백만원 변동률 상여 서구 서귀포 서문 서산 서산시 서초구 석재 석탄
석회 선수 선원 선장 선정 선정자 성과 성과금 성과급 성북구 소득 손녀 손자 송장 송파구 수강 수료 신고서 신뢰도 신안 신안군 신용도 신입생 신장 신청금 신청서 신청액 신청일 심사 심사관 심사자 심사평 심판 심판관 안건명 안산시 양배추 양천구 어머니 여동생 연간 연구비
연도 연령 연수생 오산 옥탑 용산구 우유 원소속 원천세 원화 위도 유공자 유급 유리 유선 유의 유제품 유치원 유학생 유형 은평구 이내 이동 이륙 이모 이수증 이외 이웃 이월액 이중 이천 이천시  이행 이행률 이혼 인건 인건비 인삼 인솔자 인장 임대료 임실군 임차
임차료 장모 장성 장성군 장애 장애인 장인 장학생 장흥군 재학 전결 전남편 전세금 전자책 전표 전학생 정교수 정규 정답 정문 정산서 정산액 정산일 정직 정책관 제목 제수 제조사 제주시 제출 제출일 제출자 조력자 조부모 조사관 조수 조원 조치 조카 조회 조회수 졸업 주기
주민세 주방 주식 주장 주전공 주제 주차장 주택 주특기 지도원 지도자 지목 지방 지방세 지번 지분 지붕 지상 지역 지역명 지원금 지원액 지원율 지층 지하 진도 진도군 진도율 진안 진안군 진행률 진행율 차감액 차종 채널 채점 채택 천원 최종본 추진일 편입생 표고 표제
표준어 하동 하동군 하위 하차 하청업 한국인 한도 한도액 한약 함장 현관 현물 현소속 현주소 현지 현직위 현직장  홍수 홍천 황토방 휴학
""".split())
# 외자 이름에 흔한 글자. 담당자·신청인 열에는 부서나 물건 이름도 적히므로 두 글자는 이것으로 끝날 때만 이름으로 본다
_SINGLE_GIVEN = set("현철영우준산솔윤빈찬건결훈혁민은웅율별봄샘훤환균근린람란희숙겸범섭욱묵완헌한홍휘흔슬")
_TWO_WORDS = set("구현 표현 전철 고철 주철 반영 방영 경영 국영 공영 경우 배우 여우 육우 한우".split())        # 두 글자 낱말. 성명 열에서는 이름일 수 있다
_RARE_SURNAMES = set("태팽피형감간갈빙경봉사부가복목두빈온호범좌승시종창화환아초단내당")      # '성명' 열에서만 본다
_NOT_NAME_ENDS = ("센터", "본부", "학교", "은행", "회사", "지사", "지점", "대학", "병원", "사업", "번호", "일자", "현황")
# 앞 두 글자가 업무 낱말이면 '신청+일', '기획+실' 처럼 이어 만든 말로 본다. 이름 앞부분으로도 흔한 낱말은 뺀다 (이용구, 정수일)
_NAME_STEMS = set("이용 이상 정수 정기 이동 신용 이번 전기 정상 주민 양성 지원 임원 정원 이수 사이 이사 이하 인사 이자 유지 성인 한우 기준 공유 하자 장비 기혼 "
                  "이해 이중 김해 조경 신장 안성 장성 안동 홍성 고성 이정 정보 채용".split())
_NAME_STEMS_OFFICE = set("정보 인사 지원 채용 임원 장비 전기 이용 정기".split())      # 그 가운데 '정보실', '인사국' 처럼 부서 이름으로 더 흔한 것
# 업무 낱말에 한 글자를 붙인 꼴이지만 사람 이름으로 흔한 것
_ALSO_NAMES = set("이재민 배정원 배정자 배수인 조수일 정규일 하동원 조원일 최종일 강원일 전원일 남원일".split())
_ALSO_NAMES_IN_NAME = _ALSO_NAMES | {"강동구", "강서구"}
_JOB_NAME = re.compile(r"성\s*명|이\s*름|성\s*함")
# '제품 이름', '파일 이름' 처럼 사람이 아닌 것의 이름. 여기 없는 말은 사람 이름으로 본다 (놓치는 것보다 낫다)
_THING_NAME = re.compile(
    r"(?:제품|상품|품목|물품|비품|부품|자재|재료|원료|파일|폴더|문서|서류|자료|서식|양식|시트|부서|조직|기관|회사|업체|기업|법인|단체|모임|동아리|학교|학원|유치원|어린이집|학과|학급|과목|과정|강좌|강의|수업|교육|훈련"
    r"|사업|과제|행사|축제|대회|캠프|회의|프로젝트|프로그램|시스템|서비스|장비|기계|기기|도구|공구|약품|농약|비료|품종|작물|작목|농장|나무|동물|식물|가축|반려견|반려동물|강아지|고양이|도시|나라|국가|지역|지점|장소|건물|시설|회의실|교실|마을|도로"
    r"|센터|매장|가게|상점|점포|마트|식당|호텔|병원|약국|연구소|거래처|협력사|협회|조합|공장|창고|사무실|사무소|본부|지사|작품|모델|변수|항목|필드|컬럼|규정|법령|계정|그룹|도메인|서버|컴퓨터|프린터|차량|도서|영화|노래|메뉴|음식|요리|게임"
    r"|브랜드|은행|상표|사이트|시험|자격증|훈장|그림|사진|(?:^|[\s/·(])(?:팀|방|역|길|꽃|책|곡|열|차|표|상|법|약|앱|검사))\s*이\s*름"
)
_PERSON_HEAD = re.compile(
    r"^(?:(?:신청|참석|참가|참여|이용|수강|수료|교육|졸업|응시|지원|수급|수혜|대상|근로|작업|소유|사용|관리|감독|점검|검사|인수|인계"
    r"|입금|송금|예금|출장|출연|발표|추천|민원|제안|제출|요청|접수|처리|배우|보증|채무|채권|임대|임차|매도|매수)(?:(?:자|인|생|주)\s*(?:명|명단)?|\s*명단)"
    r"|(?:강사|직원|사원|위원|학생|환자|회원|고객|자녀|참여\s?연구원|담당)\s*(?:명|명단)?)$"
)


def _head_kind(head: str) -> str | None:
    if _BIRTH_LABEL_ONLY.match(head):
        return "birth"
    if _ADDRESS_LABEL_ONLY.match(head):
        return "address"
    head = re.sub(r"^\d{1,2}\s?[.)]\s*", "", head)          # '1. 이름'
    if _JOB_NAME.search(head) and not _THING_NAME.search(head) and len(head) <= 12 and not re.search(r"\d|확인|기재|변경|순", head):
        return "name"
    if _LABEL_ONLY.match(head):
        return "person"
    return "person" if _PERSON_HEAD.match(head) else None


def column_kind(head: str) -> str | None:
    """열 머리글이 무엇을 가리키는지: name(성명·이름), person(담당자·신청인처럼 사람을 적는 칸), birth, address 또는 None."""
    head = head.strip().rstrip("*:： ")
    if not head or len(head) > 20:
        return None
    bare = re.sub(r"\s*[(\[][^)\]]*[)\]]\s*$", "", head)
    for part in (head, bare, re.split(r"\s*[/·,\n]\s*|\s+및\s+", bare)[0]):      # '성명(한글)', '성명/직위'
        kind = _head_kind(part)
        if kind:
            return kind
    return None


def _is_name(kind: str, name: str) -> bool:
    words = _NOT_NAMES | _NOT_COLUMN_NAMES
    if name in (_ALSO_NAMES_IN_NAME if kind == "name" else _ALSO_NAMES):
        return True
    if name in words or (name.endswith(_NOT_NAME_ENDS) and not (len(name) == 3 and name.endswith("일자"))):      # '이일자' 는 이름이다
        return False
    if name[:2] not in _LONG_SURNAMES and (len(name) > 3 or name[:1] not in (_SURNAMES | _RARE_SURNAMES if kind == "name" else _SURNAMES)):
        return False
    if len(name) == 2:
        return kind == "name" or (name[1] in _SINGLE_GIVEN and name not in _TWO_WORDS)
    stem, end = name[:-1], name[-1]
    if kind == "person" and end in "팀과처부시료액":
        return False
    if stem in words:                              # '이해+인', '안성+자' 처럼 이름으로도 흔한 앞부분은 이름으로 본다
        if end in "팀과처부시료액률" or (stem in _NAME_STEMS_OFFICE and end in ("실비" if kind == "name" else "실국관비")) or (stem not in _NAME_STEMS and end in ("실국비금품증률" if kind == "name" else "실국군일비금서율률구자품표증장소직관원인")):
            return False
    return True


def _is_phrase(text: str) -> bool:
    """'주 업무', '전 직원' 처럼 낱말 앞에 한 글자를 띄어 붙인 말. 성으로 훨씬 흔한 글자면 이름으로 본다 ('김 지원')."""
    first, *rest = text.split()
    return bool(rest) and rest[-1] in _NOT_NAMES | _NOT_COLUMN_NAMES and first not in _LONG_SURNAMES and first not in set("김이박최정강조윤장임문오서권황안송류홍손배백허심곽차")


# 다른 표가 시작되는 줄에 있는 말 (이름 목록이 이어지는 줄에는 값으로 잘 오지 않는다)
_HEAD_WORDS = set("""
연락처 전화 전화번호 휴대폰 휴대전화 주소 이메일 소속 직위 직급 부서 부서명 성별 나이 국적 기관 기관명 회사 회사명 업체 업체명 상호 직책 내용 사항 구분 비고
금액 수량 단가 예산 계좌번호 연번 순번 번호 연령 직업 직종 학과 학년 등급 점수 단계 상태 품명 규격 명칭 품목 물품 제품 단위 날짜 일자 일시 장소 시간 기간 사유 목적 항목 산출내역
""".split())


_TABLE_WORDS = {"구분", "연번", "순번", "번호", "항목", "비목"}        # 머리글에만 쓰는 말


def _is_head(text: str) -> bool:
    bare = re.sub(r"\s", "", text)
    return (bare in _HEAD_WORDS or re.fullmatch(r"[가-힣]{1,8}(?:번호|일자|금액|여부)", bare) is not None
            or (len(bare) > 2 and re.fullmatch(r"[가-힣]{2,8}명", bare) is not None and not _is_name("name", bare)))


def goes_on(kind: str, below) -> bool:
    """머리글처럼 보이는 줄 아래(below)에 이름이 이어지면 '구분 | 계약직' 같은 구역 줄이다. 두 글자는 낱말과 가릴 수 없어 세지 않는다."""
    return any(len(re.sub(r"\s", "", piece)) > 2 for text in below for _, piece, _ in column_pieces(kind, text))


def starts_table(row, own, below=()) -> bool:
    """이어지던 목록 아래의 한 줄(row)이 새 표의 머리글로 보이는지. own 은 목록 열에 있는 글들 [(열 종류, 글)].

    '업체 | 김가람 | 정상' 처럼 값에도 머리글로 쓰는 말이 오므로, 목록 열의 글이 머리글이거나 그런 말이 둘은 있어야 한다.
    below 는 목록 열에서 그 아래에 이어지는 글 몇 개."""
    own = [(kind, text) for kind, text in own if text.strip()]
    if not own or any(next(column_pieces(kind, text), None) for kind, text in own) or any(re.fullmatch(r"\s*[\d.,%]+\s*", text) for text in row):
        return False                               # 숫자가 있으면 값이 적힌 줄이다
    if any(goes_on(kind, below) for kind, _ in own):
        return False
    if any(re.sub(r"\s", "", text) in _TABLE_WORDS for text in row):
        return True
    return any(_is_head(text) for _, text in own) or sum(_is_head(text) for text in row) > 1


# 이름 칸에 이름 대신 적는 말
_NO_NAME = set("공석 채용예정 여백 이하여백 소계 총계 합계 누계 미정 미배정 모집중 해당없음 추후통보 추후결정 학번 지도교수 지원동기 상동 위와같음".split())
_NO_NAME_ENDS = tuple("팀과부실국률율비액표서증용편직급권군청지안장류품")        # 이름이 아닌 세 글자 이상의 말에 흔한 끝


def looks_unsure(kind: str | None, text: str) -> bool:
    """'성명' 열에 있는데 이름으로 보지 않은 글 가운데 이름일 수 있는 것. 외국 이름, 네 글자 이름, 이름에 다른 글이 붙은 것."""
    if kind != "name" or column_kind(text) or text.lstrip().startswith("※"):
        return False
    if "*" in text:
        return False
    plain = re.sub(r"\S+@\S+|\d+\s*[년월일명인회차구세]|[\W\d_]", " ", text).split()
    words = _NOT_NAMES | _NOT_COLUMN_NAMES | _NO_NAME
    other = [w for w in plain if not re.search("[가-힣]", w)]
    if any(len(w) > 1 for w in other):             # 로마자나 한자로 적은 이름
        return len(plain) < 7
    plain = [k for k in (re.sub(r"[^가-힣]", "", w) for w in plain) if k]
    bare = "".join(plain)
    if not 2 <= len(bare) <= 12 or bare in words or len(plain) > 4 or all(w in words for w in plain):
        return False
    if all(len(w) == 1 for w in plain):
        return True
    if len(plain) > 3 or (len(plain) > 1 and re.search(r"[다요음함됨끝]$|[을를의에]\s", " ".join(plain))):
        return False                               # 문장
    return any(2 <= len(w) <= 6 and w not in words and (w[:2] not in words or (len(w) == 4 and w[0] in "김이박최정"))
               and not w.endswith(_NOT_NAME_ENDS) and (len(w) < 3 or _is_name("name", w) or not w.endswith(_NO_NAME_ENDS)) for w in plain)


def column_prev(kind: str | None, text: str) -> str | None:
    """그 열에 있는 글을 어떤 이름표 뒤에 온 것으로 볼지. 해당하지 않으면 None."""
    if kind == "birth":
        return "생년월일" if _BIRTH_ONLY.match(text) else None
    if kind == "address":
        return "주소" if _ADDRESS_ONLY.match(text) else None
    if kind not in ("name", "person"):
        return None
    m = _NAME_ONLY.match(text) or re.fullmatch(r"\s*(?P<m>[가-힣](?: {1,3}[가-힣]){1,2}|[가-힣] {1,2}[가-힣]{2}|(?:" + "|".join(_LONG_SURNAMES) + r") {1,2}[가-힣]{1,2})\s*", text)
    if m and _is_phrase(m.group("m")):
        return None
    return "성명" if m and _is_name(kind, re.sub(r"\s", "", m.group("m"))) else None


_HIDDEN_NAME = re.compile(r"^\s*(?:[가-힣]?\*{1,3}[가-힣]?|[가-힣]{2}\*[가-힣])(?:\s.*|\(.*|님)?$")


def is_filled(kind: str, text: str) -> bool:
    """머리글 바로 오른쪽 글이 그 머리글의 값인지 ('성명 | 홍길동'). 그러면 열 머리글이 아니라 양식의 이름표일 수 있다. 이미 가린 값도 값이다."""
    if text.strip().endswith("률"):                 # '성명 | 성공률' 은 머리글이 나란한 것이다
        return False
    return bool(_HIDDEN_NAME.match(text)) or next(column_pieces("person" if kind == "name" else kind, text), None) is not None


_COLUMN_PIECE = re.compile(r"[^,，/·;&\n]+")
_NAME_DRESS = re.compile(r"^\s*(?:\d{1,3}\s*[.)]\s*|[-•○●▶▷■□*※①-⑳]\s*)?(?P<m>[가-힣][가-힣 ]*?)\s*(?:\([^()]{1,15}\)?|외\s*\d+\s*[명인]|귀하|님|씨|[*※]+|[\s(/]*(?:[☎☏✆]|(?i:tel|hp|h\.p|mobile|phone|[tmh](?=[.:\s]))|전화|휴대폰|핸드폰|연락처)?[\s.:)]*(?:\+?\d[\d\-.() ]{6,}|(?<=\s)\S+@\S+)[\s\S]*)?\s*$")


def column_pieces(kind: str | None, text: str):
    """그 열의 칸에서 검사할 조각들 (시작 자리, 글, 이름표). 한 칸에 여럿을 적었거나 번호·괄호가 붙은 이름도 하나씩 떼어 본다."""
    if kind is None or column_kind(text):
        return                                     # 머리글이거나, 양식의 이름표 칸
    if kind in ("birth", "address"):
        label = column_prev(kind, text)
        if label:
            yield 0, text, label
        return
    if len(text) > 200:
        return
    for m in _COLUMN_PIECE.finditer(text):
        dressed = _NAME_DRESS.match(m.group())
        if dressed and column_prev(kind, dressed.group("m")):
            yield m.start() + dressed.start("m"), dressed.group("m"), "성명"
        elif dressed and kind == "name":           # '총무팀 박다온': 앞에 부서가 붙은 이름
            last = re.search(rf"(?:팀|과|부|실|국|처|소|센터|본부|지사|회사|학교|대학)장?\s+([가-힣]{{3,4}})(?:\s*{_TITLE})?$", dressed.group("m"))
            if last and last[1][0] in "김이박최정강조윤장임오서권황송류홍손배백허심곽신한남선" and last[1][-1] not in "실표" and _is_name("name", last[1]):
                yield m.start() + dressed.start("m") + last.start(1), last[1], "성명"


# ---- 여러 칸에 나눠 적은 번호: 900101 | 1234567, 010 | 1234 | 5678, 한 칸에 한 자씩 적은 것 ----
_PHONE_FULL = re.compile(r"[가-힣\s]{0,5}(?:전화|연락처|휴대폰|휴대전화|핸드폰|직통|팩스|tel|phone|fax|mobile|h\.?p)\s?(?:번호)?\s*[.:：]?(?:\([^)]*\))?", re.I)
_RRN_FULL = re.compile(r".{0,6}(?:주민\s?(?:등록)?\s?번호|외국인\s?등록\s?번호).{0,10}")
_LONG_FULL = re.compile(r".{0,8}(?:계좌|카드|면허)\s?번호.{0,10}")


def _valid_rrn_sum(digits: str) -> bool:
    """주민등록번호 끝자리 검증."""
    total = sum(int(c) * w for c, w in zip(digits, (2, 3, 4, 5, 6, 7, 8, 9, 2, 3, 4, 5)))
    return len(digits) == 13 and (11 - total % 11) % 10 == int(digits[12])


def split_number(texts: list[str], names: list[str], written: list[bool]) -> list[tuple[int, list[str], str]]:
    """나란한 칸의 숫자들(texts)을 한 번호로 볼 수 있는 방법 [(칸 수, 칸마다의 글, 사이에 넣을 글자)].

    names 는 그 줄이나 열의 이름표, written 은 칸의 값이 숫자가 아니라 글로 적혀 있는지."""
    def named(rx) -> bool:
        return any(rx.fullmatch(t) for t in names)

    phone, rrn = named(_PHONE_FULL), named(_RRN_FULL)
    tries: list[tuple[int, list[str], str]] = []
    if all(len(t) == 1 for t in texts):
        whole = "".join(texts)
        if (len(texts) == 13 and (rrn or _valid_rrn_sum(whole))) or (len(texts) in (10, 11) and phone):
            tries.append((len(texts), texts, ""))
    elif len(texts) == 2 and len(texts[1]) == 7 and 4 <= len(texts[0]) <= 6:
        if rrn or (written[0] and written[1] and _valid_rrn_sum(texts[0] + texts[1])):
            tries.append((2, [texts[0].zfill(6), texts[1]], "-"))
    elif len(texts) == 3:
        code = texts[0] if texts[0].startswith("0") else "0" + texts[0]
        if phone or (written[0] and re.fullmatch(r"01[016789]", texts[0]) and len(texts[1]) in (3, 4) and len(texts[2]) == 4):
            tries.append((3, [code, texts[1], texts[2].zfill(4)], "-"))
    if named(_LONG_FULL) and len(texts) in (3, 4):
        tries.append((len(texts), [t.zfill(4) if any("카드" in n for n in names) else t for t in texts], "-"))
    return tries


# ---- 차량번호: 12가3456, 123가4567, 서울12가3456 ----
_CAR_HANGUL = "가나다라마거너더러머버서어저고노도로모보소오조구누두루무부수우주아바사자배하허호"
_CAR = re.compile(
    rf"(?<![가-힣0-9])(?:(?:서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주)\s?)?"
    rf"\d{{2,3}}\s?[{_CAR_HANGUL}]\s?(?P<m>\d{{4}})(?!\d)"
)

# ---- IP 주소 (IPv4) ----
_IP4 = re.compile(r"(?<![\d.])(?P<a>(?:\d{1,3}\.){2})(?P<m>\d{1,3}\.\d{1,3})(?![\d.]|\.\d)")

# ---- 사업자등록번호 (검증 숫자로 확인) ----
_BIZ = re.compile(rf"(?<![\d\-])(?P<a>\d{{3}}){HY}(?P<b>\d{{2}}){HY}(?P<m>\d{{5}})(?![\d\-])")

# ---- 법인등록번호: '법인등록번호' 이름표 뒤의 6-7자리 ----
_CORP = re.compile(rf"법인\s?(?:등록)?\s?번호\s*[:：]?\s*(?P<all>\d{{6}}\s?{HY}\s?(?P<m>\d{{7}}))")


def _valid_biz(digits: str) -> bool:
    """사업자등록번호 끝자리 검증 (국세청 방식)."""
    if len(digits) != 10:
        return False
    d = [int(c) for c in digits]
    weights = [1, 3, 7, 1, 3, 7, 1, 3, 5]
    total = sum(x * w for x, w in zip(d, weights)) + (d[8] * 5) // 10
    return (10 - total % 10) % 10 == d[9]


# ---- 개인정보가 아닌 번호 (가리지 않음) ----
# 산업재산권 번호: 권리 구분 2자리(10 특허, 20 실용신안, 30 디자인, 40~ 상표)로 시작
_IP = r"(?:10|20|30|4\d|50)"
_NOT_PII = [
    # 출원·공개·공고번호: 10-2023-0012345, 1020230012345
    re.compile(rf"(?<![\d\-]){_IP}\s?{HY}?\s?(?:19|20)\d{{2}}\s?{HY}?\s?\d{{7}}(?![\d\-])"),
    # 등록번호: 10-1234567, 10-1234567-0000
    re.compile(rf"(?<![\d\-]){_IP}{HY}\d{{7}}(?:{HY}\d{{4}})?(?![\d\-])"),
    # 문서·공문 번호: 제2024-01-123456호
    re.compile(rf"제\s?\d{{2,6}}(?:\s?{HY}\s?\d{{1,8}}){{1,3}}\s?호"),
    # "출원번호 ..." 처럼 이름표가 붙은 번호는 형식과 관계없이 제외
    re.compile(
        r"(?:출원\s?번호|공개\s?번호|공고\s?번호|특허\s?번호|특허\s?등록\s?번호|등록\s?특허"
        r"|과제\s?(?:고유\s?)?번호|문서\s?번호|접수\s?번호|주문\s?번호|계약\s?번호|관리\s?번호|실용신안\s?등록|디자인\s?등록|상표\s?등록|국제\s?출원|우선권\s?주장|법인\s?(?:등록)?\s?번호"
        r"|(?:Application|Patent|Publication|Registration)\s?(?:No|Number))"
        # 다음 줄로 이어질 때는 휴대전화·전화·주민등록번호 모양을 빼지 않는다 (빈 '접수번호' 칸 아래에 온 다른 번호)
        rf"(?:[ \t.:：()\[\]제第호번]{{0,6}}|[\s.:：()\[\]제第호번]{{0,6}}(?!0\d{{1,2}}\s?{HY}?\s?\d{{3,4}}\s?{HY}?\s?\d{{4}}(?!\d)|\d{{6}}\s?{HY}\s?[1-8]\d{{6}}(?!\d)))(?:PCT/)?[A-Z]{{0,3}}\d+(?:\s?(?:{HY}|/)\s?\d+)*",
        re.IGNORECASE,
    ),
    # 같은 줄에 있을 때만, 그리고 휴대전화·주민등록번호·카드번호 모양이 아닐 때만 제외하는 것
    re.compile(
        r"(?:사업\s?번호|공사\s?번호|입찰\s?번호|품의\s?번호|바코드|상품\s?코드|제품\s?코드)[ \t.:：()]{0,6}"
        rf"(?!01[016789]|\d{{6}}\s?{HY}|\d{{4}}{HY}\d{{4}}{HY}\d{{4}}{HY})[A-Z]{{0,3}}\d+(?:{HY}\d+)*"
    ),
]


def _not_pii_spans(text: str) -> list[tuple[int, int]]:
    return [m.span() for rx in _NOT_PII for m in rx.finditer(text)]


@dataclass(frozen=True)
class Match:
    kind: str
    start: int
    end: int
    mask_start: int
    mask_end: int
    text: str
    keep: str = ""          # 가릴 범위 안에서도 남길 글자 (예: 생년월일의 '년·월·일')

    @property
    def label(self) -> str:
        return KINDS.get(self.kind, CUSTOM_LABEL)


def _valid_rrn(m: re.Match[str]) -> bool:
    front = m.group("a")
    month, day = int(front[2:4]), int(front[4:6])
    return 1 <= month <= 12 and 1 <= day <= 31


def _valid_account(m: re.Match[str]) -> bool:
    parts = re.split(_SEP, m.group(0))
    if [len(p) for p in parts] == [3, 2, 5]:  # 사업자등록번호 형식은 제외
        return False
    return 10 <= sum(map(len, parts)) <= 16


_VALIDATORS = {"rrn": _valid_rrn, "account": _valid_account}


_FULLWIDTH_DIGITS = str.maketrans("０１２３４５６７８９＠", "0123456789@")
_CUT_KINDS = ("rrn", "mobile", "phone", "email", "card", "driver", "account")


def _normalize(text: str) -> str:
    return re.sub(rf"[\s.()]|{HY}", "", text.translate(_FULLWIDTH_DIGITS)).lower()


def _name_mask_range(start: int, end: int) -> tuple[int, int]:
    """일부만 가릴 때 이름은 성을 남기고 가운데를 가린다 (홍*동, 남궁**)."""
    n = end - start
    return (start + 1, end - 1) if n == 3 else (start + 1, end if n == 2 else end - 1)


_UNSEEN = re.compile("[\u00ad\u200b-\u200d\u2060\ufeff]")      # 화면에 보이지 않는 글자 (붙여 넣은 글에 섞여 온다)


def _joins(text: str, i: int) -> bool:
    """i 자리의 글자가 번호나 메일 주소를 끊어 놓은 것인지."""
    if _UNSEEN.match(text[i]):
        return True
    if text[i] != "\n" or not 0 < i < len(text) - 1:
        return False
    a, b = text[i - 1], text[i + 1]
    word = lambda c: c.isascii() and c.isalnum()
    return bool((a.isdigit() and (b.isdigit() or re.match(HY, b))) or (word(b) and a in "._-+@") or (word(a) and b in ".@")
                or (b.isdigit() and re.match(HY, a)))


_REACH = 60      # 끊긴 자리 앞뒤로 살펴볼 글자 수


def _across_lines(text: str, kinds: list[str]) -> list[Match]:
    """숫자 묶음이나 메일 주소 한가운데서 줄이 바뀐 것: '900101-123⏎4567', 'hong.⏎gildong@…'.

    줄마다 따로인 숫자를 잇지 않도록, 하이픈이나 @ 가 든 것만 본다.
    """
    cuts = [i for i, ch in enumerate(text) if (ch == "\n" or ord(ch) > 0xA0) and _joins(text, i)]
    out: list[Match] = []
    done = -1
    for cut in cuts:
        if cut < done:
            continue
        low, high = max(0, cut - _REACH), min(len(text), cut + _REACH)
        at = [i for i in range(low, high) if text[i] not in "\n\u00ad\u200b\u200c\u200d\u2060\ufeff" or not _joins(text, i)]
        joined = "".join(text[i] for i in at)
        for kind in kinds:
            for m in _PATTERNS[kind].finditer(joined):
                s, e = at[m.start()], at[m.end() - 1] + 1
                if not s < cut < e or not re.search(rf"{HY}|@", m.group(0)):
                    continue
                if (low and m.start() < 3) or (high < len(text) and m.end() > len(joined) - 3):
                    continue              # 살펴본 범위의 끝에서 잘린 것
                if kind in _VALIDATORS and not _VALIDATORS[kind](m):
                    continue
                if text[s:e].count("\n") > 1 or (kind == "account" and re.search(r"\d\n\d", text[s:e])):
                    continue              # 줄마다 따로인 짧은 번호들 (계좌번호는 자릿수가 제각각이라 하이픈에서 끊긴 것만 잇는다)
                if re.match(rf"(?:19|20)\d\d{HY}[01]\d{HY}[0-3]\d\n", text[s:e]):
                    continue              # 날짜로 끝난 줄 다음에 숫자가 온 것
                g = "m" if m.group("m") is not None or "m2" not in m.re.groupindex else "m2"
                if not any(s < o.end and o.start < e for o in out):
                    out.append(Match(kind, s, e, at[m.start(g)], at[m.end(g) - 1] + 1, text[s:e]))
                    done = e
    return out


def find_pii(
    text: str,
    kinds: Iterable[str] | None = None,
    keywords: Iterable[str] = (),
    regexes: Iterable[str] = (),
    exceptions: Iterable[str] = (),
    prev: str | None = None,
) -> list[Match]:
    """text 에서 개인정보를 찾는다. 겹치는 결과는 우선순위가 높은 것만 남긴다."""
    enabled = [k for k in KINDS if k not in DEFAULT_OFF] if kinds is None else [k for k in KINDS if k in set(kinds)]
    found: list[Match] = []
    original = text
    # 전각 숫자(０１０)는 같은 자리의 보통 숫자로 바꿔 찾는다 (글자 수가 같아 위치는 그대로)
    text = text.translate(_FULLWIDTH_DIGITS)

    def overlaps(s: int, e: int) -> bool:
        return any(s < f.end and f.start < e for f in found)

    def add(kind: str, s: int, e: int, ms: int, me: int, keep: str = "") -> None:
        if e > s and not overlaps(s, e):
            found.append(Match(kind, s, e, ms, me, original[s:e], keep))

    # 사용자 지정 항목이 가장 우선
    for kw in keywords:
        kw = kw.strip()
        if not kw:
            continue
        # 글자 사이 공백은 무시 (OCR 결과는 "홍 길 동" 처럼 띄어질 수 있음)
        pattern = r"\s*".join(re.escape(ch) for ch in kw if not ch.isspace())
        for m in re.finditer(pattern, text, re.IGNORECASE):
            add(CUSTOM_KIND, m.start(), m.end(), m.start(), m.end())
    for rx in regexes:
        if not rx.strip():
            continue
        for m in re.finditer(rx, text):
            add(CUSTOM_KIND, m.start(), m.end(), m.start(), m.end())

    excluded = _not_pii_spans(text)
    for kind in enabled:
        if kind == "name":
            for m in _NAME.finditer(text):
                word = m.group("m").replace(" ", "")
                if word not in _NOT_NAMES and not (word[-1] in "을를의에와는" and word[:-1] in _NOT_NAMES):      # '참석자 명단을'
                    add(kind, m.start("m"), m.end("m"), *_name_mask_range(m.start("m"), m.end("m")))
            # 표에서 '성명' 칸 다음 칸에 이름만 있는 경우
            if prev is not None and _LABEL_ONLY.match(prev):
                m = _NAME_ONLY.match(text)
                if m and re.sub(r"\s", "", m.group("m")) not in _NOT_NAMES and not _is_phrase(m.group("m")):
                    add(kind, m.start("m"), m.end("m"), *_name_mask_range(m.start("m"), m.end("m")))
            continue
        if kind == "address":
            for m in _ADDRESS.finditer(text):
                add(kind, m.start(), m.end(), m.start("m"), m.end())
            for m in _ADDRESS_LABELED.finditer(text):
                add(kind, m.start("a"), m.end("a"), m.start("m"), m.end("a"))
            # 표에서 '주소' 칸 다음 칸에 시·도 없이 적힌 주소
            if prev is not None and _ADDRESS_LABEL_ONLY.match(prev):
                m = _ADDRESS_ONLY.match(text)
                if m:
                    add(kind, m.start("a"), m.end("a"), m.start("m"), m.end("a"))
            continue
        if kind == "birth":
            found_birth = [m for rx in (_BIRTH, _BIRTH_AFTER) for m in rx.finditer(text)]
            # 표에서 '생년월일' 칸 다음 칸에 날짜만 있는 경우
            if prev is not None and _BIRTH_LABEL_ONLY.match(prev):
                only = _BIRTH_ONLY.match(text)
                if only:
                    found_birth.append(only)
            for m in found_birth:
                part = _birth_part(m)
                if part:
                    add(kind, m.start("all"), m.end("all"), *part, keep="년월일")
            continue
        if kind == "car":
            for m in _CAR.finditer(text):
                add(kind, m.start(), m.end(), m.start("m"), m.end("m"))
            continue
        if kind == "ip":
            for m in _IP4.finditer(text):
                octets = (m.group("a") + m.group("m")).split(".")
                before = text[max(0, m.start() - 12):m.start()]
                if re.search(r"(?:버전|version|ver\.?|v\.?)\s*$", before, re.I):
                    continue  # 1.2.3.4 같은 버전 번호
                line_start = text.rfind("\n", 0, m.start()) + 1
                if (not text[line_start:m.start()].strip() and len(octets[0]) == 1
                        and all(len(o) <= 2 for o in octets) and re.match(r"\s+[가-힣]", text[m.end():])):
                    continue  # 줄 맨 앞의 목차 번호 ('3.1.2.1 시스템 개요')
                if all(o and int(o) <= 255 for o in octets):
                    add(kind, m.start(), m.end(), m.start("m"), m.end("m"))
            continue
        if kind == "biz":
            for m in _BIZ.finditer(text):
                if _valid_biz(m.group("a") + m.group("b") + m.group("m")):
                    add(kind, m.start(), m.end(), m.start("m"), m.end("m"))
            continue
        if kind == "corp":
            for m in _CORP.finditer(text):
                add(kind, m.start("all"), m.end("all"), m.start("m"), m.end("m"))
            continue
        validator = _VALIDATORS.get(kind)
        for m in _PATTERNS[kind].finditer(text):
            if validator and not validator(m):
                continue
            # 특허 출원번호 등은 주민등록번호·계좌번호와 모양이 비슷해도 가리지 않는다
            if kind != "email" and any(m.start() < e and s < m.end() for s, e in excluded):
                continue
            g = "m" if m.group("m") is not None or "m2" not in m.re.groupindex else "m2"
            add(kind, m.start(), m.end(), m.start(g), m.end(g))
        if kind == "account":
            for m in _ACCOUNT_LABELED.finditer(text):
                g = "m" if m.group("m") else "m2"
                if 10 <= len(re.sub(r"\D", "", m.group(g))) <= 16 and not any(m.start(g) < e and s < m.end() for s, e in excluded):
                    add(kind, m.start(g), m.end(), m.start(g), m.end())
        if kind == "card":
            for m in _CARD_LABELED.finditer(text):
                add(kind, m.start("m"), m.end("m"), m.start("m") + 4, m.end("m") - 4)
        if kind == "phone":
            for m in _PHONE_LABELED.finditer(text):
                if not any(m.start("m") < e and s < m.end() for s, e in excluded):
                    add(kind, m.start("m"), m.end(), m.start("m"), m.end("m"))

    if "\n" in text or _UNSEEN.search(text):
        for m in _across_lines(text, [k for k in _CUT_KINDS if k in enabled]):
            old = [f for f in found if f.start < m.end and m.start < f.end]
            if any(f.start <= m.start or f.kind == CUSTOM_KIND for f in old):
                continue              # 앞줄에서 이미 온전히 찾았다
            if any(m.start < e and s < m.end for s, e in excluded):
                continue
            found = [f for f in found if f not in old]
            found.append(Match(m.kind, m.start, m.end, m.mask_start, m.mask_end, original[m.start:m.end]))

    # 예외 목록: 기관 대표번호처럼 가리지 않을 값
    skip = [_normalize(e) for e in exceptions if e and e.strip()]
    if skip:
        found = [f for f in found if not any(_normalize(f.text) and _normalize(f.text) in e for e in skip)]
    found.sort(key=lambda f: f.start)
    return found


_KEEP = set("-‐‑‒–—―−－﹣ㅡ─@＠./() \t\r\n")


def mask_text(text: str, matches: Iterable[Match], partial: bool = False, char: str = "*") -> str:
    """글자 자체를 바꿔 가린다 (엑셀 등). 구분 기호는 남겨 형식을 알아볼 수 있게 한다."""
    out = list(text)
    for m in matches:
        s, e = (m.mask_start, m.mask_end) if partial else (m.start, m.end)
        for i in range(s, e):
            if out[i] not in _KEEP and out[i] not in m.keep:
                out[i] = char
    return "".join(out)
