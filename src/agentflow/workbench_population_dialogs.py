"""Population creation, ratio, context menu, and deletion dialogs for ScreenWindow."""

import copy

from PySide6 import QtCore
from PySide6 import QtWidgets as W

from .channel_names import add_detector_choices, available_detectors, select_detector
from .desktop_chrome import button, label


class WorkbenchPopulationDialogsMixin:
    """Dialogs for adding, combining, and deleting populations in ScreenWindow."""

    def ratio_dialog(self):
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Reporter scatter and ratio")
        form = W.QFormLayout(dialog)
        active = self.state.gate(self.active_name)
        existing = active if active and active["kind"] == "ratio" else None
        name = W.QLineEdit(existing["name"] if existing else "gfp_cy5_ratio")
        name.setEnabled(existing is None)
        name.setObjectName("ratio_name")
        numerator, denominator, parent = W.QComboBox(), W.QComboBox(), W.QComboBox()
        roles = self.state.recipe.get("channel_roles", {})
        channels = available_detectors(self.state.prepared.sample, self.state.recipe)
        for combo, role, index in [(numerator, "gfp", 0), (denominator, "cy5", 1)]:
            add_detector_choices(combo, self.state.prepared.sample, channels)
            select_detector(
                combo, existing["channels"][index] if existing else roles.get(role, {}).get("detector", "")
            )
        parent.addItems(
            ["root"]
            + [g["name"] for g in self.state.recipe["gates"] if not existing or g["name"] != existing["name"]]
        )
        parent.setCurrentText(
            existing["parent"]
            if existing
            else "live"
            if "live" in [g["name"] for g in self.state.recipe["gates"]]
            else "root"
        )
        low, high, floor = W.QLineEdit(), W.QLineEdit(), W.QLineEdit()
        for field, identifier in [(low, "ratio_low"), (high, "ratio_high"), (floor, "ratio_floor")]:
            field.setObjectName(identifier)
        low.setText(str(existing["bounds"][0]) if existing else "0.5")
        high.setText(str(existing["bounds"][1]) if existing else "2")
        floor.setText(str(existing["denominator_min"]) if existing else "0")
        for title, field in [
            ("Population name", name),
            ("Parent", parent),
            ("Numerator (X)", numerator),
            ("Denominator (Y)", denominator),
            ("Ratio minimum ≥", low),
            ("Ratio maximum <", high),
            ("Denominator signal must exceed", floor),
        ]:
            form.addRow(title, field)
        note = label(
            "Shared population · numerator / denominator uses compensated signal before display transforms. "
            "Set the denominator cutoff from controls to exclude background near zero. Initial bounds are examples.",
            "muted",
        )
        note.setWordWrap(True)
        form.addRow(note)

        def create():
            try:
                self.flush_bounds()
                if existing and any(
                    existing["name"] in changes
                    for changes in self.state.recipe.get("sample_overrides", {}).values()
                ):
                    raise ValueError(
                        "Reset this ratio population’s sample exceptions before changing its shared definition."
                    )
                gate = {
                    "name": name.text().strip(),
                    "parent": parent.currentText(),
                    "kind": "ratio",
                    "channels": [numerator.currentData(), denominator.currentData()],
                    "bounds": [float(low.text()), float(high.text())],
                    "denominator_min": float(floor.text()),
                    "reviewed": False,
                }
                candidate = copy.deepcopy(self.state.recipe)
                reprepare = self.state._ensure_candidate_transforms(candidate, gate["channels"])
                if existing:
                    candidate["gates"][
                        next(i for i, g in enumerate(candidate["gates"]) if g["name"] == existing["name"])
                    ] = gate
                    self.state.invalidate(candidate, gate["name"])
                    gate["reviewed"] = True
                else:
                    candidate["gates"].append(gate)
                self.state.apply(candidate, reprepare=reprepare)
                self.rebuild(gate["name"])
                self.plot_type.setCurrentText("Scatter")
                dialog.accept()
            except (ValueError, KeyError, TypeError) as error:
                note.setText(str(error))

        form.addRow(button("Show scatter and apply ratio", create, True))
        form.addRow(button("Cancel", dialog.reject))
        dialog.exec()

    def population_menu(self, position):
        item = self.gates.itemAt(position)
        if item is None:
            return
        self.gates.setCurrentItem(item)
        if self.active_name != item.data(0, QtCore.Qt.UserRole):
            return
        menu = W.QMenu(self)
        menu.addAction("New subpopulation…", self.new_population)
        menu.addAction("Create NOT gate (invert)…", self.new_not_gate)
        menu.addAction("Rename population…", self.rename_population)
        menu.addAction("Delete population…", self.delete_population)
        menu.exec(self.gates.viewport().mapToGlobal(position))

    def new_not_gate(self):
        """Open the population dialog pre-filled to invert the selected population."""
        active = self.state.gate(self.active_name)
        if active is None:
            self.message.setText("Select a completed population to invert with a NOT gate.")
            return
        self.new_population(
            preferred_kind="boolean",
            preferred_channels=active["channels"] if len(active["channels"]) == 2 else None,
            parent_name=active["parent"],
            preferred_operation="not",
            preferred_reference=active["name"],
            preferred_name=f"not_{active['name']}",
        )

    def delete_population(self):
        try:
            self.flush_bounds()
            draft = self.state.draft(self.active_name)
            affected = [self.active_name] if draft else self.state.deletion_set(self.active_name)
            parent = (draft or self.state.gate(self.active_name))["parent"]
            message = W.QMessageBox(self)
            message.setWindowTitle("Delete population")
            message.setText(f"Remove {len(affected)} population(s) from all samples?")
            message.setInformativeText(
                "This includes child and dependent populations:\n"
                + ", ".join(affected)
                + "\n\nYou can Undo this change. It is written to the recipe when you save."
            )
            message.setStandardButtons(W.QMessageBox.Cancel | W.QMessageBox.Yes)
            message.button(W.QMessageBox.Yes).setText("Delete populations")
            message.setDefaultButton(W.QMessageBox.Cancel)
            if message.exec() != W.QMessageBox.Yes:
                return
            self.state.delete_population(self.active_name)
            self.rebuild(parent)
            self.message.setText(f"Removed {len(affected)} population(s). Undo restores them.")
        except (ValueError, KeyError) as error:
            self.message.setText(str(error))

    def new_population(
        self,
        preferred_kind=None,
        preferred_channels=None,
        parent_name=None,
        *,
        preferred_operation=None,
        preferred_reference=None,
        preferred_name=None,
    ):
        active = self.state.gate(self.active_name)
        if active is None:
            self.message.setText("Draw this population before adding children.")
            return
        dialog = W.QDialog(self)
        dialog.setWindowTitle("Add population")
        form = W.QFormLayout(dialog)
        name, x, y, parent, kind = W.QLineEdit(), W.QComboBox(), W.QComboBox(), W.QComboBox(), W.QComboBox()
        if preferred_name:
            name.setText(preferred_name)
        for identifier, widget in [
            ("population_name", name),
            ("x_detector", x),
            ("y_detector", y),
            ("parent_population", parent),
            ("gate_kind", kind),
        ]:
            widget.setObjectName(identifier)
        detectors = available_detectors(self.state.prepared.sample, self.state.recipe)
        for combo in [x, y]:
            add_detector_choices(combo, self.state.prepared.sample, detectors)
        select_detector(x, active["channels"][0])
        select_detector(y, active["channels"][-1])
        if x.currentText() == y.currentText() and y.count() > 1:
            y.setCurrentIndex((x.currentIndex() + 1) % y.count())
        if preferred_channels:
            select_detector(x, preferred_channels[0])
            select_detector(y, preferred_channels[1])
        parent.addItems(["root"] + [g["name"] for g in self.state.recipe["gates"]])
        relationship = W.QComboBox()
        relationship.setObjectName("population_relationship")
        relationship.addItems(
            ["Child of selected population", "Sibling of selected population", "Choose parent"]
        )
        parent.setCurrentText(active["name"])
        parent.setEnabled(False)

        def choose_relationship(index):
            parent.setEnabled(index == 2)
            if index != 2:
                parent.setCurrentText(active["name"] if index == 0 else active["parent"])

        relationship.currentIndexChanged.connect(choose_relationship)
        if parent_name is not None:
            relationship.setCurrentIndex(2)
            parent.setCurrentText(parent_name)
        form.addRow("Create as", relationship)
        kind.addItems(["Choose in plot", "rectangle", "polygon", "ellipse", "range", "boolean"])
        for title, field in [
            ("Name", name),
            ("Parent population", parent),
            ("Gate type", kind),
            ("X detector", x),
            ("Y detector", y),
        ]:
            form.addRow(title, field)
        left, right, operation = W.QComboBox(), W.QComboBox(), W.QComboBox()
        for field in [left, right]:
            field.addItems([g["name"] for g in self.state.recipe["gates"]])
        left.setObjectName("left_population")
        right.setObjectName("right_population")
        operation.setObjectName("boolean_operation")
        if preferred_reference and left.findText(preferred_reference) >= 0:
            left.setCurrentText(preferred_reference)
        else:
            left.setCurrentText("gfp")
        right.setCurrentText("mscarlet")
        operation.addItems(["and", "or", "not"])
        if preferred_operation and operation.findText(preferred_operation) >= 0:
            operation.setCurrentText(preferred_operation)
        for title, field in [
            ("First population", left),
            ("Combine with", operation),
            ("Second population", right),
        ]:
            form.addRow(title, field)
            form.setRowVisible(field, False)

        def sync_boolean_rows(*_):
            is_bool = kind.currentText() == "boolean"
            is_not = operation.currentText() == "not"
            form.setRowVisible(left, is_bool)
            form.setRowVisible(operation, is_bool)
            form.setRowVisible(right, is_bool and not is_not)
            form.setRowVisible(y, kind.currentText() != "range")

        kind.currentTextChanged.connect(sync_boolean_rows)
        operation.currentTextChanged.connect(sync_boolean_rows)
        kind.setCurrentText(preferred_kind if isinstance(preferred_kind, str) else "Choose in plot")
        sync_boolean_rows()
        message = label(
            "Name the population and choose its parent and detectors. Then choose a tool and draw "
            "in the plot. No count is assigned until drawing is finished. You can save unfinished "
            "work, but must draw or delete it before running analysis.",
            "muted",
        )
        message.setWordWrap(True)
        form.addRow(message)

        def create():
            try:
                if kind.currentText() != "boolean":
                    self.state.add_draft(
                        name.text(),
                        parent.currentText(),
                        [x.currentData()]
                        if kind.currentText() == "range" and x.currentData() == y.currentData()
                        else [x.currentData(), y.currentData()],
                        "rectangle" if kind.currentText() == "Choose in plot" else kind.currentText(),
                    )
                    self.rebuild(name.text().strip())
                    dialog.accept()
                    return
                candidate = copy.deepcopy(self.state.recipe)
                reprepare = self.state._ensure_candidate_transforms(
                    candidate, [x.currentData(), y.currentData()]
                )
                op = operation.currentText()
                refs = [left.currentText()] if op == "not" else [left.currentText(), right.currentText()]
                candidate["gates"].append(
                    {
                        "name": name.text().strip(),
                        "parent": parent.currentText(),
                        "kind": "boolean",
                        "channels": [x.currentData(), y.currentData()],
                        "reviewed": False,
                        "operation": op,
                        "references": refs,
                    }
                )
                self.state.apply(
                    candidate,
                    reprepare=reprepare,
                    label="create NOT population" if op == "not" else "create combined population",
                )
                self.rebuild(name.text().strip())
                dialog.accept()
            except (ValueError, KeyError, TypeError) as error:
                message.setText(str(error))

        form.addRow(button("Add draft population", create, True))
        dialog.exec()
