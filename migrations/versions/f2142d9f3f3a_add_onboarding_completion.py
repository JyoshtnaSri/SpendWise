"""Persist onboarding completion per user.

Revision ID: f2142d9f3f3a
Revises: b3179e3dc26a
Create Date: 2026-12-26

"""
from alembic import op
import sqlalchemy as sa


revision = "f2142d9f3f3a"
down_revision = "b3179e3dc26a"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("tour_completed", sa.Boolean(), nullable=False, server_default="0")
        )


def downgrade():
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_column("tour_completed")