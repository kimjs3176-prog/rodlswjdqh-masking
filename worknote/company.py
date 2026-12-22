# SPDX-License-Identifier: AGPL-3.0-or-later
"""기업조회: 상호나 사업자등록번호로 회사의 상태와 개요를 찾는다. 공공데이터포털(data.go.kr)의 두 자료를 쓴다.

- 국세청 사업자등록정보 상태조회 (15081808): 계속·휴업·폐업, 과세 유형, 폐업일. 모든 사업자, 한 번에 100개까지.
- 금융위원회 기업기본정보 (15043184): 상호·대표자·주소·전화·설립일·업종 등. 법인만. 하루 한 번 갱신.

사용자가 '조회'를 누를 때만, 적은 상호·번호와 인증키만 보낸다. 인증키는 자료 파일과 따로 둔다 (백업·옮기기 파일에 들어가지 않게).
번호의 짜임(검증 숫자)은 인터넷 없이 확인한다.
"""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import quote, unquote, urlencode

from . import __version__
from .store import data_dir

STATUS_URL = "https://api.odcloud.kr/api/nts-businessman/v1/status"
OUTLINE_URL = "https://apis.data.go.kr/1160100/service/GetCorpBasicInfoService_V2/getCorpOutline_V2"
KEY_PAGES = {"status": "https://www.data.go.kr/data/15081808/openapi.do", "outline": "https://www.data.go.kr/data/15043184/openapi.do"}
MAX_NUMBERS = 100
MAX_BYTES = 8 * 1024 * 1024
TIMEOUT = 15


class CompanyError(Exception):
    """조회할 수 없음. 메시지는 사용자에게 그대로 보여 준다 (인증키가 든 주소는 넣지 않는다)."""


# ---------------------------------------------------------------- 인증키

def _key_file() -> Path:
    return data_dir() / "company.json"


def saved_key() -> str:
    try:
        return str(json.loads(_key_file().read_text("utf-8")).get("key") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def save_key(key: str) -> None:
    """포털의 일반 인증키는 두 모양(Encoding·Decoding)으로 나온다. 어느 쪽을 붙여 넣어도 풀린 모양으로 저장한다."""
    path, key = _key_file(), key.strip()
    if not key:
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"key": unquote(key) if "%" in key else key}), "utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


# ---------------------------------------------------------------- 번호

def valid_number(number: str) -> bool:
    """사업자등록번호 10자리의 마지막 검증 숫자가 맞는지."""
    if not re.fullmatch(r"\d{10}", number):
        return False
    d = [int(c) for c in number]
    total = sum(a * b for a, b in zip(d, (1, 3, 7, 1, 3, 7, 1, 3, 5))) + d[8] * 5 // 10
    return (10 - total % 10) % 10 == d[9]


def find_numbers(text: str) -> list[str]:
    """글에서 사업자등록번호(123-45-67890 또는 숫자 10자리)를 차례대로, 겹치지 않게 찾는다."""
    found = re.findall(r"(?<![\d-])(\d{3})\s?[-–]?\s?(\d{2})\s?[-–]?\s?(\d{5})(?![\d-])", text)
    return list(dict.fromkeys("".join(m) for m in found))


# ---------------------------------------------------------------- 요청

def _open(request: urllib.request.Request) -> bytes:
    with urllib.request.urlopen(request, timeout=TIMEOUT) as r:
        return r.read(MAX_BYTES)


def _call(url: str, params: dict, body: dict | None, what: str) -> dict:
    request = urllib.request.Request(f"{url}?{urlencode(params, quote_via=quote)}",
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"User-Agent": f"WorkNote/{__version__}", "Accept": "application/json", "Content-Type": "application/json"})
    status = 200
    try:
        raw = _open(request)
    except urllib.error.HTTPError as e:
        status, raw = e.code, e.read(MAX_BYTES)
    except (OSError, ValueError) as e:
        if isinstance(e, TimeoutError) or isinstance(getattr(e, "reason", None), TimeoutError):
            raise CompanyError(f"{what} 서버가 답하지 않습니다. 잠시 뒤 다시 해 주세요.") from None
        raise CompanyError(f"{what}에 연결하지 못했습니다. 인터넷 연결을 확인해 주세요.") from None
    text = raw.decode("utf-8", "replace")
    if status in (401, 403) or re.search(r"SERVICE[_ ]?(?:KEY|ACCESS)|등록되지 않은 인증키|\bUnauthorized\b|\bForbidden\b", text[:2000]):
        raise CompanyError(f"{what}: 인증키가 맞지 않거나 활용신청이 아직 처리되지 않았습니다. 설정에서 두 자료를 모두 신청했는지 확인해 주세요.")
    if status == 429 or "LIMITED_NUMBER_OF_SERVICE_REQUESTS" in text[:2000]:
        raise CompanyError(f"{what}: 오늘 조회할 수 있는 횟수를 다 썼습니다.")
    try:
        data = json.loads(text)
    except ValueError:
        data = None
    if status != 200 or not isinstance(data, dict):
        raise CompanyError(f"{what}에서 답을 받지 못했습니다. 잠시 뒤 다시 해 주세요. (오류 {status})")
    return data


def _day(text) -> str:
    t = re.sub(r"\D", "", str(text or ""))
    return f"{t[:4]}-{t[4:6]}-{t[6:8]}" if len(t) == 8 else ""


