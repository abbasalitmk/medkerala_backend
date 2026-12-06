import re

from django.core.exceptions import ValidationError

IN_PHONE_REGEX = re.compile(r"^\+91[6-9]\d{9}$")


def validate_in_phone(value: str) -> None:
    """Validate Indian E.164 mobile phone numbers (+91 followed by 6-9 and 9 digits)."""
    if not isinstance(value, str) or not IN_PHONE_REGEX.match(value):
        raise ValidationError(
            "Enter a valid Indian mobile number in E.164 format (+91XXXXXXXXXX).",
            code="invalid_phone",
        )
