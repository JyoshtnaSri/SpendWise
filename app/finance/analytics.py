from calendar import monthrange
from datetime import date, timedelta

from sqlalchemy import func, select

from app.extensions import db
from app.models import (
    Category,
    CategoryBudget,
    GoalContribution,
    MonthlyBudget,
    SavingsGoal,
    Transaction,
)


def budget_warning(spent_minor: int, limit_minor: int) -> str | None:
    if limit_minor <= 0:
        return None
    percentage = spent_minor * 100 / limit_minor
    if percentage >= 100:
        return "Over budget"
    if percentage >= 90:
        return "90% used"
    if percentage >= 75:
        return "75% used"
    return None


def _period_totals(
    user_id: int, start_date: date, end_date: date, currency_code: str
) -> dict[str, int]:
    rows = db.session.execute(
        select(Transaction.type, func.coalesce(func.sum(Transaction.amount_minor), 0))
        .where(
            Transaction.user_id == user_id,
            Transaction.currency_code == currency_code,
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        )
        .group_by(Transaction.type)
    ).all()
    totals = {"income": 0, "expense": 0}
    totals.update({kind: int(amount) for kind, amount in rows})
    return totals


def _monthly_start(month: date) -> date:
    return month.replace(day=1)


def _year_month_expr(column):
    dialect = db.engine.dialect.name
    if dialect == "postgresql":
        return func.to_char(column, "YYYY-MM")
    return func.strftime("%Y-%m", column)


def _month_end(month: date) -> date:
    return month.replace(day=monthrange(month.year, month.month)[1])


