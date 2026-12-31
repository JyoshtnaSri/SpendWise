
"""Protect transaction and budget category ownership.

Revision ID: b3179e3dc26a
Revises: 8fce14fe1662
Create Date: 2026-12-26
"""

from alembic import op
import sqlalchemy as sa


revision = "b3179e3dc26a"
down_revision = "8fce14fe1662"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    dialect = connection.dialect.name

    invalid_transaction = connection.execute(
        sa.text("""
            SELECT transactions.id
            FROM transactions
            LEFT JOIN categories ON categories.id = transactions.category_id
            WHERE categories.id IS NULL
               OR categories.user_id != transactions.user_id
               OR categories.type != transactions.type
            LIMIT 1
        """)
    ).first()

    invalid_budget = connection.execute(
        sa.text("""
            SELECT category_budgets.id
            FROM category_budgets
            LEFT JOIN categories ON categories.id = category_budgets.category_id
            WHERE categories.id IS NULL
               OR categories.user_id != category_budgets.user_id
               OR categories.type != 'expense'
            LIMIT 1
        """)
    ).first()

    if invalid_transaction or invalid_budget:
        raise RuntimeError(
            "Category integrity migration stopped: existing transaction or budget "
            "references a category owned by another user or with an incompatible type."
        )

    with op.batch_alter_table("categories") as batch_op:
        batch_op.add_column(
            sa.Column(
                "is_default",
                sa.Boolean(),
                nullable=False,
                server_default=sa.false()
            )
        )

    if dialect == "sqlite":
        op.execute("""
            CREATE TRIGGER transactions_category_integrity_insert
            BEFORE INSERT ON transactions
            FOR EACH ROW
            WHEN NOT EXISTS (
                SELECT 1 FROM categories
                WHERE id = NEW.category_id
                  AND user_id = NEW.user_id
                  AND type = NEW.type
            )
            BEGIN
                SELECT RAISE(ABORT, 'transaction category owner/type mismatch');
            END;
        """)

        op.execute("""
            CREATE TRIGGER transactions_category_integrity_update
            BEFORE UPDATE OF user_id, category_id, type ON transactions
            FOR EACH ROW
            WHEN NOT EXISTS (
                SELECT 1 FROM categories
                WHERE id = NEW.category_id
                  AND user_id = NEW.user_id
                  AND type = NEW.type
            )
            BEGIN
                SELECT RAISE(ABORT, 'transaction category owner/type mismatch');
            END;
        """)

        op.execute("""
            CREATE TRIGGER category_budgets_category_integrity_insert
            BEFORE INSERT ON category_budgets
            FOR EACH ROW
            WHEN NOT EXISTS (
                SELECT 1 FROM categories
                WHERE id = NEW.category_id
                  AND user_id = NEW.user_id
                  AND type = 'expense'
            )
            BEGIN
                SELECT RAISE(ABORT, 'category budget requires an owned expense category');
            END;
        """)

        op.execute("""
            CREATE TRIGGER category_budgets_category_integrity_update
            BEFORE UPDATE OF user_id, category_id ON category_budgets
            FOR EACH ROW
            WHEN NOT EXISTS (
                SELECT 1 FROM categories
                WHERE id = NEW.category_id
                  AND user_id = NEW.user_id
                  AND type = 'expense'
            )
            BEGIN
                SELECT RAISE(ABORT, 'category budget requires an owned expense category');
            END;
        """)

        op.execute("""
            CREATE TRIGGER categories_preserve_referenced_integrity
            BEFORE UPDATE OF user_id, type ON categories
            FOR EACH ROW
            WHEN EXISTS (
                SELECT 1 FROM transactions
                WHERE category_id = OLD.id
                  AND (user_id != NEW.user_id OR type != NEW.type)
            ) OR EXISTS (
                SELECT 1 FROM category_budgets
                WHERE category_id = OLD.id
                  AND (user_id != NEW.user_id OR NEW.type != 'expense')
            )
            BEGIN
                SELECT RAISE(ABORT, 'category update would invalidate financial records');
            END;
        """)

    elif dialect == "postgresql":
        op.execute("""
            CREATE FUNCTION spendwise_check_transaction_category()
            RETURNS TRIGGER AS $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM categories
                    WHERE id = NEW.category_id
                      AND user_id = NEW.user_id
                      AND type = NEW.type
                ) THEN
                    RAISE EXCEPTION
                        'transaction category owner/type mismatch';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """)

        op.execute("""
            CREATE TRIGGER transactions_category_integrity
            BEFORE INSERT OR UPDATE OF user_id, category_id, type
            ON transactions
            FOR EACH ROW
            EXECUTE FUNCTION spendwise_check_transaction_category();
        """)

        op.execute("""
            CREATE FUNCTION spendwise_check_budget_category()
            RETURNS TRIGGER AS $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM categories
                    WHERE id = NEW.category_id
                      AND user_id = NEW.user_id
                      AND type = 'expense'
                ) THEN
                    RAISE EXCEPTION
                        'category budget requires an owned expense category';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """)

        op.execute("""
            CREATE TRIGGER category_budgets_category_integrity
            BEFORE INSERT OR UPDATE OF user_id, category_id
            ON category_budgets
            FOR EACH ROW
            EXECUTE FUNCTION spendwise_check_budget_category();
        """)

        op.execute("""
            CREATE FUNCTION spendwise_preserve_category_integrity()
            RETURNS TRIGGER AS $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM transactions
                    WHERE category_id = OLD.id
                      AND (user_id != NEW.user_id OR type != NEW.type)
                ) OR EXISTS (
                    SELECT 1 FROM category_budgets
                    WHERE category_id = OLD.id
                      AND (user_id != NEW.user_id OR NEW.type != 'expense')
                ) THEN
                    RAISE EXCEPTION
                        'category update would invalidate financial records';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """)

        op.execute("""
            CREATE TRIGGER categories_preserve_referenced_integrity
            BEFORE UPDATE OF user_id, type
            ON categories
            FOR EACH ROW
            EXECUTE FUNCTION spendwise_preserve_category_integrity();
        """)

    else:
        raise RuntimeError(
            f"Unsupported database dialect for category integrity: {dialect}"
        )


def downgrade():
    dialect = op.get_bind().dialect.name

    if dialect == "sqlite":
        op.execute(
            "DROP TRIGGER IF EXISTS categories_preserve_referenced_integrity"
        )
        op.execute(
            "DROP TRIGGER IF EXISTS category_budgets_category_integrity_update"
        )
        op.execute(
            "DROP TRIGGER IF EXISTS category_budgets_category_integrity_insert"
        )
        op.execute(
            "DROP TRIGGER IF EXISTS transactions_category_integrity_update"
        )
        op.execute(
            "DROP TRIGGER IF EXISTS transactions_category_integrity_insert"
        )

    elif dialect == "postgresql":
        op.execute(
            "DROP TRIGGER IF EXISTS categories_preserve_referenced_integrity ON categories"
        )
        op.execute(
            "DROP TRIGGER IF EXISTS category_budgets_category_integrity ON category_budgets"
        )
        op.execute(
            "DROP TRIGGER IF EXISTS transactions_category_integrity ON transactions"
        )

        op.execute(
            "DROP FUNCTION IF EXISTS spendwise_preserve_category_integrity()"
        )
        op.execute(
            "DROP FUNCTION IF EXISTS spendwise_check_budget_category()"
        )
        op.execute(
            "DROP FUNCTION IF EXISTS spendwise_check_transaction_category()"
        )

    with op.batch_alter_table("categories") as batch_op:
        batch_op.drop_column("is_default")
