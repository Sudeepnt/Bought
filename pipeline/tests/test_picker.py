"""The AI picker: candidates zip, answer checks, applying (pipeline/editorial/picker.py)."""
import io
import json
import sqlite3
import zipfile
from datetime import datetime, timezone

import pytest

from pipeline import config, desk as dk
from pipeline.editorial import picker

pytestmark = pytest.mark.skipif(not (dk.data_dir() / "news.db").exists(), reason="needs a fetched news.db")


@pytest.fixture
def world(tmp_path, monkeypatch):
    import shutil
    for n in ("news.db", "desk.db"):
        shutil.copy(dk.data_dir() / n, tmp_path / n)
    desk = dk.connect(tmp_path / "desk.db")
    news = sqlite3.connect(tmp_path / "news.db")
    news.row_factory = sqlite3.Row
    now = datetime.now(timezone.utc)
    return news, desk, config.load_config(), dk.working_date(desk, now), now


def test_picker_round_trip(world):
    news, desk, cfg, date, now = world
    name, data = picker.bundle(news, desk, cfg, date)
    c = json.loads(zipfile.ZipFile(io.BytesIO(data)).read("candidates.json"))
    assert name.endswith(f"{date}.zip") and len(c["stories"]) <= 100
    ids = [s["id"] for s in c["stories"][:3]]
    for bad in ({"final": ids + ["nope"]}, {"final": ids, "video": ["x"]}, {"final": ids + ids}, {"final": []}):
        with pytest.raises(ValueError):
            picker.apply(news, desk, cfg, date, json.dumps(bad), now)
    assert dk.stage(desk, date) == "review"                      # a refused answer changes nothing
    final, video = picker.apply(news, desk, cfg, date, "Here:\n```json\n" + json.dumps({"final": ids, "video": ids[:1]}) + "\n```", now)
    assert final and dk.stage(desk, date) == "finalized" and video == ids[:1]
