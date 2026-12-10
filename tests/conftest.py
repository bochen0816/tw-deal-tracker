"""測試預設把 GA、Search Console 關掉，結果才不會隨 config.json 的實際設定改變（需要的測試再自己打開）。"""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


@pytest.fixture(autouse=True)
def _no_tracking(monkeypatch):
    import build_site  # noqa: F401  確保各模組都已載入
    for m in list(sys.modules.values()):
        if getattr(m, "__file__", "") and "/src/" in (m.__file__ or ""):
            for name in ("GA_ID", "GSC_VERIFY"):
                if hasattr(m, name):
                    monkeypatch.setattr(m, name, "")
