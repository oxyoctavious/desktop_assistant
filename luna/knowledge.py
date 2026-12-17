"""Zero-API-cost local knowledge search across user documents in safe_files_dir."""

from collections import Counter
from dataclasses import dataclass
import math
from pathlib import Path
import re
from typing import List


ALLOWED_EXTENSIONS = {".txt", ".md", ".py", ".json", ".csv", ".log"}

_STOPWORDS = {
    "the", "is", "are", "was", "were", "a", "an", "and", "or", "to", "in",
    "of", "for", "on", "with", "at", "by", "from", "what", "how", "why",
    "who", "when", "where", "my", "do", "notes", "file", "files", "say", "about",
}


@dataclass(frozen=True)
class SearchHit:
    filename: str
    score: float
    snippet: str


class LocalKnowledgeBase:
    """Pure-Python BM25-style keyword/chunk retriever over local text documents."""

    def __init__(self, root_dir: Path, max_chunk_chars: int = 360) -> None:
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)
        self.max_chunk_chars = max_chunk_chars

    @staticmethod
    def _tokenize(text: str) -> List[str]:
        return [
            t
            for t in re.findall(r"[a-z0-9_]+", text.lower())
            if len(t) > 1 and t not in _STOPWORDS
        ]

    def _iter_chunks(self) -> List[tuple[str, str]]:
        chunks: List[tuple[str, str]] = []
        if not self.root_dir.exists():
            return chunks

        for path in sorted(self.root_dir.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in ALLOWED_EXTENSIONS:
                continue
            try:
                content = path.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            if not content:
                continue

            rel_name = str(path.relative_to(self.root_dir))
            paragraphs = [p.strip() for p in re.split(r"\n\s*\n", content) if p.strip()]
            for para in paragraphs:
                if len(para) <= self.max_chunk_chars:
                    chunks.append((rel_name, para))
                else:
                    for start in range(0, len(para), self.max_chunk_chars):
                        chunks.append((rel_name, para[start : start + self.max_chunk_chars]))
        return chunks

    def search(self, query: str, top_k: int = 2) -> List[SearchHit]:
        q_tokens = self._tokenize(query)
        if not q_tokens:
            return []

        chunks = self._iter_chunks()
        if not chunks:
            return []

        doc_tokens = [self._tokenize(f"{fname} {text}") for fname, text in chunks]
        n_docs = len(doc_tokens)
        avg_dl = sum(len(t) for t in doc_tokens) / max(1, n_docs)

        df = Counter()
        for tokens in doc_tokens:
            for tok in set(tokens):
                df[tok] += 1

        k1, b = 1.2, 0.75
        hits: List[SearchHit] = []
        for (fname, text), tokens in zip(chunks, doc_tokens):
            if not tokens:
                continue
            tf = Counter(tokens)
            dl = len(tokens)
            score = 0.0
            for qt in q_tokens:
                if qt not in tf:
                    continue
                idf = math.log(1 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
                freq = tf[qt]
                denom = freq + k1 * (1 - b + b * (dl / max(1.0, avg_dl)))
                score += idf * ((freq * (k1 + 1)) / denom)
            if score > 0:
                hits.append(SearchHit(filename=fname, score=round(score, 3), snippet=text))

        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]
