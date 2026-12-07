"""Management command to create or update a shopkeeper superuser non-interactively."""
from django.core.management.base import BaseCommand

from apps.accounts.models import User, UserRole


class Command(BaseCommand):
    help = "Create a shopkeeper superuser account."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--phone", default="+919876543210")
        parser.add_argument("--email", default="admin@motospare.in")
        parser.add_argument("--name", default="MotoSpare Admin")
        parser.add_argument("--password", default="MotoSpare@2026")

    def handle(self, *args, **options) -> None:
        phone = options["phone"]
        user, created = User.objects.get_or_create(
            phone=phone,
            defaults={
                "email": options["email"],
                "name": options["name"],
                "role": UserRole.SHOPKEEPER,
                "is_staff": True,
                "is_superuser": True,
            },
        )
        user.set_password(options["password"])
        user.role = UserRole.SHOPKEEPER
        user.is_staff = True
        user.is_superuser = True
        user.save()
        verb = "Created" if created else "Updated"
        self.stdout.write(self.style.SUCCESS(f"{verb} shopkeeper superuser: {phone}"))
