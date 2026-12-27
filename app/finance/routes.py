import csv
import io
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from flask import Response, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.finance import bp
from app.finance.analytics import (
    budget_warning,
    get_dashboard_data,
    get_reports_data,
    get_savings_goals_summary,
    get_user_currencies,
)
from app.finance.companion import answer_question
from app.finance.currencies import (
    COUNTRIES,
    CURRENCIES,
    DATE_FORMATS,
    TIMEZONES,
    country_choices,
    currency_choices,
)
from app.finance.money import amount_to_minor, format_money, minor_to_input
from app.finance.recurring import compute_next_run, process_due_schedules
from app.forms import (
    BudgetForm,
    CategoryForm,
    CategoryRenameForm,
    GoalContributionForm,
    RecurringTransactionForm,
    RegionalPreferencesForm,
    SavingsGoalForm,
    TransactionForm,
    country_date_format,
)
from app.models import (
    Category,
    CategoryBudget,
    GoalContribution,
    MonthlyBudget,
    RecurringOccurrence,
    RecurringTransaction,
    SavingsGoal,
    Transaction,
)


PAYMENT_LABELS = {
    "upi": "UPI",
    "cash": "Cash",
    "debit_card": "Debit Card",
    "credit_card": "Credit Card",
    "bank_transfer": "Bank Transfer",
}
def _today() -> date:
    return datetime.now(ZoneInfo(current_user.timezone_name)).date()


def _dashboard_range(period: str, today: date, start_value: str, end_value: str):
    current_month = today.replace(day=1)
    if period == "today":
        return today, today
    if period == "week":
        return today - timedelta(days=today.weekday()), today
    if period == "last_month":
        end = current_month - timedelta(days=1)
        return end.replace(day=1), end
    if period == "custom":
        start = date.fromisoformat(start_value)
        end = date.fromisoformat(end_value)
        if start > end or (end - start).days > 366:
            raise ValueError
        return start, end
    return current_month, today


@bp.app_template_filter("money")
def money_filter(amount_minor: int, currency_code: str | None = None) -> str:
    return format_money(
        amount_minor,
        currency_code or current_user.currency_code,
        current_user.country_code,
    )


@bp.app_template_filter("inr")
def inr_filter(amount_minor: int) -> str:
    return format_money(amount_minor, "INR", "IN")


@bp.app_template_filter("localized_date")
def localized_date(value: date) -> str:
    date_format = DATE_FORMATS.get(current_user.date_format, "%d-%m-%Y")
    return value.strftime(date_format)


def _owned_categories(category_type: str | None = None) -> list[Category]:
    query = Category.query.filter_by(user_id=current_user.id, is_archived=False)
    if category_type:
        query = query.filter_by(type=category_type)
    return query.order_by(Category.type, Category.name).all()


def _category_name_exists(name: str, category_type: str, exclude_id: int | None = None) -> bool:
    query = Category.query.filter(
        Category.user_id == current_user.id,
        Category.type == category_type,
        func.lower(Category.name) == name.strip().lower(),
    )
    if exclude_id:
        query = query.filter(Category.id != exclude_id)
    return query.first() is not None


def _duplicate_count(
    *,
    transaction_date: date,
    amount_minor: int,
    category_id: int,
    currency_code: str,
    payment_method: str,
    exclude_id: int | None = None,
) -> int:
    query = Transaction.query.filter_by(
        user_id=current_user.id,
        transaction_date=transaction_date,
        amount_minor=amount_minor,
        category_id=category_id,
        currency_code=currency_code,
        payment_method=payment_method,
    )
    if exclude_id:
        query = query.filter(Transaction.id != exclude_id)
    return query.count()


@bp.get("/categories")
@login_required
def categories():
    category_type = request.args.get("type")
    if category_type not in {"income", "expense"}:
        category_type = None
    archived = request.args.get("archived") == "1"
    search = request.args.get("q", "").strip()[:100]
    query = Category.query.filter_by(user_id=current_user.id, is_archived=archived)
    if category_type:
        query = query.filter_by(type=category_type)
    if search:
        query = query.filter(Category.name.ilike(f"%{search}%"))
    categories_list = query.order_by(Category.type, Category.name).all()
    stats = {}
    category_ids = [category.id for category in categories_list]
    if category_ids:
        for category_id, currency_code, total, count in db.session.execute(
            select(
                Transaction.category_id,
                Transaction.currency_code,
                func.sum(Transaction.amount_minor),
                func.count(Transaction.id),
            )
            .where(
                Transaction.user_id == current_user.id,
                Transaction.category_id.in_(category_ids),
            )
            .group_by(Transaction.category_id, Transaction.currency_code)
        ).all():
            stats.setdefault(category_id, {"count": 0, "totals": []})
            stats[category_id]["count"] += count
            stats[category_id]["totals"].append((currency_code, int(total)))
    transaction_counts = dict(
        db.session.execute(
            select(Transaction.category_id, func.count(Transaction.id))
            .where(
                Transaction.user_id == current_user.id,
                Transaction.category_id.in_(category_ids or [-1]),
            )
            .group_by(Transaction.category_id)
        ).all()
    )
    return render_template(
        "categories/list.html",
        categories=categories_list,
        category_stats=stats,
        transaction_counts=transaction_counts,
        category_type=category_type,
        archived=archived,
        search=search,
    )


@bp.route("/categories/new", methods=["GET", "POST"])
@login_required
def category_new():
    form = CategoryForm()
    if "icon" not in request.form:
        form.icon.data = form.icon.data or "📦"
    if "color" not in request.form:
        form.color.data = form.color.data or "#64748B"
    if form.validate_on_submit():
        name = form.name.data.strip()
        category_type = form.type.data
        if _category_name_exists(name, category_type):
            form.name.errors.append("You already have a category with this name and type.")
        else:
            category = Category(
                user_id=current_user.id,
                name=name,
                type=category_type,
                icon=form.icon.data,
                color=form.color.data,
                is_default=False,
                is_archived=False,
            )
            db.session.add(category)
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                form.name.errors.append("A category with this name and type already exists.")
            else:
                flash("Category created.", "success")
                return redirect(url_for("finance.categories"))
    return render_template("categories/form.html", form=form, heading="New category")


@bp.route("/categories/<int:category_id>/edit", methods=["GET", "POST"])
@login_required
def category_edit(category_id: int):
    category = Category.query.filter_by(
        id=category_id, user_id=current_user.id
    ).first_or_404()
    form = CategoryRenameForm(obj=category)
    if "type" not in request.form:
        form.type.data = category.type
    if "icon" not in request.form:
        form.icon.data = category.icon
    if "color" not in request.form:
        form.color.data = category.color
    if form.validate_on_submit():
        name = form.name.data.strip()
        category_type = form.type.data
        has_financial_records = (
            Transaction.query.filter_by(category_id=category.id).first()
            or CategoryBudget.query.filter_by(category_id=category.id).first()
        )
        if has_financial_records and category_type != category.type:
            form.type.errors.append("Category type cannot change while financial records use it.")
        elif _category_name_exists(name, category_type, category.id):
            form.name.errors.append("You already have a category with this name and type.")
        else:
            category.name = name
            category.type = category_type
            category.icon = form.icon.data
            category.color = form.color.data
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                form.name.errors.append("A category with this name and type already exists.")
            else:
                flash("Category updated.", "success")
                return redirect(
                    url_for(
                        "finance.categories",
                        archived="1" if category.is_archived else None,
                    )
                )
    return render_template(
        "categories/form.html", form=form, heading="Edit category", category=category
    )