def status(numbers: list[str], key: str) -> dict[str, dict]:
    """번호마다 {state: 계속사업자·휴업자·폐업자·미등록, tax, closed}."""
    out = {}
    for i in range(0, len(numbers), MAX_NUMBERS):
        data = _call(STATUS_URL, {"serviceKey": key}, {"b_no": numbers[i:i + MAX_NUMBERS]}, "국세청")
        for r in data.get("data") if isinstance(data.get("data"), list) else []:
            if not isinstance(r, dict):
                continue
            state, tax = str(r.get("b_stt") or "").strip(), str(r.get("tax_type") or "").strip()
            if not state:                           # 등록되지 않은 번호는 상태가 비고 tax_type 에 안내 글이 온다
                state, tax = "미등록", ""
            out[str(r.get("b_no") or "")] = {"state": state, "tax": tax, "closed": _day(r.get("end_dt"))}
    return out


def outline(key: str, *, name: str = "", crno: str = "", bzno: str = "", rows: int = 100) -> list[dict]:
    """법인 개요. 같은 법인이 바뀐 때마다 여러 줄로 오므로 법인마다 가장 새것만 남긴다."""
    query = {k: v for k, v in (("corpNm", name), ("crno", crno), ("bzno", bzno)) if v}
    data = _call(OUTLINE_URL, {"serviceKey": key, "pageNo": 1, "numOfRows": rows, "resultType": "json", **query}, None, "금융위원회")
    response = data.get("response") if isinstance(data.get("response"), dict) else {}
    header, body = response.get("header") or {}, response.get("body") or {}
    if str(header.get("resultCode") or "00") not in ("00", "0"):
        raise CompanyError(f"금융위원회: {str(header.get('resultMsg') or '조회하지 못했습니다.')[:100]}")
    items = body.get("items") if isinstance(body, dict) else None
    items = items.get("item") if isinstance(items, dict) else items      # 결과가 없으면 items 가 빈 글자로 온다
    items = [items] if isinstance(items, dict) else items if isinstance(items, list) else []

    newest: dict[str, tuple[str, dict]] = {}
    for r in items:
        if not isinstance(r, dict):
            continue

        def get(field, r=r):
            v = str(r.get(field) or "").strip()
            return "" if v in ("-", "null") else v

        number = re.sub(r"\D", "", get("bzno"))
        number = number if len(number) == 10 else ""
        if bzno and number != bzno:                 # 번호로 거르는 기능은 안내문에 없다: 듣지 않았으면 엉뚱한 회사가 온다
            continue
        staff = re.sub(r"\D", "", get("enpEmpeCnt"))
        item = {"name": get("corpNm"), "crno": re.sub(r"\D", "", get("crno")), "bzno": number, "ceo": get("enpRprFnm"),
                "address": " ".join(x for x in (get("enpBsadr"), get("enpDtadr")) if x), "phone": get("enpTlno"), "homepage": get("enpHmpgUrl"),
                "founded": _day(get("enpEstbDt")), "business": get("sicNm") or get("enpMainBizNm"), "market": get("corpRegMrktDcdNm"),
                "staff": "" if staff.strip("0") == "" else staff}
        stamp = get("fssCorpChgDtm") or get("lastOpegDt")
        ident = item["crno"] or item["name"]
        if ident and (ident not in newest or stamp > newest[ident][0]):
            newest[ident] = (stamp, item)
    return [item for _, item in newest.values()]


BLANK = {"name": "", "crno": "", "bzno": "", "ceo": "", "address": "", "phone": "", "homepage": "", "founded": "", "business": "",
         "market": "", "staff": "", "state": "", "tax": "", "closed": "", "valid": True}


def lookup(text: str, key: str) -> dict:
    """상호, 사업자등록번호(여러 개), 법인등록번호로 찾는다. 한쪽 자료가 안 되면 되는 쪽만 보여 주고 notes 에 까닭을 적는다."""
    text = " ".join(text.split())
    numbers = find_numbers(text)
    digits = re.sub(r"[\s\-–]", "", text)
    notes: list[str] = []

    if numbers:
        extra = len(numbers) - MAX_NUMBERS
        if extra > 0:
            numbers = numbers[:MAX_NUMBERS]
            notes.append(f"한 번에 {MAX_NUMBERS}개까지 조회합니다. 나머지 {extra}개는 따로 조회해 주세요.")
        items = [{**BLANK, "bzno": n, "valid": valid_number(n)} for n in numbers]
        good = [n for n in numbers if valid_number(n)]
        if not key:
            return {"items": items, "notes": notes, "need_key": bool(good)}
        if len(good) == 1:                          # 하나만 찾을 때는 법인 개요도 함께
            try:
                found = outline(key, bzno=good[0])
                if found:
                    next(i for i in items if i["bzno"] == good[0]).update(found[0])
            except CompanyError as e:
                notes.append(str(e))
    elif digits.isdigit() and len(digits) not in (13,):
        raise CompanyError("사업자등록번호는 10자리, 법인등록번호는 13자리입니다.")
    elif len(text) < 2:
        raise CompanyError("상호를 두 글자 이상 적거나 사업자등록번호를 적어 주세요.")
    else:
        if not key:
            return {"items": [], "notes": notes, "need_key": True}
        found = outline(key, crno=digits) if digits.isdigit() else outline(key, name=text)
        plain = re.sub(r"\(주\)|㈜|주식회사|\s", "", text)
        found.sort(key=lambda i: (re.sub(r"\(주\)|㈜|주식회사|\s", "", i["name"]) != plain, len(i["name"]), i["name"]))
        items = [{**BLANK, **i} for i in found[:MAX_NUMBERS]]
        good = [i["bzno"] for i in items if i["bzno"]]
    if good:
        try:
            states = status(list(dict.fromkeys(good)), key)
            for i in items:
                i.update(states.get(i["bzno"], {}))
        except CompanyError as e:
            notes.append(str(e))
    return {"items": items, "notes": list(dict.fromkeys(notes)), "need_key": False}
