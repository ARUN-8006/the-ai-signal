import sys

import pytest

from ai_signal import cli


def run_cli(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["ai-signal", *argv])
    cli.main()


@pytest.mark.parametrize(
    "command,collector_name,database",
    [
        ("collect-jobs", "collect_jobs", "temp/jobs.db"),
        ("collect-news", "collect_news", "temp/news.db"),
    ],
)
def test_collection_command_passes_explicit_database(
    monkeypatch, command, collector_name, database
):
    calls = []

    async def fake_collector(**kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(cli, collector_name, fake_collector)

    run_cli(monkeypatch, [command, "--database", database])

    assert calls == [{"database_path": database}]


@pytest.mark.parametrize(
    "command,collector_name",
    [
        ("collect-jobs", "collect_jobs"),
        ("collect-news", "collect_news"),
    ],
)
def test_collection_command_uses_configured_database_by_default(
    monkeypatch, command, collector_name
):
    calls = []

    async def fake_collector(**kwargs):
        calls.append(kwargs)

    monkeypatch.setattr(cli, collector_name, fake_collector)

    run_cli(monkeypatch, [command])

    assert calls == [{"database_path": None}]


def test_help_includes_new_and_existing_commands(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["ai-signal", "--help"])

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 0

    output = capsys.readouterr().out

    expected_commands = [
        "init-db",
        "collect-arxiv",
        "collect-startups",
        "collect-products",
        "enrich-github",
        "export",
        "collect-jobs",
        "collect-news",
    ]

    for command in expected_commands:
        assert command in output


def test_invalid_command_exits_with_code_2(monkeypatch):
    monkeypatch.setattr(
        sys, "argv", ["ai-signal", "invalid-command"]
    )

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 2


@pytest.mark.parametrize("command", ["collect-jobs", "collect-news"])
def test_database_option_requires_value(monkeypatch, command):
    monkeypatch.setattr(
        sys, "argv", ["ai-signal", command, "--database"]
    )

    with pytest.raises(SystemExit) as exc:
        cli.main()

    assert exc.value.code == 2
