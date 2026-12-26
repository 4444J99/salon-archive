"""Tests for the repository module.

These tests verify the SalonRepository can be instantiated and that its
methods exist. Live database tests are skipped unless DATABASE_URL is set.
"""

import os
from unittest import mock

import pytest
from sqlalchemy.dialects import postgresql

from salon_archive.repository import SalonRepository

# Skip live DB tests unless DATABASE_URL is in the environment
requires_db = pytest.mark.skipif(
    not os.environ.get("DATABASE_URL"),
    reason="DATABASE_URL not set — skipping live DB tests",
)


class TestSalonRepositoryInit:
    def test_creates_with_plain_url(self):
        repo = SalonRepository("postgresql+psycopg://localhost/test")
        assert repo._engine is not None

    def test_accepts_preconverted_psycopg_url(self):
        """Config now handles URL conversion; repository accepts pre-converted URLs."""
        repo = SalonRepository("postgresql+psycopg://localhost/test")
        url_str = str(repo._engine.url)
        assert "psycopg" in url_str

    def test_has_session_methods(self):
        repo = SalonRepository("postgresql+psycopg://localhost/test")
        assert callable(repo.add_session)
        assert callable(repo.get_session)
        assert callable(repo.list_sessions)
        assert callable(repo.search_by_topic)
        assert callable(repo.search_by_text)
        assert callable(repo.get_participants)
        assert callable(repo.get_segments)

    def test_has_taxonomy_methods(self):
        repo = SalonRepository("postgresql+psycopg://localhost/test")
        assert callable(repo.add_taxonomy_node)
        assert callable(repo.get_taxonomy_roots)
        assert callable(repo.search_taxonomy)

    def test_has_count_methods(self):
        repo = SalonRepository("postgresql+psycopg://localhost/test")
        assert callable(repo.count_sessions)
        assert callable(repo.count_taxonomy_nodes)


class TestSalonRepositoryQueries:
    """Verify generated SQL statements without requiring a live Postgres server."""

    @staticmethod
    def _capture_sql(call_fn) -> str:
        captured = []

        class FakeSession:
            def __init__(self, _engine):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

            def scalars(self, stmt):
                captured.append(stmt)
                return []

        with mock.patch("salon_archive.repository.Session", FakeSession):
            call_fn()

        assert len(captured) == 1
        compiled = captured[0].compile(
            dialect=postgresql.dialect(),
            compile_kwargs={"literal_binds": True},
        )
        return str(compiled)

    def test_get_participants_all(self):
        repo = SalonRepository("postgresql+psycopg://localhost/test")
        sql = self._capture_sql(lambda: repo.get_participants(7))
        where_clause = sql.split("WHERE", 1)[1]
        assert "salons.participants.session_id = 7" in where_clause
        assert "ORDER BY salons.participants.id" in where_clause
        assert "consent_given" not in where_clause

    def test_get_participants_consented_only(self):
        repo = SalonRepository("postgresql+psycopg://localhost/test")
        sql = self._capture_sql(lambda: repo.get_participants(7, consented_only=True))
        assert "salons.participants.session_id = 7" in sql
        assert "salons.participants.consent_given IS true" in sql
        assert "ORDER BY salons.participants.id" in sql

    def test_search_by_topic_respects_limit(self):
        repo = SalonRepository("postgresql+psycopg://localhost/test")
        sql_limited = self._capture_sql(lambda: repo.search_by_topic("i-theoria", limit=5))
        assert "ORDER BY salons.sessions.date DESC" in sql_limited
        assert "LIMIT 5" in sql_limited

        sql_unlimited = self._capture_sql(lambda: repo.search_by_topic("i-theoria"))
        assert "ORDER BY salons.sessions.date DESC" in sql_unlimited
        assert "LIMIT" not in sql_unlimited

    def test_search_by_text_respects_limit(self):
        repo = SalonRepository("postgresql+psycopg://localhost/test")
        sql_limited = self._capture_sql(lambda: repo.search_by_text("recursion", limit=3))
        assert "ORDER BY salons.sessions.date DESC" in sql_limited
        assert "LIMIT 3" in sql_limited

        sql_unlimited = self._capture_sql(lambda: repo.search_by_text("recursion"))
        assert "ORDER BY salons.sessions.date DESC" in sql_unlimited
        assert "LIMIT" not in sql_unlimited


@requires_db
class TestSalonRepositoryLive:
    """Live DB tests: run only when DATABASE_URL is set."""

    @pytest.fixture()
    def repo(self):
        return SalonRepository(os.environ["DATABASE_URL"])

    def test_count_sessions(self, repo):
        count = repo.count_sessions()
        assert isinstance(count, int)
        assert count >= 0

    def test_count_taxonomy_nodes(self, repo):
        count = repo.count_taxonomy_nodes()
        assert isinstance(count, int)
        assert count >= 0

    def test_list_sessions(self, repo):
        sessions = repo.list_sessions(limit=5)
        assert isinstance(sessions, list)

    def test_get_taxonomy_roots(self, repo):
        roots = repo.get_taxonomy_roots()
        assert isinstance(roots, list)
