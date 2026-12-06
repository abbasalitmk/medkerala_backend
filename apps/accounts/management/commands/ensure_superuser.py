import os

from django.core.management.base import BaseCommand, CommandError

from apps.accounts.models import User


class Command(BaseCommand):
    help = "Idempotently create or update the platform superuser."

    def add_arguments(self, parser):
        parser.add_argument("--phone", default=os.environ.get("SUPERUSER_PHONE", "+919847000001"))
        parser.add_argument(
            "--email",
            default=os.environ.get("SUPERUSER_EMAIL", "admin@medkerala.abbasali.cloud"),
        )
        parser.add_argument("--name", default=os.environ.get("SUPERUSER_NAME", "Med Kerala Admin"))
        parser.add_argument("--password", default=os.environ.get("SUPERUSER_PASSWORD", ""))

    def handle(self, *args, **options):
        password = options["password"]
        if not password:
            raise CommandError("Provide --password or set SUPERUSER_PASSWORD.")

        phone = options["phone"].strip() or None
        email = options["email"].strip() or None
        name = options["name"].strip()

        user = (User.objects.filter(email__iexact=email).first() if email else None) or (
            User.objects.filter(phone=phone).first() if phone else None
        )
        if user is None:
            user = User.objects.create_superuser(
                phone=phone,
                email=email,
                password=password,
                full_name=name,
            )
            self.stdout.write(self.style.SUCCESS(f"Created superuser {email} ({phone})"))
        else:
            user.phone = phone or user.phone
            user.email = email or user.email
            user.full_name = name or user.full_name
            user.role = User.Role.ADMIN
            user.is_staff = True
            user.is_superuser = True
            user.is_active = True
            user.is_phone_verified = True
            user.set_password(password)
            user.save()
            self.stdout.write(self.style.SUCCESS(f"Updated superuser {email} ({phone})"))
