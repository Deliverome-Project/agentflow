"""Automated visual-layout and font-glyph health checks for the desktop workbench."""

import os
import warnings

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6 import QtWidgets as W


def _assert_axes_inside_canvas(figure, canvas, tol=2.0):
    canvas.draw()
    renderer = canvas.get_renderer()
    width = figure.bbox.width
    height = figure.bbox.height
    for ax in figure.axes:
        if not ax.get_visible():
            continue
        bbox = ax.get_tightbbox(renderer)
        if bbox is None:
            continue
        assert bbox.x0 >= -tol, f"Left clip ({bbox.x0:.1f} < -{tol}) on axes {ax.get_title()!r}"
        assert bbox.y0 >= -tol, f"Bottom clip ({bbox.y0:.1f} < -{tol}) on axes {ax.get_title()!r}"
        assert bbox.x1 <= width + tol, f"Right clip ({bbox.x1:.1f} > {width + tol:.1f}) on {ax.get_title()!r}"
        assert bbox.y1 <= height + tol, f"Top clip ({bbox.y1:.1f} > {height + tol:.1f}) on {ax.get_title()!r}"


def test_workbench_zero_missing_glyph_warnings_and_clean_layout(window):
    app = W.QApplication.instance()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", UserWarning)
        for width, height in [(1440, 900), (1280, 760)]:
            window.resize(width, height)
            window.gallery_mode.setCurrentText("All populations")
            window.update_gallery()
            app.processEvents()
            _assert_axes_inside_canvas(window.figure, window.canvas)
            _assert_axes_inside_canvas(window.gallery_figure, window.gallery_canvas)
            assert window.save_button.isVisible()
            assert window.draw_button.isVisible()
            assert window.gates.isVisible()

            window.display_toggle.setChecked(True)
            window.gallery_mode.setCurrentText("Compare samples")
            window.update_gallery()
            app.processEvents()
            _assert_axes_inside_canvas(window.gallery_figure, window.gallery_canvas)
            window.display_toggle.setChecked(False)

        window.start_quick_draw("split")
        app.processEvents()
        _assert_axes_inside_canvas(window.figure, window.canvas)
        window.cancel_quick_draw()
        app.processEvents()

    glyph_warnings = [
        str(item.message) for item in caught if "missing from font" in str(item.message).lower()
    ]
    assert not glyph_warnings, f"Unexpected missing-glyph warnings: {glyph_warnings}"
