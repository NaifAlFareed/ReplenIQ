import io
import json

import pandas as pd
from streamlit.testing.v1 import AppTest

from src.ics487_idss.data import ROOT
from src.ics487_idss import repleniq
from src.ics487_idss.repleniq import candidate_csv
from src.ics487_idss.run import row_record

BASELINE = ROOT / "tests" / "fixtures"


def test_real_streamlit_flow():
    baseline = json.loads((BASELINE / "parity.json").read_text(encoding="utf-8"))
    expected_replay = json.loads((BASELINE / "holdout_replay.json").read_text(encoding="utf-8"))
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=440).run()

    def element(group, label):
        return next(item for item in getattr(app, group) if item.label == label)

    def page(label):
        element("radio", "Sections").set_value(label).run()
        assert not app.exception

    def click(label):
        element("button", label).click().run()
        assert not app.exception

    def check_run(name):
        active = app.session_state.active
        expected = baseline["cases"][name]
        assert active.bank.digest == baseline["bank"]
        assert active.settings == expected["settings"]
        assert [row_record(row) for row in active.rows] == expected["rows"]
        assert (row_record(active.winner) if active.winner else None) == expected["winner"]
        exported = pd.read_csv(io.StringIO(candidate_csv(active)), float_precision="round_trip")
        assert exported.to_dict("records") == expected["rows"]

    assert not app.exception and not app.error
    assert len(element("radio", "Sections").options) == 6
    check_run("default")
    assert any("95.0013%" in item.value for item in app.markdown)
    assert any("32%" in item.value for item in app.markdown)
    page("Demand & Forecast")
    assert any("93,254" in item.value for item in app.markdown)
    assert any("Reference tolerance not met" in item.value for item in app.warning)
    assert app.dataframe[0].value.iloc[1]["MAE"] == 576.2059
    page("Policy Comparison")
    assert len(app.get("download_button")) == 1
    element("selectbox", "Trace policy").select_index(19).run()
    element("selectbox", "Shared demand path").select_index(1).run()
    assert not app.exception
    assert any("position_before_order" in item.value.columns for item in app.dataframe)
    page("Decision Explanation")
    click("Approve recommendation")
    assert app.session_state.judgment[0] == "Approved"

    page("What-if Lab")
    click("Run comparison")
    check_run("default")
    assert app.session_state.judgment is None
    click("Supplier delay")
    page("Decision Explanation")
    assert element("button", "Approve recommendation").disabled
    assert element("button", "Record override").disabled
    page("Policy Comparison")
    assert not app.get("download_button")
    page("What-if Lab")
    assert element("text_input", "Lead time").value == "5"
    element("text_input", "Starting inventory").set_value("").run()
    assert any("Starting inventory is required." in item.value for item in app.error)
    assert element("button", "Run comparison").disabled
    page("Decision Explanation")
    assert element("button", "Approve recommendation").disabled
    page("What-if Lab")
    assert element("text_input", "Starting inventory").value == ""
    click("Supplier delay")
    click("Run comparison")
    check_run("supplier_delay")
    assert app.session_state.previous.settings == baseline["cases"]["default"]["settings"]
    assert any("Shared demand paths reused" in item.value for item in app.caption)
    page("Policy Comparison")
    new_download = app.get("download_button")
    assert len(new_download) == 1
    assert app.session_state.run_id == 3

    page("What-if Lab")
    click("Service stress")
    click("Run comparison")
    check_run("infeasible")
    assert any("87.6763%" in item.value for item in app.error)
    page("Decision Explanation")
    assert element("button", "Approve recommendation").disabled
    choice = element("selectbox", "Choose an evaluated setting")
    assert choice.value is None and element("button", "Record override").disabled
    choice.select_index(0).run()
    assert any("override fails" in item.value for item in app.warning)
    confirmation = "I accept the below-target service risk"
    assert element("button", "Record override").disabled
    element("checkbox", confirmation).check().run()
    element("selectbox", "Choose an evaluated setting").select_index(1).run()
    assert not element("checkbox", confirmation).value and element("button", "Record override").disabled
    element("checkbox", confirmation).check().run()
    click("Record override")
    assert app.session_state.judgment[0] == "Overridden"
    element("selectbox", "Choose an evaluated setting").select_index(2).run()
    assert any("Recorded override misses" in item.value for item in app.warning)

    page("What-if Lab")
    element("text_input", "Ordering cost").set_value("0").run()
    element("text_input", "Holding cost").set_value("0").run()
    click("Run comparison")
    assert app.session_state.active.winner is None
    assert all(row.expected_cost == 0 for row in app.session_state.active.rows)

    last_good = app.session_state.active
    previous_id = app.session_state.run_id
    element("text_input", "Holding cost").set_value("1e308").run()
    click("Run comparison")
    assert app.session_state.active == last_good and app.session_state.run_id == previous_id
    assert "costs exceed the supported numeric range" in app.session_state.run_error
    page("Decision Explanation")
    assert element("button", "Approve recommendation").disabled
    assert element("button", "Record override").disabled
    page("What-if Lab")
    element("text_input", "Holding cost").set_value("0").run()
    click("Run comparison")
    assert app.session_state.run_error is None

    page("Validation & Evidence")
    click("Show default replay")
    assert app.session_state.frozen_replay == expected_replay
    assert app.dataframe[-1].value["Replay fill"].tolist() == ["93.18%", "95.25%"]
    page("Overview")
    assert app.session_state.active.winner is None
    page("Validation & Evidence")
    assert app.dataframe[-1].value["Replay fill"].tolist() == ["93.18%", "95.25%"]


def test_unavailable_source_never_publishes_a_run(monkeypatch):
    monkeypatch.setattr(repleniq, "ARCHIVE", ROOT / "unavailable-source-for-test.zip")
    app = AppTest.from_file(str(ROOT / "app.py")).run()
    assert not app.exception
    assert any("verified local source" in item.value for item in app.error)
    assert not app.button and not app.get("download_button")