@bp.post("/categories/<int:category_id>/delete")
@login_required
def category_delete(category_id: int):
    category = Category.query.filter_by(
        id=category_id, user_id=current_user.id
    ).first_or_404()
    if Transaction.query.filter_by(category_id=category.id).first() or CategoryBudget.query.filter_by(
        category_id=category.id
    ).first():
        flash("This category is in use. Move or remove its records before deleting it.", "error")
    else:
        db.session.delete(category)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("This category is still in use and cannot be deleted.", "error")
        else:
            flash("Category deleted.", "success")
    return redirect(url_for("finance.categories"))


@bp.post("/categories/<int:category_id>/archive")
@login_required
def category_archive(category_id: int):
    category = Category.query.filter_by(id=category_id, user_id=current_user.id).first_or_404()
    category.is_archived = True
    db.session.commit()
    flash(f"{category.name} archived. Historical records are unchanged.", "success")
    return redirect(url_for("finance.categories"))


@bp.post("/categories/<int:category_id>/restore")
@login_required
def category_restore(category_id: int):
    category = Category.query.filter_by(
        id=category_id, user_id=current_user.id, is_archived=True
    ).first_or_404()
    category.is_archived = False
    db.session.commit()
    flash(f"{category.name} restored.", "success")
    return redirect(url_for("finance.categories", archived="1"))


def _csv_safe(value: str | None) -> str:
    text = value or ""
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


def _filtered_transactions_query(today: date):
    period = request.args.get("period", "month")
    if period not in {"today", "week", "month", "custom", "all"}:
        period = "month"

    currency_filter = request.args.get("currency", current_user.currency_code).upper()
    if currency_filter != "ALL" and currency_filter not in CURRENCIES:
        currency_filter = current_user.currency_code
    query = select(Transaction).join(Category).where(Transaction.user_id == current_user.id)
    if currency_filter != "ALL":
        query = query.where(Transaction.currency_code == currency_filter)
    start_date = end_date = None
    if period == "today":
        start_date = end_date = today
    elif period == "week":
        start_date = today - timedelta(days=today.weekday())
        end_date = today
    elif period == "month":
        start_date = today.replace(day=1)
        end_date = today
    elif period == "custom":
        try:
            start_date = date.fromisoformat(request.args.get("from", ""))
            end_date = date.fromisoformat(request.args.get("to", ""))
            if start_date > end_date:
                raise ValueError
        except ValueError:
            start_date = end_date = None
            period = "month"
            flash("Choose a valid custom date range.", "error")

    if start_date:
        query = query.where(Transaction.transaction_date >= start_date)
    if end_date:
        query = query.where(Transaction.transaction_date <= end_date)

    transaction_type = request.args.get("type", "")
    if transaction_type in {"income", "expense"}:
        query = query.where(Transaction.type == transaction_type)
    payment_method = request.args.get("payment_method", "")
    if payment_method in PAYMENT_LABELS:
        query = query.where(Transaction.payment_method == payment_method)
    category_id = request.args.get("category", type=int)
    if category_id:
        query = query.where(Transaction.category_id == category_id)
    search = request.args.get("q", "").strip()[:100]
    if search:
        query = query.where(
            or_(Transaction.notes.ilike(f"%{search}%"), Category.name.ilike(f"%{search}%"))
        )

    query = query.order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
    return (
        query,
        {
            "period": period,
            "currency_filter": currency_filter,
            "start_date": start_date,
            "end_date": end_date,
            "transaction_type": transaction_type,
            "payment_method": payment_method,
            "category_id": category_id,
            "search": search,
        },
    )


@bp.get("/transactions")
@login_required
def transactions():
    today = _today()
    query, state = _filtered_transactions_query(today)
    page = request.args.get("page", 1, type=int) or 1
    pagination = db.paginate(query, page=max(page, 1), per_page=20, error_out=False)
    export_args = request.args.to_dict()
    export_args.pop("page", None)
    return render_template(
        "transactions/list.html",
        pagination=pagination,
        categories=Category.query.filter_by(user_id=current_user.id).order_by(
            Category.type, Category.name
        ).all(),
        payment_labels=PAYMENT_LABELS,
        period=state["period"],
        search=state["search"],
        selected_type=state["transaction_type"],
        selected_payment_method=state["payment_method"],
        selected_category=state["category_id"],
        selected_currency=state["currency_filter"],
        currencies=currency_choices(),
        active_currencies=get_user_currencies(current_user.id, current_user.currency_code),
        range_start=state["start_date"],
        range_end=state["end_date"],
        export_url=url_for("finance.transactions_export", **export_args),
        page_url=lambda target_page: url_for(
            "finance.transactions", **{**request.args.to_dict(), "page": target_page}
        ),
    )


