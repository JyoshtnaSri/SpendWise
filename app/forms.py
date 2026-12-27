import re

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    DateField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import (
    DataRequired,
    EqualTo,
    InputRequired,
    Length,
    Optional,
    Regexp,
    ValidationError,
)
from sqlalchemy import func

from app.models import Category, User
from app.finance.currencies import (
    COUNTRIES,
    DATE_FORMATS,
    TIMEZONES,
    country_choices,
    currency_choices,
)


EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class RegistrationForm(FlaskForm):
    full_name = StringField("Full name", validators=[Length(max=120)])
    username = StringField(
        "Username",
        validators=[DataRequired(message="Choose a username."), Length(max=40)],
    )
    email = StringField("Email", validators=[InputRequired(), Length(max=254)])
    country_code = SelectField("Country of residence", choices=country_choices(), validators=[DataRequired()])
    currency_code = SelectField("Preferred currency", choices=currency_choices(), validators=[DataRequired()])
    password = PasswordField(
        "Password",
        validators=[
            InputRequired(message="Enter a password."),
            Length(min=8, max=128, message="Password must be at least 8 characters."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm password",
        validators=[InputRequired(), EqualTo("password", message="Passwords must match.")],
    )
    submit = SubmitField("Create account")

    def validate_email(self, field):
        normalized_email = field.data.strip().lower()
        if not EMAIL_PATTERN.fullmatch(normalized_email):
            raise ValidationError("Enter a valid email address.")
        if User.query.filter_by(email=normalized_email).first():
            raise ValidationError("An account with this email already exists.")

    def validate_username(self, field):
        normalized_username = field.data.strip().lower()
        if User.query.filter(func.lower(User.username) == normalized_username).first():
            raise ValidationError("This username is already in use.")


class LoginForm(FlaskForm):
    identity = StringField("Username or email", validators=[InputRequired(), Length(max=254)])
    password = PasswordField("Password", validators=[InputRequired()])
    remember = BooleanField("Remember me on this device")
    submit = SubmitField("Sign in")


class PasswordChangeForm(FlaskForm):
    current_password = PasswordField("Current password", validators=[InputRequired()])
    new_password = PasswordField(
        "New password",
        validators=[
            InputRequired(message="Enter a new password."),
            Length(min=8, max=128, message="Password must be at least 8 characters."),
        ],
    )
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[InputRequired(), EqualTo("new_password", message="Passwords must match.")],
    )
    submit = SubmitField("Update password")


class CategoryForm(FlaskForm):
    name = StringField("Category name", validators=[DataRequired(), Length(max=60)])
    type = SelectField(
        "Category type",
        choices=[("expense", "Expense"), ("income", "Income")],
        validators=[DataRequired()],
    )
    icon = SelectField(
        "Category icon",
        choices=[
            ("🍜", "🍜 Food"), ("☕", "☕ Coffee"), ("🛒", "🛒 Groceries"),
            ("🛍️", "🛍️ Shopping"), ("🚗", "🚗 Transport"), ("🚌", "🚌 Transit"),
            ("⛽", "⛽ Fuel"), ("🏠", "🏠 Home"), ("🎓", "🎓 Education"),
            ("📚", "📚 Books"), ("🎭", "🎭 Entertainment"), ("🎮", "🎮 Gaming"),
            ("🩺", "🩺 Health"), ("🏋️", "🏋️ Fitness"), ("📱", "📱 Subscriptions"),
            ("✈️", "✈️ Travel"), ("🧾", "🧾 Bills"), ("💡", "💡 Utilities"),
            ("🐾", "🐾 Pets"), ("💼", "💼 Salary"), ("💻", "💻 Freelance"),
            ("🏅", "🏅 Scholarship"), ("🎁", "🎁 Gifts"), ("📈", "📈 Investments"),
            ("🏦", "🏦 Refund"), ("✨", "✨ Other"), ("📦", "📦 General"),
        ],
        validators=[DataRequired()],
    )
    color = StringField("Category colour", validators=[DataRequired(), Regexp(r"^#[0-9A-Fa-f]{6}$", message="Choose a valid colour.")])
    submit = SubmitField("Save category")


class CategoryRenameForm(FlaskForm):
    name = StringField("Category name", validators=[DataRequired(), Length(max=60)])
    type = SelectField(
        "Category type",
        choices=[("expense", "Expense"), ("income", "Income")],
        validators=[DataRequired()],
    )
    icon = SelectField("Category icon", choices=CategoryForm.icon.kwargs["choices"], validators=[DataRequired()])
    color = StringField("Category colour", validators=[DataRequired(), Regexp(r"^#[0-9A-Fa-f]{6}$", message="Choose a valid colour.")])
    submit = SubmitField("Save changes")


class TransactionForm(FlaskForm):
    type = SelectField(
        "Transaction type",
        choices=[("expense", "Expense"), ("income", "Income")],
        validators=[DataRequired()],
    )
    amount = StringField("Amount", validators=[InputRequired(), Length(max=30)])
    currency_code = SelectField("Currency", choices=currency_choices(), validators=[DataRequired()])
    transaction_date = DateField(
        "Date", format="%Y-%m-%d", validators=[InputRequired()]
    )
    category_id = SelectField("Category", coerce=int, validators=[DataRequired()])
    payment_method = SelectField(
        "Payment method",
        choices=[
            ("upi", "UPI"),
            ("cash", "Cash"),
            ("debit_card", "Debit Card"),
            ("credit_card", "Credit Card"),
            ("bank_transfer", "Bank Transfer"),
        ],
        validators=[DataRequired()],
    )
    notes = TextAreaField("Notes (optional)", validators=[Length(max=1000)])
    submit = SubmitField("Save transaction")

    def validate_category_id(self, field):
        if field.data <= 0:
            raise ValidationError("Choose a category.")


class BudgetForm(FlaskForm):
    month = StringField(
        "Budget month",
        validators=[
            InputRequired(),
            Regexp(r"^\d{4}-(0[1-9]|1[0-2])$", message="Choose a valid month."),
        ],
    )
    amount = StringField("Monthly limit", validators=[InputRequired(), Length(max=30)])
    currency_code = SelectField("Currency", choices=currency_choices(), validators=[DataRequired()])
    category_id = SelectField("Expense category", coerce=int, validators=[DataRequired()])
    submit = SubmitField("Save budget")


class RegionalPreferencesForm(FlaskForm):
    country_code = SelectField("Country of residence", choices=country_choices(), validators=[DataRequired()])
    currency_code = SelectField("Preferred currency", choices=currency_choices(), validators=[DataRequired()])
    date_format = SelectField(
        "Date format",
        choices=[(value, value) for value in DATE_FORMATS],
        validators=[DataRequired()],
    )
    timezone_name = SelectField(
        "Time zone",
        choices=[(value, value.replace("_", " ")) for value in TIMEZONES],
        validators=[DataRequired()],
    )
    submit = SubmitField("Save regional preferences")


def country_date_format(country_code: str) -> str:
    if country_code == "US":
        return "MM-DD-YYYY"
    if country_code in {"CN", "JP", "KR"}:
        return "YYYY-MM-DD"
    return "DD-MM-YYYY"


class SavingsGoalForm(FlaskForm):
    name = StringField(
        "Goal name",
        validators=[DataRequired(message="Give your goal a name."), Length(max=100)],
    )
    target_amount = StringField(
        "Target amount",
        validators=[InputRequired(message="Enter a target amount."), Length(max=30)],
    )
    currency_code = SelectField(
        "Currency", choices=currency_choices(), validators=[DataRequired()]
    )
    start_date = DateField(
        "Start date", format="%Y-%m-%d", validators=[InputRequired()]
    )
    target_date = DateField(
        "Target date (optional)", format="%Y-%m-%d", validators=[Optional()]
    )
    submit = SubmitField("Save goal")


class GoalContributionForm(FlaskForm):
    amount = StringField(
        "Contribution amount",
        validators=[InputRequired(message="Enter a contribution amount."), Length(max=30)],
    )
    contribution_date = DateField(
        "Date", format="%Y-%m-%d", validators=[InputRequired()]
    )
    note = StringField("Note (optional)", validators=[Length(max=500)])
    submit = SubmitField("Add contribution")


class RecurringTransactionForm(FlaskForm):
    type = SelectField(
        "Type",
        choices=[("expense", "Expense"), ("income", "Income")],
        validators=[DataRequired()],
    )
    amount = StringField(
        "Amount", validators=[InputRequired(message="Enter an amount."), Length(max=30)]
    )
    currency_code = SelectField(
        "Currency", choices=currency_choices(), validators=[DataRequired()]
    )
    category_id = SelectField("Category", coerce=int, validators=[DataRequired()])
    payment_method = SelectField(
        "Payment method",
        choices=[
            ("upi", "UPI"),
            ("cash", "Cash"),
            ("debit_card", "Debit Card"),
            ("credit_card", "Credit Card"),
            ("bank_transfer", "Bank Transfer"),
        ],
        validators=[DataRequired()],
    )
    frequency = SelectField(
        "Frequency",
        choices=[
            ("daily", "Daily"),
            ("weekly", "Weekly"),
            ("monthly", "Monthly"),
            ("yearly", "Yearly"),
        ],
        validators=[DataRequired()],
    )
    start_date = DateField(
        "Start date", format="%Y-%m-%d", validators=[InputRequired()]
    )
    end_date = DateField(
        "End date (optional)", format="%Y-%m-%d", validators=[Optional()]
    )
    notes = TextAreaField("Notes (optional)", validators=[Length(max=1000)])
    submit = SubmitField("Save schedule")

    def validate_category_id(self, field):
        if field.data <= 0:
            raise ValidationError("Choose a category.")