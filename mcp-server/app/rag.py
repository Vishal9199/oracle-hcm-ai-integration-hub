"""Tenant-free local HR Policy RAG engine for the Oracle HCM MCP Chatbot stack.

Features:
- Ingests Markdown (.md), plain text (.txt), and PDF (.pdf via pypdf)
- Section-aware overlapping chunking (preserves Markdown headings and PDF page numbers)
- Persistent SQLite store + pure-Python BM25 ranking (zero heavy ML deps, fast on Python 3.14)
- Zero-key extractive cited answers by default
- Optional LLM synthesis when OPENAI_API_KEY, GEMINI_API_KEY, or ANTHROPIC_API_KEY is set in .env
  (strictly grounded in retrieved excerpts; auto-falls back to extractive mode on error)
"""

from __future__ import annotations

import hashlib
import io
import math
import os
import re
import sqlite3
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
import httpx

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DB_PATH = ROOT / "mcp-server" / "data" / "hr_policy_rag.db"
DEFAULT_SEED_DIR = ROOT / "knowledge" / "hr-policies"

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for",
    "from", "get", "has", "have", "how", "i", "in", "is", "it", "many", "may",
    "me", "my", "of", "on", "or", "our", "policy", "please", "tell", "the", "this",
    "to", "what", "when", "where", "which", "who", "will", "with", "would", "about",
    "show", "give", "rule", "rules", "hr",
}


def _tokenize(text: str) -> list[str]:
    words = re.findall(r"[a-z0-9]+", text.lower())
    out: list[str] = []
    for w in words:
        if len(w) <= 1 or w in STOPWORDS:
            continue
        # Lightweight suffix normalization so "carry"/"carried" and "days"/"day" match
        if len(w) > 4 and w.endswith("ing"):
            w = w[:-3]
        elif len(w) > 3 and w.endswith("ed"):
            w = w[:-2]
        elif len(w) > 3 and w.endswith("es"):
            w = w[:-2]
        elif len(w) > 3 and w.endswith("s"):
            w = w[:-1]
        out.append(w)
    return out


def _clean_text(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def extract_sections(filename: str, content: bytes) -> list[tuple[str, str]]:
    """Extracts (section_label, text) pairs from .md, .txt, or .pdf bytes."""
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(content))
        sections: list[tuple[str, str]] = []
        for idx, page in enumerate(reader.pages, start=1):
            text = (page.extract_text() or "").strip()
            if text:
                sections.append((f"Page {idx}", text))
        return sections

    raw = content.decode("utf-8", errors="replace")
    if ext == ".md":
        sections = []
        current_title = "Overview"
        buf: list[str] = []
        for line in raw.splitlines():
            m = re.match(r"^(#{1,3})\s+(.+?)\s*$", line)
            if m:
                body = "\n".join(buf).strip()
                if body:
                    sections.append((current_title, body))
                current_title = m.group(2).strip()
                buf = []
            else:
                buf.append(line)
        body = "\n".join(buf).strip()
        if body:
            sections.append((current_title, body))
        return sections

    # Plain text fallback
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", raw) if p.strip()]
    return [(f"Section {i}", p) for i, p in enumerate(paragraphs, start=1)] or [("Overview", raw.strip())]


def chunk_sections(
    sections: list[tuple[str, str]], *, max_chars: int = 750, overlap_chars: int = 120
) -> list[tuple[str, str]]:
    chunks: list[tuple[str, str]] = []
    for label, text in sections:
        cleaned = _clean_text(text)
        if not cleaned:
            continue
        if len(cleaned) <= max_chars:
            chunks.append((label, cleaned))
            continue
        start = 0
        part = 1
        while start < len(cleaned):
            end = min(len(cleaned), start + max_chars)
            chunks.append((f"{label} (part {part})", cleaned[start:end].strip()))
            if end == len(cleaned):
                break
            start = max(end - overlap_chars, start + 1)
            part += 1
    return chunks


@dataclass
class RetrievedChunk:
    doc_id: str
    filename: str
    title: str
    section: str
    content: str
    score: float


def active_synthesis_mode() -> str:
    if os.environ.get("OPENAI_API_KEY"):
        return "openai"
    if os.environ.get("GEMINI_API_KEY"):
        return "gemini"
    if os.environ.get("ANTHROPIC_API_KEY"):
        return "anthropic"
    return "extractive"


