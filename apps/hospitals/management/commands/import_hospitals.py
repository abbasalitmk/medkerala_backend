from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from apps.hospitals.services import import_hospitals_from_csv


class Command(BaseCommand):
    help = "Import or update hospitals from a CSV file."

    def add_arguments(self, parser):
        parser.add_argument("csv_path", type=str, help="Path to the CSV file")
        parser.add_argument(
            "--verify",
            action="store_true",
            help="Mark imported hospitals as verified",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Validate CSV without committing changes",
        )

    def handle(self, *args, **options):
        csv_path = Path(options["csv_path"])
        if not csv_path.exists():
            raise CommandError(f"CSV file not found: {csv_path}")

        with csv_path.open("rb") as f:
            result = import_hospitals_from_csv(
                f,
                verify=options["verify"],
                dry_run=options["dry_run"],
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"Import complete (dry_run={result['dry_run']}): "
                f"created={result['created']}, updated={result['updated']}, "
                f"errors={len(result['errors'])}"
            )
        )
        for err in result["errors"]:
            self.stdout.write(self.style.WARNING(f"  Row {err['row']}: {err['error']}"))
