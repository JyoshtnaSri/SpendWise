"""add recurring transactions tables

Revision ID: e7a2b9c4d108
Revises: d480a1c95e31
Create Date: 2026-12-26 17:10:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = "e7a2b9c4d108"
down_revision = "d480a1c95e31"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "recurring_transactions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("category_id", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=10), nullable=False),
        sa.Column("amount_minor", sa.Integer(), nullable=False),
        sa.Column(
            "currency_code",
            sa.String(length=3),
            server_default="INR",
            nullable=False,
        ),
        sa.Column("payment_method", sa.String(length=20), nullable=False),
        sa.Column("notes", sa.String(length=1000), nullable=True),
        sa.Column("frequency", sa.String(length=12), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("next_run_date", sa.Date(), nullable=True),
        sa.Column("last_generated_date", sa.Date(), nullable=True),
        sa.Column(
            "status", sa.String(length=10), server_default="active", nullable=False
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "type IN ('income', 'expense')", name="ck_recurring_type"
        ),
        sa.CheckConstraint(
            "amount_minor > 0", name="ck_recurring_amount_positive"
        ),
        sa.CheckConstraint(
            "frequency IN ('daily', 'weekly', 'monthly', 'yearly')",
            name="ck_recurring_frequency",
        ),
        sa.CheckConstraint(
            "payment_method IN ('upi', 'cash', 'debit_card', 'credit_card', 'bank_transfer')",
            name="ck_recurring_payment_method",
        ),
        sa.CheckConstraint(
            "status IN ('active', 'paused')", name="ck_recurring_status"
        ),
        sa.ForeignKeyConstraint(["category_id"], ["categories.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["currency_code"], ["currency_metadata.code"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("recurring_transactions", schema=None) as batch_op:
        batch_op.create_index(
            "ix_recurring_user_status_next",
            ["user_id", "status", "next_run_date"],
            unique=False,
        )

    op.create_table(
        "recurring_occurrences",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("recurring_id", sa.Integer(), nullable=False),
        sa.Column("transaction_id", sa.Integer(), nullable=True),
        sa.Column("scheduled_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["recurring_id"], ["recurring_transactions.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["transaction_id"], ["transactions.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "recurring_id", "scheduled_date", name="uq_recurring_occurrence_date"
        ),
    )


def downgrade():
    op.drop_table("recurring_occurrences")
    with op.batch_alter_table("recurring_transactions", schema=None) as batch_op:
        batch_op.drop_index("ix_recurring_user_status_next")
    op.drop_table("recurring_transactions")
