import re
from calendar import monthrange
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.extensions import db
from app.finance.currencies import COUNTRIES, CURRENCIES
from app.finance.money import amount_to_minor, format_money
from app.models import Category, CategoryBudget, MonthlyBudget, Transaction


PREFIXED_PRICE_PATTERN = re.compile(
    r"(?:[₹$£€¥₩₱฿৳₨]|රු|R\$|د\.إ|ر\.س|د\.ك|د\.ب|\b(?:rs\.?|rm|rp|inr|usd|eur|gbp|cad|aud|nzd|jpy|cny|sgd|aed|sar|chf|krw|zar|brl|mxn|idr|myr|thb|php|bdt|pkr|lkr|kwd|bhd)\s*)\s*(\d[\d,]*(?:\.\d+)?)",
    re.I,
)
PRICE_PATTERN = re.compile(r"\b(\d[\d,]*(?:\.\d+)?)\b")
HELP_PROMPT = (
    "I can analyze saved spending by category or month, budgets, recent trends, "
    "month comparisons, and simple savings or discretionary limits. For meal questions, "
    "I can compare prices you provide with your recorded food budget."
)


def _month_start(day: date) -> date:
    return day.replace(day=1)


def _month_bounds(day: date) -> tuple[date, date]:
    start = _month_start(day)
    return start, date(start.year, start.month, monthrange(start.year, start.month)[1])


def _previous_month(day: date) -> tuple[date, date]:
    start = _month_start(day)
    previous = start.replace(year=start.year - 1, month=12) if start.month == 1 else start.replace(month=start.month - 1)
    return previous, date(previous.year, previous.month, monthrange(previous.year, previous.month)[1])


def _sum_between(user_id: int, kind: str, start: date, end: date, currency: str) -> int:
    return int(
        db.session.scalar(
            select(func.coalesce(func.sum(Transaction.amount_minor), 0)).where(
                Transaction.user_id == user_id,
                Transaction.currency_code == currency,
                Transaction.type == kind,
                Transaction.transaction_date >= start,
                Transaction.transaction_date <= end,
            )
        )
        or 0
    )


def _month_sum(user_id: int, day: date, kind: str, currency: str) -> int:
    start, end = _month_bounds(day)
    return _sum_between(user_id, kind, start, min(end, day), currency)


def _category_totals(user_id: int, day: date, currency: str):
    start, _end = _month_bounds(day)
    return db.session.execute(
        select(Category.id, Category.name, func.sum(Transaction.amount_minor))
        .join(Transaction, Transaction.category_id == Category.id)
        .where(
            Transaction.user_id == user_id,
            Transaction.currency_code == currency,
            Transaction.type == "expense",
            Transaction.transaction_date >= start,
            Transaction.transaction_date <= day,
        )
        .group_by(Category.id, Category.name)
        .order_by(func.sum(Transaction.amount_minor).desc())
    ).all()


def _budget_context(user_id: int, day: date, currency: str):
    month = _month_start(day)
    overall = MonthlyBudget.query.filter_by(
        user_id=user_id, month=month, currency_code=currency
    ).first()
    rows = db.session.execute(
        select(CategoryBudget, Category.name)
        .join(Category, Category.id == CategoryBudget.category_id)
        .where(
            CategoryBudget.user_id == user_id,
            CategoryBudget.month == month,
            CategoryBudget.currency_code == currency,
        )
    ).all()
    spent = _month_sum(user_id, day, "expense", currency)
    by_category = {
        category_id: int(amount)
        for category_id, amount in db.session.execute(
            select(Transaction.category_id, func.sum(Transaction.amount_minor))
            .where(
                Transaction.user_id == user_id,
                Transaction.currency_code == currency,
                Transaction.type == "expense",
                Transaction.transaction_date >= month,
                Transaction.transaction_date <= day,
            )
            .group_by(Transaction.category_id)
        ).all()
    }
    category_budgets = [
        {
            "name": name,
            "limit": budget.amount_minor,
            "spent": by_category.get(budget.category_id, 0),
        }
        for budget, name in rows
    ]
    return overall, spent, category_budgets


