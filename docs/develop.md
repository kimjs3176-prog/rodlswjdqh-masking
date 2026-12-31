# 개발

```bash
pip install -r requirements.txt -r requirements-build.txt
```

```bash
python -m pytest
```

## 새 버전 내기

`worknote/__init__.py` 의 `__version__` 숫자를 올려 `main` 에 반영하면, GitHub Actions 가 `WorkNote.exe` 를 빌드해 `worknote-v버전` 릴리스를 자동으로 만듭니다. 버전이 그대로면 릴리스는 바뀌지 않습니다.

개인정보 가리기 엔진은 `pdf_masker/`, 창과 나머지 기능은 `worknote/` 에 있습니다.

## 휴대폰판, 서식, 엑셀 화면

- 휴대폰판 만들기: `python tools/build_mobile.py` → `site/` 폴더 (정적 파일뿐이라 어느 웹 호스팅에 올려도 됩니다).
- 서식의 바탕이 된 공개 서식 틀(MIT·Apache-2.0)의 출처와 라이선스는 [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)와 `licenses/forms/` 에 있습니다. 서식을 더하려면 `worknote/form_files/` 에 hwpx 와 첫 쪽부터의 미리보기 PNG 를 넣고 `forms.json` 에 적습니다. 법령 별지 서식과 직접 짠 서식은 `tools/form_defs.py` 에 내용을 적고 `python tools/make_forms.py` 를 돌리면 hwpx 와 `forms.json` 이 만들어집니다(미리보기 PNG 는 따로).
- 엑셀 메뉴의 화면은 `excel/` 폴더에 소스가 있습니다. 전에 따로 있던 엑셀 로컬 1.7.0 을 옮겨 온 것입니다. `worknote/web/excel.html` 은 거기서 만든 파일이니 직접 고치지 말고, 소스를 고친 뒤 다시 만들어 함께 올리세요 (Node.js 22 이상).

```bash
cd excel
npm ci --ignore-scripts
npm test
npm run build
```

## 경고를 없애려면: 코드 서명

경고를 근본적으로 없애려면 기관 명의의 **코드 서명 인증서**가 필요합니다 (인증 기관에서 연 단위로 구매, 또는 Microsoft Trusted Signing). 인증서를 받으면 저장소 **Settings → Secrets and variables → Actions** 에 아래 두 값을 넣기만 하면, 그 뒤 만드는 모든 exe 에 자동으로 서명됩니다.

| 이름 | 값 |
|---|---|
| `WINDOWS_CERT_PFX` | 인증서 `.pfx` 파일을 base64 로 바꾼 글 (PowerShell: `[Convert]::ToBase64String([IO.File]::ReadAllBytes("cert.pfx"))`) |
| `WINDOWS_CERT_PASSWORD` | `.pfx` 암호 |

서명한 뒤에도 내려받은 사람이 적은 초기에는 Edge 경고가 잠시 남을 수 있으며, 같은 인증서로 서명한 파일이 쌓이면 사라집니다.
