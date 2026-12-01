from ai_kit.chunking import split


def test_chunks_cover_all_text_within_size():
    text = "\n\n".join(f"Paragraph {i} " + "word " * 60 for i in range(12))
    chunks = split(text, size=500, overlap=80)
    assert all(0 < len(c) <= 500 for c in chunks)
    assert all(any(f"Paragraph {i} " in c for c in chunks) for i in range(12))


def test_one_very_long_line_is_split_and_blank_text_gives_nothing():
    assert all(len(c) <= 500 for c in split("x" * 3000, size=500, overlap=50))
    assert split("   \n\n ") == []
