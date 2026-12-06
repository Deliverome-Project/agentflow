"""Fast dialogs for jumping across large sample sheets and anchoring thresholds to controls."""

import copy

import numpy as np
from PySide6 import QtCore
from PySide6 import QtWidgets as W

from .channel_names import channel_label
from .desktop_chrome import button, label
from .engine import make_transform, prepare
from .workflow import control_threshold, default_transform


def _sample_summary_line(record):
    parts = [record["sample_id"]]
    if record.get("plate"):
        parts.append(str(record["plate"]))
    if record.get("well"):
        parts.append(str(record["well"]))
    if record.get("condition") and record.get("condition") != record.get("group"):
        parts.append(str(record["condition"]))
    if record.get("group"):
        parts.append(str(record["group"]))
    return " · ".join(parts)


class SampleJumpDialog(W.QDialog):
    """Instant searchable picker across sample_id, well, plate, condition, and group."""

    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.selected_index = None
        self.setWindowTitle("Jump to sample (Ctrl+K)")
        self.resize(520, 420)
        layout = W.QVBoxLayout(self)
        self.search = W.QLineEdit(objectName="sample_jump_search")
        self.search.setPlaceholderText("Filter by sample ID, well (e.g. E2), plate, condition, or group…")
        self.search.textChanged.connect(self._populate)
        self.search.returnPressed.connect(self._accept_current)
        layout.addWidget(self.search)
        self.list_widget = W.QListWidget(objectName="sample_jump_list")
        self.list_widget.itemActivated.connect(self._accept_item)
        layout.addWidget(self.list_widget, 1)
        self.status = label("", "muted")
        layout.addWidget(self.status)
        buttons = W.QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(button("Cancel", self.reject))
        buttons.addWidget(button("Go to sample", self._accept_current, True))
        layout.addLayout(buttons)
        self._populate("")
        self.search.setFocus()

    def _populate(self, query):
        tokens = [tok for tok in query.lower().split() if tok]
        self.list_widget.clear()
        current_id = self.window.record["sample_id"]
        matched = 0
        for index, record in enumerate(self.window.records):
            haystack = " ".join(str(v) for k, v in record.items() if k != "fcs_path").lower()
            if tokens and not all(tok in haystack for tok in tokens):
                continue
            text = _sample_summary_line(record)
            if record["sample_id"] in self.window.pinned:
                text = "★ " + text
            item = W.QListWidgetItem(text, self.list_widget)
            item.setData(QtCore.Qt.UserRole, index)
            if record["sample_id"] == current_id:
                self.list_widget.setCurrentItem(item)
            matched += 1
        if self.list_widget.count() and self.list_widget.currentRow() < 0:
            self.list_widget.setCurrentRow(0)
        self.status.setText(f"{matched} of {len(self.window.records)} samples")

    def _accept_item(self, item):
        if item is not None:
            self.selected_index = item.data(QtCore.Qt.UserRole)
            self.accept()

    def _accept_current(self):
        self._accept_item(self.list_widget.currentItem())


class AnchorControlDialog(W.QDialog):
    """Choose a control sample and percentile to anchor a 1D threshold or linked −/+ split."""

    def __init__(self, window, parent_name, channel):
        super().__init__(window)
        self.window = window
        self.parent_name = parent_name
        self.channel = channel
        self.result_threshold = None
        self.result_record = None
        self.result_percentile = None
        self.setWindowTitle("Anchor threshold to control sample")
        self.resize(460, 230)
        form = W.QFormLayout(self)
        ch_text = channel_label(window.state.prepared.sample, channel)
        form.addRow(label(f"Compute {ch_text} cutoff on '{parent_name}' events", "title"))
        self.sample_box = W.QComboBox(objectName="anchor_control_sample")
        preferred_id = next(iter(sorted(window.pinned)), window.record["sample_id"])
        preferred_idx = 0
        for idx, record in enumerate(window.records):
            self.sample_box.addItem(_sample_summary_line(record), idx)
            if record["sample_id"] == preferred_id:
                preferred_idx = idx
        self.sample_box.setCurrentIndex(preferred_idx)
        self.sample_box.currentIndexChanged.connect(self._preview)
        form.addRow("Control sample", self.sample_box)

        self.percentile = W.QDoubleSpinBox(objectName="anchor_control_percentile")
        self.percentile.setRange(0.1, 99.99)
        self.percentile.setDecimals(2)
        self.percentile.setSingleStep(0.5)
        self.percentile.setValue(99.5)
        self.percentile.setSuffix("%")
        self.percentile.valueChanged.connect(self._preview)
        presets = W.QHBoxLayout()
        presets.addWidget(self.percentile)
        for pct in (99.0, 99.5, 99.9):
            presets.addWidget(button(f"{pct:g}%", lambda _=False, v=pct: self.percentile.setValue(v)))
        form.addRow("Percentile", presets)

        self.preview_label = label("", "muted")
        self.preview_label.setWordWrap(True)
        form.addRow("Preview", self.preview_label)

        actions = W.QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("Cancel", self.reject))
        self.apply_btn = button("Apply threshold", self._commit, True)
        actions.addWidget(self.apply_btn)
        form.addRow(actions)
        self._preview()

    def _compute(self):
        record = self.window.records[self.sample_box.currentData()]
        recipe = self.window.state.recipe
        prepared, masks = self.window.session.get(record, recipe)
        if self.channel not in recipe["transforms"]:
            temp = copy.deepcopy(recipe)
            temp["transforms"][self.channel] = default_transform(prepared.sample, self.channel)
            prepared = prepare(prepared.sample, temp)
            spec = temp["transforms"][self.channel]
        else:
            spec = recipe["transforms"][self.channel]
        pct = float(self.percentile.value())
        threshold = control_threshold(prepared, masks, self.parent_name, self.channel, pct)
        transform = make_transform(spec)
        raw = threshold if transform is None else float(transform.inverse(np.array([threshold]))[0])
        n_parent = int(masks[self.parent_name].sum())
        return record, pct, threshold, raw, n_parent

    def _preview(self):
        try:
            record, pct, _threshold, raw, n_parent = self._compute()
            self.preview_label.setText(
                f"{record['sample_id']} ({n_parent:,} '{self.parent_name}' events) → "
                f"p{pct:g} = {raw:,.4g} signal units"
            )
            self.apply_btn.setEnabled(True)
        except (ValueError, KeyError, OSError, TypeError) as error:
            self.preview_label.setText(f"Unavailable: {error}")
            self.apply_btn.setEnabled(False)

    def _commit(self):
        try:
            record, pct, threshold, _raw, _n = self._compute()
        except (ValueError, KeyError, OSError, TypeError) as error:
            self.preview_label.setText(f"Unavailable: {error}")
            return
        self.result_record = record
        self.result_percentile = pct
        self.result_threshold = threshold
        self.accept()
