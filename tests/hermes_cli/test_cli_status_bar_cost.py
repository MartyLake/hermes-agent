"""The classic CLI status bar shows the session cost read from the session row in state.db.

The CLI runs no agent of its own (GatewayAgent) and the usage frames carry no cost, so the bar reads
``estimated_cost_usd`` / ``actual_cost_usd`` from the row the gateway updates after each API call.
"""

import threading
from datetime import datetime, timedelta
from types import SimpleNamespace

from cli import HermesCLI
from hermes_cli.cli_status_bar_mixin import _cost_label_from_row


def _make_cli(rows: dict, review_usd=None):
    cli_obj = HermesCLI.__new__(HermesCLI)
    cli_obj.model = "anthropic/claude-sonnet-4-20250514"
    cli_obj.session_start = datetime.now() - timedelta(minutes=14, seconds=32)
    cli_obj.conversation_history = [{"role": "user", "content": "hi"}]
    cli_obj.agent = None
    cli_obj.session_id = "session-1"
    cli_obj._status_bar_plugin_refresh_lock = threading.Lock()
    cli_obj._status_bar_plugin_refresh_running = False
    cli_obj._status_bar_plugin_refresh_thread = None
    aux = {} if review_usd is None else {"background_review": SimpleNamespace(estimated_cost_usd=review_usd)}
    cli_obj._session_db = SimpleNamespace(
        get_session=lambda sid: rows.get(sid),
        get_session_title=lambda sid: None,
        get_compression_tip=lambda sid: None,
        persistence=SimpleNamespace(usage=SimpleNamespace(auxiliary_usage_by_task=lambda sid: aux)),
    )
    return cli_obj


def test_estimated_cost_shows_with_tilde():
    row = {"estimated_cost_usd": 3.7947, "actual_cost_usd": None, "cost_status": "estimated"}
    assert _cost_label_from_row(row) == "~$3.79"


def test_billed_cost_drops_the_tilde():
    row = {"estimated_cost_usd": 1.0, "actual_cost_usd": 1.25, "cost_status": "actual"}
    assert _cost_label_from_row(row) == "$1.25"


def test_no_cost_gives_no_label():
    for row in (None, {}, {"estimated_cost_usd": None}, {"estimated_cost_usd": 0.0},
                {"estimated_cost_usd": float("nan")}, {"estimated_cost_usd": -1.0}):
        assert _cost_label_from_row(row) == ""


def test_snapshot_reads_the_cost_of_the_session_row():
    cli_obj = _make_cli({"session-1": {"estimated_cost_usd": 0.5, "cost_status": "estimated"}})

    assert cli_obj._get_status_bar_snapshot()["session_cost_label"] == "~$0.50"


def test_cost_is_polled_once_per_interval():
    calls = []
    cli_obj = _make_cli({})
    cli_obj._session_db.get_session = lambda sid: calls.append(sid) or {"estimated_cost_usd": 2.0}

    cli_obj._get_status_bar_session_cost_label()
    cli_obj._get_status_bar_session_cost_label()

    assert calls == ["session-1"]


def test_a_failing_read_leaves_the_bar_without_cost():
    cli_obj = _make_cli({})

    def broken(sid):
        raise RuntimeError("database is locked")

    cli_obj._session_db.get_session = broken

    assert cli_obj._get_status_bar_session_cost_label() == ""


def test_wide_bar_shows_a_placeholder_while_the_row_has_no_cost():
    cli_obj = _make_cli({})

    assert "~$??.??" in cli_obj._build_status_bar_text(width=100)


def test_wide_bar_shows_the_cost_and_the_field_list_can_hide_it():
    cli_obj = _make_cli({"session-1": {"estimated_cost_usd": 3.79, "cost_status": "estimated"}})

    assert "~$3.79" in cli_obj._build_status_bar_text(width=100)

    cli_obj._status_bar_cost_checked_at = 0.0
    cli_obj._get_status_bar_field_set = lambda: {"model", "duration"}

    assert "~$3.79" not in cli_obj._build_status_bar_text(width=100)


def test_review_cost_comes_from_the_background_review_usage():
    cli_obj = _make_cli({"session-1": {"estimated_cost_usd": 6.25}}, review_usd=1.426)

    snapshot = cli_obj._get_status_bar_snapshot()

    assert snapshot["session_cost_label"] == "~$6.25"
    assert snapshot["review_cost_label"] == "~$1.43"


def test_wide_bar_shows_the_review_cost_beside_the_session_cost():
    cli_obj = _make_cli({"session-1": {"estimated_cost_usd": 6.25}}, review_usd=1.426)

    text = cli_obj._build_status_bar_text(width=120)

    assert "~$6.25" in text
    assert "review ~$1.43" in text


def test_no_review_yet_shows_a_zero_review_cost():
    cli_obj = _make_cli({"session-1": {"estimated_cost_usd": 0.5}})

    assert "review $0.00" in cli_obj._build_status_bar_text(width=120)


def test_a_failing_review_read_keeps_the_session_cost():
    cli_obj = _make_cli({"session-1": {"estimated_cost_usd": 0.5}})

    def broken(sid):
        raise RuntimeError("database is locked")

    cli_obj._session_db.persistence.usage.auxiliary_usage_by_task = broken

    assert cli_obj._refresh_status_bar_cost_labels() == ("~$0.50", "")
    cli_obj._status_bar_cost_checked_at = 0.0
    assert "review" not in cli_obj._build_status_bar_text(width=120)


def test_the_field_list_can_hide_the_review_cost():
    cli_obj = _make_cli({"session-1": {"estimated_cost_usd": 6.25}}, review_usd=1.426)
    cli_obj._get_status_bar_field_set = lambda: {"model", "duration", "cost"}

    text = cli_obj._build_status_bar_text(width=120)

    assert "~$6.25" in text
    assert "review" not in text
