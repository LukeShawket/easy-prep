import importlib
import sys
from importlib.util import cache_from_source
from pathlib import Path

from services import plugin_loader


class PluginInstaller:
    """Adds plugins to the app by copying their files into apps/. The picked files stay as they are."""

    @classmethod
    def replaces(cls, source: str | Path) -> bool:
        """Whether adding a file would overwrite a different one in apps/."""
        target = cls._target(Path(source))
        return target.exists() and target.read_bytes() != Path(source).read_bytes()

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

    @classmethod
    def _install(cls, source: Path, others: list):
        if source.suffix.lower() != ".py":
            raise ValueError("this is not a Python file (.py)")
        if "." in source.stem:
            raise ValueError("the name of the file can't have a dot in it")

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
