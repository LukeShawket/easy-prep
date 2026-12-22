"""The SQL editor always belongs to the database that is selected."""

from tests.helpers import AppTestCase


class SqlEditorContextTest(AppTestCase):
    def setUp(self):
        super().setUp()
        for name, text in (("sales", "price\n5\n"), ("people", "name\nAnn\nBob\n")):
            path = self.folder / f"{name}.csv"
            path.write_text(text)
            self.open(path)
        self.sales, self.people = [key for key, _ in self.window.databases.items()]
        self.editor = self.window.dashboard_page.sql_editor
        self.controller.open_sql_editor()

    def suggestions(self, sql: str) -> set[str]:
        self.controller.suggest_sql(sql, len(sql), True)
        popup = self.editor.completion_popup
        return {popup.item(row).text() for row in range(popup.count())}

    def run_editor(self):
        self.controller.run_current_view()
        self.wait_until(lambda: not self.window.log_bar.spinner.isVisible())
        return self.window.dashboard_page.sql_page.table_view.model.page.total_rows

    def test_each_database_keeps_its_own_query(self):
        self.assertIn('"people"', self.editor.get_sql())
        self.editor.set_sql("SELECT name FROM people")
        self.controller.select_database(self.sales)
        self.assertTrue(self.window.dashboard_page.is_sql_view())
        self.assertIn('"sales"', self.editor.get_sql())  # starts on its own table
        self.assertEqual(self.run_editor(), 1)

        self.controller.select_database(self.people)
        self.assertEqual(self.editor.get_sql(), "SELECT name FROM people")
        self.assertEqual(self.run_editor(), 2)
        self.assertIn("default_db_2", self.window.log_bar.message.full_text())

    def test_undo_does_not_bring_back_another_databases_query(self):
        self.controller.select_database(self.sales)
        text = self.editor.text()
        for _ in range(3):
            self.controller.undo()
        self.assertNotIn("people", self.editor.text())
        self.controller.select_database(self.people)
        self.assertNotIn("sales", self.editor.text())
        self.assertIn("sales", text)

    def test_suggestions_come_from_the_selected_database(self):
        self.assertIn("people", self.suggestions("SELECT * FROM "))
        self.controller.select_database(self.sales)
        tables = self.suggestions("SELECT * FROM ")
        self.assertIn("sales", tables)
        self.assertNotIn("people", tables)
        self.assertIn("price", self.suggestions("SELECT * FROM sales WHERE "))

    def test_opening_a_file_starts_with_an_empty_editor(self):
        path = self.folder / "more.csv"
        path.write_text("a\n1\n")
        self.open(path)
        self.assertEqual(self.editor.text(), "")
        self.controller.select_database(self.people)
        self.assertIn('"people"', self.editor.text())
