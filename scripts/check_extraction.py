"""Read CVs with the real model and show what was found, what was refused and how long it took.

    python scripts/check_extraction.py cv.pdf [more.pdf ...]

Uses OLLAMA_* from the environment, else from .env. Nothing is saved; the CV text goes only to
the Ollama address.
"""

import asyncio
import os
import sys
import time
from pathlib import Path

from app.modules.resume_builder.errors import Rejected, message
from app.modules.resume_builder.llm.base import ModelError
from app.modules.resume_builder.llm.ollama import OllamaClient
from app.modules.resume_builder.people.extractor import Extractor
from app.modules.resume_builder.resumes.pdf import extract_text
from app.modules.resume_builder.settings import ResumeBuilderSettings

ENV_FILE = Path(__file__).parent.parent / ".env"


def option(name: str) -> str:
    """One OLLAMA_ value; no other line of .env is used."""
    if name in os.environ:
        return os.environ[name]
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.is_file() else []
    found = next((line.split("=", 1)[1] for line in lines if line.startswith(f"{name}=")), "")
    default = ResumeBuilderSettings.model_fields[name.lower()].default
    return found.strip().strip("\"'") or str(default)


async def check(paths: list[str]) -> int:
    context = int(option("OLLAMA_CONTEXT_SIZE"))
    client = OllamaClient(option("OLLAMA_URL"), option("OLLAMA_CHAT_MODEL"), option("OLLAMA_EMBED_MODEL"),
                          int(option("OLLAMA_TIMEOUT")), context)
    try:
        await client.check()
    except ModelError as error:
        print(message(error.code))
        return 1
    extractor = Extractor(client, context * 2)
    pages = ResumeBuilderSettings.model_fields["max_pages"].default
    failed = 0
    for path in paths:
        started = time.monotonic()
        try:
            text, count = extract_text(Path(path).read_bytes(), pages)
            found, unverified = await extractor.read(text)
        except (Rejected, ModelError) as error:
            print(f"{path}: {message(error.code)} ({time.monotonic() - started:.0f}s)")
            failed += 1
            continue
        print(f"{path}: {count} page(s), {len(text)} characters, {time.monotonic() - started:.0f}s")
        print(found.model_dump_json(indent=2))
        print("Not verified:", *(unverified or ["nothing"]), sep="\n  ")
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    raise SystemExit(asyncio.run(check(sys.argv[1:])))
