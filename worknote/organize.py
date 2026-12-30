# SPDX-License-Identifier: AGPL-3.0-or-later
"""회의록 정리: 적은 글(또는 손글씨)을 안건·결정 사항·할 일로 나눈다.

- 규칙으로 정리 (인터넷 없이): '결정:', '→', '할 일:', '□', '@이름', '12/24까지' 같은 표시를 읽는다.
- AI 로 정리 (켠 경우에만): 손글씨 그림과 적은 글을 Claude 에 보내 글자로 옮기고 나눈다.
  보내기 전에 화면에서 무엇이 나가는지 알리며, API 키는 자료 파일(백업)과 따로 둔다.
"""

from __future__ import annotations

import base64
import json
import os
import re
from datetime import date, timedelta
from pathlib import Path

MODEL = "claude-opus-5-5"
MAX_IMAGES = 20
MAX_IMAGE_BYTES = 5 * 1024 * 1024

_BULLET = re.compile(r"^\s*(?:[-*•·○◦▪▶►]|\d{1,2}[.)]|[가-하][.)])\s*")
_AGENDA = re.compile(r"^(?:안건|의제)\s*\d*\s*[:：.\-)]\s*|^(?:안건|의제)\s+\d+\s*")
_DECISION = re.compile(r"^(?:(?:결정|결론|합의|확정)(?:\s*사항)?\s*[:：\-]\s*|(?:→|=>|⇒|✔|✓)\s*)")
_ACTION = re.compile(r"^(?:(?:할\s*일|todo|to-do|조치(?:\s*사항)?|액션|과제)\s*[:：\-]\s*|(?:\[\s?\]|□|☐)\s*)", re.I)
_OWNER = (re.compile(r"@\s*([가-힣A-Za-z]{2,10})"),
          re.compile(r"담당(?:자)?\s*[:：]\s*([가-힣A-Za-z]{2,10})"),
          re.compile(r"담당(?:자)?\s+([가-힣A-Za-z]{2,10})\s*(?=$|[,，)])"),
          re.compile(r"\((?!(?:초안|최종|최종안|수정|수정안|완료|예정|보류|긴급|참고|계속|추가|필수|선택|내부|외부|공유|가안|시안)\))([가-힣]{2,4})\)"))
_DAY = r"(?:\s*\([월화수목금토일]\))?"          # 12월 24일(목)까지
# '3/4분기', '예산 1/2 감액' 을 날짜로 읽지 않게, 12/24 꼴은 맨 앞이거나 ~ 가 붙었거나 뒤에 '까지'·괄호·쉼표·담당·줄 끝이 올 때만 기한으로 본다
_MD = r"(?<![\d./])(\d{1,2})/(\d{1,2})(?![\d./])(?!\s*분기)"
_DUE = (re.compile(r"~?\s*(?<!\d)(\d{4})(?:\s*[-./]\s*|년\s*)(\d{1,2})(?:\s*[-./]\s*|월\s*)(\d{1,2})(?!\d)[.일]?" + _DAY + r"\s*(?:까지)?"),
        re.compile(r"~?\s*(\d{1,2})월\s*(\d{1,2})일" + _DAY + r"\s*(?:까지)?"),
        re.compile(r"(?:^|~)\s*" + _MD + _DAY + r"\s*(?:까지)?"),
        re.compile(r"\s*" + _MD + _DAY + r"\s*(?:까지|(?=$|[,，()@]|담당))"),
        re.compile(r"~?\s*(?<![\d./])(\d{1,2})\.\s?(\d{1,2})\.?" + _DAY + r"\s*까지"))      # '1.5억' 같은 소수와 헷갈리지 않게 '까지'가 있을 때만


class OrganizeError(Exception):
    """정리하지 못함. 메시지는 사용자에게 그대로 보여 준다."""


def _due(text: str, today: date) -> tuple[str, str]:
    """글에서 기한을 찾아 (YYYY-MM-DD, 기한을 뺀 글). 연도가 없으면 올해, 두 달 넘게 지난 날이면 내년으로 본다."""
    for n, pattern in enumerate(_DUE):
        m = pattern.search(text)
        if not m:
            continue
        try:
            if n == 0:
                when = date(int(m[1]), int(m[2]), int(m[3]))
            else:
                when = date(today.year, int(m[1]), int(m[2]))
                if when < today - timedelta(days=60):
                    when = when.replace(year=today.year + 1)
        except ValueError:
            continue
        return when.isoformat(), f"{text[:m.start()]} {text[m.end():]}".strip()
    return "", text


