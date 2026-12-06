from django.contrib.auth.base_user import BaseUserManager


class UserManager(BaseUserManager):
    """Custom manager for phone-first Med Kerala User model."""

    use_in_migrations = True

    def create_user(
        self,
        phone: str | None = None,
        email: str | None = None,
        password: str | None = None,
        **extra_fields,
    ):
        clean_phone = phone.strip() if isinstance(phone, str) and phone.strip() else None
        clean_email = (
            self.normalize_email(email.strip())
            if isinstance(email, str) and email.strip()
            else None
        )
        if not clean_phone and not clean_email:
            raise ValueError("A user must have either a phone number or an email address.")

        extra_fields.setdefault("is_active", True)
        user = self.model(phone=clean_phone, email=clean_email, **extra_fields)
        if password:
            user.set_password(password)
        else:
            user.set_unusable_password()
        user.save(using=self._db)
        return user

    def create_superuser(
        self,
        phone: str | None = None,
        password: str | None = None,
        email: str | None = None,
        **extra_fields,
    ):
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        extra_fields.setdefault("is_active", True)
        extra_fields.setdefault("is_phone_verified", True)
        extra_fields.setdefault("role", "admin")

        if extra_fields.get("is_staff") is not True:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is not True:
            raise ValueError("Superuser must have is_superuser=True.")
        if not password:
            raise ValueError("Superuser must have a password.")

        return self.create_user(phone=phone, email=email, password=password, **extra_fields)
