"""Shared pytest fixtures for desktop workbench tests (Qt imported lazily)."""

import json
import os

import pytest

from agentflow.demo import make_demo
from agentflow.samples import read_samples


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    return make_demo(tmp_path_factory.mktemp("desktop-screen") / "demo")


@pytest.fixture
def window(demo, tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6")
    from PySide6 import QtWidgets as W

    from agentflow.workbench import ScreenWindow

    app = W.QApplication.instance() or W.QApplication([])
    recipe = json.loads((demo / "workflow/recipe.json").read_text())
    path = tmp_path / "recipe.json"
    path.write_text(json.dumps(recipe))
    w = ScreenWindow(read_samples(demo / "workflow/samples.csv"), recipe, "live", path)
    w.show()
    app.processEvents()
    yield w
    w.discarding = True
    w.close()
    app.processEvents()
