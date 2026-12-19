import pytest

from engine.planner import sanitize_ad_copy
from engine.qr_pure import encode_qr_matrix, render_qr_pil


def test_copy_keeps_schedule_but_removes_ranking() -> None:
    clean, hits = sanitize_ad_copy("第一场从第一站出发，全网最低")
    assert clean.startswith("第一场从第一站出发")
    assert "全网最低" not in clean
    assert hits == ["全网最低"]


def test_qr_capacity_counts_utf8_bytes() -> None:
    assert len(encode_qr_matrix("街" * 35 + "a")) == 37
    with pytest.raises(ValueError):
        encode_qr_matrix("街" * 35 + "ab")


def test_registration_poster_uses_requested_size() -> None:
    image = render_qr_pil("https://example.org/?event=7", box_px=210)
    assert image.size == (210, 210)
    assert image.mode == "RGB"
