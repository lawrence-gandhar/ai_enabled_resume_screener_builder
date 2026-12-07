"""Serving an uploaded video, whole or in the part a player asks for, so that it can be skipped through."""

import re
from collections.abc import Iterator
from pathlib import Path

from litestar.response import Response, Stream

CHUNK = 256 * 1024


def _read(path: Path, start: int, length: int) -> Iterator[bytes]:
    with path.open("rb") as source:
        source.seek(start)
        while length > 0 and (piece := source.read(min(CHUNK, length))):
            length -= len(piece)
            yield piece


def ranged(path: Path, media_type: str, wanted: str) -> Response | Stream:
    """Answer a Range header of one span (`bytes=0-`, `bytes=5-9`, `bytes=-100`); anything else gets the whole file."""
    size = path.stat().st_size
    start, end, status = 0, size - 1, 200
    found = re.fullmatch(r"bytes=(\d*)-(\d*)", wanted)
    if found and any(found.groups()):
        first, last = found.groups()
        if first:
            start, end = int(first), min(int(last), size - 1) if last else size - 1
        else:
            start = max(size - int(last), 0)
        if start > end:
            return Response(b"", status_code=416, headers={"content-range": f"bytes */{size}"})
        status = 206
    headers = {"accept-ranges": "bytes", "content-length": str(end - start + 1), "content-disposition": "inline"}
    if status == 206:
        headers["content-range"] = f"bytes {start}-{end}/{size}"
    return Stream(_read(path, start, end - start + 1), media_type=media_type, status_code=status, headers=headers)
