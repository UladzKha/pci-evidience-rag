"""Ingestion — Docling + HybridChunker, structure-preserving (IDEA.md §9, §4.2).

Metadata schema (decided 2026-08-17): YAML front-matter in every corpus .md
file, colocated with content rather than a separate sidecar, so it can't
drift out of sync with the document it describes and diffs cleanly in git.

    ---
    doc_id: MEDIA-DISPOSAL-2021
    business_unit: ecommerce
    doc_type: policy          # policy | procedure | scan_report | ticket
                               # | config | attestation | log
    document_date: 2021-03-15  # evidentiary validity date, NOT file mtime
    status: approved            # approved | draft | stale
    title: Media Disposal Policy
    ---

`status` is not in IDEA.md explicitly — added as a direct, structured hook
for thin_path finding #2 (NEEDS_HUMAN vs NOT_MET calibration gap): the
checker no longer has to infer "this looks unapproved" from prose, and
verify_gates() (verifier.py, hand-authored by Ulad) can gate on it directly.

Chunking: front-matter is stripped (python-frontmatter) before the body
reaches Docling, since Docling's markdown backend does not recognise
`---`-delimited front-matter and will otherwise mangle it into a heading.
HybridChunker then produces structure-aware chunks with a heading trail
(`chunk.meta.headings`) used as `section_path`. Every chunk inherits the
full document-level metadata plus a deterministic chunk_id.

Tokenizer note: HybridChunker needs a tokenizer to size chunks. This
defaults to the HF tokenizer for BAAI/bge-m3 (matches the embedding model
used in Step 2 thin_path and Step 3 retrieval), downloaded from
huggingface.co on first run. That download will not succeed in a sandboxed
environment without HF access — if it fails, this module falls back to a
crude whitespace-token approximation and prints a warning. Real corpus
ingestion should always use the bge-m3 tokenizer; the fallback exists only
so this file doesn't hard-crash in restricted environments.
"""

from __future__ import annotations

import io
import warnings
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import frontmatter
from docling.datamodel.base_models import DocumentStream
from docling.document_converter import DocumentConverter
from docling.chunking import HybridChunker
from docling_core.transforms.chunker.tokenizer.base import BaseTokenizer
from llama_index.core.schema import TextNode

REQUIRED_FRONTMATTER_FIELDS = {
    "doc_id",
    "business_unit",
    "doc_type",
    "document_date",
    "status",
    "title",
}
VALID_DOC_TYPES = {
    "policy",
    "procedure",
    "scan_report",
    "ticket",
    "config",
    "attestation",
    "log",
    # Added during real-corpus migration (2026-08-17) — the original 7
    # types from IDEA.md §9 didn't cover contracts or generic
    # inventory/completion records seen in the actual corpus. Extend this
    # set rather than force-fitting docs into the wrong category.
    "contract",
    "record",
}
VALID_STATUSES = {"approved", "draft", "stale"}


class _FallbackWordTokenizer(BaseTokenizer):
    """Offline approximate tokenizer. Used only if the bge-m3 HF tokenizer
    can't be downloaded (e.g. no network access to huggingface.co). Chunk
    boundaries will be slightly off vs. the real bge-m3 tokenization —
    acceptable for a smoke test, not for the real corpus."""

    max_tokens: int = 512

    def count_tokens(self, text: str) -> int:
        return max(1, len(text.split()))

    def get_max_tokens(self) -> int:
        return self.max_tokens

    def get_tokenizer(self) -> Any:
        return None


def _build_tokenizer() -> BaseTokenizer:
    try:
        from docling_core.transforms.chunker.tokenizer.huggingface import (
            HuggingFaceTokenizer,
        )

        return HuggingFaceTokenizer.from_pretrained(model_name="BAAI/bge-m3")
    except Exception as e:  # noqa: BLE001 — deliberately broad, this is a fallback
        warnings.warn(
            f"Could not load BAAI/bge-m3 tokenizer ({e!r}); falling back to "
            "a crude whitespace-token approximation. Chunk sizes will not "
            "match the real bge-m3 tokenization. Fine for a smoke test, "
            "not for real corpus ingestion.",
            stacklevel=2,
        )
        return _FallbackWordTokenizer()


@dataclass
class DocMetadataError(Exception):
    path: Path
    problem: str

    def __str__(self) -> str:
        return f"{self.path}: {self.problem}"


def parse_frontmatter(path: Path) -> tuple[dict[str, Any], str]:
    """Parse and validate a corpus document's front-matter.

    Returns (metadata, body_markdown). Raises DocMetadataError on any
    missing/invalid field — fail loudly at ingestion time rather than
    silently indexing a document with broken metadata (which would make
    verify_gates()'s date-window gate unreliable).
    """
    post = frontmatter.load(path)
    meta = dict(post.metadata)

    missing = REQUIRED_FRONTMATTER_FIELDS - meta.keys()
    if missing:
        raise DocMetadataError(path, f"missing front-matter fields: {sorted(missing)}")
    if meta["doc_type"] not in VALID_DOC_TYPES:
        raise DocMetadataError(path, f"invalid doc_type: {meta['doc_type']!r}")
    if meta["status"] not in VALID_STATUSES:
        raise DocMetadataError(path, f"invalid status: {meta['status']!r}")
    if not isinstance(meta["document_date"], date):
        raise DocMetadataError(
            path, f"document_date must parse as a YAML date, got {meta['document_date']!r}"
        )

    meta["document_date"] = meta["document_date"].isoformat()
    meta["source_file"] = str(path)
    return meta, post.content


def chunk_document(doc_metadata: dict[str, Any], body_markdown: str) -> list[TextNode]:
    """Structure-aware chunking of one document's body via Docling HybridChunker.

    Every returned TextNode carries the full document-level metadata plus:
      - chunk_id: deterministic, f"{doc_id}::{index:03d}"
      - section_path: " > ".join(heading trail), e.g. "Media Disposal Policy
        > Procedure > Physical media"
    """
    converter = DocumentConverter()
    stream = DocumentStream(
        name=f"{doc_metadata['doc_id']}.md",
        stream=io.BytesIO(body_markdown.encode("utf-8")),
    )
    result = converter.convert(stream)

    chunker = HybridChunker(tokenizer=_build_tokenizer())
    nodes: list[TextNode] = []
    for i, chunk in enumerate(chunker.chunk(result.document)):
        section_path = " > ".join(chunk.meta.headings or [])
        chunk_id = f"{doc_metadata['doc_id']}::{i:03d}"
        nodes.append(
            TextNode(
                id_=chunk_id,
                text=chunk.text,
                metadata={
                    **doc_metadata,
                    "chunk_id": chunk_id,
                    "section_path": section_path,
                },
            )
        )
    return nodes


def load_corpus_nodes(corpus_dir: Path) -> list[TextNode]:
    """Parse + chunk every .md file in corpus_dir. Fails fast on the first
    document with invalid/missing front-matter (see parse_frontmatter)."""
    nodes: list[TextNode] = []
    for path in sorted(corpus_dir.glob("*.md")):
        meta, body = parse_frontmatter(path)
        nodes.extend(chunk_document(meta, body))
    return nodes
