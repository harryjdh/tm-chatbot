from __future__ import annotations


def normalize_text(raw_text: str) -> str:
    lines = [line.strip() for line in raw_text.splitlines()]
    compact = "\n".join(line for line in lines if line)
    return " ".join(compact.split())


def chunk_text(text: str, *, chunk_size: int = 700, overlap: int = 120) -> list[str]:
    if not text:
        return []
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")

    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + chunk_size)
        chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks
