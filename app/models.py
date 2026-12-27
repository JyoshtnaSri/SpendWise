from datetime import date, datetime, timezone

from flask_login import UserMixin
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.extensions import db


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str | None] = mapped_column(String(120))
    country_code: Mapped[str] = mapped_column(
        String(2), nullable=False, default="IN", server_default="IN"
    )
    currency_code: Mapped[str] = mapped_column(String(3), nullable=False, default="INR")
    date_format: Mapped[str] = mapped_column(
        String(12), nullable=False, default="DD-MM-YYYY", server_default="DD-MM-YYYY"
    )
    timezone_name: Mapped[str] = mapped_column(
        String(64), nullable=False, default="Asia/Kolkata"
    )
    tour_completed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=utc_now)

    categories: Mapped[list["Category"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    transactions: Mapped[list["Transaction"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    monthly_budgets: Mapped[list["MonthlyBudget"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    category_budgets: Mapped[list["CategoryBudget"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    savings_goals: Mapped[list["SavingsGoal"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )

    def set_password(self, password: str) -> None:
        from werkzeug.security import generate_password_hash

        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        from werkzeug.security import check_password_hash

        return check_password_hash(self.password_hash, password)


class Category(db.Model):
    __tablename__ = "categories"
    __table_args__ = (
        UniqueConstraint("user_id", "name", "type", name="uq_categories_owner_name_type"),
        CheckConstraint("type IN ('income', 'expense')", name="ck_categories_type"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    type: Mapped[str] = mapped_column(String(10), nullable=False)
    icon: Mapped[str] = mapped_column(
        String(16), nullable=False, default="📦", server_default="📦"
    )
    color: Mapped[str] = mapped_column(
        String(7), nullable=False, default="#64748B", server_default="#64748B"
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    is_archived: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="0"
    )
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=utc_now)

    user: Mapped[User] = relationship(back_populates="categories")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="category")
    category_budgets: Mapped[list["CategoryBudget"]] = relationship(
        back_populates="category"
    )


class Transaction(db.Model):
    __tablename__ = "transactions"
    __table_args__ = (
        CheckConstraint("type IN ('income', 'expense')", name="ck_transactions_type"),
        CheckConstraint("amount_minor > 0", name="ck_transactions_amount_positive"),
        CheckConstraint(
            "payment_method IN ('upi', 'cash', 'debit_card', 'credit_card', 'bank_transfer')",
            name="ck_transactions_payment_method",
        ),
        Index("ix_transactions_user_date", "user_id", "transaction_date"),
        Index("ix_transactions_user_category_date", "user_id", "category_id", "transaction_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(10), nullable=False)
    amount_minor: Mapped[int] = mapped_column(nullable=False)
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("currency_metadata.code"), nullable=False,
        default="INR", server_default="INR"
    )
    transaction_date: Mapped[date] = mapped_column(nullable=False)
    payment_method: Mapped[str] = mapped_column(String(20), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(1000))
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=utc_now)

    user: Mapped[User] = relationship(back_populates="transactions")
    category: Mapped[Category] = relationship(back_populates="transactions")


class MonthlyBudget(db.Model):
    __tablename__ = "monthly_budgets"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "month", "currency_code", name="uq_monthly_budgets_owner_month_currency"
        ),
        CheckConstraint("amount_minor > 0", name="ck_monthly_budgets_amount_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    month: Mapped[date] = mapped_column(nullable=False)
    amount_minor: Mapped[int] = mapped_column(nullable=False)
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("currency_metadata.code"), nullable=False,
        default="INR", server_default="INR"
    )
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=utc_now)

    user: Mapped[User] = relationship(back_populates="monthly_budgets")


class CategoryBudget(db.Model):
    __tablename__ = "category_budgets"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "category_id", "month", "currency_code",
            name="uq_category_budgets_owner_category_month_currency",
        ),
        CheckConstraint("amount_minor > 0", name="ck_category_budgets_amount_positive"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    month: Mapped[date] = mapped_column(nullable=False)
    amount_minor: Mapped[int] = mapped_column(nullable=False)
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("currency_metadata.code"), nullable=False,
        default="INR", server_default="INR"
    )
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=utc_now)

    user: Mapped[User] = relationship(back_populates="category_budgets")
    category: Mapped[Category] = relationship(back_populates="category_budgets")


class SavingsGoal(db.Model):
    __tablename__ = "savings_goals"
    __table_args__ = (
        CheckConstraint("target_minor > 0", name="ck_savings_goals_target_positive"),
        CheckConstraint(
            "status IN ('active', 'completed')", name="ck_savings_goals_status"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    target_minor: Mapped[int] = mapped_column(nullable=False)
    currency_code: Mapped[str] = mapped_column(
        String(3), nullable=False, default="INR", server_default="INR"
    )
    start_date: Mapped[date] = mapped_column(nullable=False)
    target_date: Mapped[date | None] = mapped_column()
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="active")
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=utc_now)

    user: Mapped[User] = relationship(back_populates="savings_goals")
    contributions: Mapped[list["GoalContribution"]] = relationship(
        back_populates="goal", cascade="all, delete-orphan", passive_deletes=True
    )


class GoalContribution(db.Model):
    __tablename__ = "goal_contributions"
    __table_args__ = (
        CheckConstraint("amount_minor > 0", name="ck_goal_contributions_amount_positive"),
        Index("ix_goal_contributions_goal_date", "goal_id", "contribution_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    goal_id: Mapped[int] = mapped_column(
        ForeignKey("savings_goals.id", ondelete="CASCADE"), nullable=False
    )
    amount_minor: Mapped[int] = mapped_column(nullable=False)
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("currency_metadata.code"), nullable=False,
        default="INR", server_default="INR"
    )
    contribution_date: Mapped[date] = mapped_column(nullable=False)
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=utc_now)

    goal: Mapped[SavingsGoal] = relationship(back_populates="contributions")


class CurrencyMetadata(db.Model):
    __tablename__ = "currency_metadata"

    code: Mapped[str] = mapped_column(String(3), primary_key=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    symbol: Mapped[str] = mapped_column(String(12), nullable=False)
    minor_units: Mapped[int] = mapped_column(nullable=False)
    countries: Mapped[str] = mapped_column(String(120), nullable=False)


class RecurringTransaction(db.Model):
    __tablename__ = "recurring_transactions"
    __table_args__ = (
        CheckConstraint("type IN ('income', 'expense')", name="ck_recurring_type"),
        CheckConstraint("amount_minor > 0", name="ck_recurring_amount_positive"),
        CheckConstraint(
            "frequency IN ('daily', 'weekly', 'monthly', 'yearly')",
            name="ck_recurring_frequency",
        ),
        CheckConstraint(
            "payment_method IN ('upi', 'cash', 'debit_card', 'credit_card', 'bank_transfer')",
            name="ck_recurring_payment_method",
        ),
        CheckConstraint(
            "status IN ('active', 'paused')",
            name="ck_recurring_status",
        ),
        Index("ix_recurring_user_status_next", "user_id", "status", "next_run_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[int] = mapped_column(
        ForeignKey("categories.id", ondelete="RESTRICT"), nullable=False
    )
    type: Mapped[str] = mapped_column(String(10), nullable=False)
    amount_minor: Mapped[int] = mapped_column(nullable=False)
    currency_code: Mapped[str] = mapped_column(
        String(3), ForeignKey("currency_metadata.code"), nullable=False,
        default="INR", server_default="INR"
    )
    payment_method: Mapped[str] = mapped_column(String(20), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(1000))
    frequency: Mapped[str] = mapped_column(String(12), nullable=False)
    start_date: Mapped[date] = mapped_column(nullable=False)
    end_date: Mapped[date | None] = mapped_column()
    next_run_date: Mapped[date | None] = mapped_column()
    last_generated_date: Mapped[date | None] = mapped_column()
    status: Mapped[str] = mapped_column(
        String(10), nullable=False, default="active", server_default="active"
    )
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=utc_now)

    user: Mapped[User] = relationship()
    category: Mapped[Category] = relationship()
    occurrences: Mapped[list["RecurringOccurrence"]] = relationship(
        back_populates="recurring", cascade="all, delete-orphan", passive_deletes=True
    )


class RecurringOccurrence(db.Model):
    __tablename__ = "recurring_occurrences"
    __table_args__ = (
        UniqueConstraint(
            "recurring_id", "scheduled_date", name="uq_recurring_occurrence_date"
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    recurring_id: Mapped[int] = mapped_column(
        ForeignKey("recurring_transactions.id", ondelete="CASCADE"), nullable=False
    )
    transaction_id: Mapped[int | None] = mapped_column(
        ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True
    )
    scheduled_date: Mapped[date] = mapped_column(nullable=False)
    created_at: Mapped[datetime] = mapped_column(nullable=False, default=utc_now)

    recurring: Mapped[RecurringTransaction] = relationship(back_populates="occurrences")
    transaction: Mapped[Transaction | None] = relationship()