def _classify(question: str) -> str | None:
    text = question.casefold()
    if any(word in text for word in ("compare", "versus", " vs ", "last month", "month to month")):
        return "compare_months"
    if any(word in text for word in ("kfc", "restaurant", "menu", "what should i order", "craving", "dining out")):
        return "meal_limit"
    if any(word in text for word in ("overspend", "over budget", "budget remaining", "remaining budget", "budget status")):
        return "budget_status"
    if any(word in text for word in ("can i afford", "go out", "discretionary", "spending limit", "spend limit")):
        return "discretionary_limit"
    if any(word in text for word in ("how much can i save", "how much should i save", "save this month", "savings recommendation")):
        return "savings_suggestion"
    if any(word in text for word in ("trend", "trending", "spending more", "spending less")):
        return "trend"
    if re.search(r"\b(?:spend|spent|expenses?)\s+(?:on|in)\s+", text) or any(
        word in text for word in ("where is my money going", "highest", "costs me the most", "most spending", "category")
    ):
        return "category_analysis"
    if any(word in text for word in ("how much did i spend", "monthly spending", "this month", "monthly expenses", "monthly income")):
        return "monthly_summary"
    return None


def _food_category_ids(user_id: int, question: str):
    categories = Category.query.filter_by(user_id=user_id, type="expense").all()
    text = question.casefold()
    matches = [category for category in categories if category.name.casefold() in text]
    if matches:
        return [category.id for category in matches], [category.name for category in matches]
    matches = [
        category for category in categories
        if any(word in category.name.casefold() for word in ("food", "dining", "meal", "restaurant", "cafe"))
    ]
    return [category.id for category in matches], [category.name for category in matches]


def _other_currencies_in_use(user_id: int, active_currency: str) -> list[str]:
    tx_codes = db.session.scalars(
        select(Transaction.currency_code)
        .where(Transaction.user_id == user_id, Transaction.currency_code != active_currency)
        .distinct()
    ).all()
    mb_codes = db.session.scalars(
        select(MonthlyBudget.currency_code)
        .where(MonthlyBudget.user_id == user_id, MonthlyBudget.currency_code != active_currency)
        .distinct()
    ).all()
    cb_codes = db.session.scalars(
        select(CategoryBudget.currency_code)
        .where(CategoryBudget.user_id == user_id, CategoryBudget.currency_code != active_currency)
        .distinct()
    ).all()
    return sorted(set(tx_codes) | set(mb_codes) | set(cb_codes))


def _other_currencies_note(user_id: int, active_currency: str) -> str:
    others = _other_currencies_in_use(user_id, active_currency)
    if not others:
        return ""
    return f" Separate records in {', '.join(others)} are excluded because SpendWise never mixes or converts currencies without an exchange rate."


def _meal_answer(user_id: int, question: str, today: date, currency: str, country: str, fmt):
    category_ids, names = _food_category_ids(user_id, question)
    if not category_ids:
        return (
            "I couldn't find a food or dining expense category in your account. Create one under Categories to track dining spend. I don't know live menus, prices, or availability.",
            "Food-category setup; no financial estimate was made.",
        )

    month = _month_start(today)
    budgets = db.session.execute(
        select(CategoryBudget)
        .where(
            CategoryBudget.user_id == user_id,
            CategoryBudget.category_id.in_(category_ids),
            CategoryBudget.month == month,
            CategoryBudget.currency_code == currency,
        )
    ).scalars().all()
    spent = int(
        db.session.scalar(
            select(func.coalesce(func.sum(Transaction.amount_minor), 0)).where(
                Transaction.user_id == user_id,
                Transaction.currency_code == currency,
                Transaction.type == "expense",
                Transaction.category_id.in_(category_ids),
                Transaction.transaction_date >= month,
                Transaction.transaction_date <= today,
            )
        )
        or 0
    )
    if budgets:
        limit = sum(budget.amount_minor for budget in budgets)
        cap = max(0, limit - spent)
        basis = f"Your {', '.join(names)} expenses are {fmt(spent)} against {fmt(limit)} in matching monthly limits."
    else:
        overall, overall_spent, _rows = _budget_context(user_id, today, currency)
        if overall:
            cap = max(0, overall.amount_minor - overall_spent)
            basis = f"No food-specific budget is set. Your {currency} overall budget has {fmt(cap)} remaining after {fmt(overall_spent)} in recorded expenses."
        else:
            cap = None
            basis = f"Recorded {', '.join(names)} spend is {fmt(spent)}. No matching food or overall budget is set."

    prices = []
    prefixed_matches = list(PREFIXED_PRICE_PATTERN.finditer(question))
    raw_matches = prefixed_matches if prefixed_matches else list(PRICE_PATTERN.finditer(question))
    for match in raw_matches:
        try:
            prices.append(amount_to_minor(match.group(1).replace(",", ""), currency))
        except ValueError:
            continue
    if prices and cap is not None:
        affordable = [price for price in prices if price <= cap]
        suggestion = (
            f" Of your provided {currency} prices ({', '.join(fmt(value) for value in prices)}), "
            + (f"{', '.join(fmt(value) for value in affordable)} fit within the remaining limit." if affordable else "none fit within the remaining limit.")
        )
    elif prices:
        suggestion = f" Prices were interpreted as {currency}, but no saved budget is available to assess them."
    elif cap is not None:
        suggestion = f" A cautious ceiling from this data is {fmt(cap)}; compare it with the menu prices you see."
    else:
        suggestion = " Set a food or overall budget to get a data-based spending ceiling, or provide menu prices."
    return (
        f"{basis}{suggestion} All amounts use {currency}; other currencies are excluded without conversion. I don't have live restaurant menus or availability and don't provide nutrition or dietary advice.",
        f"Saved {currency} food-category transactions and applicable budgets. Country locale: {country}.",
    )


