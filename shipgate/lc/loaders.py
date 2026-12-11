"""LangChain document loaders for the two corpora ShipGate searches.

Policy corpus  already chunked by corpus.py so that the v2 evaluation stays
               comparable; the loader yields one Document per chunk with every
               governance field in metadata.
Code and docs  loaded from the repository itself and split with LangChain's
               language-aware splitters, so a chunk boundary falls between
               functions and classes rather than through the middle of one.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Iterator

from langchain_core.document_loaders import BaseLoader
from langchain_core.documents import Document
from langchain_text_splitters import (Language, MarkdownHeaderTextSplitter,
                                      RecursiveCharacterTextSplitter)

from ..config import CORPUS_DIR, ROOT


class PolicyCorpusLoader(BaseLoader):
    def __init__(self, path: Path | None = None, extra: list[dict] | None = None):
        self.path = path or (CORPUS_DIR / "chunks.jsonl")
        self.extra = extra or []

    def lazy_load(self) -> Iterator[Document]:
        with open(self.path) as f:
            rows = [json.loads(l) for l in f]
        for c in rows + self.extra:
            meta = {k: v for k, v in c.items() if k != "text"}
            meta["source"] = "policy"
            yield Document(page_content=c["text"], metadata=meta, id=c["chunk_id"])


# What counts as the engineering documentation of this repository.
CODE_GLOBS = ["shipgate/**/*.py", "experiments/*.py", "benchmarks/*.py", "mutate.py",
              "deploy/**/*.yml", "deploy/**/*.tf", "docker-compose.yml",
              "gateway/src/main/**/*.java", "console/src/**/*.ts", "console/src/**/*.tsx"]
DOC_GLOBS = ["README.md", "RESULTS.md", "docs/**/*.md"]
EXCLUDE_PARTS = {"node_modules", "__pycache__", "dist", "target", ".git", "data"}
# Generated library code (shadcn/ui components, copied in by its CLI): not ours,
# and its icon names made the code search answer unrelated questions.
EXCLUDE_PREFIXES = ("console/src/components/ui/",)

_LANG = {".py": Language.PYTHON, ".tf": None, ".yml": None, ".java": Language.JAVA, ".ts": Language.TS,
         ".tsx": Language.TS, ".md": Language.MARKDOWN}


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, max(offset, 0)) + 1


class CodeDocsLoader(BaseLoader):
    """Loads the repository's code and docs as line-addressed chunks.

    Each chunk carries path, start_line and end_line, so an answer can cite
    `shipgate/register.py:41-58` and a reader can open exactly that.
    """

    def __init__(self, root: Path | None = None, chunk_size: int = 1400,
                 chunk_overlap: int = 120):
        self.root = Path(root or ROOT)
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap

    def _files(self) -> list[Path]:
        out = []
        for g in CODE_GLOBS + DOC_GLOBS:
            for p in sorted(self.root.glob(g)):
                rel = p.relative_to(self.root)
                if (p.is_file() and not (set(rel.parts) & EXCLUDE_PARTS)
                        and not rel.as_posix().startswith(EXCLUDE_PREFIXES)):
                    out.append(p)
        seen, uniq = set(), []
        for p in out:
            if p not in seen:
                seen.add(p)
                uniq.append(p)
        return uniq

    def lazy_load(self) -> Iterator[Document]:
        seen: set[str] = set()
        for d in self._load():
            # Identical chunks (e.g. repeated YAML blocks) would share a line
            # range; keep ids unique so a vector store can hold both.
            n, base = 1, d.id
            while d.id in seen:
                n += 1
                d.id = f"{base}#{n}"
            d.metadata["chunk_id"] = d.id
            seen.add(d.id)
            yield d

    def _load(self) -> Iterator[Document]:
        for p in self._files():
            rel = str(p.relative_to(self.root))
            text = p.read_text(errors="replace")
            lang = _LANG.get(p.suffix)
            if p.suffix == ".md":
                yield from self._markdown(rel, text)
                continue
            splitter = (RecursiveCharacterTextSplitter.from_language(
                language=lang, chunk_size=self.chunk_size,
                chunk_overlap=self.chunk_overlap)
                if lang else RecursiveCharacterTextSplitter(
                    chunk_size=self.chunk_size, chunk_overlap=self.chunk_overlap))
            cursor = 0
            for i, chunk in enumerate(splitter.split_text(text)):
                start = text.find(chunk[:80], cursor)
                if start < 0:
                    start = text.find(chunk[:40], cursor)
                if start < 0:
                    start = text.find(chunk[:40])
                start = max(start, 0)
                cursor = start + 1
                l0 = _line_of(text, start)
                l1 = l0 + chunk.count("\n")
                yield Document(
                    page_content=chunk,
                    metadata={"source": "code", "path": rel, "kind": p.suffix.lstrip("."),
                              "start_line": l0, "end_line": l1,
                              "chunk_id": f"{rel}:{l0}-{l1}"},
                    id=f"{rel}:{l0}-{l1}")

    def _markdown(self, rel: str, text: str) -> Iterator[Document]:
        heads = MarkdownHeaderTextSplitter(
            headers_to_split_on=[("#", "h1"), ("##", "h2"), ("###", "h3")],
            strip_headers=False)
        sub = RecursiveCharacterTextSplitter(chunk_size=self.chunk_size,
                                             chunk_overlap=self.chunk_overlap)
        cursor = 0
        for sec in heads.split_text(text):
            for chunk in sub.split_text(sec.page_content):
                start = text.find(chunk[:80], cursor)
                if start < 0:
                    start = text.find(chunk[:40], cursor)
                if start < 0:
                    start = text.find(chunk[:40])
                start = max(start, 0)
                cursor = start + 1
                l0 = _line_of(text, start)
                l1 = l0 + chunk.count("\n")
                section = " > ".join(v for k, v in sorted(sec.metadata.items()))
                yield Document(
                    page_content=chunk,
                    metadata={"source": "docs", "path": rel, "kind": "md",
                              "section": section, "start_line": l0, "end_line": l1,
                              "chunk_id": f"{rel}:{l0}-{l1}"},
                    id=f"{rel}:{l0}-{l1}")
