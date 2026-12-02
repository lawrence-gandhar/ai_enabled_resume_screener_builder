"""Read CVs with the real model and show what was found, what was refused and how long it took.

    python scripts/check_extraction.py cv.pdf [more.pdf ...]

Uses LLM_* from the environment, else from .env. Nothing is saved; the CV text goes only to
the gateway address.
"""

import asyncio
import os
import sys
import time
from pathlib import Path

from ai_kit.errors import Rejected
from ai_kit.llm.base import ModelError
from ai_kit.llm.gateway import GatewayClient
from ai_kit.pdf import extract_text

from app.modules.resume_builder.errors import message
from app.modules.resume_builder.people.extractor import Extractor
from app.modules.resume_builder.settings import ResumeBuilderSettings

ENV_FILE = Path(__file__).parent.parent / ".env"


def option(name: str) -> str:
    """One LLM_ value; no other line of .env is used."""
    if name in os.environ:
        return os.environ[name]
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.is_file() else []
    found = next((line.split("=", 1)[1] for line in lines if line.startswith(f"{name}=")), "")
    default = ResumeBuilderSettings.model_fields[name.lower()].default
    default = default.get_secret_value() if hasattr(default, "get_secret_value") else default
    return found.strip().strip("\"'") or str(default)


async def check(paths: list[str]) -> int:
    context = int(option("LLM_CONTEXT_SIZE"))
    client = GatewayClient(option("LLM_URL"), option("LLM_CHAT_KEY"), option("LLM_EMBED_KEY"),
                           option("LLM_CHAT_MODEL"), option("LLM_EMBED_MODEL"), int(option("LLM_TIMEOUT")))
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
