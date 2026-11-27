from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

from app.services.financial_validation_calculation_service import (
    CalculationResult,
    FinancialValidationAndCalculationService,
)


class FakeSession:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeCalculationRepository:
    saved_data = None

    def __init__(self, session):
        pass

    def create(self, **kwargs):
        FakeCalculationRepository.saved_data = kwargs
        return SimpleNamespace(id=uuid4())


def test_store_calculation_preserves_document_id_and_metadata(monkeypatch):
    import app.repositories.financial_calculation_repository as repository_module

    monkeypatch.setattr(
        repository_module,
        "FinancialCalculationRepository",
        FakeCalculationRepository,
    )

    workspace_id = uuid4()
    document_id = uuid4()

    result = CalculationResult(
        calculation_type="ratio",
        calculation_name="Net Profit Margin",
        result_value=Decimal("0.25"),
        workspace_id=workspace_id,
        document_id=document_id,
        metadata={"existing_key": "preserve_me"},
    )

    service = FinancialValidationAndCalculationService()
    service.session_factory = FakeSession

    service._store_one(result, workspace_id=workspace_id)

    saved = FakeCalculationRepository.saved_data

    assert saved is not None
    assert str(saved["calculation_metadata"]["document_id"]) == str(document_id)
    assert saved["calculation_metadata"]["existing_key"] == "preserve_me"
