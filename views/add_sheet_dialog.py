from collections.abc import Callable, Iterable

from PyQt6.QtWidgets import QComboBox, QLabel

from models.catalog import MAIN_SCHEMA
from models.save_target import SaveTarget
from views.name_dialog import NameDialog


class AddSheetDialog(NameDialog):
    """Asks for the name of a new table, and where it goes: see `target`.

    `find_error` gets both, and returns why they can't be used, or "".
    """

    def __init__(
        self,
        find_error: Callable[[str, SaveTarget], str],
        default_name: str = "",
        targets: Iterable[SaveTarget] = (SaveTarget(MAIN_SCHEMA),),
        title: str = "Save as New Sheet",
        parent=None,
    ):
        super().__init__(
            title,
            "Enter a name for the new sheet:",
            ok_text="Save Sheet",
            default_name=default_name,
            placeholder="e.g. filtered_orders",
            find_error=lambda name: find_error(name, self.target),
            parent=parent,
        )
        self.schema_combo = QComboBox()
        for target in targets:
            self.schema_combo.addItem(target.label, target)
        self.schema_combo.setAccessibleName("Target schema")
        self.schema_combo.currentIndexChanged.connect(self.error_label.hide)
        position = self.body.indexOf(self.name_input) + 1
        self.body.insertWidget(position, QLabel("Target schema:"))
        self.body.insertWidget(position + 1, self.schema_combo)

    @property
    def target(self) -> SaveTarget:
        return self.schema_combo.currentData()
