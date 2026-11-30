"""add document_id to financial_calculations

Revision ID: 0005_add_document_id
Revises: 0004_add_financial_models
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_add_document_id"
down_revision: str | None = "0004_add_financial_models"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "financial_calculations",
        sa.Column(
            "document_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
        ),
    )

    op.create_foreign_key(
        "fk_financial_calculations_document_id_documents",
        "financial_calculations",
        "documents",
        ["document_id"],
        ["id"],
        ondelete="CASCADE",
    )

    op.create_index(
        "ix_financial_calculations_document_id",
        "financial_calculations",
        ["document_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_financial_calculations_document_id",
        table_name="financial_calculations",
    )

    op.drop_constraint(
        "fk_financial_calculations_document_id_documents",
        "financial_calculations",
        type_="foreignkey",
    )

    op.drop_column(
        "financial_calculations",
        "document_id",
    )