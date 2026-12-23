import ast
import importlib
import sys
from importlib.util import cache_from_source
from pathlib import Path

from services import plugin_loader
from services.database_files import DatabaseFiles


class PluginInstaller:
    """Adds plugins to the app by copying their files into apps/, and takes them out again.

    The picked files stay as they are.
    """

    @classmethod
    def inspect(cls, source: str | Path) -> tuple[str, str]:
        """Look at a file without running it. Returns the key and name of the plugin in it.

        Raises ValueError for a file that surely is no plugin. install() finds the rest.
        """
        path = Path(source)
        try:
            cls._check_name(path)
            if plugin_loader.is_built_in(path.stem):
                raise ValueError("a built-in tool has this file name. Give your file another one")
            classes = [
                node for node in ast.parse(path.read_bytes()).body if isinstance(node, ast.ClassDef)
            ]
            if not classes:
                raise ValueError("there is no class in this file")
        except (SyntaxError, ValueError) as e:
            raise ValueError(f"{path.name}: {e}") from e
        name = path.name
        for node in classes[0].body:
            if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant):
                names = [target.id for target in node.targets if isinstance(target, ast.Name)]
                if "b_name" in names and isinstance(node.value.value, str):
                    name = node.value.value
        return cls._target(path).stem, name

    @classmethod
    def change(
        cls, add: tuple[str, ...], drop: tuple[str, ...], plugins: list
    ) -> tuple[list, list, list, list[str]]:
        """Drop and add plugins.

        Returns every plugin there is now, those that were added, those that were dropped,
        and a message for each that could not be.
        """
        dropped, problems = [], []
        for plugin in plugins:
            if plugin_loader.plugin_key(plugin) in drop:
                try:
                    cls._drop(plugin)
                except (OSError, ValueError) as e:
                    problems.append(f"{plugin.b_name}: {e}")
                else:
                    dropped.append(plugin)
        kept = [plugin for plugin in plugins if plugin not in dropped]
        plugins, added, not_added = cls.install(list(add), kept)
        return plugins, added, dropped, [*problems, *not_added]

    @classmethod
    def _drop(cls, plugin):
        """Move a plugin's file to the recycle bin, as it may be the only copy there is."""
        key = plugin_loader.plugin_key(plugin)
        if plugin_loader.is_built_in(key):
            raise ValueError("it comes with the app, so it can only be hidden")
        path = plugin_loader.APPS_DIR / f"{key}.py"
        if path.exists():
            DatabaseFiles.move_to_trash(path.resolve())
        cls._forget_compiled(path)
        sys.modules.pop(plugin_loader.module_name(path), None)

    @classmethod
    def install(cls, sources: list[str], plugins: list) -> tuple[list, list, list[str]]:
        """Add plugin files next to the plugins that are loaded.

        Returns every plugin there is now, those that were added, and a message for
        each file that could not be added. Such a file leaves apps/ as it was.
        """
        plugins, added, problems = list(plugins), [], []
        for source in map(Path, sources):
            module = plugin_loader.module_name(cls._target(source))
            others = [plugin for plugin in plugins if type(plugin).__module__ != module]
            try:
                plugin = cls._install(source, others)
            except (Exception, SystemExit) as e:  # a plugin is anyone's code; scripts may call exit()
                problems.append(f"{source.name}: {str(e) or type(e).__name__}")
            else:
                plugins = [*others, plugin]
                added.append(plugin)
        return plugin_loader.sort_plugins(plugins), added, problems

    @staticmethod
    def _target(source: Path) -> Path:
        """Where a plugin file goes: over the one with the same name, in whatever case."""
        name = f"{source.stem}.py"
        for path in plugin_loader.APPS_DIR.glob("*.py"):
            if path.name.lower() == name.lower():
                return path
        return plugin_loader.APPS_DIR / name

    @staticmethod
    def _check_name(source: Path):
        if source.suffix.lower() != ".py":
            raise ValueError("this is not a Python file (.py)")
        if "." in source.stem:
            raise ValueError("the name of the file can't have a dot in it")

    @classmethod
    def _install(cls, source: Path, others: list):
        cls._check_name(source)

        target = cls._target(source)
        module = plugin_loader.module_name(target)
        content = source.read_bytes()
        old_content = target.read_bytes() if target.exists() else None
        old_module = sys.modules.pop(module, None)
        try:
            if content != old_content:
                target.write_bytes(content)
            cls._forget_compiled(target)
            plugin = plugin_loader.load_plugin(target)
            if plugin is None:
                raise ValueError("there is no class in this file")
            if any(other.b_name == plugin.b_name for other in others):
                raise ValueError(f'there already is a tool called "{plugin.b_name}"')
        except BaseException:
            cls._restore(target, content, old_content)
            sys.modules.pop(module, None)
            if old_module is not None:
                sys.modules[module] = old_module
            raise
        return plugin

    @classmethod
    def _restore(cls, target: Path, content: bytes, old_content: bytes | None):
        if old_content is None:
            target.unlink(missing_ok=True)
        elif content != old_content:
            target.write_bytes(old_content)
        cls._forget_compiled(target)

    @staticmethod
    def _forget_compiled(target: Path):
        """Python could take a file that changed within a second for the one it compiled before."""
        Path(cache_from_source(str(target))).unlink(missing_ok=True)
        importlib.invalidate_caches()
