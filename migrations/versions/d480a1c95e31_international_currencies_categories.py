
"""Add currency-aware records and richer categories."""

from alembic import op
import sqlalchemy as sa


revision = "d480a1c95e31"
down_revision = "f2142d9f3f3a"
branch_labels = None
depends_on = None


CURRENCY_ROWS = (
    ("INR", "Indian Rupee", "\u20b9", 2, "India"),
    ("USD", "US Dollar", "$", 2, "United States"),
    ("GBP", "British Pound", "\u00a3", 2, "United Kingdom"),
    ("EUR", "Euro", "\u20ac", 2, "Euro area"),
    ("CAD", "Canadian Dollar", "$", 2, "Canada"),
    ("AUD", "Australian Dollar", "$", 2, "Australia"),
    ("NZD", "New Zealand Dollar", "$", 2, "New Zealand"),
    ("JPY", "Japanese Yen", "\u00a5", 0, "Japan"),
    ("CNY", "Chinese Yuan", "\u00a5", 2, "China"),
    ("SGD", "Singapore Dollar", "$", 2, "Singapore"),
    ("AED", "UAE Dirham", "د.إ", 2, "United Arab Emirates"),
    ("SAR", "Saudi Riyal", "ر.س", 2, "Saudi Arabia"),
    ("CHF", "Swiss Franc", "CHF", 2, "Switzerland"),
    ("KRW", "South Korean Won", "\u20a9", 0, "South Korea"),
    ("ZAR", "South African Rand", "R", 2, "South Africa"),
    ("BRL", "Brazilian Real", "R$", 2, "Brazil"),
    ("MXN", "Mexican Peso", "$", 2, "Mexico"),
    ("IDR", "Indonesian Rupiah", "Rp", 2, "Indonesia"),
    ("MYR", "Malaysian Ringgit", "RM", 2, "Malaysia"),
    ("THB", "Thai Baht", "\u0e3f", 2, "Thailand"),
    ("PHP", "Philippine Peso", "\u20b1", 2, "Philippines"),
    ("BDT", "Bangladeshi Taka", "\u09f3", 2, "Bangladesh"),
    ("PKR", "Pakistani Rupee", "\u20a8", 2, "Pakistan"),
    ("LKR", "Sri Lankan Rupee", "\u0dd8\u0df2", 2, "Sri Lanka"),
    ("KWD", "Kuwaiti Dinar", "د.ك", 3, "Kuwait"),
    ("BHD", "Bahraini Dinar", "د.ب", 3, "Bahrain"),
)


