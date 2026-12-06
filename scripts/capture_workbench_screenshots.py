"""Render synthetic workbench screenshots for visual review (offscreen Qt)."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path


def capture_screenshots(out_dir: Path) -> list[Path]:
    """Capture synthetic demo workbench PNGs at standard desktop resolutions."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    os.environ.setdefault("MPLBACKEND", "Agg")
    from PySide6 import QtWidgets as W

    from agentflow.demo import make_demo
    from agentflow.samples import read_samples
    from agentflow.workbench import ScreenWindow

    out_dir.mkdir(parents=True, exist_ok=True)
    app = W.QApplication.instance() or W.QApplication([])
    saved: list[Path] = []
    with tempfile.TemporaryDirectory(prefix="agentflow-shots-") as tmp:
        demo = make_demo(Path(tmp) / "demo")
        recipe = json.loads((demo / "workflow/recipe.json").read_text())
        path = Path(tmp) / "recipe.json"
        path.write_text(json.dumps(recipe))
        records = read_samples(demo / "workflow/samples.csv")
        win = ScreenWindow(records, recipe, "live", path)
        win.show()
        try:
            for name, width, height, setup in [
                ("workbench_1440x900.png", 1440, 900, lambda: None),
                ("workbench_1280x760.png", 1280, 760, lambda: None),
                (
                    "workbench_display_compare.png",
                    1440,
                    900,
                    lambda: (
                        win.display_toggle.setChecked(True),
                        win.gallery_mode.setCurrentText("Compare samples"),
                    ),
                ),
                (
                    "workbench_quick_draw_split.png",
                    1440,
                    900,
                    lambda: (
                        win.display_toggle.setChecked(False),
                        win.gallery_mode.setCurrentText("All populations"),
                        win.start_quick_draw("split"),
                    ),
                ),
            ]:
                win.resize(width, height)
                setup()
                win.update_gallery()
                app.processEvents()
                target = out_dir / name
                win.grab().save(str(target))
                saved.append(target)
        finally:
            win.discarding = True
            win.close()
            app.processEvents()
    return saved


def main() -> int:
    parser = argparse.ArgumentParser(description="Capture synthetic workbench screenshots.")
    parser.add_argument("--out", required=True, help="Output directory for PNG screenshots")
    args = parser.parse_args()
    for path in capture_screenshots(Path(args.out)):
        print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
