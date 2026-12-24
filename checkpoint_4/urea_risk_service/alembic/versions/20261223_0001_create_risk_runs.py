"""Создание таблицы запусков рискового расчета."""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa

revision = "20261223_0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "risk_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, primary_key=True),
        sa.Column("public_id", sa.String(length=36), nullable=False),
        sa.Column("user_id", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("sale_basis", sa.String(length=10), nullable=False),
        sa.Column("region", sa.String(length=40), nullable=False),
        sa.Column("seed", sa.Integer(), nullable=True),
        sa.Column("expected_loss", sa.Float(), nullable=False),
        sa.Column("var95", sa.Float(), nullable=False),
        sa.Column("cvar95", sa.Float(), nullable=False),
        sa.Column("request_json", sa.JSON(), nullable=False),
        sa.Column("response_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP"), nullable=False),
    )
    op.create_index("ix_risk_runs_public_id", "risk_runs", ["public_id"], unique=True)
    op.create_index("ix_risk_runs_user_id", "risk_runs", ["user_id"])
    op.create_index("ix_risk_runs_status", "risk_runs", ["status"])
    op.create_index("ix_risk_runs_sale_basis", "risk_runs", ["sale_basis"])
    op.create_index("ix_risk_runs_region", "risk_runs", ["region"])
    op.create_index("ix_risk_runs_created_at", "risk_runs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_risk_runs_created_at", table_name="risk_runs")
    op.drop_index("ix_risk_runs_region", table_name="risk_runs")
    op.drop_index("ix_risk_runs_sale_basis", table_name="risk_runs")
    op.drop_index("ix_risk_runs_status", table_name="risk_runs")
    op.drop_index("ix_risk_runs_user_id", table_name="risk_runs")
    op.drop_index("ix_risk_runs_public_id", table_name="risk_runs")
    op.drop_table("risk_runs")
