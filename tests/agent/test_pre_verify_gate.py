"""The ``pre_verify`` stop gate fires at every text stop, edited or not."""

from types import SimpleNamespace
from unittest.mock import patch

from agent.turn_stop_gates import _pre_verify_nudge


def _agent(paths):
    return SimpleNamespace(
        _turn_file_mutation_paths=set(paths), session_id="s1", platform="cli",
        model="test/model", _resolved_is_coding=False,
    )


def _nudge(agent, attempt=0):
    calls = []

    def continue_message(**kwargs):
        calls.append(kwargs)
        return "finish the announced work"

    with (
        patch("hermes_cli.lifecycle.has_hook", side_effect=lambda name: name == "pre_verify"),
        patch("hermes_cli.plugins.get_pre_verify_continue_message", side_effect=continue_message),
        patch("agent.verify_hooks.max_verify_nudges", return_value=3),
    ):
        return _pre_verify_nudge(agent, "Je relancerai le build.", attempt), calls


def test_fires_when_the_turn_edited_nothing():
    message, calls = _nudge(_agent([]))
    assert message == "finish the announced work"
    assert calls[0]["changed_paths"] == []
    assert calls[0]["final_response"] == "Je relancerai le build."


def test_passes_the_edited_paths():
    _message, calls = _nudge(_agent(["b.py", "a.py"]))
    assert calls[0]["changed_paths"] == ["a.py", "b.py"]


def test_stops_at_the_nudge_cap():
    message, calls = _nudge(_agent([]), attempt=3)
    assert message is None
    assert calls == []
