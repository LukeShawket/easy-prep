from models.form_field import COLUMNS, FieldOption, FormField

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
    "step", "filter", "text_on", "text_off", "visible_if",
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

    @staticmethod
    def pass_values(plugin, values: dict):
        """Put the values where start_app() finds them: in `inputs`, by field id."""
        plugin.inputs = values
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
        if options == COLUMNS:
            return COLUMNS
        if isinstance(options, str):
            raise SchemaError(f'options must be a list or "{COLUMNS}", not {options!r}')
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
