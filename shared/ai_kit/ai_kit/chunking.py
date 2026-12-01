import re


def split(text: str, size: int = 900, overlap: int = 150) -> list[str]:
    """Pieces of at most `size` characters, keeping paragraphs together where possible."""
    chunks, current = [], ""
    for paragraph in (p.strip() for p in re.split(r"\n\s*\n", text)):
        if not paragraph:
            continue
        if len(current) + len(paragraph) + 2 <= size:
            current = f"{current}\n\n{paragraph}" if current else paragraph
            continue
        if current:
            chunks.append(current)
        while len(paragraph) > size:
            cut = paragraph.rfind(" ", size // 2, size)
            cut = cut if cut > 0 else size
            chunks.append(paragraph[:cut])
            paragraph = paragraph[max(cut - overlap, 1):].strip()
        current = paragraph
    if current:
        chunks.append(current)
    return chunks
