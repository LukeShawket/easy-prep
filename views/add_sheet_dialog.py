from collections.abc import Callable

from views.name_dialog import NameDialog


class AddSheetDialog(NameDialog):
    def __init__(self, find_error: Callable[[str], str], default_name: str = "", parent=None):
        super().__init__(
            "Save as New Sheet",
            "Enter a name for the new sheet:",
            ok_text="Save Sheet",
            default_name=default_name,
            placeholder="e.g. filtered_orders",
            find_error=find_error,
            parent=parent,
        )
