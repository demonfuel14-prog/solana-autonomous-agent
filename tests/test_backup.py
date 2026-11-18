import pytest

from solana_agent.backup import create_backup, inspect_database, restore_backup
from solana_agent.config import Settings
from solana_agent.journal import Journal
from solana_agent.paper import PaperBroker


def populated_database(path):
    settings = Settings(database_path=path)
    journal = Journal(path)
    journal.save_account_state(PaperBroker(settings).export_state())
    journal.close()


def test_backup_verify_and_restore_round_trip(tmp_path):
    original = tmp_path / "agent.sqlite3"
    backup = tmp_path / "backups" / "agent.sqlite3"
    restored = tmp_path / "restored.sqlite3"
    populated_database(original)

    created = create_backup(original, backup)
    assert created["backup_created"] is True
    assert created["integrity"] == "ok"
    assert inspect_database(backup)["account_state_present"] is True

    result = restore_backup(backup, restored)
    assert result["restored"] is True
    assert inspect_database(restored)["integrity"] == "ok"


def test_backup_refuses_same_path_and_existing_destination(tmp_path):
    source = tmp_path / "agent.sqlite3"
    existing = tmp_path / "existing.sqlite3"
    populated_database(source)
    populated_database(existing)
    with pytest.raises(ValueError):
        create_backup(source, source)
    with pytest.raises(FileExistsError):
        create_backup(source, existing)


def test_restore_requires_replace_for_existing_target_and_sidecars_are_refused(tmp_path):
    source = tmp_path / "backup.sqlite3"
    target = tmp_path / "target.sqlite3"
    populated_database(source)
    populated_database(target)
    with pytest.raises(FileExistsError):
        restore_backup(source, target)
    (tmp_path / "target.sqlite3-wal").write_bytes(b"")
    with pytest.raises(RuntimeError, match="sidecar"):
        restore_backup(source, target, replace=True)


def test_database_verification_rejects_corrupt_file(tmp_path):
    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"not a sqlite database")
    with pytest.raises(RuntimeError):
        inspect_database(corrupt)
