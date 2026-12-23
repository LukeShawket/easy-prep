import ast
import importlib
from pathlib import Path

from services.plugin_schema import PluginSchema

APPS_DIR = Path("apps")
# The files in there that come with the app. Any other is the user's.
BUILT_IN = frozenset(
    {
        "clean_data",
        "column_types",
        "compare_tables",
        "data_validation",
        "date_parts",
        "fill_empty",
        "find_replace",
        "group_aggregate",
        "join_tables",
        "mask_data",
        "split_by_delimiter",
        "stack_tables",
        "top_rows",
        "unpivot",
    }
)


def load_plugins() -> tuple[list, list[str]]:
    """Load the first class of every file in apps/.

    Returns the plugins, and a message for each file that could not be loaded.
    """
    plugins, problems = [], []
    for path in sorted(APPS_DIR.glob("*.py")):
        try:
            plugin = load_plugin(path)
        except Exception as e:  # a plugin is anyone's code and can fail in any way
            problems.append(f"{path.name}: {e}")
        else:
            if plugin is not None:
                plugins.append(plugin)
    return sort_plugins(plugins), problems


def sort_plugins(plugins: list) -> list:
    """The order of the Actions menu."""
    return sorted(plugins, key=lambda plugin: plugin.b_name.lower())


def plugin_key(plugin) -> str:
    """Name of the file that a plugin was loaded from, without .py. Stays the same if it is
    renamed in there."""
    return type(plugin).__module__.rpartition(".")[2]


def is_built_in(key: str) -> bool:
    return key.lower() in BUILT_IN


def module_name(path: Path) -> str:
    """The module that a file in apps/ is imported as."""
    return f"{APPS_DIR.name}.{path.stem}"


def load_plugin(path: Path):
    """Load the first class of a file in apps/. None if it has no class."""
    tree = ast.parse(path.read_bytes())
    names = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
    if not names:
        return None
    plugin = getattr(importlib.import_module(module_name(path)), names[0])()
    for attribute in ("b_name", "title", "start_app"):
        if not hasattr(plugin, attribute):
            raise AttributeError(f"{names[0]} has no {attribute}")
    if not isinstance(plugin.b_name, str) or not isinstance(plugin.title, str):
        raise TypeError(f"b_name and title of {names[0]} must be text")
    PluginSchema.read(plugin)  # finds mistakes in the form before it is opened
    return plugin
