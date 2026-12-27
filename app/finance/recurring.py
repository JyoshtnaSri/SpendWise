from calendar import monthrange
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Category, RecurringOccurrence, RecurringTransaction, Transaction, User


MAX_CATCHUP_OCCURRENCES = 366


def _add_months(anchor: date, months: int, preferred_day: int) -> date:
    month_index = anchor.year * 12 + (anchor.month - 1) + months
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    day = min(preferred_day, monthrange(year, month)[1])
    return date(year, month, day)


def advance_date(current: date, frequency: str, *, anchor_day: int | None = None, anchor_month: int | None = None) -> date:
    """Compute the next occurrence after `current`, preserving month-end and leap-year rules."""
    if frequency == "daily":
        return current + timedelta(days=1)
    if frequency == "weekly":
        return current + timedelta(weeks=1)
    if frequency == "monthly":
        return _add_months(current, 1, anchor_day or current.day)
    if frequency == "yearly":
        target_year = current.year + 1
        target_month = anchor_month or current.month
        target_day = min(anchor_day or current.day, monthrange(target_year, target_month)[1])
        return date(target_year, target_month, target_day)
    raise ValueError(f"Unsupported frequency: {frequency}")


def compute_next_run(schedule: RecurringTransaction) -> date | None:
    """Return the next due date on or after `schedule.start_date` respecting `end_date`."""
    if schedule.status != "active":
        return schedule.next_run_date
    cursor = schedule.last_generated_date
    if cursor is None:
        candidate = schedule.start_date
    else:
        candidate = advance_date(
            cursor,
            schedule.frequency,
            anchor_day=schedule.start_date.day,
            anchor_month=schedule.start_date.month,
        )
    if schedule.end_date and candidate > schedule.end_date:
        return None
    return candidate


def user_today(user: User) -> date:
    return datetime.now(ZoneInfo(user.timezone_name)).date()


def process_due_schedules(
    *, user_id: int | None = None, as_of: date | None = None
) -> dict[str, int]:
    """
    Idempotently generate due transactions for active recurring schedules.
    Safe to run repeatedly: (recurring_id, scheduled_date) uniqueness prevents duplicates.
    """
    query = RecurringTransaction.query.filter_by(status="active")
    if user_id is not None:
        query = query.filter_by(user_id=user_id)
    schedules = query.order_by(RecurringTransaction.id.asc()).all()

    created_count = 0
    skipped_count = 0
    schedules_updated = 0

    for schedule in schedules:
        owner = db.session.get(User, schedule.user_id)
        if owner is None:
            continue
        cutoff = as_of or user_today(owner)
        category = Category.query.filter_by(
            id=schedule.category_id, user_id=schedule.user_id, type=schedule.type
        ).first()
        if category is None:
            skipped_count += 1
            continue

        current_due = schedule.next_run_date or schedule.start_date
        if schedule.end_date and current_due > schedule.end_date:
            schedule.next_run_date = None
            schedules_updated += 1
            continue

        generated_for_schedule = 0
        steps = 0
        while current_due is not None and current_due <= cutoff and steps < MAX_CATCHUP_OCCURRENCES:
            if schedule.end_date and current_due > schedule.end_date:
                current_due = None
                break

            existing = RecurringOccurrence.query.filter_by(
                recurring_id=schedule.id, scheduled_date=current_due
            ).first()
            if existing is None:
                tx = Transaction(
                    user_id=schedule.user_id,
                    category_id=schedule.category_id,
                    type=schedule.type,
                    amount_minor=schedule.amount_minor,
                    currency_code=schedule.currency_code,
                    transaction_date=current_due,
                    payment_method=schedule.payment_method,
                    notes=schedule.notes,
                )
                db.session.add(tx)
                db.session.flush()
                occurrence = RecurringOccurrence(
                    recurring_id=schedule.id,
                    transaction_id=tx.id,
                    scheduled_date=current_due,
                )
                db.session.add(occurrence)
                try:
                    db.session.commit()
                    created_count += 1
                    generated_for_schedule += 1
                except IntegrityError:
                    db.session.rollback()
                    skipped_count += 1
            else:
                skipped_count += 1

            schedule.last_generated_date = current_due
            next_due = advance_date(
                current_due,
                schedule.frequency,
                anchor_day=schedule.start_date.day,
                anchor_month=schedule.start_date.month,
            )
            current_due = None if (schedule.end_date and next_due > schedule.end_date) else next_due
            schedule.next_run_date = current_due
            db.session.add(schedule)
            db.session.commit()
            steps += 1

        if generated_for_schedule or schedule.next_run_date != current_due:
            schedules_updated += 1

    return {
        "created": created_count,
        "skipped": skipped_count,
        "schedules_updated": schedules_updated,
    }
