import os
import shutil
import tempfile
from pathlib import Path

from PyQt6.QtCore import QFile


class DatabaseFiles:
    """Handles the files that databases are stored in. None may be open meanwhile."""

    SUFFIX = ".duckdb"

    @classmethod
    def make_temp_path(cls, name: str) -> Path:
        """A path for a temporary database, in a new folder of its own.

        DuckDB names a database after its file. The folder lets every database
        have any name, even with two copies of the app running.
        """
        return Path(tempfile.mkdtemp(prefix="easy_prep_")) / f"{name}{cls.SUFFIX}"

    @staticmethod
    def copy_aside(source: Path, folder: Path) -> Path:
        """Copy a file into the folder of a temporary database, under a name of its own."""
        handle, target = tempfile.mkstemp(prefix="source_", suffix=source.suffix, dir=folder)
        os.close(handle)
        shutil.copyfile(source, target)
        return Path(target)

    @staticmethod
    def delete_folder(folder: Path):
        shutil.rmtree(folder, ignore_errors=True)

    @staticmethod
    def move_to_trash(path: Path):
        """Move a file to the recycle bin. Raises OSError if that isn't possible."""
        moved = QFile.moveToTrash(str(path))
        if not (moved[0] if isinstance(moved, tuple) else moved):
            raise OSError(
                f'"{path.name}" could not be moved to the recycle bin. '
                "Another program may be using it, or its drive has no recycle bin."
            )

    @classmethod
    def names_in(cls, folder: Path) -> list[str]:
        return [path.stem for path in folder.glob(f"*{cls.SUFFIX}")]

    @classmethod
    def with_suffix(cls, path: str | Path) -> Path:
        """The path, ending in .duckdb. Refuses to pick an existing file by adding that."""
        target = Path(path)
        if target.suffix.lower() != cls.SUFFIX:
            target = target.with_name(f"{target.name}{cls.SUFFIX}")
            if target.exists():  # nobody was asked whether to replace this one
                raise FileExistsError(f'"{target.name}" already exists.')
        return target

    @staticmethod
    def copy(source: Path, target: Path):
        """Copy a database over another file, which stays as it was if that fails."""
        partial = target.with_name(f"{target.name}.partial")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            # Copy aside, then swap in, so a full disk can't ruin an existing file
            shutil.copy2(source, partial)
            os.replace(partial, target)
        except OSError:
            partial.unlink(missing_ok=True)
            raise
        # Leftover changes of the replaced file don't belong to this one
        target.with_name(f"{target.name}.wal").unlink(missing_ok=True)
