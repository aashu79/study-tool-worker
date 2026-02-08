def chunk_text(text: str, max_chars: int = 1200, overlap: int = 150):
    """
    Simple, reliable chunking by characters with overlap.
    (You can swap for token-based later.)
    """
    if not text:
        return []
    chunks = []
    start = 0
    n = len(text)
    while start < n:
        end = min(n, start + max_chars)
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        start = end - overlap
        if start < 0:
            start = 0
        if end == n:
            break
    return chunks
