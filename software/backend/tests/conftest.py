import pytest
from fastapi.testclient import TestClient

from app import config, main, robust
from app.state import State


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path / "measurements")
    (tmp_path / "measurements").mkdir()
    monkeypatch.setattr(robust, "CONFIG_FILE", tmp_path / "analysis_config.json")
    main.state = State()
    with TestClient(main.app) as c:
        yield c
    if main.state.recorder is not None:
        main.state.recorder.stop()