def get_dashboard_data(
    user_id: int,
    start_date: date,
    end_date: date,
    today: date,
    currency_code: str,
):
    totals = _period_totals(user_id, start_date, end_date, currency_code)
    category_rows = db.session.execute(
        select(
            Category.id,
            Category.name,
            Category.icon,
            Category.color,
            func.sum(Transaction.amount_minor),
        )
        .join(Transaction, Transaction.category_id == Category.id)
        .where(
            Transaction.user_id == user_id,
            Transaction.currency_code == currency_code,
            Transaction.type == "expense",
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        )
        .group_by(Category.id, Category.name, Category.icon, Category.color)
        .order_by(func.sum(Transaction.amount_minor).desc())
    ).all()

    daily_rows = db.session.execute(
        select(Transaction.transaction_date, func.sum(Transaction.amount_minor))
        .where(
            Transaction.user_id == user_id,
            Transaction.currency_code == currency_code,
            Transaction.type == "expense",
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        )
        .group_by(Transaction.transaction_date)
        .order_by(Transaction.transaction_date)
    ).all()
    daily_values = {day: int(amount) for day, amount in daily_rows}
    daily_labels = []
    daily_spending = []
    day = start_date
    while day <= end_date:
        daily_labels.append(day.strftime("%d %b"))
        daily_spending.append(daily_values.get(day, 0))
        day += timedelta(days=1)

    month_cursor = _monthly_start(end_date)
    for _ in range(5):
        if month_cursor.month == 1:
            month_cursor = month_cursor.replace(year=month_cursor.year - 1, month=12)
        else:
            month_cursor = month_cursor.replace(month=month_cursor.month - 1)
    monthly_trend_start = month_cursor
    ym_expr = _year_month_expr(Transaction.transaction_date)
    monthly_rows = db.session.execute(
        select(
            ym_expr,
            func.sum(Transaction.amount_minor),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.currency_code == currency_code,
            Transaction.type == "expense",
            Transaction.transaction_date >= monthly_trend_start,
            Transaction.transaction_date <= end_date,
        )
        .group_by(ym_expr)
        .order_by(ym_expr)
    ).all()
    monthly_totals = {month: int(amount) for month, amount in monthly_rows}
    monthly_labels = []
    monthly_spending = []
    last_month = _monthly_start(end_date)
    while month_cursor <= last_month:
        key = month_cursor.strftime("%Y-%m")
        monthly_labels.append(month_cursor.strftime("%b %Y"))
        monthly_spending.append(monthly_totals.get(key, 0))
        if month_cursor.month == 12:
            month_cursor = month_cursor.replace(year=month_cursor.year + 1, month=1)
        else:
            month_cursor = month_cursor.replace(month=month_cursor.month + 1)

    budget_month = _monthly_start(end_date)
    spending_cutoff = min(end_date, today, _month_end(budget_month))
    month_to_date_expense = 0
    if spending_cutoff >= budget_month:
        month_to_date_expense = int(
            db.session.scalar(
                select(func.coalesce(func.sum(Transaction.amount_minor), 0)).where(
                    Transaction.user_id == user_id,
                    Transaction.currency_code == currency_code,
                    Transaction.type == "expense",
                    Transaction.transaction_date >= budget_month,
                    Transaction.transaction_date <= spending_cutoff,
                )
            )
            or 0
        )

    overall_budget = db.session.scalar(
        select(MonthlyBudget).where(
            MonthlyBudget.user_id == user_id,
            MonthlyBudget.month == budget_month,
            MonthlyBudget.currency_code == currency_code,
        )
    )
    category_budgets = db.session.execute(
        select(CategoryBudget, Category.name, Category.icon, Category.color)
        .join(Category, Category.id == CategoryBudget.category_id)
        .where(
            CategoryBudget.user_id == user_id,
            CategoryBudget.month == budget_month,
            CategoryBudget.currency_code == currency_code,
        )
        .order_by(Category.name)
    ).all()
    category_spending = {
        category_id: int(amount)
        for category_id, amount in db.session.execute(
            select(Transaction.category_id, func.sum(Transaction.amount_minor))
            .where(
                Transaction.user_id == user_id,
                Transaction.currency_code == currency_code,
                Transaction.type == "expense",
                Transaction.transaction_date >= budget_month,
                Transaction.transaction_date <= spending_cutoff,
            )
            .group_by(Transaction.category_id)
        ).all()
    }
    budget_rows = []
    for budget, name, icon, color in category_budgets:
        spent = category_spending.get(budget.category_id, 0)
        budget_rows.append(
            {
                "category": name,
                "icon": icon,
                "color": color,
                "amount_minor": budget.amount_minor,
                "spent_minor": spent,
                "remaining_minor": budget.amount_minor - spent,
                "percent": min(100, round(spent * 100 / budget.amount_minor)),
                "warning": budget_warning(spent, budget.amount_minor),
            }
        )

    overall_amount = overall_budget.amount_minor if overall_budget else 0
    previous_range_end = start_date - timedelta(days=1)
    previous_range_start = previous_range_end - (end_date - start_date)
    previous_expense = _period_totals(
        user_id, previous_range_start, previous_range_end, currency_code
    )["expense"]
    current_expense = totals["expense"]
    trend_percent = None
    if previous_expense:
        trend_percent = round(
            (current_expense - previous_expense) * 100 / previous_expense, 1
        )

    return {
        "currency_code": currency_code,
        "income_minor": totals["income"],
        "expense_minor": current_expense,
        "net_minor": totals["income"] - current_expense,
        "highest_category": category_rows[0][1] if category_rows else None,
        "highest_category_minor": int(category_rows[0][4]) if category_rows else 0,
        "category_labels": [row[1] for row in category_rows],
        "category_icons": [row[2] for row in category_rows],
        "category_colors": [row[3] for row in category_rows],
        "category_values": [int(row[4]) for row in category_rows],
        "daily_labels": daily_labels,
        "daily_values": daily_spending,
        "monthly_labels": monthly_labels,
        "monthly_values": monthly_spending,
        "budget_month": budget_month,
        "overall_budget": {
            "amount_minor": overall_amount,
            "spent_minor": month_to_date_expense,
            "remaining_minor": overall_amount - month_to_date_expense,
            "percent": min(100, round(month_to_date_expense * 100 / overall_amount))
            if overall_amount
            else 0,
            "warning": budget_warning(month_to_date_expense, overall_amount),
        },
        "category_budgets": budget_rows,
        "trend_percent": trend_percent,
        "previous_expense_minor": previous_expense,
    }


def get_user_currencies(user_id: int, preferred_currency: str) -> list[str]:
    codes = {preferred_currency.upper()}
    for model in (Transaction, MonthlyBudget, CategoryBudget, SavingsGoal):
        rows = db.session.scalars(
            select(model.currency_code).where(model.user_id == user_id).distinct()
        ).all()
        codes.update(code for code in rows if code)
    ordered = [preferred_currency.upper()]
    ordered.extend(sorted(code for code in codes if code != preferred_currency.upper()))
    return ordered


