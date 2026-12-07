import shutil
from pathlib import Path, PurePosixPath
from typing import BinaryIO

from ai_kit.errors import Rejected

MAX_FILES = 20  # in one upload
MAX_UPLOAD_TOTAL_MB = 200  # all of one upload's files together, which are held in memory


def upload_limit_mb(max_file_mb: int) -> int:
    """The most one upload may hold: room for every file allowed, but never beyond the total."""
    return min(max_file_mb * MAX_FILES, max(MAX_UPLOAD_TOTAL_MB, max_file_mb))


def upload_hint(max_file_mb: int) -> str:
    return (f"PDF files up to {max_file_mb} MB each, {MAX_FILES} at a time "
            f"and {upload_limit_mb(max_file_mb)} MB in all.")


def check_pdf(data: bytes, max_mb: int) -> None:
    """Refuse an upload that is too large or does not start like a PDF."""
    if len(data) > max_mb * 1024 * 1024:
        raise Rejected("too_large")
    if not data.startswith(b"%PDF-"):
        raise Rejected("not_pdf")


def clean_filename(name: str, default: str = "document.pdf") -> str:
    """The name without any folder or control characters."""
    name = PurePosixPath(name.replace("\\", "/")).name
    return "".join(c for c in name if c.isprintable()) or default


class FileStore:
    """Uploaded files, named only by their ID."""

    def __init__(self, folder: Path, suffix: str = ".pdf") -> None:
        self._folder, self._suffix = folder, suffix

    def path(self, item_id: str) -> Path:
        return self._folder / f"{item_id}{self._suffix}"

    def save(self, item_id: str, data: bytes) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        self.path(item_id).write_bytes(data)

    def save_stream(self, item_id: str, source: BinaryIO) -> None:
        """Copy a large upload to disk in pieces; nothing is left behind if it fails."""
        self._folder.mkdir(parents=True, exist_ok=True)
        try:
            with self.path(item_id).open("wb") as target:
                shutil.copyfileobj(source, target)
        except BaseException:
            self.delete(item_id)
            raise

    def read(self, item_id: str) -> bytes:
        return self.path(item_id).read_bytes()

    def delete(self, item_id: str) -> None:
        self.path(item_id).unlink(missing_ok=True)
