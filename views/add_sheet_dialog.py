from collections.abc import Callable, Iterable

from PyQt6.QtWidgets import QComboBox, QLabel

from models.catalog import MAIN_SCHEMA
from views.name_dialog import NameDialog


class AddSheetDialog(NameDialog):
    """Asks for the name of a new table, and which schema it goes in: see `schema`.

    `find_error` gets both, and returns why they can't be used, or "".
    """

    def __init__(
        self,
        find_error: Callable[[str, str], str],
        default_name: str = "",
        schemas: Iterable[str] = (MAIN_SCHEMA,),
        parent=None,
    ):
        super().__init__(
            "Save as New Sheet",
            "Enter a name for the new sheet:",
            ok_text="Save Sheet",
            default_name=default_name,
            placeholder="e.g. filtered_orders",
            find_error=lambda name: find_error(name, self.schema),
            parent=parent,
        )
        self.schema_combo = QComboBox()
        self.schema_combo.addItems(list(schemas))
        self.schema_combo.setCurrentText(MAIN_SCHEMA)
        self.schema_combo.setAccessibleName("Target schema")
        self.schema_combo.currentIndexChanged.connect(self.error_label.hide)
        position = self.body.indexOf(self.name_input) + 1
        self.body.insertWidget(position, QLabel("Target schema:"))
        self.body.insertWidget(position + 1, self.schema_combo)

    @property
    def schema(self) -> str:
        return self.schema_combo.currentText()
