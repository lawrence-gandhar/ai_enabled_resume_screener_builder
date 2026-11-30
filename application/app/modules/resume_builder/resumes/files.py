from pathlib import Path


class FileStore:
    """Uploaded files, named only by their ID."""

    def __init__(self, folder: Path) -> None:
        self._folder = folder

    def _path(self, resume_id: str) -> Path:
        return self._folder / f"{resume_id}.pdf"

    def save(self, resume_id: str, data: bytes) -> None:
        self._folder.mkdir(parents=True, exist_ok=True)
        self._path(resume_id).write_bytes(data)

    def read(self, resume_id: str) -> bytes:
        return self._path(resume_id).read_bytes()

    def delete(self, resume_id: str) -> None:
        self._path(resume_id).unlink(missing_ok=True)
