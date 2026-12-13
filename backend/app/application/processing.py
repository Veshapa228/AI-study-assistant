"""Background document processing: extract, chunk, embed and store (ADR 0004, ADR 0009).

Each job runs in short transactions so no database lock is held while a file is parsed or while
the embedding API is called:

1. Claim: lock the next runnable job with ``FOR UPDATE SKIP LOCKED`` and mark it running.
2. Work (no transaction): read the stored file, extract text, chunk, call the embedder.
3. Finish: lock the document row, replace its chunks (with vectors) and record usage/result.

If the worker crashes between steps 1 and 3, the job stays ``running`` until
``processing_stale_after_seconds`` has passed, then another worker claims it again (NFR-REL-1).
"""

from __future__ import annotations

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeout
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from app.ai.embeddings import EmbeddingClient
from app.ai.usage import record_embedding_usage
from app.application.notifications import NotificationService
from app.application.usage_quotas import UsageQuotaService
from app.config.settings import Settings
from app.data.models.document import DocumentChunk, ProcessingJob
from app.data.repositories.documents import (
    DocumentChunkRepository,
    DocumentRepository,
    ProcessingJobRepository,
)
from app.documents.chunking import TextChunk, chunk_sections
from app.documents.extractors import extract_document
from app.documents.storage import FileStorage
from app.documents.types import DocumentFormat, ExtractedDocument
from app.domain.enums import DocumentStatus, JobStatus, NotificationEventType
from app.domain.exceptions import (
    EmptyDocumentError,
    ServiceUnavailableError,
    UnreadableDocumentError,
    UsageQuotaExceededError,
)

QUOTA_FAILED_CODE = "USAGE_QUOTA_EXCEEDED"
QUOTA_FAILED_MESSAGE = "Monthly embedding limit reached. Indexing is paused until the quota resets."
SITE_LIMIT_FAILED_CODE = "SITE_DAILY_LIMIT"
SITE_LIMIT_FAILED_MESSAGE = "Today's site-wide limit for processing documents is reached."

logger = logging.getLogger(__name__)

PROCESSING_FAILED_CODE = "PROCESSING_FAILED"
PROCESSING_FAILED_MESSAGE = "This file could not be processed. Please try again later."
EMBEDDING_FAILED_CODE = "EMBEDDING_FAILED"
EMBEDDING_FAILED_MESSAGE = "Document text was extracted, but embedding failed. Please retry."


@dataclass(frozen=True, slots=True)
class _ClaimedJob:
    job_id: uuid.UUID
    document_id: uuid.UUID
    user_id: uuid.UUID
    storage_key: str
    document_format: DocumentFormat
    attempts: int


