"""Initial schema: models, predictions, drift_metrics.

Revision ID: 0001
Revises:
Create Date: 2026-07-12

"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

model_status = sa.Enum("staging", "canary", "production", "archived", name="model_status")
prediction_variant = sa.Enum("production", "canary", name="prediction_variant")


def upgrade() -> None:
    op.create_table(
        "models",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column("status", model_status, nullable=False),
        sa.Column("artifact_uri", sa.Text(), nullable=False),
        sa.Column("metrics", postgresql.JSONB(), nullable=False),
        sa.Column("reference_distribution", postgresql.JSONB(), nullable=False),
        sa.Column(
            "trained_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("promoted_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_models_status", "models", ["status"])

    op.create_table(
        "predictions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("model_id", sa.Uuid(), sa.ForeignKey("models.id"), nullable=False),
        sa.Column("request_id", sa.Uuid(), nullable=False),
        sa.Column("input_features", postgresql.JSONB(), nullable=False),
        sa.Column("prediction", postgresql.JSONB(), nullable=False),
        sa.Column("latency_ms", sa.Numeric(), nullable=False),
        sa.Column("batch_size", sa.Integer(), nullable=False),
        sa.Column("variant", prediction_variant, nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_predictions_model_id", "predictions", ["model_id"])
    op.create_index("ix_predictions_created_at", "predictions", ["created_at"])

    op.create_table(
        "drift_metrics",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("model_id", sa.Uuid(), sa.ForeignKey("models.id"), nullable=False),
        sa.Column("feature_name", sa.Text(), nullable=False),
        sa.Column("psi_score", sa.Numeric(), nullable=False),
        sa.Column("is_drifted", sa.Boolean(), nullable=False),
        sa.Column(
            "computed_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_drift_metrics_model_id", "drift_metrics", ["model_id"])
    op.create_index("ix_drift_metrics_computed_at", "drift_metrics", ["computed_at"])


def downgrade() -> None:
    op.drop_table("drift_metrics")
    op.drop_table("predictions")
    op.drop_table("models")
    model_status.drop(op.get_bind(), checkfirst=True)
    prediction_variant.drop(op.get_bind(), checkfirst=True)
