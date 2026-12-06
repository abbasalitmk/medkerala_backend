from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.conf import settings
from django.utils import timezone


@dataclass(frozen=True)
class EligibilityResult:
    is_eligible: bool
    next_eligible_date: date
    reasons: list[str]


def _rules() -> dict:
    return getattr(
        settings,
        "DONOR_RULES",
        {
            "MIN_AGE": 18,
            "MAX_AGE": 65,
            "MIN_WEIGHT_KG": 45.0,
            "MALE_INTERVAL_DAYS": 90,
            "DEFAULT_INTERVAL_DAYS": 120,
        },
    )


def compute_age_years(dob: date, today: date) -> int:
    years = today.year - dob.year
    if (today.month, today.day) < (dob.month, dob.day):
        years -= 1
    return years


def compute_next_eligible_date(
    gender: str | None,
    last_donation_date: date | None,
    *,
    today: date | None = None,
) -> date:
    """Compute the earliest date the donor is eligible to donate again."""
    ref_today = today or timezone.localdate()
    if last_donation_date is None:
        return ref_today
    rules = _rules()
    interval = rules["MALE_INTERVAL_DAYS"] if gender == "male" else rules["DEFAULT_INTERVAL_DAYS"]
    return last_donation_date + timedelta(days=interval)


def check_eligibility(
    user,
    *,
    weight_kg: float | Decimal | None = None,
    last_donation_date: date | None = None,
    today: date | None = None,
) -> EligibilityResult:
    """Evaluate donor eligibility against age, weight, and donation interval rules."""
    ref_today = today or timezone.localdate()
    rules = _rules()
    reasons: list[str] = []

    dob = getattr(user, "date_of_birth", None)
    if dob is None:
        reasons.append("missing_dob")
    else:
        age = compute_age_years(dob, ref_today)
        if age < rules["MIN_AGE"]:
            reasons.append("age_below_18")
        elif age > rules["MAX_AGE"]:
            reasons.append("age_above_65")

    if weight_kg is not None and float(weight_kg) < float(rules["MIN_WEIGHT_KG"]):
        reasons.append("weight_below_45")

    next_date = compute_next_eligible_date(
        getattr(user, "gender", None),
        last_donation_date,
        today=ref_today,
    )
    if last_donation_date is not None and next_date > ref_today:
        reasons.append("recent_donation")

    return EligibilityResult(
        is_eligible=len(reasons) == 0,
        next_eligible_date=next_date,
        reasons=reasons,
    )
