# SPDX-License-Identifier: AGPL-3.0-or-later
import json

import pytest

from pdf_masker.open_request import take_paths


def test_handoff_filters_and_is_consumed(tmp_path):
    doc = tmp_path / "문서 - 1.PDF"
    doc.touch()
    other = tmp_path / "other.png"
    other.touch()
    request = tmp_path / ("mask-open-" + "a" * 32 + ".json")
    request.write_text(json.dumps({"version": 1, "files": [str(doc), str(doc), str(other), "relative.pdf"]}), encoding="utf-8")
    assert take_paths(str(request), root=tmp_path) == [doc]
    assert not request.exists()


def test_no_unrelated_file_is_read_or_deleted(tmp_path):
    unrelated = tmp_path / "private.json"
    unrelated.write_text("preserve", encoding="utf-8")
    with pytest.raises(ValueError):
        take_paths(str(unrelated), root=tmp_path)
    assert unrelated.read_text(encoding="utf-8") == "preserve"
