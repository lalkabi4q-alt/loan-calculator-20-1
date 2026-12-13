import pytest
import db


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    path = tmp_path / "test.db"
    monkeypatch.setattr(db, "DB_NAME", str(path))
    db.init_db()
    yield path
    path.unlink(missing_ok=True)