def get_savings_goals_summary(user_id: int, currency_code: str, limit: int | None = None) -> list[dict]:
    goals = (
        SavingsGoal.query.filter_by(user_id=user_id, currency_code=currency_code)
        .order_by(SavingsGoal.status.asc(), SavingsGoal.target_date.asc().nullslast(), SavingsGoal.id.desc())
        .all()
    )
    if limit is not None:
        goals = goals[:limit]
    if not goals:
        return []
    goal_ids = [goal.id for goal in goals]
    saved_map = {
        goal_id: int(total)
        for goal_id, total in db.session.execute(
            select(GoalContribution.goal_id, func.coalesce(func.sum(GoalContribution.amount_minor), 0))
            .where(
                GoalContribution.goal_id.in_(goal_ids),
                GoalContribution.currency_code == currency_code,
            )
            .group_by(GoalContribution.goal_id)
        ).all()
    }
    count_map = {
        goal_id: int(count)
        for goal_id, count in db.session.execute(
            select(GoalContribution.goal_id, func.count(GoalContribution.id))
            .where(
                GoalContribution.goal_id.in_(goal_ids),
                GoalContribution.currency_code == currency_code,
            )
            .group_by(GoalContribution.goal_id)
        ).all()
    }
    summaries = []
    for goal in goals:
        saved = saved_map.get(goal.id, 0)
        remaining = max(0, goal.target_minor - saved)
        percent = min(100, round(saved * 100 / goal.target_minor)) if goal.target_minor else 0
        summaries.append(
            {
                "goal": goal,
                "saved_minor": saved,
                "remaining_minor": remaining,
                "over_minor": max(0, saved - goal.target_minor),
                "percent": percent,
                "contribution_count": count_map.get(goal.id, 0),
                "is_reached": saved >= goal.target_minor,
            }
        )
    return summaries


def _shift_month(anchor: date, delta_months: int) -> date:
    month_index = anchor.year * 12 + (anchor.month - 1) + delta_months
    year, month_zero = divmod(month_index, 12)
    return date(year, month_zero + 1, 1)


