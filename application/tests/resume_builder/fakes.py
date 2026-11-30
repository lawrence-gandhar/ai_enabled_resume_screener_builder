"""Stand-ins for the model server and job queue, plus real PDF builders."""

import io

import weasyprint
from pypdf import PdfWriter

from app.modules.resume_builder.llm.base import ModelError

# One dimension per topic, so similarity is predictable.
TOPICS = ("python", "java", "sql", "docker", "nursing", "sales")


def vector(text: str) -> list[float]:
    lowered = text.lower()
    counts = [float(lowered.count(topic)) for topic in TOPICS]
    return counts + [0.01] * (768 - len(counts))


class FakeEmbedder:
    model = "fake-embed"

    def __init__(self) -> None:
        self.failure: str | None = None

    async def embed_documents(self, texts):
        if self.failure:
            raise ModelError(self.failure)
        return [vector(t) for t in texts]

    async def embed_queries(self, texts):
        return await self.embed_documents(texts)


class FakeModel:
    """Replies come from a function of (schema name, prompt)."""

    def __init__(self, reply=None) -> None:
        self.reply = reply
        self.failure: str | None = None
        self.prompts: list[tuple[str, str]] = []

    async def generate(self, system, user, schema):
        self.prompts.append((system, user))
        if self.failure:
            raise ModelError(self.failure)
        return schema.model_validate(self.reply(schema.__name__, user))

    async def check(self):
        if self.failure:
            raise ModelError(self.failure)


class RecordingQueue:
    def __init__(self) -> None:
        self.jobs: list[tuple[str, str]] = []
        self.fail = False

    async def enqueue(self, kind: str, item_id: str) -> None:
        if self.fail:
            raise ConnectionError("queue down")
        self.jobs.append((kind, item_id))


def pdf(*lines: str) -> bytes:
    body = "".join(f"<p>{line}</p>" for line in lines)
    return weasyprint.HTML(string=f"<html><body>{body}</body></html>").write_pdf()


def blank_pdf(pages: int = 1) -> bytes:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def _cosine(a, b) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / ((sum(x * x for x in a) ** 0.5) * (sum(y * y for y in b) ** 0.5))


class MemoryVectorStore:
    """The pgvector store's behaviour, without a database."""

    def __init__(self) -> None:
        self.rows: dict[str, tuple[str, list[tuple[str, list[float]]]]] = {}

    async def replace(self, resume_id, model, chunks, vectors):
        self.rows[resume_id] = (model, list(zip(chunks, vectors)))

    async def similarities(self, model, query):
        return {rid: max(_cosine(v, query) for _, v in rows) for rid, (m, rows) in self.rows.items() if m == model}

    async def closest(self, resume_id, model, queries, limit):
        rows = self.rows.get(resume_id, (model, []))[1]
        ranked = sorted(range(len(rows)), key=lambda i: -max(_cosine(rows[i][1], q) for q in queries))[:limit]
        return [rows[i][0] for i in sorted(ranked)]

    async def delete(self, resume_id):
        self.rows.pop(resume_id, None)

    def count(self, resume_id) -> int:
        return len(self.rows.get(resume_id, ("", []))[1])
