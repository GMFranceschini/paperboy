"""The one-time pickup of files Loki left behind, before the 0.2.0 rename.

data/ is not in git, so an upgrade brings new code to an old data directory.
If these stop working, an existing install looks like a fresh one: an empty
database beside a full one nobody reads.
"""

import pytest

from paperboi import paths


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    """Point the path module at an empty data directory."""
    logs = tmp_path / "logs"
    logs.mkdir()
    monkeypatch.setattr("paperboi.paths.DATA_DIR", tmp_path)
    monkeypatch.setattr("paperboi.paths.LOG_DIR", logs)
    monkeypatch.setattr("paperboi.paths.DB_FILE", tmp_path / "paperboi.db")
    monkeypatch.setattr("paperboi.paths.OLD_DB_FILE", tmp_path / "loki.db")
    return tmp_path


def test_the_old_database_is_adopted(data_dir):
    (data_dir / "loki.db").write_bytes(b"sqlite")

    moved = paths.adopt_old_names()

    assert moved == [data_dir / "paperboi.db"]
    assert (data_dir / "paperboi.db").read_bytes() == b"sqlite"
    assert not (data_dir / "loki.db").exists()


def test_the_wal_and_shm_files_move_with_it(data_dir):
    # WAL mode leaves these beside the database. SQLite finds them by the
    # database's name, so one left behind strands uncheckpointed writes.
    (data_dir / "loki.db").write_bytes(b"sqlite")
    (data_dir / "loki.db-wal").write_bytes(b"wal")
    (data_dir / "loki.db-shm").write_bytes(b"shm")

    paths.adopt_old_names()

    assert (data_dir / "paperboi.db-wal").read_bytes() == b"wal"
    assert (data_dir / "paperboi.db-shm").read_bytes() == b"shm"
    assert not list(data_dir.glob("loki.db*"))


def test_a_database_under_the_new_name_is_never_overwritten(data_dir):
    (data_dir / "loki.db").write_bytes(b"old")
    (data_dir / "paperboi.db").write_bytes(b"current")

    assert paths.adopt_old_names() == []
    assert (data_dir / "paperboi.db").read_bytes() == b"current"
    assert (data_dir / "loki.db").read_bytes() == b"old"


def test_the_old_log_is_adopted(data_dir):
    (data_dir / "logs" / "loki.log").write_text("a fetch\n")

    moved = paths.adopt_old_names()

    assert moved == [data_dir / "logs" / "paperboi.log"]
    assert (data_dir / "logs" / "paperboi.log").read_text() == "a fetch\n"


def test_a_clean_data_directory_is_left_alone(data_dir):
    assert paths.adopt_old_names() == []
    assert list(data_dir.iterdir()) == [data_dir / "logs"]