async def _llm_synthesize(query: str, chunks: list[RetrievedChunk]) -> tuple[str, str] | None:
    """Optional strictly-grounded LLM synthesis. Returns (answer, provider) or None on failure."""
    context = "\n\n".join(
        f"[SOURCE: {c.filename} | {c.section}]\n{c.content}" for c in chunks
    )
    system = (
        "You are an HR Policy Assistant. Answer the user's question strictly using ONLY the "
        "policy excerpts provided below. Always include inline citations like [filename · section]. "
        "If the excerpts do not contain the answer, say so clearly."
    )
    user_prompt = f"Policy Excerpts:\n{context}\n\nQuestion: {query}"

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            if os.environ.get("OPENAI_API_KEY"):
                model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
                r = await client.post(
                    os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/") + "/chat/completions",
                    headers={"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"},
                    json={"model": model, "messages": [{"role": "system", "content": system}, {"role": "user", "content": user_prompt}], "temperature": 0.0},
                )
                r.raise_for_status()
                return r.json()["choices"][0]["message"]["content"].strip(), f"openai:{model}"

            if os.environ.get("GEMINI_API_KEY"):
                model = os.environ.get("GEMINI_MODEL", "gemini-2.0-flash")
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={os.environ['GEMINI_API_KEY']}"
                r = await client.post(
                    url,
                    json={"contents": [{"parts": [{"text": f"{system}\n\n{user_prompt}"}]}]},
                )
                r.raise_for_status()
                text = r.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
                return text, f"gemini:{model}"

            if os.environ.get("ANTHROPIC_API_KEY"):
                model = os.environ.get("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest")
                r = await client.post(
                    "https://api.anthropic.com/v1/messages",
                    headers={"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"},
                    json={"model": model, "max_tokens": 512, "system": system, "messages": [{"role": "user", "content": user_prompt}]},
                )
                r.raise_for_status()
                return r.json()["content"][0]["text"].strip(), f"anthropic:{model}"
    except Exception:
        return None
    return None


def _extractive_synthesize(query: str, chunks: list[RetrievedChunk]) -> str:
    """Zero-key deterministic extractive answer picking the highest-overlap sentences with citations."""
    q_tokens = set(_tokenize(query))
    scored_sentences: list[tuple[float, str, RetrievedChunk]] = []
    for c in chunks:
        sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", c.content) if len(s.strip()) > 15]
        for s in sents or [c.content]:
            st = set(_tokenize(s))
            overlap = len(q_tokens & st)
            scored_sentences.append((overlap + c.score * 0.2, s, c))
    scored_sentences.sort(key=lambda x: x[0], reverse=True)
    top = scored_sentences[:3]
    lines = [f"{sent} [{c.filename} · {c.section}]" for _, sent, c in top]
    return " ".join(lines)


