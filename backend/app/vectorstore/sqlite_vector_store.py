"""SQLite backed implementation of the VectorStore protocol.

Used for local development and environments where PostgreSQL/pgvector
is unavailable. It persists chunks and embeddings into the DocumentChunk
table and performs cosine similarity search in Python with NumPy.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from typing import Any
from uuid import UUID

import numpy as np
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.core.enums import ChunkType
from app.core.exceptions import VectorStoreError
from app.db.models.chunk import EMBEDDING_DIMENSION, DocumentChunk
from app.db.models.document import Document
from app.db.session import SessionLocal
from app.vectorstore.base import (
    SearchHit,
    VectorRecord,
    clamp_limit,
    record_content_hash,
    record_embedding_config_hash,
    record_token_count,
    resolve_chunk_indexes,
)

__all__ = ["SqliteVectorStore"]


def _default_config_hash(dimension: int) -> str:
    payload = f"sqlite_vector:dimension={dimension}".encode()
    return hashlib.sha256(payload).hexdigest()


class SqliteVectorStore:
    """A VectorStore backed by SQLite and NumPy cosine similarity."""

    def __init__(
        self,
        session_factory: Callable[[], Session] = SessionLocal,
        *,
        dimension: int = EMBEDDING_DIMENSION,
        embedding_config_hash: str | None = None,
    ) -> None:
        self.session_factory = session_factory
        self.dimension = dimension
        self.embedding_config_hash = (
            embedding_config_hash
            if embedding_config_hash is not None
            else _default_config_hash(dimension)
        )

    @contextmanager
    def _session_scope(self) -> Iterator[Session]:
        session = self.session_factory()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    def _validated_embedding(self, values: Sequence[float]) -> list[float]:
        try:
            arr = np.asarray([float(v) for v in values], dtype=np.float64)
        except (TypeError, ValueError) as exc:
            raise VectorStoreError(
                "embedding must be a sequence of finite floating point numbers",
                code="invalid_embedding",
                details={"dimension": self.dimension},
            ) from exc

        if arr.ndim != 1 or arr.shape[0] != self.dimension:
            raise VectorStoreError(
                "embedding dimension does not match the store configuration",
                code="embedding_dimension_mismatch",
                details={"expected": self.dimension, "actual": int(arr.shape[0])},
            )
        if not bool(np.all(np.isfinite(arr))):
            raise VectorStoreError(
                "embedding contains a non-finite value",
                code="embedding_not_finite",
                details={"dimension": self.dimension},
            )
        return arr.tolist()

    @staticmethod
    def _validated_chunk_type(chunk_type: str) -> str:
        try:
            return ChunkType(chunk_type).value
        except ValueError as exc:
            allowed = ", ".join(member.value for member in ChunkType)
            raise VectorStoreError(
                f"unknown chunk type {chunk_type!r}",
                code="invalid_chunk_type",
                details={"chunk_type": chunk_type, "allowed": allowed},
            ) from exc

    @staticmethod
    def _metadata_json(record: VectorRecord) -> dict[str, Any]:
        metadata = dict(record.metadata)
        try:
            json.dumps(metadata)
        except (TypeError, ValueError) as exc:
            raise VectorStoreError(
                "chunk metadata is not JSON serialisable",
                code="invalid_metadata",
                details={"document_id": str(record.document_id)},
            ) from exc
        return metadata

    def upsert_chunks(self, records: Sequence[VectorRecord]) -> int:
        batch = list(records)
        if not batch:
            return 0

        chunk_indexes = resolve_chunk_indexes(batch)
        with self._session_scope() as session:
            for record, chunk_index in zip(batch, chunk_indexes, strict=True):
                validated_emb = self._validated_embedding(record.embedding)
                c_type = self._validated_chunk_type(record.chunk_type)
                m_json = self._metadata_json(record)
                c_hash = record_content_hash(record)
                ec_hash = record_embedding_config_hash(record, self.embedding_config_hash)
                t_count = record_token_count(record)

                existing = (
                    session.query(DocumentChunk)
                    .filter(
                        DocumentChunk.document_id == record.document_id,
                        DocumentChunk.chunk_index == chunk_index,
                    )
                    .first()
                )
                if existing:
                    existing.content = record.content
                    existing.content_hash = c_hash
                    existing.page_start = record.page_start
                    existing.page_end = record.page_end
                    existing.section_heading = record.section_heading
                    existing.chunk_type = c_type
                    existing.token_count = t_count
                    existing.metadata_json = m_json
                    existing.embedding = validated_emb
                    existing.embedding_config_hash = ec_hash
                else:
                    new_chunk = DocumentChunk(
                        id=record.chunk_id,
                        document_id=record.document_id,
                        chunk_index=chunk_index,
                        content=record.content,
                        content_hash=c_hash,
                        page_start=record.page_start,
                        page_end=record.page_end,
                        section_heading=record.section_heading,
                        chunk_type=c_type,
                        token_count=t_count,
                        metadata_json=m_json,
                        embedding=validated_emb,
                        embedding_config_hash=ec_hash,
                    )
                    session.add(new_chunk)
        return len(batch)

    def search(
        self,
        embedding: Sequence[float],
        workspace_id: UUID,
        *,
        limit: int = 10,
        document_ids: Sequence[UUID] | None = None,
        chunk_types: Sequence[str] | None = None,
    ) -> list[SearchHit]:
        effective_limit = clamp_limit(limit)
        query_vector = np.asarray(self._validated_embedding(embedding), dtype=np.float64)

        if document_ids is not None and not list(document_ids):
            return []
        if chunk_types is not None and not list(chunk_types):
            return []

        with self._session_scope() as session:
            stmt = (
                select(
                    DocumentChunk.id.label("chunk_id"),
                    DocumentChunk.document_id.label("document_id"),
                    Document.workspace_id.label("workspace_id"),
                    DocumentChunk.content.label("content"),
                    DocumentChunk.embedding.label("embedding"),
                    DocumentChunk.page_start.label("page_start"),
                    DocumentChunk.page_end.label("page_end"),
                    DocumentChunk.section_heading.label("section_heading"),
                    DocumentChunk.chunk_type.label("chunk_type"),
                    DocumentChunk.metadata_json.label("metadata_json"),
                    Document.document_title.label("document_title"),
                    Document.company_name.label("company_name"),
                    Document.document_type.label("document_type"),
                    Document.fiscal_period.label("fiscal_period"),
                )
                .select_from(DocumentChunk)
                .join(Document, Document.id == DocumentChunk.document_id)
                .where(Document.workspace_id == workspace_id)
            )

            if document_ids is not None:
                stmt = stmt.where(Document.id.in_(list(document_ids)))

            if chunk_types is not None:
                normalised = [self._validated_chunk_type(ct) for ct in chunk_types]
                stmt = stmt.where(DocumentChunk.chunk_type.in_(normalised))

            rows = session.execute(stmt).all()
            if not rows:
                return []

            matrix = np.asarray([r.embedding for r in rows], dtype=np.float64)
            query_norm = float(np.linalg.norm(query_vector))
            norms = np.linalg.norm(matrix, axis=1)
            denominator = norms * query_norm
            similarities = np.zeros(matrix.shape[0], dtype=np.float64)
            non_zero = denominator > 0.0
            if bool(np.any(non_zero)):
                similarities[non_zero] = (matrix[non_zero] @ query_vector) / denominator[non_zero]
            similarities = np.clip(similarities, -1.0, 1.0)

            ranked_indices = np.argsort(-similarities)[:effective_limit]

            hits = []
            for idx in ranked_indices:
                row = rows[idx]
                hits.append(
                    SearchHit(
                        chunk_id=row.chunk_id,
                        document_id=row.document_id,
                        workspace_id=row.workspace_id,
                        content=row.content,
                        score=float(similarities[idx]),
                        page_start=row.page_start,
                        page_end=row.page_end,
                        section_heading=row.section_heading,
                        chunk_type=row.chunk_type,
                        metadata=dict(row.metadata_json or {}),
                        document_title=row.document_title,
                        company_name=row.company_name,
                        document_type=row.document_type,
                        fiscal_period=row.fiscal_period,
                    )
                )
            return hits

    def delete_by_document(self, document_id: UUID) -> int:
        with self._session_scope() as session:
            stmt = delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
            result = session.execute(stmt)
            return int(result.rowcount or 0)

    delete_document_chunks = delete_by_document

    def count_by_workspace(self, workspace_id: UUID) -> int:
        with self._session_scope() as session:
            stmt = (
                select(func.count())
                .select_from(DocumentChunk)
                .join(Document, Document.id == DocumentChunk.document_id)
                .where(Document.workspace_id == workspace_id)
            )
            return int(session.execute(stmt).scalar_one())

    def count_by_document(self, document_id: UUID) -> int:
        with self._session_scope() as session:
            stmt = (
                select(func.count())
                .select_from(DocumentChunk)
                .where(DocumentChunk.document_id == document_id)
            )
            return int(session.execute(stmt).scalar_one())