@bp.get("/transactions/export")
@login_required
def transactions_export():
    today = _today()
    query, state = _filtered_transactions_query(today)
    rows = db.session.scalars(query).all()
    buffer = io.StringIO()
    buffer.write("\ufeff")
    writer = csv.writer(buffer)
    writer.writerow(
        ["Date", "Type", "Category", "Amount", "Currency", "Payment Method", "Notes"]
    )
    for tx in rows:
        writer.writerow(
            [
                tx.transaction_date.isoformat(),
                tx.type,
                _csv_safe(tx.category.name),
                minor_to_input(tx.amount_minor, tx.currency_code),
                tx.currency_code,
                PAYMENT_LABELS.get(tx.payment_method, tx.payment_method),
                _csv_safe(tx.notes),
            ]
        )
    currency_tag = state["currency_filter"].lower()
    filename = f"spendwise-transactions-{currency_tag}-{today.isoformat()}.csv"
    return Response(
        buffer.getvalue(),
        mimetype="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


def _prepare_transaction_form(form: TransactionForm, *, quick: bool, transaction=None):
    if quick:
        form.type.choices = [("expense", "Expense")]
        form.type.data = "expense"
    category_type = "expense" if quick else form.type.data
    if category_type not in {"income", "expense"}:
        category_type = transaction.type if transaction else "expense"
    categories = Category.query.filter_by(
        user_id=current_user.id, type=category_type, is_archived=False
    ).order_by(Category.name).all()
    if (
        transaction
        and transaction.category.is_archived
        and transaction.category.type == category_type
    ):
        categories.append(transaction.category)
    form.category_id.choices = [(0, "Choose a category")] + [
        (
            category.id,
            f"{category.name} (archived)" if category.is_archived else category.name,
        )
        for category in categories
    ]
    return categories


def _render_transaction_form(
    form: TransactionForm,
    *,
    heading: str,
    quick: bool,
    transaction=None,
    duplicate_count: int = 0,
    status: int = 200,
):
    categories = _prepare_transaction_form(form, quick=quick, transaction=transaction)
    selected_currency = form.currency_code.data or current_user.currency_code
    return (
        render_template(
            "transactions/form.html",
            form=form,
            heading=heading,
            quick=quick,
            transaction=transaction,
            duplicate_count=duplicate_count,
            categories=categories,
            all_category_options=[
                {"id": category.id, "name": category.name, "type": category.type}
                for category in _owned_categories()
            ]
            + (
                [
                    {
                        "id": transaction.category.id,
                        "name": f"{transaction.category.name} (archived)",
                        "type": transaction.category.type,
                    }
                ]
                if transaction and transaction.category.is_archived
                else []
            ),
            selected_currency=selected_currency,
            currency=CURRENCIES.get(
                selected_currency, CURRENCIES[current_user.currency_code]
            ),
            currencies=currency_choices(),
        ),
        status,
    )


def _save_transaction(form: TransactionForm, *, quick: bool, transaction=None):
    if quick:
        transaction_type = "expense"
    else:
        transaction_type = form.type.data
    category = Category.query.filter_by(
        id=form.category_id.data,
        user_id=current_user.id,
        type=transaction_type,
    ).first()
    if (
        category is None
        or (
            category.is_archived
            and (transaction is None or category.id != transaction.category_id)
        )
    ):
        form.category_id.errors.append("Choose one of your categories for this transaction type.")
        return None

    if form.currency_code.data not in CURRENCIES:
        form.currency_code.errors.append("Choose a supported currency.")
        return None

    try:
        amount_minor = amount_to_minor(form.amount.data, form.currency_code.data)
    except ValueError as error:
        form.amount.errors.append(str(error))
        return None

    duplicates = _duplicate_count(
        transaction_date=form.transaction_date.data,
        amount_minor=amount_minor,
        category_id=category.id,
        currency_code=form.currency_code.data,
        payment_method=form.payment_method.data,
        exclude_id=transaction.id if transaction else None,
    )
    confirmed = request.form.get("confirm_duplicate") == "yes"
    if duplicates and not confirmed:
        return duplicates

    if transaction is None:
        transaction = Transaction(user_id=current_user.id)
    transaction.type = transaction_type
    transaction.amount_minor = amount_minor
    transaction.currency_code = form.currency_code.data
    transaction.transaction_date = form.transaction_date.data
    transaction.category_id = category.id
    transaction.payment_method = form.payment_method.data
    transaction.notes = form.notes.data.strip() or None
    db.session.add(transaction)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("The transaction could not be saved. Check its category and details.", "error")
        return None

    if duplicates:
        flash("Transaction saved after you confirmed the duplicate warning.", "warning")
    else:
        flash("Transaction saved.", "success")
    return transaction


@bp.route("/transactions/new", methods=["GET", "POST"])
@login_required
def transaction_new():
    form = TransactionForm()
    if request.method == "GET":
        form.transaction_date.data = _today()
        form.currency_code.data = current_user.currency_code
    _prepare_transaction_form(form, quick=False)
    if form.validate_on_submit():
        result = _save_transaction(form, quick=False)
        if isinstance(result, int):
            return _render_transaction_form(
                form,
                heading="New transaction",
                quick=False,
                duplicate_count=result,
            )
        if result:
            return redirect(url_for("finance.transactions"))
    return _render_transaction_form(form, heading="New transaction", quick=False)


@bp.route("/transactions/quick-add", methods=["GET", "POST"])
@login_required
def quick_add_expense():
    form = TransactionForm()
    if request.method == "GET":
        form.transaction_date.data = _today()
        form.type.data = "expense"
        form.currency_code.data = current_user.currency_code
    _prepare_transaction_form(form, quick=True)
    if form.validate_on_submit():
        result = _save_transaction(form, quick=True)
        if isinstance(result, int):
            return _render_transaction_form(
                form,
                heading="Quick add expense",
                quick=True,
                duplicate_count=result,
            )
        if result:
            return redirect(url_for("finance.transactions"))
    return _render_transaction_form(form, heading="Quick add expense", quick=True)


@bp.route("/transactions/<int:transaction_id>/edit", methods=["GET", "POST"])
@login_required
def transaction_edit(transaction_id: int):
    transaction = Transaction.query.filter_by(
        id=transaction_id, user_id=current_user.id
    ).first_or_404()
    form = TransactionForm()
    if request.method == "GET":
        form.type.data = transaction.type
        form.amount.data = minor_to_input(
            transaction.amount_minor, transaction.currency_code
        )
        form.currency_code.data = transaction.currency_code
        form.transaction_date.data = transaction.transaction_date
        form.category_id.data = transaction.category_id
        form.payment_method.data = transaction.payment_method
        form.notes.data = transaction.notes or ""
    _prepare_transaction_form(form, quick=False, transaction=transaction)
    if form.validate_on_submit():
        result = _save_transaction(form, quick=False, transaction=transaction)
        if isinstance(result, int):
            return _render_transaction_form(
                form,
                heading="Edit transaction",
                quick=False,
                transaction=transaction,
                duplicate_count=result,
            )
        if result:
            return redirect(url_for("finance.transactions"))
    return _render_transaction_form(
        form, heading="Edit transaction", quick=False, transaction=transaction
    )


@bp.post("/transactions/<int:transaction_id>/delete")
@login_required
def transaction_delete(transaction_id: int):
    transaction = Transaction.query.filter_by(
        id=transaction_id, user_id=current_user.id
    ).first_or_404()
    db.session.delete(transaction)
    db.session.commit()
    flash("Transaction deleted.", "success")
    return redirect(url_for("finance.transactions"))


@bp.get("/dashboard")
@login_required
def dashboard():
    today = _today()
    period = request.args.get("period", "month")
    if period not in {"today", "week", "month", "last_month", "custom"}:
        period = "month"
    try:
        start_date, end_date = _dashboard_range(
            period,
            today,
            request.args.get("from", ""),
            request.args.get("to", ""),
        )
    except ValueError:
        period = "month"
        start_date, end_date = _dashboard_range(period, today, "", "")
        flash("Choose a valid range of up to 367 days.", "error")

    currency_code = request.args.get("currency", current_user.currency_code).upper()
    if currency_code not in CURRENCIES:
        currency_code = current_user.currency_code
    data = get_dashboard_data(current_user.id, start_date, end_date, today, currency_code)
    recent_transactions = Transaction.query.filter_by(
        user_id=current_user.id, currency_code=currency_code
    ).order_by(
        Transaction.transaction_date.desc(), Transaction.id.desc()
    ).limit(6).all()
    chart_data = {
        "categoryLabels": data["category_labels"],
        "categoryValues": data["category_values"],
        "cashflowLabels": ["Income", "Expenses"],
        "cashflowValues": [data["income_minor"], data["expense_minor"]],
        "dailyLabels": data["daily_labels"],
        "dailyValues": data["daily_values"],
        "monthlyLabels": data["monthly_labels"],
        "monthlyValues": data["monthly_values"],
        "comparisonLabels": data["category_labels"][:8],
        "comparisonValues": data["category_values"][:8],
        "categoryColors": data["category_colors"],
        "currencyCode": currency_code,
        "countryCode": current_user.country_code,
        "currencyLocale": COUNTRIES.get(current_user.country_code, COUNTRIES["IN"]).locale,
        "minorUnits": CURRENCIES[currency_code].minor_units,
    }
    return render_template(
        "dashboard.html",
        data=data,
        chart_data=chart_data,
        recent_transactions=recent_transactions,
        savings_goals=get_savings_goals_summary(current_user.id, currency_code, limit=3),
        active_currencies=get_user_currencies(current_user.id, current_user.currency_code),
        period=period,
        currency_code=currency_code,
        currencies=currency_choices(),
        range_start=start_date,
        range_end=end_date,
        today=today,
        timezone_name=current_user.timezone_name,
        tour_pending=not current_user.tour_completed,
    )


@bp.get("/budgets")
@login_required
def budgets():
    month_value = request.args.get("month", _today().strftime("%Y-%m"))
    try:
        month = date.fromisoformat(f"{month_value}-01")
    except ValueError:
        month = _today().replace(day=1)
        month_value = month.strftime("%Y-%m")
    start_date = month.replace(day=1)
    end_date = date(start_date.year + (start_date.month == 12), start_date.month % 12 + 1, 1) - timedelta(days=1)
    currency_code = request.args.get("currency", current_user.currency_code).upper()
    if currency_code not in CURRENCIES:
        currency_code = current_user.currency_code
    expense = int(
        db.session.scalar(
            select(func.coalesce(func.sum(Transaction.amount_minor), 0)).where(
                Transaction.user_id == current_user.id,
                Transaction.currency_code == currency_code,
                Transaction.type == "expense",
                Transaction.transaction_date >= start_date,
                Transaction.transaction_date <= end_date,
            )
        )
        or 0
    )
    overall = MonthlyBudget.query.filter_by(
        user_id=current_user.id, month=start_date, currency_code=currency_code
    ).first()
    category_rows = db.session.execute(
        select(CategoryBudget, Category.name, Category.icon, Category.color)
        .join(Category, Category.id == CategoryBudget.category_id)
        .where(
            CategoryBudget.user_id == current_user.id,
            CategoryBudget.month == start_date,
            CategoryBudget.currency_code == currency_code,
        )
        .order_by(Category.name)
    ).all()
    spent_by_category = dict(
        db.session.execute(
            select(Transaction.category_id, func.sum(Transaction.amount_minor))
            .where(
                Transaction.user_id == current_user.id,
                Transaction.currency_code == currency_code,
                Transaction.type == "expense",
                Transaction.transaction_date >= start_date,
                Transaction.transaction_date <= end_date,
            )
            .group_by(Transaction.category_id)
        ).all()
    )
    category_budgets_data = [
        {
            "id": budget.id,
            "category": name,
            "icon": icon,
            "color": color,
            "amount_minor": budget.amount_minor,
            "spent_minor": int(spent_by_category.get(budget.category_id, 0)),
            "remaining_minor": budget.amount_minor
            - int(spent_by_category.get(budget.category_id, 0)),
            "warning": budget_warning(
                int(spent_by_category.get(budget.category_id, 0)), budget.amount_minor
            ),
            "percent": min(
                100,
                round(int(spent_by_category.get(budget.category_id, 0)) * 100 / budget.amount_minor),
            ),
        }
        for budget, name, icon, color in category_rows
    ]
    form = BudgetForm()
    form.month.data = month_value
    form.currency_code.data = currency_code
    form.category_id.choices = [(0, "Choose an expense category")] + [
        (category.id, category.name) for category in _owned_categories("expense")
    ]
    return render_template(
        "budgets.html",
        month=month,
        month_value=month_value,
        overall=overall,
        expenses_minor=expense,
        currency_code=currency_code,
        currency=CURRENCIES[currency_code],
        overall_amount_input=(
            minor_to_input(overall.amount_minor, currency_code) if overall else ""
        ),
        currencies=currency_choices(),
        category_budgets=category_budgets_data,
        form=form,
    )


def _budget_input():
    try:
        month = date.fromisoformat(f"{request.form.get('month', '')}-01")
        currency_code = request.form.get("currency_code", current_user.currency_code).upper()
        amount_minor = amount_to_minor(request.form.get("amount", ""), currency_code)
    except (ValueError, TypeError):
        return None, None, None
    if currency_code not in CURRENCIES:
        return None, None, None
    return month, amount_minor, currency_code


@bp.post("/budgets/overall")
@login_required
def budget_overall_save():
    fallback_month = request.form.get("month", _today().strftime("%Y-%m"))
    fallback_currency = request.form.get("currency_code", current_user.currency_code).upper()
    if fallback_currency not in CURRENCIES:
        fallback_currency = current_user.currency_code
    month, amount_minor, currency_code = _budget_input()
    if month is None or amount_minor is None:
        flash("Enter a valid month, currency, and positive budget amount.", "error")
        return redirect(
            url_for("finance.budgets", month=fallback_month, currency=fallback_currency)
        )
    budget = MonthlyBudget.query.filter_by(
        user_id=current_user.id, month=month, currency_code=currency_code
    ).first()
    if budget is None:
        budget = MonthlyBudget(
            user_id=current_user.id, month=month, currency_code=currency_code
        )
        db.session.add(budget)
    budget.amount_minor = amount_minor
    db.session.commit()
    flash("Overall monthly budget saved.", "success")
    return redirect(
        url_for(
            "finance.budgets",
            month=month.strftime("%Y-%m"),
            currency=currency_code,
        )
    )


@bp.post("/budgets/overall/<int:budget_id>/delete")
@login_required
def budget_overall_delete(budget_id: int):
    budget = MonthlyBudget.query.filter_by(
        id=budget_id, user_id=current_user.id
    ).first_or_404()
    month = budget.month.strftime("%Y-%m")
    currency_code = budget.currency_code
    db.session.delete(budget)
    db.session.commit()
    flash("Overall monthly budget removed.", "success")
    return redirect(
        url_for("finance.budgets", month=month, currency=currency_code)
    )


@bp.post("/budgets/category")
@login_required
def budget_category_save():
    fallback_month = request.form.get("month", _today().strftime("%Y-%m"))
    fallback_currency = request.form.get("currency_code", current_user.currency_code).upper()
    if fallback_currency not in CURRENCIES:
        fallback_currency = current_user.currency_code
    form = BudgetForm()
    form.currency_code.choices = currency_choices()
    if "currency_code" not in request.form:
        form.currency_code.data = current_user.currency_code
    form.category_id.choices = [(0, "Choose an expense category")] + [
        (category.id, category.name) for category in _owned_categories("expense")
    ]
    if not form.validate_on_submit():
        flash("Choose an expense category and enter a valid month and amount.", "error")
        return redirect(
            url_for("finance.budgets", month=fallback_month, currency=fallback_currency)
        )
    month, amount_minor, currency_code = _budget_input()
    category = Category.query.filter_by(
        id=form.category_id.data, user_id=current_user.id, type="expense"
    ).first()
    if month is None or amount_minor is None or category is None:
        flash("Choose an owned expense category and valid budget details.", "error")
        return redirect(
            url_for("finance.budgets", month=fallback_month, currency=fallback_currency)
        )
    budget = CategoryBudget.query.filter_by(
        user_id=current_user.id,
        category_id=category.id,
        month=month,
        currency_code=currency_code,
    ).first()
    if budget is None:
        budget = CategoryBudget(
            user_id=current_user.id,
            category_id=category.id,
            month=month,
            currency_code=currency_code,
        )
        db.session.add(budget)
    budget.amount_minor = amount_minor
    db.session.commit()
    flash(f"{category.name} budget saved.", "success")
    return redirect(
        url_for(
            "finance.budgets",
            month=month.strftime("%Y-%m"),
            currency=currency_code,
        )
    )


@bp.post("/budgets/category/<int:budget_id>/delete")
@login_required
def budget_category_delete(budget_id: int):
    budget = CategoryBudget.query.filter_by(
        id=budget_id, user_id=current_user.id
    ).first_or_404()
    month = budget.month.strftime("%Y-%m")
    currency_code = budget.currency_code
    db.session.delete(budget)
    db.session.commit()
    flash("Category budget removed.", "success")
    return redirect(
        url_for("finance.budgets", month=month, currency=currency_code)
    )


@bp.post("/onboarding/complete")
@login_required
def onboarding_complete():
    current_user.tour_completed = True
    db.session.commit()
    return jsonify({"ok": True})


@bp.post("/settings/tour/restart")
@login_required
def restart_tour():
    current_user.tour_completed = False
    db.session.commit()
    flash("Your SpendWise tour is ready to restart.", "success")
    return redirect(url_for("finance.dashboard"))


@bp.get("/settings")
@login_required
def settings():
    form = RegionalPreferencesForm(obj=current_user)
    counts = {
        "transactions": Transaction.query.filter_by(user_id=current_user.id).count(),
        "categories": Category.query.filter_by(user_id=current_user.id).count(),
        "budgets": MonthlyBudget.query.filter_by(user_id=current_user.id).count()
        + CategoryBudget.query.filter_by(user_id=current_user.id).count(),
        "goals": SavingsGoal.query.filter_by(user_id=current_user.id).count(),
    }
    return render_template(
        "settings.html",
        form=form,
        counts=counts,
        active_currencies=get_user_currencies(current_user.id, current_user.currency_code),
        currencies=currency_choices(),
        country_currencies={
            country.code: country.default_currency for country in COUNTRIES.values()
        },
    )


@bp.post("/settings/regional")
@login_required
def regional_preferences_save():
    form = RegionalPreferencesForm()
    form.country_code.choices = country_choices()
    form.currency_code.choices = currency_choices()
    form.date_format.choices = [(value, value) for value in DATE_FORMATS]
    form.timezone_name.choices = [(value, value.replace("_", " ")) for value in TIMEZONES]
    if not form.validate_on_submit():
        flash("Check the country, currency, date format, and time zone selections.", "error")
        return render_template(
            "settings.html",
            form=form,
            currencies=currency_choices(),
            country_currencies={
                country.code: country.default_currency
                for country in COUNTRIES.values()
            },
        ), 400
    if form.country_code.data not in COUNTRIES or form.currency_code.data not in CURRENCIES:
        flash("Choose a supported country and currency.", "error")
        return redirect(url_for("finance.settings"))
    current_user.country_code = form.country_code.data
    current_user.currency_code = form.currency_code.data
    current_user.date_format = form.date_format.data
    current_user.timezone_name = form.timezone_name.data
    db.session.commit()
    flash(
        "Regional preferences saved. Existing transactions, budgets, and goals keep their recorded currencies.",
        "success",
    )
    return redirect(url_for("finance.settings"))


@bp.get("/companion")
@login_required
def companion():
    currency_code = request.args.get("currency", current_user.currency_code).upper()
    if currency_code not in CURRENCIES:
        currency_code = current_user.currency_code
    today = _today()
    month_start = today.replace(day=1)
    quick_data = get_dashboard_data(current_user.id, month_start, today, today, currency_code)
    return render_template(
        "companion.html",
        currency_code=currency_code,
        currency=CURRENCIES[currency_code],
        currencies=currency_choices(),
        active_currencies=get_user_currencies(current_user.id, current_user.currency_code),
        quick_data=quick_data,
        today=today,
    )


@bp.post("/companion/ask")
@login_required
def companion_ask():
    payload = request.get_json(silent=True)
    question = payload.get("question", "") if isinstance(payload, dict) else ""
    if not isinstance(question, str) or not question.strip():
        return jsonify({"error": "Enter a question to continue."}), 400
    if len(question) > 500:
        return jsonify({"error": "Questions can be up to 500 characters."}), 400
    requested_currency = (
        payload.get("currency_code") if isinstance(payload, dict) else None
    )
    if isinstance(requested_currency, str) and requested_currency.upper() in CURRENCIES:
        currency_code = requested_currency.upper()
    else:
        currency_code = current_user.currency_code
    result = answer_question(
        current_user.id,
        question,
        currency_code=currency_code,
        country_code=current_user.country_code,
    )
    result["currency_code"] = currency_code
    return jsonify(result)


@bp.get("/goals")
@login_required
def goals():
    currency_filter = request.args.get("currency", "ALL").upper()
    if currency_filter != "ALL" and currency_filter not in CURRENCIES:
        currency_filter = "ALL"
    status_filter = request.args.get("status", "all")
    if status_filter not in {"all", "active", "completed"}:
        status_filter = "all"

    query = SavingsGoal.query.filter_by(user_id=current_user.id)
    if currency_filter != "ALL":
        query = query.filter_by(currency_code=currency_filter)
    if status_filter != "all":
        query = query.filter_by(status=status_filter)
    all_goals = query.order_by(
        SavingsGoal.status.asc(),
        SavingsGoal.target_date.asc().nullslast(),
        SavingsGoal.id.desc(),
    ).all()

    goal_ids = [goal.id for goal in all_goals]
    saved_map = {}
    count_map = {}
    if goal_ids:
        for goal_id, total, count in db.session.execute(
            select(
                GoalContribution.goal_id,
                func.coalesce(func.sum(GoalContribution.amount_minor), 0),
                func.count(GoalContribution.id),
            )
            .where(GoalContribution.goal_id.in_(goal_ids))
            .group_by(GoalContribution.goal_id)
        ).all():
            saved_map[goal_id] = int(total)
            count_map[goal_id] = int(count)

    goal_cards = []
    totals_by_currency: dict[str, dict[str, int]] = {}
    for goal in all_goals:
        saved = saved_map.get(goal.id, 0)
        remaining = max(0, goal.target_minor - saved)
        percent = min(100, round(saved * 100 / goal.target_minor)) if goal.target_minor else 0
        goal_cards.append(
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
        bucket = totals_by_currency.setdefault(
            goal.currency_code, {"saved": 0, "target": 0, "count": 0}
        )
        bucket["saved"] += saved
        bucket["target"] += goal.target_minor
        bucket["count"] += 1

    return render_template(
        "goals/list.html",
        goal_cards=goal_cards,
        totals_by_currency=totals_by_currency,
        selected_currency=currency_filter,
        selected_status=status_filter,
        currencies=currency_choices(),
        active_currencies=get_user_currencies(current_user.id, current_user.currency_code),
    )


@bp.route("/goals/new", methods=["GET", "POST"])
@login_required
def goal_new():
    form = SavingsGoalForm()
    if request.method == "GET":
        form.currency_code.data = current_user.currency_code
        form.start_date.data = _today()
    if form.validate_on_submit():
        if form.currency_code.data not in CURRENCIES:
            form.currency_code.errors.append("Choose a supported currency.")
        else:
            try:
                target_minor = amount_to_minor(form.target_amount.data, form.currency_code.data)
            except ValueError as error:
                form.target_amount.errors.append(str(error))
            else:
                if form.target_date.data and form.target_date.data < form.start_date.data:
                    form.target_date.errors.append("Target date cannot be before the start date.")
                else:
                    goal = SavingsGoal(
                        user_id=current_user.id,
                        name=form.name.data.strip(),
                        target_minor=target_minor,
                        currency_code=form.currency_code.data,
                        start_date=form.start_date.data,
                        target_date=form.target_date.data,
                        status="active",
                    )
                    db.session.add(goal)
                    db.session.commit()
                    flash(f"Savings goal '{goal.name}' created.", "success")
                    return redirect(url_for("finance.goal_detail", goal_id=goal.id))
    selected_currency = form.currency_code.data or current_user.currency_code
    return render_template(
        "goals/form.html",
        form=form,
        heading="New savings goal",
        goal=None,
        has_contributions=False,
        currency=CURRENCIES.get(selected_currency, CURRENCIES[current_user.currency_code]),
    )


@bp.get("/goals/<int:goal_id>")
@login_required
def goal_detail(goal_id: int):
    goal = SavingsGoal.query.filter_by(id=goal_id, user_id=current_user.id).first_or_404()
    contributions = (
        GoalContribution.query.filter_by(goal_id=goal.id)
        .order_by(GoalContribution.contribution_date.desc(), GoalContribution.id.desc())
        .all()
    )
    saved_minor = sum(item.amount_minor for item in contributions)
    remaining_minor = max(0, goal.target_minor - saved_minor)
    percent = min(100, round(saved_minor * 100 / goal.target_minor)) if goal.target_minor else 0
    form = GoalContributionForm()
    form.contribution_date.data = _today()
    return render_template(
        "goals/detail.html",
        goal=goal,
        contributions=contributions,
        saved_minor=saved_minor,
        remaining_minor=remaining_minor,
        over_minor=max(0, saved_minor - goal.target_minor),
        percent=percent,
        is_reached=saved_minor >= goal.target_minor,
        currency=CURRENCIES[goal.currency_code],
        form=form,
    )


@bp.route("/goals/<int:goal_id>/edit", methods=["GET", "POST"])
@login_required
def goal_edit(goal_id: int):
    goal = SavingsGoal.query.filter_by(id=goal_id, user_id=current_user.id).first_or_404()
    has_contributions = GoalContribution.query.filter_by(goal_id=goal.id).first() is not None
    form = SavingsGoalForm()
    if request.method == "GET":
        form.name.data = goal.name
        form.target_amount.data = minor_to_input(goal.target_minor, goal.currency_code)
        form.currency_code.data = goal.currency_code
        form.start_date.data = goal.start_date
        form.target_date.data = goal.target_date
    if form.validate_on_submit():
        chosen_currency = goal.currency_code if has_contributions else form.currency_code.data
        if chosen_currency not in CURRENCIES:
            form.currency_code.errors.append("Choose a supported currency.")
        else:
            try:
                target_minor = amount_to_minor(form.target_amount.data, chosen_currency)
            except ValueError as error:
                form.target_amount.errors.append(str(error))
            else:
                if form.target_date.data and form.target_date.data < form.start_date.data:
                    form.target_date.errors.append("Target date cannot be before the start date.")
                else:
                    goal.name = form.name.data.strip()
                    goal.target_minor = target_minor
                    goal.currency_code = chosen_currency
                    goal.start_date = form.start_date.data
                    goal.target_date = form.target_date.data
                    saved_total = int(
                        db.session.scalar(
                            select(func.coalesce(func.sum(GoalContribution.amount_minor), 0)).where(
                                GoalContribution.goal_id == goal.id
                            )
                        )
                        or 0
                    )
                    if saved_total >= goal.target_minor:
                        goal.status = "completed"
                    db.session.commit()
                    flash("Savings goal updated.", "success")
                    return redirect(url_for("finance.goal_detail", goal_id=goal.id))
    selected_currency = goal.currency_code if has_contributions else (form.currency_code.data or goal.currency_code)
    return render_template(
        "goals/form.html",
        form=form,
        heading="Edit savings goal",
        goal=goal,
        has_contributions=has_contributions,
        currency=CURRENCIES.get(selected_currency, CURRENCIES[goal.currency_code]),
    )


@bp.post("/goals/<int:goal_id>/contribute")
@login_required
def goal_contribute(goal_id: int):
    goal = SavingsGoal.query.filter_by(id=goal_id, user_id=current_user.id).first_or_404()
    form = GoalContributionForm()
    if not form.validate_on_submit():
        flash("Enter a valid contribution amount and date.", "error")
        return redirect(url_for("finance.goal_detail", goal_id=goal.id))
    try:
        amount_minor = amount_to_minor(form.amount.data, goal.currency_code)
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("finance.goal_detail", goal_id=goal.id))

    contribution = GoalContribution(
        goal_id=goal.id,
        amount_minor=amount_minor,
        currency_code=goal.currency_code,
        contribution_date=form.contribution_date.data,
        note=(form.note.data or "").strip() or None,
    )
    db.session.add(contribution)
    db.session.flush()
    saved_total = int(
        db.session.scalar(
            select(func.coalesce(func.sum(GoalContribution.amount_minor), 0)).where(
                GoalContribution.goal_id == goal.id
            )
        )
        or 0
    )
    if saved_total >= goal.target_minor and goal.status != "completed":
        goal.status = "completed"
        flash("Congratulations! You reached your savings goal.", "success")
    else:
        flash("Contribution recorded.", "success")
    db.session.commit()
    return redirect(url_for("finance.goal_detail", goal_id=goal.id))


@bp.post("/goals/<int:goal_id>/contributions/<int:contribution_id>/delete")
@login_required
def goal_contribution_delete(goal_id: int, contribution_id: int):
    goal = SavingsGoal.query.filter_by(id=goal_id, user_id=current_user.id).first_or_404()
    contribution = GoalContribution.query.filter_by(
        id=contribution_id, goal_id=goal.id
    ).first_or_404()
    db.session.delete(contribution)
    db.session.flush()
    saved_total = int(
        db.session.scalar(
            select(func.coalesce(func.sum(GoalContribution.amount_minor), 0)).where(
                GoalContribution.goal_id == goal.id
            )
        )
        or 0
    )
    if saved_total < goal.target_minor and goal.status == "completed":
        goal.status = "active"
    db.session.commit()
    flash("Contribution removed.", "success")
    return redirect(url_for("finance.goal_detail", goal_id=goal.id))


@bp.post("/goals/<int:goal_id>/status")
@login_required
def goal_toggle_status(goal_id: int):
    goal = SavingsGoal.query.filter_by(id=goal_id, user_id=current_user.id).first_or_404()
    goal.status = "active" if goal.status == "completed" else "completed"
    db.session.commit()
    flash(
        "Goal marked as completed." if goal.status == "completed" else "Goal reopened as active.",
        "success",
    )
    return redirect(url_for("finance.goal_detail", goal_id=goal.id))


@bp.post("/goals/<int:goal_id>/delete")
@login_required
def goal_delete(goal_id: int):
    goal = SavingsGoal.query.filter_by(id=goal_id, user_id=current_user.id).first_or_404()
    name = goal.name
    db.session.delete(goal)
    db.session.commit()
    flash(f"Savings goal '{name}' deleted.", "success")
    return redirect(url_for("finance.goals"))


@bp.get("/reports")
@login_required
def reports():
    today = _today()
    period = request.args.get("period", "month")
    if period not in {"month", "last_month", "quarter", "year", "custom"}:
        period = "month"
    months_count = request.args.get("months", 6, type=int)
    if months_count not in {6, 12}:
        months_count = 6
    try:
        if period == "quarter":
            start_date = today - timedelta(days=89)
            end_date = today
        elif period == "year":
            start_date = date(today.year, 1, 1)
            end_date = today
        else:
            start_date, end_date = _dashboard_range(
                period, today, request.args.get("from", ""), request.args.get("to", "")
            )
    except ValueError:
        period = "month"
        start_date, end_date = _dashboard_range("month", today, "", "")
        flash("Choose a valid range of up to 367 days.", "error")

    currency_code = request.args.get("currency", current_user.currency_code).upper()
    if currency_code not in CURRENCIES:
        currency_code = current_user.currency_code
    report = get_reports_data(
        current_user.id, start_date, end_date, today, currency_code, months_count
    )
    report_chart_data = {
        "monthlyLabels": report["monthly_labels"],
        "monthlyIncome": report["monthly_income"],
        "monthlyExpenses": report["monthly_expenses"],
        "monthlyNet": report["monthly_net"],
        "dailyLabels": report["daily_labels"],
        "dailyValues": report["daily_values"],
        "categoryLabels": [row["name"] for row in report["category_breakdown"]],
        "categoryValues": [row["amount_minor"] for row in report["category_breakdown"]],
        "categoryColors": [row["color"] for row in report["category_breakdown"]],
        "currencyCode": currency_code,
        "currencyLocale": COUNTRIES.get(current_user.country_code, COUNTRIES["IN"]).locale,
        "minorUnits": CURRENCIES[currency_code].minor_units,
    }
    return render_template(
        "reports.html",
        report=report,
        report_chart_data=report_chart_data,
        period=period,
        months_count=months_count,
        currency_code=currency_code,
        currencies=currency_choices(),
        active_currencies=get_user_currencies(current_user.id, current_user.currency_code),
        range_start=start_date,
        range_end=end_date,
        today=today,
    )


# ---------- Recurring Transactions ----------

FREQUENCY_LABELS = {
    "daily": "Daily",
    "weekly": "Weekly",
    "monthly": "Monthly",
    "yearly": "Yearly",
}


def _prepare_recurring_form(form: RecurringTransactionForm, schedule=None):
    category_type = form.type.data if form.type.data in {"income", "expense"} else (
        schedule.type if schedule else "expense"
    )
    categories = Category.query.filter_by(
        user_id=current_user.id, type=category_type, is_archived=False
    ).order_by(Category.name).all()
    if (
        schedule
        and schedule.category.is_archived
        and schedule.category.type == category_type
    ):
        categories.append(schedule.category)
    form.category_id.choices = [(0, "Choose a category")] + [
        (c.id, f"{c.name} (archived)" if c.is_archived else c.name)
        for c in categories
    ]
    return categories


@bp.get("/recurring")
@login_required
def recurring():
    status_filter = request.args.get("status", "all")
    if status_filter not in {"all", "active", "paused"}:
        status_filter = "all"
    today = _today()
    query = RecurringTransaction.query.filter_by(user_id=current_user.id)
    if status_filter != "all":
        query = query.filter_by(status=status_filter)
    schedules = query.order_by(
        RecurringTransaction.status.asc(),
        RecurringTransaction.next_run_date.asc().nullslast(),
        RecurringTransaction.id.desc(),
    ).all()

    occurrence_counts = {}
    recent_occurrences = []
    if schedules:
        schedule_ids = [s.id for s in schedules]
        occurrence_counts = dict(
            db.session.execute(
                select(RecurringOccurrence.recurring_id, func.count(RecurringOccurrence.id))
                .where(RecurringOccurrence.recurring_id.in_(schedule_ids))
                .group_by(RecurringOccurrence.recurring_id)
            ).all()
        )
        recent_occurrences = (
            db.session.execute(
                select(RecurringOccurrence, RecurringTransaction, Transaction)
                .join(
                    RecurringTransaction,
                    RecurringTransaction.id == RecurringOccurrence.recurring_id,
                )
                .outerjoin(
                    Transaction,
                    Transaction.id == RecurringOccurrence.transaction_id,
                )
                .where(RecurringTransaction.user_id == current_user.id)
                .order_by(
                    RecurringOccurrence.scheduled_date.desc(),
                    RecurringOccurrence.id.desc(),
                )
                .limit(12)
            ).all()
        )

    due_count = sum(
        1
        for s in schedules
        if s.status == "active" and s.next_run_date is not None and s.next_run_date <= today
    )
    return render_template(
        "recurring/list.html",
        schedules=schedules,
        occurrence_counts=occurrence_counts,
        recent_occurrences=recent_occurrences,
        frequency_labels=FREQUENCY_LABELS,
        payment_labels=PAYMENT_LABELS,
        selected_status=status_filter,
        due_count=due_count,
        today=today,
    )


@bp.route("/recurring/new", methods=["GET", "POST"])
@login_required
def recurring_new():
    form = RecurringTransactionForm()
    if request.method == "GET":
        form.currency_code.data = current_user.currency_code
        form.start_date.data = _today()
        form.frequency.data = "monthly"
    _prepare_recurring_form(form)
    if form.validate_on_submit():
        category = Category.query.filter_by(
            id=form.category_id.data,
            user_id=current_user.id,
            type=form.type.data,
            is_archived=False,
        ).first()
        if category is None:
            form.category_id.errors.append("Choose one of your active categories for this type.")
        elif form.currency_code.data not in CURRENCIES:
            form.currency_code.errors.append("Choose a supported currency.")
        elif form.end_date.data and form.end_date.data < form.start_date.data:
            form.end_date.errors.append("End date cannot be before the start date.")
        else:
            try:
                amount_minor = amount_to_minor(form.amount.data, form.currency_code.data)
            except ValueError as error:
                form.amount.errors.append(str(error))
            else:
                schedule = RecurringTransaction(
                    user_id=current_user.id,
                    category_id=category.id,
                    type=form.type.data,
                    amount_minor=amount_minor,
                    currency_code=form.currency_code.data,
                    payment_method=form.payment_method.data,
                    notes=(form.notes.data or "").strip() or None,
                    frequency=form.frequency.data,
                    start_date=form.start_date.data,
                    end_date=form.end_date.data,
                    next_run_date=form.start_date.data,
                    status="active",
                )
                db.session.add(schedule)
                db.session.commit()
                flash("Recurring schedule created.", "success")
                return redirect(url_for("finance.recurring"))

    selected_currency = form.currency_code.data or current_user.currency_code
    return render_template(
        "recurring/form.html",
        form=form,
        heading="New recurring schedule",
        schedule=None,
        has_occurrences=False,
        currency=CURRENCIES.get(selected_currency, CURRENCIES[current_user.currency_code]),
        all_category_options=[
            {"id": c.id, "name": c.name, "type": c.type}
            for c in _owned_categories()
        ],
    )


@bp.route("/recurring/<int:schedule_id>/edit", methods=["GET", "POST"])
@login_required
def recurring_edit(schedule_id: int):
    schedule = RecurringTransaction.query.filter_by(
        id=schedule_id, user_id=current_user.id
    ).first_or_404()
    has_occurrences = (
        RecurringOccurrence.query.filter_by(recurring_id=schedule.id).first() is not None
    )
    form = RecurringTransactionForm()
    if request.method == "GET":
        form.type.data = schedule.type
        form.amount.data = minor_to_input(schedule.amount_minor, schedule.currency_code)
        form.currency_code.data = schedule.currency_code
        form.category_id.data = schedule.category_id
        form.payment_method.data = schedule.payment_method
        form.frequency.data = schedule.frequency
        form.start_date.data = schedule.start_date
        form.end_date.data = schedule.end_date
        form.notes.data = schedule.notes or ""
    _prepare_recurring_form(form, schedule=schedule)
    if form.validate_on_submit():
        chosen_currency = schedule.currency_code if has_occurrences else form.currency_code.data
        chosen_type = schedule.type if has_occurrences else form.type.data
        category = Category.query.filter_by(
            id=form.category_id.data,
            user_id=current_user.id,
            type=chosen_type,
        ).first()
        if category is None or (category.is_archived and category.id != schedule.category_id):
            form.category_id.errors.append("Choose one of your categories for this type.")
        elif chosen_currency not in CURRENCIES:
            form.currency_code.errors.append("Choose a supported currency.")
        elif form.end_date.data and form.end_date.data < form.start_date.data:
            form.end_date.errors.append("End date cannot be before the start date.")
        else:
            try:
                amount_minor = amount_to_minor(form.amount.data, chosen_currency)
            except ValueError as error:
                form.amount.errors.append(str(error))
            else:
                schedule.type = chosen_type
                schedule.amount_minor = amount_minor
                schedule.currency_code = chosen_currency
                schedule.category_id = category.id
                schedule.payment_method = form.payment_method.data
                schedule.frequency = form.frequency.data
                schedule.start_date = form.start_date.data
                schedule.end_date = form.end_date.data
                schedule.notes = (form.notes.data or "").strip() or None
                schedule.next_run_date = compute_next_run(schedule)
                db.session.commit()
                flash("Recurring schedule updated.", "success")
                return redirect(url_for("finance.recurring"))

    selected_currency = schedule.currency_code if has_occurrences else (form.currency_code.data or schedule.currency_code)
    return render_template(
        "recurring/form.html",
        form=form,
        heading="Edit recurring schedule",
        schedule=schedule,
        has_occurrences=has_occurrences,
        currency=CURRENCIES.get(selected_currency, CURRENCIES[schedule.currency_code]),
        all_category_options=[
            {"id": c.id, "name": c.name, "type": c.type}
            for c in _owned_categories()
        ]
        + (
            [{"id": schedule.category.id, "name": f"{schedule.category.name} (archived)", "type": schedule.category.type}]
            if schedule.category.is_archived
            else []
        ),
    )


@bp.post("/recurring/<int:schedule_id>/toggle")
@login_required
def recurring_toggle(schedule_id: int):
    schedule = RecurringTransaction.query.filter_by(
        id=schedule_id, user_id=current_user.id
    ).first_or_404()
    if schedule.status == "active":
        schedule.status = "paused"
        flash("Schedule paused. Existing transactions are preserved.", "success")
    else:
        schedule.status = "active"
        schedule.next_run_date = compute_next_run(schedule)
        flash("Schedule resumed.", "success")
    db.session.commit()
    return redirect(url_for("finance.recurring"))


@bp.post("/recurring/<int:schedule_id>/delete")
@login_required
def recurring_delete(schedule_id: int):
    schedule = RecurringTransaction.query.filter_by(
        id=schedule_id, user_id=current_user.id
    ).first_or_404()
    db.session.delete(schedule)
    db.session.commit()
    flash("Recurring schedule deleted. Previously generated transactions are kept.", "success")
    return redirect(url_for("finance.recurring"))


@bp.post("/recurring/process")
@login_required
def recurring_process():
    result = process_due_schedules(user_id=current_user.id, as_of=_today())
    created = result["created"]
    if created:
        flash(
            f"Generated {created} due transaction{'' if created == 1 else 's'} from your active schedules.",
            "success",
        )
    else:
        flash("No recurring transactions are due right now.", "success")
    return redirect(url_for("finance.recurring"))