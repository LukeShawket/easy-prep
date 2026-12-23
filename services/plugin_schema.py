from models.form_field import COLUMNS, TABLES, FieldOption, FormField

TYPES = {
    "text", "textarea", "int", "float", "checkbox", "select", "radio", "date", "datetime",
    "file", "folder", "slider", "multiselect",
}  # fmt: skip
# Other names for the same types. The second group is from older plugins.
ALIASES = {
    "bool": "checkbox",
    "dropdown": "select",
    "entry": "text",
    "entry_box": "textarea",
    "combo": "select",
    "check": "checkbox",
    "multi-select": "multiselect",
}
WITH_OPTIONS = {"select", "radio", "multiselect"}
_KEYS = {
    "id", "type", "label", "help", "default", "required", "placeholder", "options", "min", "max",
    "table", "step", "filter", "text_on", "text_off", "visible_if",
}  # fmt: skip


class SchemaError(ValueError):
    """A plugin describes its form in a way that can't be shown."""


class PluginSchema:
    """Reads a plugin's form, and hands it what the user filled in.

    Plugins list their fields in `input_schema`. The older `input_items` still work.
    """

    @classmethod
    def read(cls, plugin) -> list[FormField]:
        if hasattr(plugin, "input_schema"):
            fields = [cls._read_field(item) for item in plugin.input_schema]
        else:
            fields = [cls._read_old_field(item) for item in getattr(plugin, "input_items", [])]
        cls._check(fields)
        return fields

    @classmethod
    def asks_for_tables(cls, plugin) -> bool:
        return any(field.options == TABLES for field in cls.read(plugin))

    @classmethod
    def picked_tables(cls, plugin, values: dict) -> list[str] | None:
        """The names of the tables that were picked, None if the form doesn't ask for any."""
        fields = [field for field in cls.read(plugin) if field.options == TABLES]
        if not fields:
            return None
        names = []
        for field in fields:
            value = values.get(field.id)
            names += value if isinstance(value, list) else [value] if value else []
        return list(dict.fromkeys(names))

    @staticmethod
    def pass_values(plugin, values: dict, tables: dict | None = None):
        """Put the values where start_app() finds them: in `inputs`, by field id.

        The rows of the tables that were picked are in `tables`, by name.
        """
        plugin.inputs = values
        if tables is not None:
            plugin.tables = tables
        if not hasattr(plugin, "input_schema"):
            for item in getattr(plugin, "input_items", []):
                item["return"] = values.get(item.get("id"))

    @classmethod
    def _read_field(cls, item: dict) -> FormField:
        unknown = set(item) - _KEYS
        if unknown:
            raise SchemaError(f"field {item.get('id')!r} has unknown keys: {sorted(unknown)}")
        if "id" not in item:
            raise SchemaError("a field has no id")
        condition = item.get("visible_if") or {}
        values = condition.get("values")
        return FormField(
            id=item["id"],
            type=cls._type(item),
            label=item.get("label", ""),
            help=item.get("help", ""),
            default=item.get("default"),
            required=item.get("required", False),
            placeholder=item.get("placeholder", ""),
            options=cls._options(item.get("options", ())),
            table_field=item.get("table"),
            minimum=item.get("min"),
            maximum=item.get("max"),
            step=item.get("step"),
            file_filter=item.get("filter", "All Files (*)"),
            text_on=item.get("text_on", ""),
            text_off=item.get("text_off", ""),
            depends_on=condition.get("field"),
            depends_values=None if values is None else tuple(values),
        )

    @classmethod
    def _read_old_field(cls, item: dict) -> FormField:
        field_type = cls._type(item)
        has_options = field_type in WITH_OPTIONS
        return FormField(
            id=item.get("id"),
            type=field_type,
            label=(item.get("frame_name") or item.get("field_name") or "").strip(),
            default=item.get("default_text"),
            options=cls._options(item.get("content", ())) if has_options else (),
            text_on=item.get("notify_true", ""),
            text_off=item.get("notify_false", ""),
            depends_on=item.get("parent_id"),
        )

    @staticmethod
    def _type(item: dict) -> str:
        name = item.get("type")
        field_type = ALIASES.get(name, name)
        if field_type not in TYPES:
            raise SchemaError(f"field {item.get('id')!r} has an unknown type: {name!r}")
        return field_type

    @staticmethod
    def _options(options) -> tuple[FieldOption, ...] | str:
        """Options are values, or (value, label) pairs."""
        if options in (COLUMNS, TABLES):
            return options
        if isinstance(options, str):
            raise SchemaError(
                f'options must be a list, "{COLUMNS}" or "{TABLES}", not {options!r}'
            )
        return tuple(
            FieldOption(option[0], str(option[1]))
            if isinstance(option, (tuple, list))
            else FieldOption(option, str(option))
            for option in options
        )

    @staticmethod
    def _check(fields: list[FormField]):
        ids = [field.id for field in fields]
        for field in fields:
            if ids.count(field.id) > 1:
                raise SchemaError(f"two fields have the id {field.id!r}")
            if field.depends_on is not None and field.depends_on not in ids:
                raise SchemaError(f"field {field.id!r} depends on a missing field")
            if field.options == TABLES and field.type not in ("select", "multiselect"):
                raise SchemaError(f"field {field.id!r} needs the type select or multiselect")
            if field.table_field is not None and not any(
                other.id == field.table_field
                and other.options == TABLES
                and other.type == "select"
                for other in fields
            ):
                raise SchemaError(
                    f'field {field.id!r} takes its columns from {field.table_field!r}, which has '
                    f'to be a select with the options "{TABLES}"'
                )
            if field.table_field is not None and field.options != COLUMNS:
                raise SchemaError(f'field {field.id!r} has a "table", so its options must be "{COLUMNS}"')
