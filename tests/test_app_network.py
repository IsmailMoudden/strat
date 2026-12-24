"""Smoke test of the Streamlit app on live data (network)."""
from pathlib import Path

import pandas as pd
import pytest

APP = str(Path(__file__).resolve().parents[1] / "app" / "lab.py")


@pytest.mark.network
@pytest.mark.parametrize("page", ["Data lab", "Monitor", "Trade analyzer"])
def test_pages_render(page):
    from streamlit.testing.v1 import AppTest

    at = AppTest.from_file(APP, default_timeout=300)
    at.run()
    at.sidebar.radio[0].set_value(page).run()
    assert not at.exception, [e.value for e in at.exception]
    if page == "Trade analyzer":
        at.session_state["legs_df"] = pd.DataFrame([
            {"kind": "call", "contract": "CLK27", "quantity": 1.0, "strike": 80.0, "vol": None},
            {"kind": "call", "contract": "CLK27", "quantity": -1.0, "strike": 90.0, "vol": None}])
        at.run()
        next(b for b in at.button if b.label == "Analyze structure").click().run()
        assert not at.exception, [e.value for e in at.exception]
        assert not at.error, [e.value for e in at.error]
        assert any(m.label == "Net premium $" for m in at.metric)