class DocumentProcessor:
    def __init__(
        self,
        session_factory: sessionmaker[Session],
        settings: Settings,
        storage: FileStorage,
        embeddings: EmbeddingClient,
    ) -> None:
        self._session_factory = session_factory
        self._settings = settings
        self._storage = storage
        self._embeddings = embeddings

    def _extract_with_timeout(
        self, data: bytes, document_format: DocumentFormat
    ) -> ExtractedDocument:
        """Run extract_document with a wall-clock timeout (SEC-05)."""
        timeout = self._settings.document_extract_timeout_seconds
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(extract_document, data, document_format)
            return future.result(timeout=timeout)

    def process_next(self) -> bool:
        """Process one job. Returns ``False`` when no job was waiting."""
        claimed = self._claim()
        if claimed is None:
            return False
        if claimed.attempts > self._settings.processing_max_attempts:
            self._fail(claimed, PROCESSING_FAILED_CODE, PROCESSING_FAILED_MESSAGE)
            return True

        try:
            data = self._storage.read(claimed.storage_key)
            extracted = self._extract_with_timeout(data, claimed.document_format)
            chunks = chunk_sections(
                extracted.sections,
                chunk_size=self._settings.document_chunk_size_chars,
                chunk_overlap=self._settings.document_chunk_overlap_chars,
            )
            with self._session_factory() as session:
                UsageQuotaService(session, self._settings).ensure_embedding_quota(claimed.user_id)
            embed_result = self._embeddings.embed(
                [chunk.content for chunk in chunks],
                input_type="search_document",
            )
        except (EmptyDocumentError, UnreadableDocumentError) as exc:
            self._fail(claimed, exc.code, exc.message)
            return True
        except FuturesTimeout:
            self._fail(
                claimed,
                PROCESSING_FAILED_CODE,
                "Document extraction timed out. Try a smaller file or retry later.",
            )
            return True
        except UsageQuotaExceededError as exc:
            if exc.details.get("reason") == "site_daily_limit":
                self._fail(claimed, SITE_LIMIT_FAILED_CODE, SITE_LIMIT_FAILED_MESSAGE)
            else:
                self._fail(claimed, QUOTA_FAILED_CODE, QUOTA_FAILED_MESSAGE)
            return True
        except ServiceUnavailableError as exc:
            logger.warning(
                "Embedding unavailable for document %s (attempt %d): %s",
                claimed.document_id,
                claimed.attempts,
                type(exc).__name__,
            )
            if claimed.attempts >= self._settings.processing_max_attempts:
                self._fail(claimed, EMBEDDING_FAILED_CODE, EMBEDDING_FAILED_MESSAGE)
            else:
                self._requeue(claimed, type(exc).__name__)
            return True
        except Exception as exc:
            logger.warning(
                "Processing document %s failed (attempt %d): %s",
                claimed.document_id,
                claimed.attempts,
                type(exc).__name__,
            )
            if claimed.attempts >= self._settings.processing_max_attempts:
                self._fail(claimed, PROCESSING_FAILED_CODE, PROCESSING_FAILED_MESSAGE)
            else:
                self._requeue(claimed, type(exc).__name__)
            return True

        if len(embed_result.vectors) != len(chunks):
            logger.warning(
                "Embedding count mismatch for document %s (%d vectors, %d chunks)",
                claimed.document_id,
                len(embed_result.vectors),
                len(chunks),
            )
            if claimed.attempts >= self._settings.processing_max_attempts:
                self._fail(claimed, EMBEDDING_FAILED_CODE, EMBEDDING_FAILED_MESSAGE)
            else:
                self._requeue(claimed, "EmbeddingCountMismatch")
            return True

        self._complete(
            claimed,
            chunks,
            vectors=embed_result.vectors,
            embedding_model=embed_result.model,
            embedding_provider=embed_result.provider,
            input_tokens=embed_result.input_tokens,
            page_count=extracted.page_count,
        )
        return True

    def _claim(self) -> _ClaimedJob | None:
        now = datetime.now(UTC)
        stale_before = now - timedelta(seconds=self._settings.processing_stale_after_seconds)
        with self._session_factory() as session:
            job = ProcessingJobRepository(session).claim_next(stale_before=stale_before, now=now)
            if job is None:
                return None
            document = DocumentRepository(session).get_for_update(job.document_id, skip_locked=True)
            if document is None:
                return None
            job.status = JobStatus.RUNNING.value
            job.locked_at = now
            job.run_after = None
            job.attempts += 1
            document.status = DocumentStatus.PROCESSING.value
            claimed = _ClaimedJob(
                job_id=job.id,
                document_id=document.id,
                user_id=document.user_id,
                storage_key=document.storage_key,
                document_format=DocumentFormat(document.file_type),
                attempts=job.attempts,
            )
            session.commit()
        logger.info("Processing document %s (attempt %d)", claimed.document_id, claimed.attempts)
        return claimed

    def _complete(
        self,
        claimed: _ClaimedJob,
        chunks: list[TextChunk],
        *,
        vectors: list[list[float]],
        embedding_model: str,
        embedding_provider: str,
        input_tokens: int,
        page_count: int | None,
    ) -> None:
        with self._session_factory() as session:
            document = DocumentRepository(session).get_for_update(claimed.document_id)
            job = ProcessingJobRepository(session).get(claimed.job_id)
            if document is None or job is None:
                logger.info("Document %s was deleted during processing", claimed.document_id)
                return
            DocumentChunkRepository(session).replace_for_document(
                document,
                [
                    DocumentChunk(
                        document_id=document.id,
                        user_id=document.user_id,
                        chunk_index=chunk.chunk_index,
                        content=chunk.content,
                        page_start=chunk.page_start,
                        page_end=chunk.page_end,
                        token_count=max(1, len(chunk.content.split())),
                        embedding=vector,
                        embedding_model=embedding_model,
                    )
                    for chunk, vector in zip(chunks, vectors, strict=True)
                ],
            )
            record_embedding_usage(
                session,
                user_id=document.user_id,
                provider=embedding_provider,
                model=embedding_model,
                input_tokens=input_tokens,
            )
            document.status = DocumentStatus.READY.value
            document.page_count = page_count
            document.error_code = None
            document.error_message = None
            document.processed_at = datetime.now(UTC)
            _finish_job(job, JobStatus.DONE, last_error=None)
            NotificationService(session).create(
                document.user_id,
                NotificationEventType.DOCUMENT_READY,
                resource_type="document",
                resource_id=document.id,
                resource_title=document.original_filename,
                href=f"/subject.html?id={document.subject_id}",
            )
            session.commit()
        logger.info("Document %s is ready (%d chunks)", claimed.document_id, len(chunks))

    def _fail(self, claimed: _ClaimedJob, code: str, message: str) -> None:
        with self._session_factory() as session:
            document = DocumentRepository(session).get_for_update(claimed.document_id)
            job = ProcessingJobRepository(session).get(claimed.job_id)
            if document is None or job is None:
                return
            document.status = DocumentStatus.FAILED.value
            document.error_code = code
            document.error_message = message
            _finish_job(job, JobStatus.FAILED, last_error=code)
            NotificationService(session).create(
                document.user_id,
                NotificationEventType.DOCUMENT_FAILED,
                resource_type="document",
                resource_id=document.id,
                resource_title=document.original_filename,
                href=f"/subject.html?id={document.subject_id}",
            )
            session.commit()
        logger.info("Document %s failed: %s", claimed.document_id, code)

    def _requeue(self, claimed: _ClaimedJob, error_type: str) -> None:
        with self._session_factory() as session:
            document = DocumentRepository(session).get_for_update(claimed.document_id)
            job = ProcessingJobRepository(session).get(claimed.job_id)
            if document is None or job is None:
                return
            document.status = DocumentStatus.PENDING.value
            _finish_job(job, JobStatus.PENDING, last_error=error_type)
            # Exponential backoff: base, 2x base, 4x base ... so transient outages can recover.
            delay = self._settings.processing_retry_backoff_seconds * 2 ** max(
                0, claimed.attempts - 1
            )
            job.run_after = datetime.now(UTC) + timedelta(seconds=delay) if delay > 0 else None
            session.commit()


def _finish_job(job: ProcessingJob, status: JobStatus, *, last_error: str | None) -> None:
    job.status = status.value
    job.locked_at = None
    job.last_error = last_error[:100] if last_error else None
