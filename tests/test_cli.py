"""Tests for the salon Click CLI commands."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest import mock

from click.testing import CliRunner

from salon_archive.__main__ import cli


class _FakeRepository:
    """In-memory stub for SalonRepository used by CLI tests."""

    last_instance: _FakeRepository | None = None

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.calls: list[tuple] = []
        self.sessions = {
            1: SimpleNamespace(
                id=1,
                title="Recursive Systems as Creative Practice",
                date="2026-02-20",
                format="deep_dive",
                facilitator="4444J99",
                notes="Notes about recursion.",
                organ_tags=["i-theoria", "i-recursive-systems"],
            ),
        }
        self.participants = {
            1: [
                SimpleNamespace(name="4444J99", role="facilitator", consent_given=True),
                SimpleNamespace(name="Participant A", role="participant", consent_given=True),
                SimpleNamespace(name="Private Guest", role="participant", consent_given=False),
            ]
        }
        self.segments = {
            1: [
                SimpleNamespace(
                    speaker="4444J99",
                    text="Opening remarks.",
                    start_seconds=0.0,
                    end_seconds=15.0,
                    confidence=0.95,
                ),
            ]
        }
        _FakeRepository.last_instance = self

    def get_session(self, session_id: int):
        self.calls.append(("get_session", session_id))
        return self.sessions.get(session_id)

    def get_participants(self, session_id: int, *, consented_only: bool = False):
        self.calls.append(("get_participants", session_id, consented_only))
        rows = self.participants.get(session_id, [])
        if consented_only:
            return [p for p in rows if p.consent_given]
        return list(rows)

    def get_segments(self, session_id: int):
        self.calls.append(("get_segments", session_id))
        return list(self.segments.get(session_id, []))

    def search_by_topic(self, topic: str, limit: int | None = None):
        self.calls.append(("search_by_topic", topic, limit))
        rows = [s for s in self.sessions.values() if topic in s.organ_tags]
        return rows[:limit] if limit is not None else rows

    def search_by_text(self, query: str, limit: int | None = None):
        self.calls.append(("search_by_text", query, limit))
        q = query.lower()
        rows = [s for s in self.sessions.values() if q in s.title.lower() or q in s.notes.lower()]
        return rows[:limit] if limit is not None else rows

    def list_sessions(self, limit: int = 20):
        self.calls.append(("list_sessions", limit))
        return list(self.sessions.values())[:limit]

    def count_sessions(self) -> int:
        self.calls.append(("count_sessions",))
        return len(self.sessions)

    def count_taxonomy_nodes(self) -> int:
        self.calls.append(("count_taxonomy_nodes",))
        return 4


def _invoke(args: list[str], db_url: str | None = "postgresql://localhost/test"):
    runner = CliRunner()
    env = {"DATABASE_URL": db_url} if db_url is not None else {}
    with (
        mock.patch.dict("os.environ", env, clear=True),
        mock.patch("salon_archive.repository.SalonRepository", _FakeRepository),
    ):
        return runner.invoke(cli, args)


class TestExportCommand:
    def test_export_json_includes_only_consented_participants(self):
        result = _invoke(["export", "--session-id", "1", "--format", "json"])
        assert result.exit_code == 0, result.output
        payload = json.loads(result.output)
        assert payload["participants"] == [
            {"name": "4444J99", "role": "facilitator"},
            {"name": "Participant A", "role": "participant"},
        ]
        assert len(payload["segments"]) == 1
        assert _FakeRepository.last_instance is not None
        assert ("get_participants", 1, True) in _FakeRepository.last_instance.calls

    def test_export_markdown_includes_only_consented_participants(self):
        result = _invoke(["export", "--session-id", "1", "--format", "markdown"])
        assert result.exit_code == 0, result.output
        assert "## Participants" in result.output
        assert "- 4444J99 (facilitator)" in result.output
        assert "- Participant A (participant)" in result.output
        assert "Private Guest" not in result.output

    def test_export_missing_session_exits_nonzero(self):
        result = _invoke(["export", "--session-id", "999"])
        assert result.exit_code == 1
        assert "Session 999 not found." in result.output


class TestSearchCommand:
    def test_search_topic_passes_limit(self):
        result = _invoke(["search", "--topic", "recursion", "--limit", "5"])
        assert result.exit_code == 0, result.output
        assert "Recursive Systems as Creative Practice" in result.output
        assert _FakeRepository.last_instance is not None
        assert ("search_by_text", "recursion", 5) in _FakeRepository.last_instance.calls

    def test_search_exact_tag_passes_limit(self):
        result = _invoke(["search", "--exact-tag", "i-theoria", "--limit", "3"])
        assert result.exit_code == 0, result.output
        assert "1 session(s) found." in result.output
        assert _FakeRepository.last_instance is not None
        assert ("search_by_topic", "i-theoria", 3) in _FakeRepository.last_instance.calls

    def test_search_default_lists_with_limit(self):
        result = _invoke(["search", "--limit", "4"])
        assert result.exit_code == 0, result.output
        assert _FakeRepository.last_instance is not None
        assert ("list_sessions", 4) in _FakeRepository.last_instance.calls

    def test_search_rejects_both_topic_and_exact_tag(self):
        result = _invoke(["search", "--topic", "recursion", "--exact-tag", "i-theoria"])
        assert result.exit_code == 2
        assert "Pass either --topic or --exact-tag, not both." in result.output

    def test_search_rejects_both_even_when_empty(self):
        result = _invoke(["search", "--topic", "", "--exact-tag", "i-theoria"])
        assert result.exit_code == 2
        assert "Pass either --topic or --exact-tag, not both." in result.output

    def test_search_rejects_nonpositive_limit(self):
        result = _invoke(["search", "--limit", "0"])
        assert result.exit_code == 2


class TestOtherCommands:
    def test_stats_prints_counts(self):
        result = _invoke(["stats"])
        assert result.exit_code == 0, result.output
        assert "Sessions:       1" in result.output
        assert "Taxonomy nodes: 4" in result.output

    def test_stats_without_database_url_exits_nonzero(self):
        result = _invoke(["stats"], db_url=None)
        assert result.exit_code == 1
        assert "DATABASE_URL" in result.output

    def test_ingest_mock_backend(self):
        result = _invoke(["ingest", "--audio", "/tmp/session.wav", "--session-id", "S01"])
        assert result.exit_code == 0, result.output
        assert "Ingested session S01: 6 segment(s)" in result.output
        assert "Status: completed" in result.output