def _create_integrity_triggers():
    connection = op.get_bind()
    dialect = connection.dialect.name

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
            CREATE OR REPLACE FUNCTION spendwise_check_transaction_category()
            RETURNS trigger AS $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM categories
                    WHERE id = NEW.category_id
                      AND user_id = NEW.user_id
                      AND type = NEW.type
                ) THEN
                    RAISE EXCEPTION 'transaction category owner/type mismatch';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """)

        op.execute("""
            CREATE TRIGGER transactions_category_integrity_insert
            BEFORE INSERT ON transactions
            FOR EACH ROW
            EXECUTE FUNCTION spendwise_check_transaction_category();
        """)

        op.execute("""
            CREATE TRIGGER transactions_category_integrity_update
            BEFORE UPDATE OF user_id, category_id, type ON transactions
            FOR EACH ROW
            EXECUTE FUNCTION spendwise_check_transaction_category();
        """)

        op.execute("""
            CREATE OR REPLACE FUNCTION spendwise_check_category_budget()
            RETURNS trigger AS $$
            BEGIN
                IF NOT EXISTS (
                    SELECT 1 FROM categories
                    WHERE id = NEW.category_id
                      AND user_id = NEW.user_id
                      AND type = 'expense'
                ) THEN
                    RAISE EXCEPTION 'category budget requires an owned expense category';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """)

        op.execute("""
            CREATE TRIGGER category_budgets_category_integrity_insert
            BEFORE INSERT ON category_budgets
            FOR EACH ROW
            EXECUTE FUNCTION spendwise_check_category_budget();
        """)

        op.execute("""
            CREATE TRIGGER category_budgets_category_integrity_update
            BEFORE UPDATE OF user_id, category_id ON category_budgets
            FOR EACH ROW
            EXECUTE FUNCTION spendwise_check_category_budget();
        """)

        op.execute("""
            CREATE OR REPLACE FUNCTION spendwise_preserve_category_integrity()
            RETURNS trigger AS $$
            BEGIN
                IF EXISTS (
                    SELECT 1 FROM transactions
                    WHERE category_id = OLD.id
                      AND (user_id IS DISTINCT FROM NEW.user_id
                           OR type IS DISTINCT FROM NEW.type)
                ) OR EXISTS (
                    SELECT 1 FROM category_budgets
                    WHERE category_id = OLD.id
                      AND (user_id IS DISTINCT FROM NEW.user_id
                           OR NEW.type != 'expense')
                ) THEN
                    RAISE EXCEPTION 'category update would invalidate financial records';
                END IF;
                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """)

        op.execute("""
            CREATE TRIGGER categories_preserve_referenced_integrity
            BEFORE UPDATE OF user_id, type ON categories
            FOR EACH ROW
            EXECUTE FUNCTION spendwise_preserve_category_integrity();
        """)

    else:
        raise RuntimeError(f"Unsupported database dialect: {dialect}")


def upgrade():
    connection = op.get_bind()

    duplicate_category = connection.execute(
        sa.text("""
            SELECT 1 FROM categories
            GROUP BY user_id, type, lower(name)
            HAVING COUNT(*) > 1 LIMIT 1
        """)
    ).first()

    if duplicate_category:
        raise RuntimeError(
            "Migration stopped because case-insensitive duplicate category names exist. "
            "No user records were changed; resolve category duplicates and retry."
        )

    op.create_table(
        "currency_metadata",
        sa.Column("code", sa.String(length=3), primary_key=True),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("symbol", sa.String(length=12), nullable=False),
        sa.Column("minor_units", sa.Integer(), nullable=False),
        sa.Column("countries", sa.String(length=120), nullable=False),
        sa.CheckConstraint("minor_units BETWEEN 0 AND 3", name="ck_currency_minor_units"),
    )

    op.bulk_insert(
        sa.table(
            "currency_metadata",
            sa.column("code", sa.String()),
            sa.column("name", sa.String()),
            sa.column("symbol", sa.String()),
            sa.column("minor_units", sa.Integer()),
            sa.column("countries", sa.String()),
        ),
        [
            {
                "code": code,
                "name": name,
                "symbol": symbol,
                "minor_units": units,
                "countries": country,
            }
            for code, name, symbol, units, country in CURRENCY_ROWS
        ],
    )

    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(
            sa.Column("full_name", sa.String(length=120), nullable=True)
        )
        batch_op.add_column(
            sa.Column(
                "country_code",
                sa.String(length=2),
                nullable=False,
                server_default="IN",
            )
        )
        batch_op.add_column(
            sa.Column(
                "date_format",
                sa.String(length=12),
                nullable=False,
                server_default="DD-MM-YYYY",
            )
        )

    country_by_currency = {
        "INR": "IN", "USD": "US", "GBP": "GB", "EUR": "DE", "CAD": "CA",
        "AUD": "AU", "NZD": "NZ", "JPY": "JP", "CNY": "CN", "SGD": "SG",
        "AED": "AE", "SAR": "SA", "CHF": "CH", "KRW": "KR", "ZAR": "ZA",
        "BRL": "BR", "MXN": "MX", "IDR": "ID", "MYR": "MY", "THB": "TH",
        "PHP": "PH", "BDT": "BD", "PKR": "PK", "LKR": "LK", "KWD": "KW",
        "BHD": "BH",
    }

    for user_id, currency_code in connection.execute(
        sa.text("SELECT id, currency_code FROM users")
    ):
        connection.execute(
            sa.text("UPDATE users SET country_code=:country WHERE id=:user_id"),
            {
                "country": country_by_currency.get(currency_code, "IN"),
                "user_id": user_id,
            },
        )

    op.add_column(
        "categories",
        sa.Column("icon", sa.String(16), nullable=False, server_default="\U0001f4ca"),
    )
    op.add_column(
        "categories",
        sa.Column("color", sa.String(7), nullable=False, server_default="#64748B"),
    )
    op.add_column(
        "categories",
        sa.Column("is_archived", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    category_styles = {
        ("expense", "food"): ("\U0001f354", "#E76F51"),
        ("expense", "groceries"): ("\U0001f6d2", "#2A9D8F"),
        ("expense", "transport"): ("\U0001f68c", "#3A86FF"),
        ("expense", "shopping"): ("\U0001f6cd\ufe0f", "#FF006E"),
        ("expense", "bills"): ("\U0001f9fe", "#8338EC"),
        ("expense", "health"): ("\U0001f48a", "#06D6A0"),
        ("expense", "education"): ("\U0001f4da", "#E9C46A"),
        ("expense", "other"): ("\u2705", "#64748B"),
        ("income", "salary"): ("\U0001f4b0", "#219EBC"),
        ("income", "scholarship"): ("\U0001f393", "#9B5DE5"),
        ("income", "gift"): ("\U0001f381", "#F15BB5"),
        ("income", "other"): ("\u2705", "#64748B"),
    }

    fallback_expense = [
        ("\U0001f354", "#E76F51"),
        ("\U0001f6d2", "#2A9D8F"),
        ("\U0001f68c", "#3A86FF"),
        ("\U0001f6cd\ufe0f", "#FF006E"),
        ("\U0001f9fe", "#8338EC"),
    ]

    fallback_income = [
        ("\U0001f4b0", "#219EBC"),
        ("\U0001f393", "#9B5DE5"),
        ("\U0001f381", "#F15BB5"),
        ("\U0001f4ca", "#43AA8B"),
    ]

    for row in connection.execute(
        sa.text("SELECT id, name, type FROM categories ORDER BY id")
    ):
        palette = fallback_expense if row.type == "expense" else fallback_income
        icon, color = category_styles.get(
            (row.type, row.name.casefold()),
            palette[(row.id - 1) % len(palette)],
        )
        connection.execute(
            sa.text("UPDATE categories SET icon=:icon,color=:color WHERE id=:id"),
            {"icon": icon, "color": color, "id": row.id},
        )

    op.create_index(
        "uq_categories_owner_type_name_ci",
        "categories",
        ["user_id", "type", sa.text("lower(name)")],
        unique=True,
    )

    if connection.dialect.name == "postgresql":
        op.execute(
            "DROP TRIGGER IF EXISTS transactions_category_integrity_insert ON transactions"
        )
        op.execute(
            "DROP TRIGGER IF EXISTS transactions_category_integrity_update ON transactions"
        )
        op.execute(
            "DROP TRIGGER IF EXISTS category_budgets_category_integrity_insert ON category_budgets"
        )
        op.execute(
            "DROP TRIGGER IF EXISTS category_budgets_category_integrity_update ON category_budgets"
        )
        op.execute(
            "DROP TRIGGER IF EXISTS categories_preserve_referenced_integrity ON categories"
        )
    else:
        op.execute("DROP TRIGGER IF EXISTS transactions_category_integrity_insert")
        op.execute("DROP TRIGGER IF EXISTS transactions_category_integrity_update")
        op.execute("DROP TRIGGER IF EXISTS category_budgets_category_integrity_insert")
        op.execute("DROP TRIGGER IF EXISTS category_budgets_category_integrity_update")
        op.execute("DROP TRIGGER IF EXISTS categories_preserve_referenced_integrity")

    with op.batch_alter_table("transactions") as batch_op:
        batch_op.drop_constraint("ck_transactions_amount_positive", type_="check")
        batch_op.alter_column(
            "amount_paise",
            new_column_name="amount_minor",
            existing_type=sa.Integer(),
            existing_nullable=False,
        )
        batch_op.add_column(
            sa.Column("currency_code", sa.String(3), nullable=False, server_default="INR")
        )
        batch_op.create_check_constraint(
            "ck_transactions_amount_minor_positive", "amount_minor > 0"
        )
        batch_op.create_foreign_key(
            "fk_transactions_currency", "currency_metadata", ["currency_code"], ["code"]
        )

    with op.batch_alter_table("monthly_budgets") as batch_op:
        batch_op.drop_constraint("uq_monthly_budgets_owner_month", type_="unique")
        batch_op.drop_constraint("ck_monthly_budgets_amount_positive", type_="check")
        batch_op.alter_column(
            "amount_paise",
            new_column_name="amount_minor",
            existing_type=sa.Integer(),
            existing_nullable=False,
        )
        batch_op.add_column(
            sa.Column("currency_code", sa.String(3), nullable=False, server_default="INR")
        )
        batch_op.create_unique_constraint(
            "uq_monthly_budgets_owner_month_currency",
            ["user_id", "month", "currency_code"],
        )
        batch_op.create_check_constraint(
            "ck_monthly_budgets_amount_minor_positive", "amount_minor > 0"
        )
        batch_op.create_foreign_key(
            "fk_monthly_budgets_currency", "currency_metadata", ["currency_code"], ["code"]
        )

    with op.batch_alter_table("category_budgets") as batch_op:
        batch_op.drop_constraint("uq_category_budgets_owner_category_month", type_="unique")
        batch_op.drop_constraint("ck_category_budgets_amount_positive", type_="check")
        batch_op.alter_column(
            "amount_paise",
            new_column_name="amount_minor",
            existing_type=sa.Integer(),
            existing_nullable=False,
        )
        batch_op.add_column(
            sa.Column("currency_code", sa.String(3), nullable=False, server_default="INR")
        )
        batch_op.create_unique_constraint(
            "uq_category_budgets_owner_category_month_currency",
            ["user_id", "category_id", "month", "currency_code"],
        )
        batch_op.create_check_constraint(
            "ck_category_budgets_amount_minor_positive", "amount_minor > 0"
        )
        batch_op.create_foreign_key(
            "fk_category_budgets_currency", "currency_metadata", ["currency_code"], ["code"]
        )

    op.execute("ALTER TABLE savings_goals RENAME COLUMN target_paise TO target_minor")
    op.add_column(
        "savings_goals",
        sa.Column("currency_code", sa.String(3), nullable=False, server_default="INR"),
    )

    with op.batch_alter_table("goal_contributions") as batch_op:
        batch_op.drop_constraint("ck_goal_contributions_amount_positive", type_="check")
        batch_op.alter_column(
            "amount_paise",
            new_column_name="amount_minor",
            existing_type=sa.Integer(),
            existing_nullable=False,
        )
        batch_op.add_column(
            sa.Column("currency_code", sa.String(3), nullable=False, server_default="INR")
        )
        batch_op.create_check_constraint(
            "ck_goal_contributions_amount_minor_positive", "amount_minor > 0"
        )
        batch_op.create_foreign_key(
            "fk_goal_contributions_currency", "currency_metadata", ["currency_code"], ["code"]
        )

    _create_integrity_triggers()

    if connection.dialect.name == "sqlite":
        op.execute("""
            CREATE TRIGGER goal_contributions_currency_insert
            BEFORE INSERT ON goal_contributions
            FOR EACH ROW
            WHEN NEW.currency_code != (
                SELECT currency_code FROM savings_goals WHERE id = NEW.goal_id
            )
            BEGIN
                SELECT RAISE(ABORT, 'goal contribution currency mismatch');
            END;
        """)

        op.execute("""
            CREATE TRIGGER goal_contributions_currency_update
            BEFORE UPDATE OF goal_id, currency_code ON goal_contributions
            FOR EACH ROW
            WHEN NEW.currency_code != (
                SELECT currency_code FROM savings_goals WHERE id = NEW.goal_id
            )
            BEGIN
                SELECT RAISE(ABORT, 'goal contribution currency mismatch');
            END;
        """)

    elif connection.dialect.name == "postgresql":
        op.execute("""
            CREATE OR REPLACE FUNCTION spendwise_check_goal_contribution_currency()
            RETURNS trigger AS $$
            DECLARE
                expected_currency text;
            BEGIN
                SELECT currency_code INTO expected_currency
                FROM savings_goals
                WHERE id = NEW.goal_id;

                IF expected_currency IS DISTINCT FROM NEW.currency_code THEN
                    RAISE EXCEPTION 'goal contribution currency mismatch';
                END IF;

                RETURN NEW;
            END;
            $$ LANGUAGE plpgsql;
        """)

        op.execute("""
            CREATE TRIGGER goal_contributions_currency_insert
            BEFORE INSERT ON goal_contributions
            FOR EACH ROW
            EXECUTE FUNCTION spendwise_check_goal_contribution_currency();
        """)

        op.execute("""
            CREATE TRIGGER goal_contributions_currency_update
            BEFORE UPDATE OF goal_id, currency_code ON goal_contributions
            FOR EACH ROW
            EXECUTE FUNCTION spendwise_check_goal_contribution_currency();
        """)


def downgrade():
    raise RuntimeError(
        "Automatic downgrade is disabled to preserve currency distinctions."
    )
