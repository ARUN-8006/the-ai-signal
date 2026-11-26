
import re


def _split_oversized(text: str, max_chars: int) -> list[str]:
    """Split oversized text at sentence or word boundaries."""
    text = text.strip()

    if not text:
        return []

    if len(text) <= max_chars:
        return [text]

    sentences = re.split(r"(?<=[.!?])\s+", text)
    pieces = []
    current = ""

    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue

        if len(sentence) > max_chars:
            if current:
                pieces.append(current)
                current = ""

            # Prefer word boundaries.
            words = sentence.split()
            part = ""

            for word in words:
                if len(word) > max_chars:
                    if part:
                        pieces.append(part)
                        part = ""

                    for i in range(0, len(word), max_chars):
                        pieces.append(word[i:i + max_chars])
                    continue

                candidate = f"{part} {word}".strip()

                if len(candidate) <= max_chars:
                    part = candidate
                else:
                    if part:
                        pieces.append(part)
                    part = word

            if part:
                pieces.append(part)

            continue

        candidate = f"{current} {sentence}".strip()

        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                pieces.append(current)
            current = sentence

    if current:
        pieces.append(current)

    return pieces


def split_chunk(text: str, max_chars: int) -> list[str]:
    """Split a chunk into smaller pieces, without exceeding max_chars."""
    if max_chars < 1:
        raise ValueError("max_chars must be positive")

    return _split_oversized(text, max_chars)


def semantic_chunks(
    text: str,
    max_chars: int = 12000,
    overlap_chars: int = 400,
) -> list[str]:
    """
    Paragraph-first chunking with bounded overlap.

    Guarantees:
    - Every chunk <= max_chars.
    - Overlap is smaller than max_chars.
    - Oversized paragraphs are split safely.
    """
    if max_chars < 1000:
        raise ValueError("max_chars must be >= 1000")

    if overlap_chars < 0:
        raise ValueError("overlap_chars cannot be negative")

    if overlap_chars >= max_chars:
        raise ValueError("overlap_chars must be smaller than max_chars")

    if not text or not text.strip():
        return []

    paragraphs = [
        p.strip()
        for p in re.split(r"\n\s*\n", text)
        if p.strip()
    ]

    atomic_pieces = []

    for paragraph in paragraphs:
        atomic_pieces.extend(
            _split_oversized(paragraph, max_chars)
        )

    chunks = []
    current = ""

    for piece in atomic_pieces:
        candidate = f"{current}\n\n{piece}".strip() if current else piece

        if len(candidate) <= max_chars:
            current = candidate
            continue

        if current:
            chunks.append(current)

        prefix = current[-overlap_chars:] if overlap_chars and current else ""
        available = max_chars - len(prefix) - (2 if prefix else 0)

        if len(piece) <= available:
            current = f"{prefix}\n\n{piece}".strip() if prefix else piece
        else:
            # Re-split to accommodate the overlap.
            smaller = split_chunk(piece, available)

            for i, sub in enumerate(smaller):
                if i == 0 and prefix:
                    current = f"{prefix}\n\n{sub}".strip()
                else:
                    current = sub

                if i < len(smaller) - 1:
                    chunks.append(current)
                    current = ""

    if current:
        chunks.append(current)

    assert all(len(chunk) <= max_chars for chunk in chunks)

    return chunks
