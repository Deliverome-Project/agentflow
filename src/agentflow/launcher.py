"""Optional desktop entry point for opening analyses or importing FCS files."""

import json
from pathlib import Path

from PySide6 import QtCore, QtGui
from PySide6 import QtWidgets as W

from .desktop import button, label
from .engine import load_recipe
from .projects import create_project
from .samples import SampleSession, read_samples
from .theme import ASSETS, desktop_style
from .workbench import ScreenWindow

RECIPE_CANDIDATES = (
    "gates.yaml",
    "gates.yml",
    "gates.json",
    "recipe.yaml",
    "recipe.yml",
    "recipe.json",
)
RECENT_FILE = Path.home() / ".config" / "agentflow" / "recent.json"


def _load_recent(path=RECENT_FILE):
    try:
        entries = json.loads(Path(path).read_text())
        if not isinstance(entries, list):
            return []
        return [
            e
            for e in entries
            if isinstance(e, dict)
            and e.get("recipe")
            and e.get("samples")
            and Path(e["recipe"]).is_file()
            and Path(e["samples"]).is_file()
        ][:8]
    except (OSError, ValueError, TypeError):
        return []


def _record_recent(recipe, samples, path=RECENT_FILE):
    try:
        entry = {"recipe": str(Path(recipe).resolve()), "samples": str(Path(samples).resolve())}
        existing = [e for e in _load_recent(path) if e != entry]
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps([entry, *existing][:8], indent=2))
    except OSError:
        pass


class Launcher(W.QDialog):
    def __init__(self, recent_path=RECENT_FILE):
        super().__init__()
        self.selection = None
        self.recent_path = Path(recent_path)
        self.setWindowTitle("Agentflow · Open an analysis")
        self.resize(680, 460)
        self.setStyleSheet(desktop_style())
        layout = W.QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(10)
        layout.addWidget(label("agentflow", "brand_large"))
        layout.addWidget(label("An experiment, clearly understood.", "title"))
        layout.addWidget(
            label("Review populations, compare samples, and save a reproducible analysis.", "muted")
        )
        layout.addSpacing(4)
        layout.addWidget(button("Continue an experiment  ·  Open analysis folder…", self.open_folder, True))
        layout.addWidget(button("Choose recipe and sample sheet…", self.open_files))
        layout.addWidget(button("Start an experiment  ·  Import FCS files…", self.import_files))
        recent = _load_recent(self.recent_path)
        self.recent_list = W.QListWidget()
        self.recent_list.setMaximumHeight(130)
        self.recent_list.itemActivated.connect(self._open_recent_item)
        if recent:
            layout.addSpacing(6)
            layout.addWidget(label("RECENT ANALYSES", "eyebrow"))
            for entry in recent:
                recipe_path = Path(entry["recipe"])
                item = W.QListWidgetItem(f"{recipe_path.parent.name}  ·  {recipe_path.name}")
                item.setToolTip(f"Recipe: {entry['recipe']}\nSamples: {entry['samples']}")
                item.setData(QtCore.Qt.UserRole, entry)
                self.recent_list.addItem(item)
            layout.addWidget(self.recent_list)
        self.status = label(
            "Choose a folder with gates.yaml or recipe.json and samples.csv. FCS inputs stay unchanged.",
            "muted",
        )
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

    def _open_recent_item(self, item):
        entry = item.data(QtCore.Qt.UserRole)
        if entry:
            self.select(entry["recipe"], entry["samples"])

    def select(self, recipe, samples):
        try:
            loaded = load_recipe(recipe)
            records = read_samples(samples)
            for record in records:
                if not Path(record["fcs_path"]).is_file():
                    raise ValueError(
                        f"Missing FCS file: {record['fcs_path']}. Update its path in the sample sheet."
                    )
            SampleSession(records).get(records[0], loaded)
            self.selection = (Path(recipe), records)
            _record_recent(recipe, samples, self.recent_path)
            self.accept()
        except (OSError, ValueError, KeyError, TypeError) as error:
            self.status.setText(f"Cannot open: {error}")

    def open_folder(self):
        folder = W.QFileDialog.getExistingDirectory(self, "Open analysis folder")
        if folder:
            root = Path(folder)
            found = [root / name for name in RECIPE_CANDIDATES if (root / name).is_file()]
            if len(found) != 1:
                self.status.setText(
                    "Choose recipe and sample sheet to select the intended recipe; this folder has multiple recipes or none."
                )
                return
            self.select(found[0], root / "samples.csv")

    def open_files(self):
        recipe, _ = W.QFileDialog.getOpenFileName(self, "Choose recipe", "", "Recipes (*.json *.yaml *.yml)")
        if not recipe:
            return
        samples, _ = W.QFileDialog.getOpenFileName(
            self, "Choose sample sheet", str(Path(recipe).parent), "CSV (*.csv)"
        )
        if samples:
            self.select(recipe, samples)

    def import_files(self):
        files, _ = W.QFileDialog.getOpenFileNames(self, "Select FCS samples", "", "FCS (*.fcs *.FCS)")
        if not files:
            return
        parent = W.QFileDialog.getExistingDirectory(self, "Choose where to create the analysis folder")
        if not parent:
            return
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Create analysis")
        form = W.QFormLayout(dialog)
        name = W.QLineEdit("flow-analysis")
        compensation = W.QComboBox()
        compensation.addItems(
            ["Choose compensation…", "Use each file's embedded matrix", "Explicitly uncompensated"]
        )
        example = W.QCheckBox("DUMMY / EXAMPLE data")
        template_state = {"path": None}
        template_row = W.QHBoxLayout()
        template_label = label("Default scatter / singlets", "muted")
        template_row.addWidget(template_label, 1)

        def pick_template():
            chosen, _ = W.QFileDialog.getOpenFileName(
                dialog, "Choose starting gate recipe", parent, "Recipes (*.yaml *.yml *.json)"
            )
            if chosen:
                template_state["path"] = chosen
                template_label.setText(Path(chosen).name)

        def clear_template():
            template_state["path"] = None
            template_label.setText("Default scatter / singlets")

        template_row.addWidget(button("Choose recipe…", pick_template))
        template_row.addWidget(button("Clear", clear_template))
        form.addRow("New folder name", name)
        form.addRow("Compensation", compensation)
        form.addRow("Starting gates", template_row)
        form.addRow(example)
        info = label(
            "Draft gates will be created unreviewed. Assign or review gates after opening.",
            "muted",
        )
        info.setWordWrap(True)
        form.addRow(info)

        def create():
            try:
                if (
                    not name.text().strip()
                    or Path(name.text()).name != name.text()
                    or name.text() in {".", ".."}
                ):
                    raise ValueError("Enter a single new folder name")
                if compensation.currentIndex() == 0:
                    raise ValueError("Choose how compensation should be handled")
                result = create_project(
                    files,
                    Path(parent) / name.text(),
                    "fcs" if compensation.currentIndex() == 1 else "none",
                    example.isChecked(),
                    template_recipe=template_state["path"],
                )
                dialog.accept()
                self.select(result / "recipe.json", result / "samples.csv")
            except (ValueError, OSError, KeyError, TypeError) as error:
                info.setText(str(error))

        form.addRow(button("Create & open", create, True))
        dialog.exec()


def run_launcher():
    app = W.QApplication.instance() or W.QApplication([])
    for path in ASSETS.glob("*.ttf"):
        QtGui.QFontDatabase.addApplicationFont(str(path))
    launcher = Launcher()
    if launcher.exec() != W.QDialog.Accepted:
        return 2
    path, records = launcher.selection
    recipe = load_recipe(path)
    window = ScreenWindow(records, recipe, None, path)
    window.show()
    app.exec()
    return 0