def _owner(text: str) -> tuple[str, str]:
    for pattern in _OWNER:
        m = pattern.search(text)
        if m:
            return m[1], (text[:m.start()] + text[m.end():]).strip()
    return "", text


def _tidy(text: str) -> str:
    return re.sub(r"\s{2,}", " ", re.sub(r"[,，]\s*$|^\s*[,，:：\-]\s*", "", text)).strip()


def organize_text(text: str, today: date | None = None) -> dict:
    """적은 글을 나눈다. 표시가 없는 줄은 회의 내용(content)에 그대로 둔다.

    lines 는 안건·결정·할 일이 각각 몇째 줄에서 왔는지 (화면에서 고른 것만 내용에서 빼는 데 쓴다)."""
    today = today or date.today()
    agenda, decisions, actions, rest = [], [], [], []
    lines: dict[str, list[int]] = {"agenda": [], "decisions": [], "actions": []}
    for n, raw in enumerate((text or "").replace("\r\n", "\n").split("\n")):
        line = _BULLET.sub("", raw).strip()
        if not line:
            rest.append(raw.rstrip())
            continue
        if m := _AGENDA.match(line):
            agenda.append(line[m.end():].strip() or line)
            lines["agenda"].append(n)
            continue
        if (m := _DECISION.match(line)) and line[m.end():].strip():
            decisions.append(line[m.end():].strip())
            lines["decisions"].append(n)
            continue
        if m := _ACTION.match(line):
            due, task = _due(line[m.end():], today)
            owner, task = _owner(task)
            if _tidy(task):
                actions.append({"task": _tidy(task), "owner": owner, "due": due})
                lines["actions"].append(n)
                continue
        rest.append(raw.rstrip())               # 표시가 없거나 '결정:' 처럼 제목만 있는 줄은 남긴다
    content = re.sub(r"\n{3,}", "\n\n", "\n".join(rest)).strip()
    return {"agenda": agenda, "content": content, "decisions": decisions,
            "actions": actions, "lines": lines, "unclear": [], "source": "rules"}


# ---------------------------------------------------------------- AI 로 정리 (Claude)

def _key_file() -> Path:
    from .store import data_dir

    return data_dir() / "ai.json"


def saved_key() -> str:
    try:
        return str(json.loads(_key_file().read_text("utf-8")).get("key") or "")
    except (OSError, ValueError, AttributeError):
        return ""


def save_key(key: str) -> None:
    """API 키를 자료 파일과 따로 저장한다 (자료 백업에 들어가지 않게). 빈 값이면 지운다."""
    path = _key_file()
    if not key.strip():
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"key": key.strip()}), "utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def sdk_ok() -> bool:
    try:
        import anthropic  # noqa: F401
    except ImportError:
        return False
    return True


