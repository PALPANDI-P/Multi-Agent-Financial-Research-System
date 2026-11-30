"""The Document Agent: the owner of a single ingestion attempt.

The agent is the component that connects the *business* side of the
ingestion (the document row, the processing job) with the *mechanical* side
(the :class:`~app.ingestion.pipeline.IngestionPipeline`).  It is the only
place that knows both.

Responsibilities
----------------
1. load the document and make sure that it exists,
2. find (or create) the processing job of the document,
3. mark the job as running - this counts the attempt,
4. run the pipeline,
5. close the job (completed or failed) and persist the extracted metadata.

Failure contract
----------------
A failure of the pipeline is **recorded, not raised**: the document and the
job carry the error, the agent returns a :class:`ProcessingOutcome` with the
status ``FAILED`` and the caller decides what to do next.  Only a *missing*
document raises (:class:`~app.core.exceptions.NotFoundError`), because that
is a programming error of the caller and not a processing failure.

The agent never leaves the job or the document in a non-terminal state: both
are closed before the outcome is returned.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.enums import ProcessingJobStatus, ProcessingStatus
from app.core.exceptions import NotFoundError
from app.core.logging import get_logger
from app.ingestion.contracts import DocumentExtractionMetadata
from app.ingestion.pipeline import (
    IngestionPipeline,
    error_code_of,
    error_message_of,
)
from app.repositories.document_repository import DocumentRepository
from app.repositories.job_repository import ProcessingJobRepository
from app.services.document_service import DocumentService

__all__ = ["DocumentAgent", "ProcessingOutcome"]

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class ProcessingOutcome:
    """The outcome of a single processing attempt."""

    document_id: UUID
    status: ProcessingStatus
    job_id: UUID | None
    attempt_count: int
    chunk_count: int
    page_count: int
    error_code: str | None
    error_message: str | None


class DocumentAgent:
    """Runs the ingestion pipeline for a single document."""

    def __init__(
        self,
        *,
        pipeline: IngestionPipeline,
        document_service: DocumentService,
        session_factory: Callable[[], Session],
    ) -> None:
        """Create the agent.

        Parameters
        ----------
        pipeline:
            The pipeline that does the actual work.
        document_service:
            Service that owns the document row (and the status bookkeeping).
        session_factory:
            Callable that returns a fresh :class:`~sqlalchemy.orm.Session`.
            The agent opens and closes its sessions itself, therefore the
            factory must return a session the agent may dispose of.
        """
        self._pipeline = pipeline
        self._document_service = document_service
        self._session_factory = session_factory

    # ------------------------------------------------------------------
    # public API
    # ------------------------------------------------------------------
    @property
    def session_factory(self) -> Callable[[], Session]:
        """Return the session factory the agent works with."""
        return self._session_factory

    def process(self, document_id: UUID) -> ProcessingOutcome:
        """Process the document *document_id* and return the outcome.

        Raises
        ------
        app.core.exceptions.NotFoundError
            If the document does not exist.
        """
        document = self._document_service.get_document(document_id)
        storage_key = self._storage_key(document_id)
        job_id = self._ensure_job(document_id)
        self._mark_running(job_id)

        try:
            result = self._pipeline.run(
                document_id=document_id,
                storage_key=storage_key,
                content_hash=document.content_hash,
                workspace_id=document.workspace_id,
            )
        except Exception as exc:
            return self._fail(document_id, job_id, exc)

        # Run financial extraction after pipeline completion and persist metrics.
        
        try:
            from app.agents.financial_extraction_agent import FinancialExtractionAgent
            from app.repositories.financial_metric_repository import FinancialMetricRepository

            agent = FinancialExtractionAgent(session_factory=self._session_factory)
            extraction = agent.extract(
                document_id=document_id,
                workspace_id=document.workspace_id,
            )

            extracted_metrics = getattr(extraction, "metrics", []) or []
            extraction_errors = getattr(extraction, "errors", []) or []

            if extraction_errors:
                raise RuntimeError(
                    f"Financial extraction returned errors: {extraction_errors}"
                )

            if not extracted_metrics:
                logger.warning(
                    "Financial extraction returned no metrics for document %s. "
                    "Existing metrics were preserved.",
                    document_id,
                )
            else:
                if (
                    str(getattr(extraction, "document_id", "")) != str(document_id)
                    or str(getattr(extraction, "workspace_id", ""))
                    != str(document.workspace_id)
                ):
                    raise RuntimeError(
                        "Extraction result document/workspace does not match "
                        "the requested document."
                    )

                
            valid_metrics = [
                metric
                for metric in extracted_metrics
                if (
                    getattr(metric, "metric_type", None)
                    and getattr(metric, "metric_name", None)
                    and getattr(metric, "metric_value", None) is not None
                )
            ]

            if not valid_metrics:
                logger.warning(
                    "No valid financial metrics found for document %s. "
                    "Existing metrics were preserved.",
                    document_id,
                )
            else:
                with self._session_factory() as session:
                    repo = FinancialMetricRepository(session)
                    repo.delete_by_document(document_id, commit=False)

                    for metric in valid_metrics:
                        repo.create(
                            workspace_id=document.workspace_id,
                            document_id=document_id,
                            metric_type=metric.metric_type,
                            metric_name=metric.metric_name,
                            metric_value=metric.metric_value,
                            currency=getattr(metric, "currency", None),
                            unit=getattr(metric, "unit", None),
                            context={
                                "reporting_period": getattr(
                                    metric, "reporting_period", None
                                )
                            },
                            source_document_chunk=str(
                                getattr(metric, "source_document_chunk", None)
                                or getattr(metric, "source_evidence", None)
                                or getattr(metric, "source_excerpt", None)
                                or ""
                            ),
                            is_estimated=bool(
                                getattr(metric, "is_estimated", False)
                            ),
                            is_projected=bool(
                                getattr(metric, "is_projected", False)
                            ),
                            notes=getattr(metric, "notes", None),
                            commit=False,
                        )

                    session.commit()

        except Exception as exc:
            logger.warning(
                "Financial extraction for document %s failed: %s. "
                "Existing metrics were preserved if the transaction was not committed.",
                document_id,
                exc,
            )

                # Automatically calculate financial ratios and run red-flag analysis.
        try:
            from app.agents.red_flag_agent import RedFlagAgent
            from app.repositories.financial_metric_repository import (
                FinancialMetricRepository,
            )
            from app.services.financial_validation_calculation_service import (
                FinancialValidationAndCalculationService,
            )

            # Load the metrics saved for this specific document.
            with self._session_factory() as session:
                metric_repo = FinancialMetricRepository(session)
                metric_rows = metric_repo.list_by_document(
                    document_id,
                    workspace_id=document.workspace_id,
                    limit=100000,
                    offset=0,
                )

                metrics = []
                for row in metric_rows:
                    context = getattr(row, "context", None) or {}

                    metrics.append({
                        "metric_type": row.metric_type,
                        "metric_name": row.metric_name,
                        "metric_value": row.metric_value,
                        "currency": getattr(row, "currency", None),
                        "unit": getattr(row, "unit", None),
                        "reporting_period": (
                            context.get("reporting_period")
                            or context.get("period")
                            or context.get("fiscal_period")
                        ),
                        "source_evidence": getattr(
                            row, "source_document_chunk", None
                        ),
                        "context": context,
                    })

            logger.info(
                "Red-flag input diagnostics for document %s: "
                "metric_count=%s, metrics=%s",
                document_id,
                len(metrics),
                [
                    {
                        "type": m.get("metric_type"),
                        "name": m.get("metric_name"),
                        "period": m.get("reporting_period"),
                        "currency": m.get("currency"),
                        "unit": m.get("unit"),
                    }
                    for m in metrics
                ],
            )


            if metrics:
                calculation_service = FinancialValidationAndCalculationService(
                    session_factory=self._session_factory,
                )

                calculations = calculation_service.calculate_and_store(
                    metrics=metrics,
                    workspace_id=document.workspace_id,
                    document_id=document_id,
                )

                logger.info(
                    "Saved %s financial calculations for document %s",
                    len(calculations or []),
                    document_id,
                )

                red_flag_agent = RedFlagAgent(
                    session_factory=self._session_factory,
                )

                red_flag_result = red_flag_agent.analyze_and_store(
                    workspace_id=document.workspace_id,
                    document_id=document_id,
                )

                
                logger.info(
                    "Red-flag analysis completed: document=%s, "
                    "metrics=%s, calculations=%s, findings=%s, warnings=%s",
                    document_id,
                    getattr(red_flag_result, "metrics_count", None),
                    getattr(red_flag_result, "calculations_count", None),
                    len(getattr(red_flag_result, "findings", []) or []),
                    getattr(red_flag_result, "warnings", []),
                )

            else:
                logger.warning(
                    "No saved financial metrics available for analysis "
                    "of document %s",
                    document_id,
                )

        except Exception:
            logger.exception(
                "Financial calculations or red-flag analysis failed "
                "for document %s",
                document_id,
            )
        self._mark_completed(job_id)
        self._apply_metadata(document_id, result.metadata)

        return ProcessingOutcome(
            document_id=document_id,
            status=ProcessingStatus.COMPLETED,
            job_id=job_id,
            attempt_count=self._attempt_count(job_id),
            chunk_count=result.chunk_count,
            page_count=result.page_count,
            error_code=None,
            error_message=None,
        )

    # ------------------------------------------------------------------
    # internals
    # ------------------------------------------------------------------
    def _storage_key(self, document_id: UUID) -> str:
        """Return the storage key of the document.

        The public summary of the document service does not carry the storage
        key - it is an implementation detail of the storage backend - so the
        row is read directly.
        """
        with self._session_factory() as session:
            record = DocumentRepository(session).get(document_id)
            if record is None:
                raise NotFoundError(
                    f"the document {document_id} does not exist",
                    details={"document_id": str(document_id)},
                )
            return record.storage_key

    def _ensure_job(self, document_id: UUID) -> UUID:
        """Return the id of the job of the document and create it when needed."""
        with self._session_factory() as session:
            repository = ProcessingJobRepository(session)
            job = repository.get_latest(document_id)
            if job is None:
                job = repository.create(
                    document_id=document_id,
                    status=ProcessingJobStatus.QUEUED,
                )
            return job.id

    def _mark_running(self, job_id: UUID) -> None:
        """Mark the job as running; this counts the attempt."""
        with self._session_factory() as session:
            ProcessingJobRepository(session).mark_running(job_id)

    def _mark_completed(self, job_id: UUID) -> None:
        """Mark the job as completed."""
        with self._session_factory() as session:
            ProcessingJobRepository(session).mark_completed(job_id)

    def _mark_failed(
        self,
        job_id: UUID,
        *,
        error_code: str,
        error_message: str,
    ) -> None:
        """Mark the job as failed and record the error on it."""
        with self._session_factory() as session:
            ProcessingJobRepository(session).mark_failed(
                job_id,
                error_code=error_code,
                error_message=error_message,
            )

    def _attempt_count(self, job_id: UUID) -> int:
        """Return the number of attempts of the job *job_id*."""
        with self._session_factory() as session:
            job = ProcessingJobRepository(session).get(job_id)
            if job is None:
                return 0
            return int(job.attempt_count or 0)

    def _apply_metadata(
        self,
        document_id: UUID,
        metadata: DocumentExtractionMetadata,
    ) -> None:
        """Persist the metadata that the extraction stage detected.

        The detected metadata may only **fill empty fields**: a value that
        was supplied when the document was registered is never overwritten
        by a heuristic of the extraction.  The rule itself is implemented
        by :meth:`DocumentService.apply_extraction_metadata`.

        The document is already ``completed`` at this point, therefore a
        failure of the (secondary) metadata write is logged and never
        changes the outcome of the attempt.
        """
        try:
            self._document_service.apply_extraction_metadata(document_id, metadata)
        except Exception:
            logger.exception(
                "the extracted metadata of the document %s could not be written",
                document_id,
            )

    def _fail(
        self,
        document_id: UUID,
        job_id: UUID,
        exc: Exception,
    ) -> ProcessingOutcome:
        """Record the failure of the attempt and return the outcome."""
        error_code = error_code_of(exc)
        error_message = error_message_of(exc)

        logger.error(
            "the processing of the document %s failed: %s",
            document_id,
            error_message,
            extra={
                "document_id": str(document_id),
                "job_id": str(job_id),
                "error_code": error_code,
            },
        )

        try:
            self._mark_failed(
                job_id,
                error_code=error_code,
                error_message=error_message,
            )
        except Exception:  # the original failure must not be masked
            logger.exception(
                "the failure of the document %s could not be recorded on its job",
                document_id,
            )

        return ProcessingOutcome(
            document_id=document_id,
            status=ProcessingStatus.FAILED,
            job_id=job_id,
            attempt_count=self._attempt_count(job_id),
            chunk_count=0,
            page_count=0,
            error_code=error_code,
            error_message=error_message,
        )