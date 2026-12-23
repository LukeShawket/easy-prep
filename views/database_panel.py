from PyQt6.QtCore import QElapsedTimer, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QGuiApplication
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
)

from models.catalog import CatalogNode, DatabaseNode, Relation
from views.detail_delegate import DETAIL_ROLE, DetailDelegate
from views.icons import IconButton, themed_icon
from views.theme import theme_manager

NODE_ROLE = Qt.ItemDataRole.UserRole
# Kind of node -> icon
ICONS = {
    "database": "database",
    "schema": "layers",
    "folder": "folder",
    "table": "table",
    "view": "eye",
    "rows": "rows-3",
    "column": "columns-3",
    "key": "key",
}


class DatabasePanel(QFrame):
    """Tree of the open databases, with the schemas, tables and views of the active one."""

    open_requested = pyqtSignal(object)  # Relation
    query_requested = pyqtSignal(object)  # Relation
    export_requested = pyqtSignal(object)  # Relation
    drop_table_requested = pyqtSignal(object, str)  # Relation, "table" or "view"
    refresh_requested = pyqtSignal()
    select_requested = pyqtSignal(int)  # key of a database
    # These are about the active database
    info_requested = pyqtSignal()
    save_requested = pyqtSignal()
    schema_requested = pyqtSignal(object)  # Relation
    new_schema_requested = pyqtSignal()
    rename_requested = pyqtSignal()
    create_requested = pyqtSignal()
    drop_requested = pyqtSignal(int)  # key of any database

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        self.setMinimumWidth(150)
        self._active: Relation | None = None
        self._last_switch = QElapsedTimer()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        title = QLabel("DATABASES")
        title.setObjectName("SectionTitle")
        self.btn_save = IconButton("save", "Save this temporary database to a file")
        self.btn_save.setObjectName("IconButton")
        self.btn_save.setFixedSize(26, 26)
        self.btn_save.clicked.connect(lambda: self.save_requested.emit())
        refresh = IconButton("refresh-cw", "Refresh the database tree")
        refresh.setObjectName("IconButton")
        refresh.setFixedSize(26, 26)
        refresh.clicked.connect(lambda: self.refresh_requested.emit())

        header = QHBoxLayout()
        header.addWidget(title, 1)
        header.addWidget(self.btn_save)
        header.addWidget(refresh)
        layout.addLayout(header)

        self.tree = QTreeWidget()
        self.tree.setObjectName("DatabaseTree")
        self.tree.setHeaderHidden(True)
        self.tree.setItemDelegate(DetailDelegate(self.tree))
        self.tree.setIndentation(16)
        self.tree.setUniformRowHeights(True)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._show_menu)
        # Double-click or Enter opens tables, and expands anything else
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.itemActivated.connect(self._on_activated)
        self.tree.itemClicked.connect(self._on_clicked)
        layout.addWidget(self.tree, 1)

        theme_manager.changed.connect(self._on_theme_changed)

    # --- Public API ---

    def set_catalog(self, databases: list[DatabaseNode]):
        """Show the open databases, keeping whatever the user has expanded or closed."""
        # Paths leave out the database, so renaming it doesn't collapse the tree
        known = {
            path[1:]: item.isExpanded()
            for path, item in self._walk()
            if not self._is_inactive(item.data(0, NODE_ROLE))
        }
        scroll = self.tree.verticalScrollBar().value()

        self.tree.clear()
        for database in databases:
            self._add_node(self.tree.invisibleRootItem(), database, (), known)
        self.btn_save.setVisible(any(node.is_active and node.is_temp for node in databases))
        self._mark_active()
        self.tree.verticalScrollBar().setValue(scroll)

    def set_active(self, relation: Relation | None):
        """Highlight the table that is currently open."""
        self._active = relation
        self._mark_active()

    # --- Tree building ---

    def _add_node(self, parent: QTreeWidgetItem, node: CatalogNode, path: tuple, known: dict):
        path = (*path, node.name)
        item = QTreeWidgetItem(parent, [node.name])
        item.setData(0, NODE_ROLE, node)
        item.setData(0, DETAIL_ROLE, node.detail)
        self._draw_icon(item)
        item.setToolTip(0, f"{node.name} {node.detail}".strip())
        if isinstance(node, DatabaseNode):
            font = item.font(0)
            font.setBold(node.is_active)
            item.setFont(0, font)
            hint = "" if node.is_active else "Click to switch to this database\n"
            item.setToolTip(0, f"{hint}{node.path}")
        for child in node.children:
            self._add_node(item, child, path, known)
        item.setExpanded(known.get(path[1:], node.expanded))

    @staticmethod
    def _draw_icon(item: QTreeWidgetItem):
        item.setIcon(0, themed_icon(ICONS[item.data(0, NODE_ROLE).kind], "muted"))

    def _on_theme_changed(self):
        for _, item in self._walk():
            self._draw_icon(item)
        self._mark_active()

    def _walk(self):
        """Yield (path of names, item) for every item in the tree."""
        root = self.tree.invisibleRootItem()
        pending = [((), root.child(i)) for i in range(root.childCount())]
        while pending:
            parent_path, item = pending.pop()
            path = (*parent_path, item.text(0))
            yield path, item
            pending.extend((path, item.child(i)) for i in range(item.childCount()))

    def _mark_active(self):
        highlight = QBrush(QColor(theme_manager.colors.active))
        for _, item in self._walk():
            relation = item.data(0, NODE_ROLE).relation
            if relation is None:
                continue
            is_active = relation == self._active
            font = item.font(0)
            font.setBold(is_active)
            item.setFont(0, font)
            item.setData(
                0, Qt.ItemDataRole.ForegroundRole, highlight if is_active else None
            )

    # --- Interaction ---

    @staticmethod
    def _is_inactive(node: CatalogNode) -> bool:
        return isinstance(node, DatabaseNode) and not node.is_active

    def _on_clicked(self, item: QTreeWidgetItem):
        node = item.data(0, NODE_ROLE)
        if self._is_inactive(node):
            self._last_switch.start()
            # Later: switching rebuilds the tree, which is still handling this click
            QTimer.singleShot(0, lambda: self.select_requested.emit(node.key))

    def _on_activated(self, item: QTreeWidgetItem):
        node = item.data(0, NODE_ROLE)
        if self._is_inactive(node):
            self._on_clicked(item)
            return
        if self._last_switch.isValid() and not self._last_switch.hasExpired(
            QGuiApplication.styleHints().mouseDoubleClickInterval()
        ):
            return  # the second click of a double-click that switched databases
        relation = node.relation
        if relation is not None:
            self.open_requested.emit(relation)
        else:
            item.setExpanded(not item.isExpanded())

    def _show_menu(self, position):
        item = self.tree.itemAt(position)
        if item is None:
            return
        node: CatalogNode = item.data(0, NODE_ROLE)
        menu = QMenu(self)
        if isinstance(node, DatabaseNode):
            self._add_database_actions(menu, node)
        else:
            self._add_object_actions(menu, node)
        menu.exec(self.tree.viewport().mapToGlobal(position))
        menu.deleteLater()

    def _add_database_actions(self, menu: QMenu, node: DatabaseNode):
        def switch_first(signal):
            def act():
                if not node.is_active:
                    self.select_requested.emit(node.key)
                signal.emit()

            return act

        if not node.is_active:
            menu.addAction(
                themed_icon("database"),
                "Switch to This DB",
                lambda: self.select_requested.emit(node.key),
            )
            menu.addSeparator()
        menu.addAction(themed_icon("info"), "DB Info", switch_first(self.info_requested))
        if node.is_temp:
            menu.addAction(themed_icon("save"), "Save DB", switch_first(self.save_requested))
        menu.addAction(
            themed_icon("layers"), "New Schema...", switch_first(self.new_schema_requested)
        )
        menu.addAction(themed_icon("pencil"), "Rename", switch_first(self.rename_requested))
        menu.addAction(
            themed_icon("plus"), "Create New DB", lambda: self.create_requested.emit()
        )
        menu.addSeparator()
        menu.addAction(
            themed_icon("trash-2", "error"),
            "Drop DB...",
            lambda: self.drop_requested.emit(node.key),
        )

    def _add_object_actions(self, menu: QMenu, node: CatalogNode):
        clipboard = QGuiApplication.clipboard()
        if node.relation is not None:
            menu.addAction(
                themed_icon("table-2"),
                "Open Data",
                lambda: self.open_requested.emit(node.relation),
            )
            menu.addAction(
                themed_icon("square-terminal"),
                "Query in SQL Editor",
                lambda: self.query_requested.emit(node.relation),
            )
            menu.addAction(
                themed_icon("info"),
                "View Schema" if node.kind == "view" else "Table Schema",
                lambda: self.schema_requested.emit(node.relation),
            )
            menu.addAction(
                themed_icon("file-output"),
                "Export...",
                lambda: self.export_requested.emit(node.relation),
            )
            menu.addSeparator()
        if node.kind == "schema":
            menu.addAction(
                themed_icon("layers"), "New Schema...", lambda: self.new_schema_requested.emit()
            )
            menu.addSeparator()
        if node.kind not in ("folder", "rows"):
            menu.addAction(
                themed_icon("copy"), "Copy Name", lambda: clipboard.setText(node.name)
            )
        if node.sql:
            menu.addAction(
                themed_icon("file-code"),
                "Copy CREATE Statement",
                lambda: clipboard.setText(node.sql),
            )
        menu.addAction(
            themed_icon("refresh-cw"), "Refresh", lambda: self.refresh_requested.emit()
        )
        if node.relation is not None:
            menu.addSeparator()
            menu.addAction(
                themed_icon("trash-2", "error"),
                f"Drop {node.kind.capitalize()}...",
                lambda: self.drop_table_requested.emit(node.relation, node.kind),
            )