def get_reports_data(
    user_id: int,
    start_date: date,
    end_date: date,
    today: date,
    currency_code: str,
    months_count: int = 6,
) -> dict:
    totals = _period_totals(user_id, start_date, end_date, currency_code)
    net_minor = totals["income"] - totals["expense"]
    savings_rate = (
        round(net_minor * 100 / totals["income"], 1) if totals["income"] > 0 else None
    )

    # Category breakdown for expenses in selected range
    category_rows = db.session.execute(
        select(
            Category.id,
            Category.name,
            Category.icon,
            Category.color,
            func.sum(Transaction.amount_minor),
            func.count(Transaction.id),
        )
        .join(Transaction, Transaction.category_id == Category.id)
        .where(
            Transaction.user_id == user_id,
            Transaction.currency_code == currency_code,
            Transaction.type == "expense",
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        )
        .group_by(Category.id, Category.name, Category.icon, Category.color)
        .order_by(func.sum(Transaction.amount_minor).desc())
    ).all()
    total_expense = totals["expense"]
    category_breakdown = [
        {
            "id": cat_id,
            "name": name,
            "icon": icon,
            "color": color,
            "amount_minor": int(amount),
            "count": int(count),
            "share_percent": round(int(amount) * 100 / total_expense, 1) if total_expense else 0.0,
            "avg_minor": int(amount) // int(count) if count else 0,
        }
        for cat_id, name, icon, color, amount, count in category_rows
    ]

    # Daily spending trend
    daily_rows = db.session.execute(
        select(Transaction.transaction_date, func.sum(Transaction.amount_minor))
        .where(
            Transaction.user_id == user_id,
            Transaction.currency_code == currency_code,
            Transaction.type == "expense",
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        )
        .group_by(Transaction.transaction_date)
        .order_by(Transaction.transaction_date)
    ).all()
    daily_map = {day: int(amount) for day, amount in daily_rows}
    daily_labels, daily_values = [], []
    cursor = start_date
    while cursor <= end_date:
        daily_labels.append(cursor.strftime("%d %b"))
        daily_values.append(daily_map.get(cursor, 0))
        cursor += timedelta(days=1)

    # Monthly income vs expenses over N months ending at end_date's month
    end_month_start = _monthly_start(end_date)
    first_month_start = _shift_month(end_month_start, -(months_count - 1))
    ym_expr = _year_month_expr(Transaction.transaction_date)
    monthly_raw = db.session.execute(
        select(
            ym_expr,
            Transaction.type,
            func.sum(Transaction.amount_minor),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.currency_code == currency_code,
            Transaction.transaction_date >= first_month_start,
            Transaction.transaction_date <= _month_end(end_month_start),
        )
        .group_by(ym_expr, Transaction.type)
    ).all()
    monthly_map: dict[tuple[str, str], int] = {
        (ym, kind): int(amount) for ym, kind, amount in monthly_raw
    }
    monthly_labels, monthly_income, monthly_expenses, monthly_net = [], [], [], []
    for offset in range(months_count):
        m = _shift_month(first_month_start, offset)
        key = m.strftime("%Y-%m")
        inc = monthly_map.get((key, "income"), 0)
        exp = monthly_map.get((key, "expense"), 0)
        monthly_labels.append(m.strftime("%b %Y"))
        monthly_income.append(inc)
        monthly_expenses.append(exp)
        monthly_net.append(inc - exp)

    # Month-to-month comparison (current end month vs previous calendar month)
    prev_month_start = _shift_month(end_month_start, -1)
    prev_month_end = _month_end(prev_month_start)
    cur_month_end = min(_month_end(end_month_start), today)
    cur_month_totals = (
        _period_totals(user_id, end_month_start, cur_month_end, currency_code)
        if cur_month_end >= end_month_start
        else {"income": 0, "expense": 0}
    )
    prev_month_totals = _period_totals(user_id, prev_month_start, prev_month_end, currency_code)

    def _pct_change(current: int, previous: int) -> float | None:
        if previous <= 0:
            return None
        return round((current - previous) * 100 / previous, 1)

    # Budget performance for end_month_start
    overall_budget = db.session.scalar(
        select(MonthlyBudget).where(
            MonthlyBudget.user_id == user_id,
            MonthlyBudget.month == end_month_start,
            MonthlyBudget.currency_code == currency_code,
        )
    )
    cat_budget_rows = db.session.execute(
        select(CategoryBudget, Category.name, Category.icon, Category.color)
        .join(Category, Category.id == CategoryBudget.category_id)
        .where(
            CategoryBudget.user_id == user_id,
            CategoryBudget.month == end_month_start,
            CategoryBudget.currency_code == currency_code,
        )
        .order_by(Category.name)
    ).all()
    spent_cur_month = {
        cat_id: int(amt)
        for cat_id, amt in db.session.execute(
            select(Transaction.category_id, func.sum(Transaction.amount_minor))
            .where(
                Transaction.user_id == user_id,
                Transaction.currency_code == currency_code,
                Transaction.type == "expense",
                Transaction.transaction_date >= end_month_start,
                Transaction.transaction_date <= cur_month_end,
            )
            .group_by(Transaction.category_id)
        ).all()
    } if cur_month_end >= end_month_start else {}
    budget_performance = [
        {
            "category": name,
            "icon": icon,
            "color": color,
            "amount_minor": b.amount_minor,
            "spent_minor": spent_cur_month.get(b.category_id, 0),
            "remaining_minor": b.amount_minor - spent_cur_month.get(b.category_id, 0),
            "percent": min(100, round(spent_cur_month.get(b.category_id, 0) * 100 / b.amount_minor))
            if b.amount_minor
            else 0,
            "warning": budget_warning(spent_cur_month.get(b.category_id, 0), b.amount_minor),
        }
        for b, name, icon, color in cat_budget_rows
    ]

    # Savings goals progress in this currency
    goals_summary = get_savings_goals_summary(user_id, currency_code)

    days_in_range = max(1, (end_date - start_date).days + 1)
    avg_daily_expense = total_expense // days_in_range

    return {
        "currency_code": currency_code,
        "income_minor": totals["income"],
        "expense_minor": total_expense,
        "net_minor": net_minor,
        "savings_rate": savings_rate,
        "avg_daily_expense_minor": avg_daily_expense,
        "days_in_range": days_in_range,
        "category_breakdown": category_breakdown,
        "top_categories": category_breakdown[:5],
        "daily_labels": daily_labels,
        "daily_values": daily_values,
        "monthly_labels": monthly_labels,
        "monthly_income": monthly_income,
        "monthly_expenses": monthly_expenses,
        "monthly_net": monthly_net,
        "comparison": {
            "current_month_label": end_month_start.strftime("%B %Y"),
            "previous_month_label": prev_month_start.strftime("%B %Y"),
            "current_income_minor": cur_month_totals["income"],
            "previous_income_minor": prev_month_totals["income"],
            "income_change_pct": _pct_change(cur_month_totals["income"], prev_month_totals["income"]),
            "current_expense_minor": cur_month_totals["expense"],
            "previous_expense_minor": prev_month_totals["expense"],
            "expense_change_pct": _pct_change(cur_month_totals["expense"], prev_month_totals["expense"]),
            "current_net_minor": cur_month_totals["income"] - cur_month_totals["expense"],
            "previous_net_minor": prev_month_totals["income"] - prev_month_totals["expense"],
        },
        "budget_month": end_month_start,
        "overall_budget": {
            "amount_minor": overall_budget.amount_minor if overall_budget else 0,
            "spent_minor": cur_month_totals["expense"],
            "remaining_minor": (overall_budget.amount_minor if overall_budget else 0) - cur_month_totals["expense"],
            "percent": min(100, round(cur_month_totals["expense"] * 100 / overall_budget.amount_minor))
            if overall_budget and overall_budget.amount_minor
            else 0,
            "warning": budget_warning(cur_month_totals["expense"], overall_budget.amount_minor)
            if overall_budget
            else None,
        },
        "budget_performance": budget_performance,
        "goals_summary": goals_summary,
        "total_saved_minor": sum(item["saved_minor"] for item in goals_summary),
        "total_target_minor": sum(item["goal"].target_minor for item in goals_summary),
    }