def answer_question(
    user_id: int,
    question: str,
    today: date | None = None,
    currency_code: str = "INR",
    country_code: str = "IN",
) -> dict[str, str]:
    currency_code = currency_code.upper()
    if currency_code not in CURRENCIES:
        currency_code = "INR"
    country = COUNTRIES.get(country_code, COUNTRIES["IN"])
    today = today or datetime.now(ZoneInfo(country.timezone)).date()
    question = question.strip()[:500]
    fmt = lambda amount: format_money(amount, currency_code, country.code)
    currency_note = (
        f"Only {currency_code} records are included; unlike currencies are excluded without conversion."
        + _other_currencies_note(user_id, currency_code)
    )
    intent = _classify(question)
    if intent is None:
        return {
            "intent": "unsupported",
            "answer": f"I don't support that question yet. {HELP_PROMPT}",
            "basis": f"Supported rules use only this user's {currency_code} transactions and budgets.",
        }
    if intent == "meal_limit":
        answer, basis = _meal_answer(user_id, question, today, currency_code, country.code, fmt)
        return {"intent": intent, "answer": answer, "basis": basis}

    if intent == "compare_months":
        current = _month_sum(user_id, today, "expense", currency_code)
        last_start, last_end = _previous_month(today)
        previous = _sum_between(user_id, "expense", last_start, last_end, currency_code)
        delta = current - previous
        direction = "up" if delta > 0 else "down" if delta < 0 else "unchanged"
        comparison = f"{direction} {abs(round(delta * 100 / previous, 1))}%" if previous else ("up from zero last month" if current else "unchanged at zero")
        return {
            "intent": intent,
            "answer": f"Recorded expenses are {fmt(current)} so far this month and {fmt(previous)} for the full previous month ({comparison}). The periods differ because this month is month-to-date.",
            "basis": f"{currency_note} Current month-to-date compared with previous full calendar month.",
        }

    if intent == "category_analysis":
        rows = _category_totals(user_id, today, currency_code)
        categories = Category.query.filter_by(user_id=user_id, type="expense").all()
        text = question.casefold()
        match = next((item for item in sorted(categories, key=lambda item: len(item.name), reverse=True) if item.name.casefold() in text), None)
        if match:
            amount = next((int(row[2]) for row in rows if row[0] == match.id), 0)
            answer = f"You have recorded {fmt(amount)} in {match.name} expenses so far this month."
            basis = f"{currency_code} expenses from {_month_start(today).isoformat()} through {today.isoformat()}."
        elif rows:
            answer = "This month's largest recorded expense categories are " + "; ".join(
                f"{name}: {fmt(int(amount))}" for _id, name, amount in rows[:5]
            ) + "."
            basis = f"Current-month expenses grouped by category. {currency_note}"
        else:
            answer = f"There are no {currency_code} expense transactions recorded this month."
            basis = currency_note
        return {"intent": intent, "answer": answer, "basis": basis}

    if intent == "monthly_summary":
        income = _month_sum(user_id, today, "income", currency_code)
        expenses = _month_sum(user_id, today, "expense", currency_code)
        return {
            "intent": intent,
            "answer": f"This month so far: {fmt(income)} income, {fmt(expenses)} expenses, and {fmt(income - expenses)} net cash flow.",
            "basis": f"Saved transactions through today in {country.timezone}. {currency_note}",
        }

    if intent in {"budget_status", "discretionary_limit", "savings_suggestion"}:
        overall, expenses, category_budgets = _budget_context(user_id, today, currency_code)
        income = _month_sum(user_id, today, "income", currency_code)
        net = income - expenses
        if intent == "budget_status":
            checks = []
            if overall:
                remaining = overall.amount_minor - expenses
                checks.append(f"overall: {fmt(remaining)} remaining" if remaining >= 0 else f"overall: {fmt(-remaining)} over limit")
            for item in category_budgets:
                remaining = item["limit"] - item["spent"]
                checks.append(f"{item['name']}: {fmt(remaining)} remaining" if remaining >= 0 else f"{item['name']}: {fmt(-remaining)} over limit")
            answer = "Budget check: " + "; ".join(checks) + "." if checks else "No budgets are set for this currency and month, so I can't determine whether you're over budget."
            return {"intent": intent, "answer": answer, "basis": f"Recorded {currency_code} expenses: {fmt(expenses)}. Compared only with same-currency saved limits."}
        if intent == "discretionary_limit":
            if overall:
                remaining = max(0, overall.amount_minor - expenses)
                available = min(remaining, max(0, net))
                answer = f"Your recorded {currency_code} net cash flow is {fmt(net)} and your budget has {fmt(remaining)} remaining. A cautious ceiling is {fmt(available)}; unrecorded bills and commitments are not included."
                basis = "Minimum of same-currency budget remaining and saved month-to-date net cash flow."
            elif income:
                available = max(0, net) // 4
                answer = f"Recorded {currency_code} net cash flow is {fmt(net)}. Without a budget, the fixed 25% rule suggests a ceiling of {fmt(available)}; unrecorded commitments are not included."
                basis = "25% rule on positive same-currency month-to-date net cash flow."
            else:
                answer = f"There is no recorded {currency_code} income or overall budget for this month, so I can't estimate a spending limit."
                basis = currency_note
            return {"intent": intent, "answer": answer, "basis": f"{basis} {currency_note}"}
        if income <= expenses:
            answer = f"Recorded {currency_code} income does not exceed expenses this month, so I can't suggest saving from a current surplus."
            basis = f"Saved income {fmt(income)} and expenses {fmt(expenses)}. {currency_note}"
        else:
            surplus = income - expenses
            suggestion = surplus // 5
            answer = f"Your recorded {currency_code} surplus is {fmt(surplus)}. A simple starting suggestion is 20%, or {fmt(suggestion)}; account for upcoming bills not recorded here."
            basis = "20% deterministic rule on same-currency monthly net cash flow."
        return {"intent": intent, "answer": answer, "basis": basis}

    if intent == "trend":
        week_start = today - timedelta(days=6)
        previous_start = today - timedelta(days=13)
        previous_end = today - timedelta(days=7)
        weekly = _sum_between(user_id, "expense", week_start, today, currency_code)
        prior = _sum_between(user_id, "expense", previous_start, previous_end, currency_code)
        current_month = _month_sum(user_id, today, "expense", currency_code)
        if prior:
            change = round((weekly - prior) * 100 / prior, 1)
            direction = "higher" if change > 0 else "lower" if change < 0 else "unchanged"
            answer = f"You recorded {fmt(weekly)} in {currency_code} expenses over the last 7 days, {abs(change)}% {direction} than the previous 7 days ({fmt(prior)}). Month-to-date: {fmt(current_month)}."
        else:
            answer = f"You recorded {fmt(weekly)} in {currency_code} expenses over the last 7 days. There is no prior-week baseline. Month-to-date: {fmt(current_month)}."
        return {"intent": intent, "answer": answer, "basis": f"Rolling 7-day windows, using {country.timezone}. {currency_note}"}

    return {
        "intent": "unsupported",
        "answer": f"I don't support that question yet. {HELP_PROMPT}",
        "basis": currency_note,
    }