class HRPolicyRAGStore:
    def __init__(self, db_path: Path | None = None, seed_dir: Path | None = DEFAULT_SEED_DIR) -> None:
        self.db_path = Path(db_path) if db_path else DEFAULT_DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()
        if seed_dir and seed_dir.exists() and not self.list_documents():
            for path in sorted(seed_dir.iterdir()):
                if path.suffix.lower() in {".md", ".txt", ".pdf"}:
                    self.ingest_document(path.name, path.read_bytes())

    def _init_schema(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS rag_documents (
                    doc_id TEXT PRIMARY KEY,
                    filename TEXT NOT NULL,
                    title TEXT NOT NULL,
                    file_type TEXT NOT NULL,
                    chunk_count INTEGER NOT NULL,
                    uploaded_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS rag_chunks (
                    chunk_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    doc_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    title TEXT NOT NULL,
                    section TEXT NOT NULL,
                    content TEXT NOT NULL,
                    FOREIGN KEY (doc_id) REFERENCES rag_documents(doc_id) ON DELETE CASCADE
                );
                """
            )
            conn.commit()

    def ingest_document(self, filename: str, content: bytes, *, title: str | None = None) -> dict[str, Any]:
        ext = Path(filename).suffix.lower()
        if ext not in {".md", ".txt", ".pdf"}:
            raise ValueError(f"Unsupported file type '{ext}'. Upload .md, .txt, or .pdf.")
        if not content:
            raise ValueError("Uploaded file is empty.")

        sections = extract_sections(filename, content)
        chunks = chunk_sections(sections)
        if not chunks:
            raise ValueError(f"No readable text extracted from '{filename}'.")

        doc_id = "pol-" + hashlib.sha256(f"{filename}:{len(content)}".encode("utf-8")).hexdigest()[:12]
        doc_title = title or Path(filename).stem.replace("-", " ").replace("_", " ").title()
        now = datetime.now(timezone.utc).isoformat()

        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("DELETE FROM rag_chunks WHERE doc_id = ?", (doc_id,))
            conn.execute(
                "INSERT OR REPLACE INTO rag_documents (doc_id, filename, title, file_type, chunk_count, uploaded_at) VALUES (?, ?, ?, ?, ?, ?)",
                (doc_id, filename, doc_title, ext.lstrip("."), len(chunks), now),
            )
            conn.executemany(
                "INSERT INTO rag_chunks (doc_id, filename, title, section, content) VALUES (?, ?, ?, ?, ?)",
                [(doc_id, filename, doc_title, sec, body) for sec, body in chunks],
            )
            conn.commit()

        return {
            "doc_id": doc_id,
            "filename": filename,
            "title": doc_title,
            "file_type": ext.lstrip("."),
            "chunk_count": len(chunks),
            "uploaded_at": now,
        }

    def list_documents(self) -> list[dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT doc_id, filename, title, file_type, chunk_count, uploaded_at FROM rag_documents ORDER BY uploaded_at DESC"
            ).fetchall()
        return [
            {
                "doc_id": r[0],
                "filename": r[1],
                "title": r[2],
                "file_type": r[3],
                "chunk_count": r[4],
                "uploaded_at": r[5],
            }
            for r in rows
        ]

    def delete_document(self, doc_id: str) -> bool:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("DELETE FROM rag_chunks WHERE doc_id = ?", (doc_id,))
            cur = conn.execute("DELETE FROM rag_documents WHERE doc_id = ?", (doc_id,))
            conn.commit()
            return cur.rowcount > 0

    def search(self, query: str, *, top_k: int = 3, min_score: float = 0.35) -> list[RetrievedChunk]:
        q_tokens = _tokenize(query)
        if not q_tokens:
            return []

        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT doc_id, filename, title, section, content FROM rag_chunks"
            ).fetchall()
        if not rows:
            return []

        docs_tokens = [_tokenize(f"{r[3]} {r[4]}") for r in rows]
        n_docs = len(rows)
        avgdl = sum(len(t) for t in docs_tokens) / max(n_docs, 1)
        df: Counter[str] = Counter()
        for toks in docs_tokens:
            for tok in set(toks):
                df[tok] += 1

        k1, b = 1.5, 0.75
        q_low = query.lower().strip()
        scored: list[RetrievedChunk] = []

        for row, toks in zip(rows, docs_tokens):
            if not toks:
                continue
            tf = Counter(toks)
            dl = len(toks)
            score = 0.0
            for qt in set(q_tokens):
                freq = tf.get(qt, 0)
                if freq == 0:
                    continue
                idf = math.log(1.0 + (n_docs - df[qt] + 0.5) / (df[qt] + 0.5))
                denom = freq + k1 * (1.0 - b + b * dl / max(avgdl, 1.0))
                score += idf * (freq * (k1 + 1.0) / denom)
            # Heading match bonus
            sec_tokens = set(_tokenize(row[3]))
            score += 0.35 * len(set(q_tokens) & sec_tokens)
            if len(q_low) > 6 and q_low in row[4].lower():
                score += 1.0
            if score >= min_score:
                scored.append(
                    RetrievedChunk(
                        doc_id=row[0],
                        filename=row[1],
                        title=row[2],
                        section=row[3],
                        content=row[4],
                        score=round(score, 3),
                    )
                )

        scored.sort(key=lambda c: c.score, reverse=True)
        return scored[: max(1, min(top_k, 10))]

    async def ask(self, query: str, *, top_k: int = 3) -> dict[str, Any]:
        chunks = self.search(query, top_k=top_k)
        if not chunks:
            return {
                "query": query,
                "answer": "No matching HR policy section was found in the uploaded documents.",
                "synthesis_mode": "none",
                "citations": [],
                "grounded": False,
            }

        llm_res = await _llm_synthesize(query, chunks)
        if llm_res is not None:
            answer, provider = llm_res
        else:
            answer = _extractive_synthesize(query, chunks)
            provider = "extractive"

        return {
            "query": query,
            "answer": answer,
            "synthesis_mode": provider,
            "grounded": True,
            "citations": [
                {
                    "doc_id": c.doc_id,
                    "filename": c.filename,
                    "title": c.title,
                    "section": c.section,
                    "score": c.score,
                    "excerpt": c.content,
                }
                for c in chunks
            ],
        }


rag_store = HRPolicyRAGStore()
