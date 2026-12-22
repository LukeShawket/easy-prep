import ast
import importlib
from pathlib import Path

from services.plugin_schema import PluginSchema

APPS_DIR = Path("apps")


def load_plugins() -> tuple[list, list[str]]:
    """Load the first class of every file in apps/.

    Returns the plugins, and a message for each file that could not be loaded.
    """
    plugins, problems = [], []
    for path in sorted(APPS_DIR.glob("*.py")):
        try:
            plugin = _load(path)
        except Exception as e:  # a plugin is anyone's code and can fail in any way
            problems.append(f"{path.name}: {e}")
        else:
            if plugin is not None:
                plugins.append(plugin)
    return sorted(plugins, key=lambda plugin: plugin.b_name.lower()), problems


def _load(path: Path):
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = [node.name for node in tree.body if isinstance(node, ast.ClassDef)]
    if not names:
        return None
    plugin = getattr(importlib.import_module(f"{APPS_DIR.name}.{path.stem}"), names[0])()
    for attribute in ("b_name", "title", "start_app"):
        if not hasattr(plugin, attribute):
            raise AttributeError(f"{names[0]} has no {attribute}")
    PluginSchema.read(plugin)  # finds mistakes in the form before it is opened
    return plugin
