from PyQt6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QFrame,
    QScrollArea,
    QLineEdit,
    QComboBox,
    QCheckBox,
    QGroupBox,
    QPlainTextEdit,
)


class ProcessView(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.current_app = None
        self.current_columns: list[str] = []
        self.field_getters: dict[int, callable] = {}
        self.child_widgets: dict[int, list[QWidget]] = {}
        self._build_ui()

    def _build_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self.title_label = QLabel("Tool")
        self.title_label.setObjectName("SectionTitle")
        root.addWidget(self.title_label)

        # Scrollable form area
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("background: transparent;")

        self.form_container = QWidget()
        self.form_container.setStyleSheet("background: transparent;")
        self.form_layout = QVBoxLayout(self.form_container)
        self.form_layout.setContentsMargins(4, 4, 4, 4)
        self.form_layout.setSpacing(12)
        self.form_layout.addStretch()

        scroll.setWidget(self.form_container)
        root.addWidget(scroll, 1)

    def load_plugin(self, plugin_app, columns: list[str]):
        self.current_app = plugin_app
        self.current_columns = list(columns)
        self.title_label.setText(plugin_app.title.strip())
        self._render_schema()

    def reset_form(self):
        if self.current_app:
            self.current_app.__init__()
            self._render_schema()

    def _render_schema(self):
        self.field_getters.clear()
        self.child_widgets.clear()
        self._clear_layout(self.form_layout)

        if not self.current_app:
            return

        for field in self.current_app.input_items:
            field_id = field.get("id")
            field_type = field.get("type")
            field_name = field.get("field_name")
            frame_name = field.get("frame_name") or field_name or ""
            parent_id = field.get("parent_id")

            row_widget = self._build_field_widget(field, field_id, field_type, field_name, frame_name)
            if not row_widget:
                continue

            if parent_id is not None:
                row_widget.setVisible(False)
                self.child_widgets.setdefault(parent_id, []).append(row_widget)

            self.form_layout.insertWidget(self.form_layout.count() - 1, row_widget)

    def _build_field_widget(self, field, field_id, field_type, field_name, frame_name):
        if field_type == "entry":
            row = self._make_row(field_name)
            entry = QLineEdit()
            row.layout().addWidget(entry, 1)
            self.field_getters[field_id] = entry.text
            return row

        if field_type == "combo":
            row = self._make_row(field_name)
            combo = QComboBox()
            combo.addItems([str(x) for x in field.get("content", [])])
            row.layout().addWidget(combo, 1)
            self.field_getters[field_id] = combo.currentText
            return row

        if field_type == "check":
            row = self._make_row(field_name)
            cb = QCheckBox(field.get("notify_false", ""))
            notify_true = field.get("notify_true", "")
            notify_false = field.get("notify_false", "")

            def on_toggle(checked, _cb=cb, _id=field_id, _t=notify_true, _f=notify_false):
                _cb.setText(_t if checked else _f)
                for child in self.child_widgets.get(_id, []):
                    child.setVisible(checked)

            cb.toggled.connect(on_toggle)
            row.layout().addWidget(cb, 1)
            self.field_getters[field_id] = cb.isChecked
            return row

        if field_type == "multi-select":
            group = QGroupBox(f" {frame_name} ")
            items = (
                self.current_columns
                if field.get("content") == "columns"
                else field.get("content", [])
            )
            is_horizontal = field.get("layout") == "horizontal"
            layout = QHBoxLayout(group) if is_horizontal else QVBoxLayout(group)
            layout.setSpacing(6)

            checkboxes: dict[str, QCheckBox] = {}
            for item in items:
                cb = QCheckBox(str(item))
                checkboxes[str(item)] = cb
                layout.addWidget(cb)

            if is_horizontal:
                layout.addStretch()

            self.field_getters[field_id] = lambda cbs=checkboxes: [
                name for name, box in cbs.items() if box.isChecked()
            ]
            return group

        if field_type == "entry_box":
            group = QGroupBox(f" {frame_name or 'Input'} ")
            layout = QVBoxLayout(group)
            editor = QPlainTextEdit()
            editor.setMinimumHeight(120)
            if field.get("default_text"):
                editor.setPlainText(field["default_text"])
            layout.addWidget(editor)
            self.field_getters[field_id] = editor.toPlainText
            return group

        return None

    def _make_row(self, label_text: str | None) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        if label_text:
            lbl = QLabel(label_text)
            lbl.setMinimumWidth(140)
            layout.addWidget(lbl)
        return row

    def apply_values_to_plugin(self):
        if not self.current_app:
            return
        items_by_id = {item["id"]: item for item in self.current_app.input_items}
        for field_id, getter in self.field_getters.items():
            if field_id in items_by_id:
                items_by_id[field_id]["return"] = getter()

    def _clear_layout(self, layout: QVBoxLayout):
        while layout.count() > 1:
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    

