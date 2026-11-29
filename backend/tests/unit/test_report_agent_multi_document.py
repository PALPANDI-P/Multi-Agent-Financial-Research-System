from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.agents.report_agent import ReportAgent


class FakeSession:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeDocumentRepository:
    documents = []

    def __init__(self, session):
        pass

    def list_by_ids(self, document_ids):
        return [
            document
            for document in self.documents
            if document.id in document_ids
        ]


class FakeMetricRepository:
    metrics_by_document = {}
    workspace_metrics = []

    def __init__(self, session):
        pass

    def list_by_document(self, document_id, *, limit=100, offset=0):
        return self.metrics_by_document.get(document_id, [])

    def list_by_workspace(self, workspace_id, *, limit=100, offset=0):
        return self.workspace_metrics


class FakeCalculationRepository:
    calculations = []

    def __init__(self, session):
        pass

    def list_by_workspace(self, workspace_id, *, calculation_type=None,
                          limit=100, offset=0):
        return self.calculations


@pytest.fixture
def report_agent_repositories(monkeypatch):
    import app.repositories.document_repository as document_module
    import app.repositories.financial_metric_repository as metric_module
    import app.repositories.financial_calculation_repository as calculation_module

    monkeypatch.setattr(
        document_module, "DocumentRepository", FakeDocumentRepository
    )
    monkeypatch.setattr(
        metric_module, "FinancialMetricRepository", FakeMetricRepository
    )
    monkeypatch.setattr(
        calculation_module,
        "FinancialCalculationRepository",
        FakeCalculationRepository,
    )

    FakeDocumentRepository.documents = []
    FakeMetricRepository.metrics_by_document = {}
    FakeMetricRepository.workspace_metrics = []
    FakeCalculationRepository.calculations = []

    return ReportAgent(session_factory=FakeSession)


def test_multiple_selected_documents_load_only_their_data(
    report_agent_repositories,
):
    agent = report_agent_repositories

    workspace_id = uuid4()
    document_a = uuid4()
    document_b = uuid4()
    document_unselected = uuid4()

    FakeDocumentRepository.documents = [
        SimpleNamespace(id=document_a, workspace_id=workspace_id),
        SimpleNamespace(id=document_b, workspace_id=workspace_id),
        SimpleNamespace(id=document_unselected, workspace_id=workspace_id),
    ]

    metric_a = SimpleNamespace(document_id=document_a, metric_name="Revenue A")
    metric_b = SimpleNamespace(document_id=document_b, metric_name="Revenue B")
    metric_unselected = SimpleNamespace(
        document_id=document_unselected, metric_name="Revenue Other"
    )

    FakeMetricRepository.metrics_by_document = {
        document_a: [metric_a],
        document_b: [metric_b],
        document_unselected: [metric_unselected],
    }

    calculation_a = SimpleNamespace(
        calculation_metadata={"document_id": str(document_a)}
    )
    calculation_b = SimpleNamespace(
        calculation_metadata={"document_id": str(document_b)}
    )
    calculation_unselected = SimpleNamespace(
        calculation_metadata={"document_id": str(document_unselected)}
    )

    FakeCalculationRepository.calculations = [
        calculation_a,
        calculation_b,
        calculation_unselected,
    ]

    metrics, calculations = agent._load_from_db(
        workspace_id,
        None,
        [document_a, document_b],
    )

    assert metrics == [metric_a, metric_b]
    assert calculations == [calculation_a, calculation_b]


def test_duplicate_document_ids_are_deduplicated(
    report_agent_repositories,
):
    agent = report_agent_repositories

    workspace_id = uuid4()
    document_id = uuid4()

    FakeDocumentRepository.documents = [
        SimpleNamespace(id=document_id, workspace_id=workspace_id)
    ]

    metric = SimpleNamespace(document_id=document_id)
    FakeMetricRepository.metrics_by_document = {
        document_id: [metric]
    }

    metrics, calculations = agent._load_from_db(
        workspace_id,
        None,
        [document_id, document_id],
    )

    assert metrics == [metric]
    assert calculations == []


def test_missing_selected_document_is_rejected(
    report_agent_repositories,
):
    agent = report_agent_repositories

    workspace_id = uuid4()
    missing_document_id = uuid4()

    FakeDocumentRepository.documents = []

    with pytest.raises(ValueError, match="were not found"):
        agent._load_from_db(
            workspace_id,
            None,
            [missing_document_id],
        )


def test_document_from_another_workspace_is_rejected(
    report_agent_repositories,
):
    agent = report_agent_repositories

    workspace_id = uuid4()
    another_workspace_id = uuid4()
    foreign_document_id = uuid4()

    FakeDocumentRepository.documents = [
        SimpleNamespace(
            id=foreign_document_id,
            workspace_id=another_workspace_id,
        )
    ]

    with pytest.raises(ValueError, match="do not belong"):
        agent._load_from_db(
            workspace_id,
            None,
            [foreign_document_id],
        )


def test_empty_document_selection_is_rejected(
    report_agent_repositories,
):
    agent = report_agent_repositories

    with pytest.raises(ValueError, match="At least one document ID"):
        agent._load_from_db(
            uuid4(),
            None,
            [],
        )


def test_workspace_wide_report_keeps_existing_behavior(
    report_agent_repositories,
):
    agent = report_agent_repositories

    workspace_id = uuid4()

    workspace_metric = SimpleNamespace(metric_name="Workspace Revenue")
    workspace_calculation = SimpleNamespace(
        calculation_metadata={"document_id": str(uuid4())}
    )

    FakeMetricRepository.workspace_metrics = [workspace_metric]
    FakeCalculationRepository.calculations = [workspace_calculation]

    metrics, calculations = agent._load_from_db(
        workspace_id,
        None,
        None,
    )

    assert metrics == [workspace_metric]
    assert calculations == [workspace_calculation]


def test_red_flags_are_loaded_when_metrics_are_already_supplied(
    report_agent_repositories, monkeypatch
):
    import app.repositories.red_flag_finding_repository as red_flag_module

    agent = report_agent_repositories

    workspace_id = uuid4()
    document_id = uuid4()

    FakeDocumentRepository.documents = [
        SimpleNamespace(id=document_id, workspace_id=workspace_id)
    ]

    finding = SimpleNamespace(
        document_id=document_id,
        severity="high",
        description="Unusual financial risk",
    )

    class FakeRedFlagRepository:
        def __init__(self, session):
            pass

        def list_by_document(self, selected_id, *, limit=100, offset=0):
            return [finding] if selected_id == document_id else []

    monkeypatch.setattr(
        red_flag_module,
        "RedFlagFindingRepository",
        FakeRedFlagRepository,
    )

    result = agent._generate(
        workspace_id=workspace_id,
        document_ids=[document_id],
        metrics=[SimpleNamespace(metric_name="Revenue")],
        calculations=[],
        comparisons=[],
        research=[],
    )

    assert result.risk_findings == [finding]
    assert result.as_dict()["risk_findings"] == [finding]
