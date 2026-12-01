from pathlib import Path, PurePosixPath


def clean_filename(name: str, default: str = "document.pdf") -> str:
    """The name without any folder or control characters, short enough to store."""
    name = PurePosixPath(name.replace("\\", "/")).name
    return "".join(c for c in name if c.isprintable())[:200] or default


class FileStore:
    """Uploaded files, named only by their ID."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def _path(self, item_id: str) -> Path:
        return self._folder / f"{item_id}.pdf"

    def save(self, item_id: str, data: bytes) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        self._path(item_id).write_bytes(data)

    def read(self, item_id: str) -> bytes:
        return self._path(item_id).read_bytes()

    def delete(self, item_id: str) -> None:
        self._path(item_id).unlink(missing_ok=True)
