from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

from app.agents.red_flag_agent import RedFlagAgent, RedFlagFinding
from app.repositories import red_flag_finding_repository


class FakeSession:
    def commit(self):
        pass

    def flush(self):
        pass


class FakeRepository:
    rows = []

    def __init__(self, session):
        pass

    def list_by_document(
        self, document_id, *, workspace_id=None, **kwargs
    ):
        return [
            row for row in self.rows
            if row.document_id == document_id
            and row.workspace_id == workspace_id
        ]

    def list_by_workspace(self, workspace_id, **kwargs):
        return [
            row for row in self.rows
            if row.workspace_id == workspace_id
        ]

    def create(self, **kwargs):
        kwargs.pop("commit", None)
        row = SimpleNamespace(id=uuid4(), **kwargs)
        self.rows.append(row)
        return row


@contextmanager
def fake_session_factory():
    yield FakeSession()


def setup_repository(monkeypatch):
    FakeRepository.rows = []
    monkeypatch.setattr(
        red_flag_finding_repository,
        "RedFlagFindingRepository",
        FakeRepository,
    )


def make_finding(workspace_id, document_id):
    return RedFlagFinding(
        workspace_id=workspace_id,
        document_id=document_id,
        flag_type="declining_revenue",
        severity="high",
        title="Declining revenue",
        description="Revenue declined.",
        evidence={
            "rule": "declining_revenue",
            "period": "2024",
        },
        finding_metadata={
            "rule": "declining_revenue",
            "period": "2024",
        },
        reporting_period="2024",
        fact="Revenue declined in 2024.",
    )


def test_repeated_persistence_does_not_create_duplicates(monkeypatch):
    setup_repository(monkeypatch)

    workspace_id = uuid4()
    document_id = uuid4()
    agent = RedFlagAgent(session_factory=fake_session_factory)

    agent.persist_findings(
        [make_finding(workspace_id, document_id)],
        workspace_id=workspace_id,
        document_id=document_id,
    )

    agent.persist_findings(
        [make_finding(workspace_id, document_id)],
        workspace_id=workspace_id,
        document_id=document_id,
    )

    assert len(FakeRepository.rows) == 1


def test_persistence_preserves_resolved_status_and_notes(monkeypatch):
    setup_repository(monkeypatch)

    workspace_id = uuid4()
    document_id = uuid4()

    existing = SimpleNamespace(
        id=uuid4(),
        workspace_id=workspace_id,
        document_id=document_id,
        financial_metric_id=None,
        financial_calculation_id=None,
        flag_type="declining_revenue",
        title="Declining revenue",
        finding_metadata={
            "rule": "declining_revenue",
            "period": "2024",
        },
        status="resolved",
        resolution_notes="Reviewed and accepted.",
    )

    FakeRepository.rows.append(existing)

    finding = make_finding(workspace_id, document_id)
    agent = RedFlagAgent(session_factory=fake_session_factory)

    agent.persist_findings(
        [finding],
        workspace_id=workspace_id,
        document_id=document_id,
    )

    assert len(FakeRepository.rows) == 1
    assert existing.status == "resolved"
    assert existing.resolution_notes == "Reviewed and accepted."
    assert finding.status == "resolved"
    assert finding.resolution_notes == "Reviewed and accepted."


def test_findings_are_isolated_by_document(monkeypatch):
    setup_repository(monkeypatch)

    workspace_id = uuid4()
    document_one = uuid4()
    document_two = uuid4()

    existing = SimpleNamespace(
        id=uuid4(),
        workspace_id=workspace_id,
        document_id=document_one,
        financial_metric_id=None,
        financial_calculation_id=None,
        flag_type="declining_revenue",
        title="Declining revenue",
        finding_metadata={
            "rule": "declining_revenue",
            "period": "2024",
        },
        status="open",
        resolution_notes=None,
    )

    FakeRepository.rows.append(existing)

    agent = RedFlagAgent(session_factory=fake_session_factory)

    agent.persist_findings(
        [make_finding(workspace_id, document_two)],
        workspace_id=workspace_id,
        document_id=document_two,
    )

    assert len(FakeRepository.rows) == 2
    assert FakeRepository.rows[0].document_id == document_one
    assert FakeRepository.rows[1].document_id == document_two
