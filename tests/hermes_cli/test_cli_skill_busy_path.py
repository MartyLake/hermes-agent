"""Classic-CLI mid-run ``/<skill>`` dispatch.

Typed while the agent was busy, a skill command went into ``_pending_input``
like any slash command, and ``process_loop`` is blocked inside ``self.chat()``
for the whole run, so the skill only loaded as a new turn after the foreground
turn. The inline dispatch loads it on the UI thread and routes its invocation
message through ``busy_input_mode`` like typed text (steer by default).

The tests exercise the detector and the routing without a prompt_toolkit app,
mirroring tests/hermes_cli/test_cli_background_busy_path.py.
"""

from __future__ import annotations

import queue

import pytest


def _make_cli():
    """Bare HermesCLI (no __init__): only the attributes the tests set exist."""
    from cli import HermesCLI

    cli = HermesCLI.__new__(HermesCLI)
    cli.config = {}
    return cli


@pytest.fixture
def skill_catalog(monkeypatch):
    import cli as cli_module
    from hermes_cli import gateway_plugin_commands

    monkeypatch.setattr(cli_module, "_session_skill_commands", lambda _cli: {"/demo": {"name": "demo"}})
    monkeypatch.setattr(cli_module, "get_skill_bundles", lambda: {"/pack": {"name": "pack"}})
    monkeypatch.setattr(cli_module, "_get_plugin_cmd_handler_names", lambda: {"plugged"})
    monkeypatch.setattr(gateway_plugin_commands, "lookup", lambda _cli, _bare: None)


class TestSkillInlineDetector:

    def test_detects_skill_and_bundle_while_running(self, skill_catalog):
        cli = _make_cli()
        cli._agent_running = True
        assert cli._should_handle_skill_command_inline("/demo do work") is True
        assert cli._should_handle_skill_command_inline("/DEMO") is True
        assert cli._should_handle_skill_command_inline("/pack do work") is True

    def test_ignores_skill_when_agent_idle(self, skill_catalog):
        cli = _make_cli()
        cli._agent_running = False
        assert cli._should_handle_skill_command_inline("/demo do work") is False

    def test_ignores_unknown_and_builtin_commands(self, skill_catalog):
        cli = _make_cli()
        cli._agent_running = True
        assert cli._should_handle_skill_command_inline("/unknown") is False
        assert cli._should_handle_skill_command_inline("/help") is False
        assert cli._should_handle_skill_command_inline("demo without slash") is False

    def test_ignores_quick_and_plugin_commands(self, skill_catalog, monkeypatch):
        import cli as cli_module

        cli = _make_cli()
        cli._agent_running = True
        cli.config = {"quick_commands": {"demo": {"type": "exec", "command": "true"}}}
        assert cli._should_handle_skill_command_inline("/demo") is False
        monkeypatch.setattr(cli_module, "_session_skill_commands", lambda _cli: {"/plugged": {}})
        cli.config = {}
        assert cli._should_handle_skill_command_inline("/plugged") is False

    def test_ignores_skill_with_attached_images(self, skill_catalog):
        cli = _make_cli()
        cli._agent_running = True
        assert cli._should_handle_skill_command_inline("/demo look", has_images=True) is False


class TestSkillMessageRouting:

    def test_running_turn_routes_message_through_busy_input_mode(self):
        cli = _make_cli()
        cli._agent_running = True
        cli._pending_input = queue.Queue()
        routed = []
        cli._tui_enter_while_busy = lambda text, images, payload: routed.append((text, images, payload))
        cli._queue_skill_message("skill message")
        assert routed == [("skill message", [], "skill message")]
        assert cli._pending_input.empty()

    def test_idle_session_queues_message_for_the_process_loop(self):
        cli = _make_cli()
        cli._agent_running = False
        cli._pending_input = queue.Queue()
        cli._queue_skill_message("skill message")
        assert cli._pending_input.get_nowait() == "skill message"
