"""Notes search by meaning: merged with word search, and harmless when the local model is absent."""
import importlib.util
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

from core import embed  # noqa: E402


def load(tmp_path, monkeypatch, fake):
    spec = importlib.util.spec_from_file_location("brain_sem", ROOT / "app" / "actions" / "second_brain.py")
    brain = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(brain)
    monkeypatch.setattr(brain, "FOLDERS", tmp_path / "folders.json")
    monkeypatch.setattr(brain, "INDEX", tmp_path / "index.db")
    monkeypatch.setattr(brain.embed, "embed", fake)
    monkeypatch.setattr(brain, "_learn_later", lambda: None)
    monkeypatch.setattr(brain.embed, "wake", lambda: True)
    notes = tmp_path / "notes"
    notes.mkdir()
    (notes / "car.md").write_text("The automobile needs new tyres before winter.", encoding="utf-8")
    (notes / "food.md").write_text("Buy rice and lentils on Friday.", encoding="utf-8")
    brain._save_folders([str(notes)])
    return brain


def topics(texts, kind="search_document", timeout=0):
    """A stand-in model that knows cars and vehicles mean the same thing."""
    groups = (("car", "vehicle", "automobile", "tyres"), ("rice", "lentils", "dinner", "eat"))
    rows = np.array([[sum(w in t.lower() for w in g) + 0.01 for g in groups] for t in texts], np.float32)
    return rows / np.linalg.norm(rows, axis=1, keepdims=True)


def test_finds_a_note_that_shares_no_words_with_the_question(tmp_path, monkeypatch):
    brain = load(tmp_path, monkeypatch, topics)
    brain.search("warm up")                               # reads the folder
    assert brain.learn() == 2 and brain.learn() == 0, "each piece is worked out once"
    total, hits = brain.search("what does my vehicle require?")
    assert total == 2 and Path(hits[0][0]).name == "car.md"


def test_without_the_local_model_word_search_still_works(tmp_path, monkeypatch):
    brain = load(tmp_path, monkeypatch, lambda *a, **k: None)
    total, hits = brain.search("lentils")
    assert brain.learn() == 0 and Path(hits[0][0]).name == "food.md"


def test_text_is_never_sent_anywhere_but_this_pc(monkeypatch):
    monkeypatch.setattr(embed, "URL", "http://example.com:11434")
    assert embed.embed(["secret note"]) is None
