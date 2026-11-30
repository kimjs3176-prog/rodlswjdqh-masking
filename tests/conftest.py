import pytest


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    """시험이 실제 사용자 설정·처리 대장을 건드리지 않도록 한다."""
    monkeypatch.setenv("PDF_MASKER_HOME", str(tmp_path / "settings"))
