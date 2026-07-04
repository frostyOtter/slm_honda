"""Fixtures test backend: ép DEMO mode (không nạp model) + cách ly cases.jsonl vào tmp."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient

from demo_web.backend import app as app_module
from demo_web.backend import diagnosis, tickets


@pytest.fixture()
def client(tmp_path, monkeypatch) -> Iterator[TestClient]:
    """TestClient với model tắt (DEMO) và kho phiếu trỏ vào file tạm."""
    # Ép DEMO mode: load_model luôn trả None → generate dùng ground truth (offline, nhanh).
    monkeypatch.setattr(diagnosis, "load_model", lambda: None)
    # Cách ly kho phiếu: mỗi test 1 file jsonl riêng.
    case_log = tmp_path / "cases.jsonl"
    monkeypatch.setattr(tickets, "CASE_LOG", case_log)
    # Xoá cache ca chẩn đoán đang chờ giữa các test.
    app_module._PENDING.clear()
    with TestClient(app_module.app) as c:
        yield c