SCHEMA = {
    "type": "object",
    "properties": {
        "agenda": {"type": "array", "items": {"type": "string"}},
        "content": {"type": "string"},
        "decisions": {"type": "array", "items": {"type": "string"}},
        "actions": {"type": "array", "items": {
            "type": "object",
            "properties": {"task": {"type": "string"}, "owner": {"type": "string"}, "due": {"type": "string"}},
            "required": ["task", "owner", "due"], "additionalProperties": False}},
        "unclear": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["agenda", "content", "decisions", "actions", "unclear"],
    "additionalProperties": False,
}

SYSTEM = """당신은 한국 공공기관 직원의 회의 메모를 정리합니다.
손글씨 그림이 있으면 먼저 글자를 그대로 옮겨 읽고, 적어 둔 글과 합쳐 회의록으로 나눕니다.
- agenda: 이야기한 안건 (짧은 명사구)
- content: 오간 이야기. 원래 뜻을 바꾸지 말고 개조식으로 정리합니다. 안건·결정·할 일로 옮긴 것은 되풀이하지 않습니다.
- decisions: 정해진 것
- actions: 누가 언제까지 할 일. owner 는 적힌 이름만 (참석자 이름과 맞으면 그 표기로), 없으면 "". due 는 YYYY-MM-DD, 없으면 "".
- unclear: 알아보기 어려운 글자나 확인이 필요한 곳 (그림의 어디쯤인지 함께)
적히지 않은 내용을 지어내지 말고, 읽을 수 없는 곳은 [판독 불가]로 둡니다. 모든 값은 한국어로 씁니다."""


def ai_organize(images: list[str], fields: dict, key: str = "", today: date | None = None) -> dict:
    """손글씨 그림(PNG base64)과 적은 글을 Claude 로 정리한다."""
    try:
        import anthropic
    except ImportError:
        raise OrganizeError("AI 정리 구성 요소가 없습니다. WorkNote.exe 를 쓰거나 'pip install anthropic' 후 다시 실행해 주세요.") from None
    if len(images) > MAX_IMAGES:
        raise OrganizeError(f"손글씨는 한 번에 {MAX_IMAGES}쪽까지 정리할 수 있습니다.")
    content: list = []
    for n, data in enumerate(images, 1):
        raw = base64.b64decode(data.split(",", 1)[-1], validate=False)
        if not raw.startswith(b"\x89PNG") or len(raw) > MAX_IMAGE_BYTES:
            raise OrganizeError("손글씨 그림을 읽을 수 없습니다.")
        content += [{"type": "text", "text": f"손글씨 {n}쪽"},
                    {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                 "data": base64.standard_b64encode(raw).decode()}}]
    today = today or date.today()
    typed = "\n".join(f"[{label}]\n{fields.get(k, '').strip()}" for k, label in
                      (("title", "회의 이름"), ("attendees", "참석자"), ("agenda", "안건"), ("content", "회의 내용"),
                       ("decisions", "결정 사항")) if str(fields.get(k, "")).strip())
    content.append({"type": "text", "text": f"오늘: {today.isoformat()}\n\n적어 둔 글:\n{typed or '(없음)'}\n\n위 회의 메모를 정리해 주세요."})
    try:
        client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()
        response = client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",                # 거절되면 서버가 알맞은 다른 모델로 다시 돌린다
            output_config={"format": {"type": "json_schema", "schema": SCHEMA}},
            system=SYSTEM,
            messages=[{"role": "user", "content": content}],
        )
    except anthropic.AuthenticationError:
        raise OrganizeError("API 키가 맞지 않습니다. 'AI 정리 설정'에서 키를 다시 넣어 주세요.") from None
    except anthropic.PermissionDeniedError:
        raise OrganizeError("이 API 키로는 정리할 수 없습니다 (권한 없음).") from None
    except anthropic.RateLimitError:
        raise OrganizeError("요청이 많아 잠시 막혔습니다. 조금 뒤 다시 해 주세요.") from None
    except anthropic.APIStatusError as e:
        raise OrganizeError(f"AI 서비스가 처리하지 못했습니다 ({e.status_code}).") from None
    except anthropic.APIConnectionError:
        raise OrganizeError("AI 서비스에 연결하지 못했습니다. 인터넷이 막혀 있는지 확인해 주세요.") from None
    except anthropic.AnthropicError as e:      # 키가 없을 때 등
        raise OrganizeError("API 키가 없습니다. 'AI 정리 설정'에서 키를 넣어 주세요." if "api_key" in str(e).lower() or "auth" in str(e).lower()
                            else f"AI 정리를 시작하지 못했습니다 ({e}).") from None
    if response.stop_reason == "refusal":
        raise OrganizeError("AI 가 이 내용을 정리하지 않았습니다. 규칙으로 정리를 써 주세요.")
    if response.stop_reason == "max_tokens":
        raise OrganizeError("내용이 너무 길어 다 정리하지 못했습니다. 쪽을 나눠 정리해 주세요.")
    text = next((b.text for b in response.content if b.type == "text"), "")
    try:
        data = json.loads(text)
    except ValueError:
        raise OrganizeError("AI 의 답을 읽지 못했습니다. 다시 해 주세요.") from None
    return clean(data) | {"source": "ai"}


def _real_date(text: str) -> bool:
    try:
        return bool(re.fullmatch(r"\d{4}-\d\d-\d\d", text)) and bool(date.fromisoformat(text))
    except ValueError:
        return False


def clean(data: dict) -> dict:
    """정리 결과를 화면에 넘길 모양으로 다듬는다 (모르는 값은 버린다)."""
    def strings(v):
        return [str(x).strip() for x in v if str(x).strip()] if isinstance(v, list) else []

    actions = []
    for a in data.get("actions") or []:
        if isinstance(a, dict) and str(a.get("task") or "").strip():
            due = str(a.get("due") or "").strip()
            actions.append({"task": str(a["task"]).strip(), "owner": str(a.get("owner") or "").strip(),
                            "due": due if _real_date(due) else ""})
    return {"agenda": strings(data.get("agenda")), "content": str(data.get("content") or "").strip(),
            "decisions": strings(data.get("decisions")), "actions": actions, "unclear": strings(data.get("unclear"))}
