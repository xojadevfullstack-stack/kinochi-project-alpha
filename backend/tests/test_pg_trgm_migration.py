"""Tests for pg_trgm GIN search indexes migration (y5b6c7d8e9f0)."""
import importlib.util
from pathlib import Path
from unittest.mock import MagicMock, patch

MIGRATION_PATH = (
    Path(__file__).resolve().parent.parent
    / "alembic"
    / "versions"
    / "y5b6c7d8e9f0_add_pg_trgm_search_indexes.py"
)
SEARCH_COLS = ("title", "original_title", "title_ru", "title_en", "search_aliases")
TABLES = ("movies", "series")


def _load_migration():
    spec = importlib.util.spec_from_file_location("mig_pg_trgm", MIGRATION_PATH)
    assert spec is not None and spec.loader is not None, f"Missing migration: {MIGRATION_PATH}"
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_pg_trgm_migration_revision_chain():
    mod = _load_migration()
    assert mod.revision == "y5b6c7d8e9f0"
    assert mod.down_revision == "x4a5b6c7d8e9"


def test_pg_trgm_migration_upgrade_and_downgrade_sql():
    mod = _load_migration()
    mock_op = MagicMock()
    with patch.object(mod, "op", mock_op):
        mod.upgrade()
        upgrade_sql = [call.args[0] for call in mock_op.execute.call_args_list]
        assert "CREATE EXTENSION IF NOT EXISTS pg_trgm" in upgrade_sql[0]
        for table in TABLES:
            for col in SEARCH_COLS:
                idx = f"ix_{table}_{col}_trgm"
                assert any(
                    f"CREATE INDEX IF NOT EXISTS {idx} ON {table} USING gin ({col} gin_trgm_ops)" in stmt
                    for stmt in upgrade_sql
                ), f"Missing GIN trigram index {idx}"

        mock_op.execute.reset_mock()
        mod.downgrade()
        downgrade_sql = [call.args[0] for call in mock_op.execute.call_args_list]
        for table in TABLES:
            for col in SEARCH_COLS:
                idx = f"ix_{table}_{col}_trgm"
                assert f"DROP INDEX IF EXISTS {idx}" in downgrade_sql
