"""Seed the dedicated Horilla sandbox with an artificial hiring organization."""

import json
import os
from pathlib import Path
from secrets import token_urlsafe

from base.models import Company, Department, JobPosition
from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import transaction
from employee.models import Employee, EmployeeWorkInformation

root = Path(os.environ["PRISM_ROOT"])
home = root / ".local/integrations/horilla"
if Path(settings.DATABASES["default"]["NAME"]).resolve() != home / "synthetic.sqlite3":
    raise RuntimeError("Fixture data requires the dedicated Horilla sandbox database.")

credentials_file = home / "synthetic-login.json"
if credentials_file.exists():
    credentials = json.loads(credentials_file.read_text())
else:
    credentials = {"username": "prism-sandbox", "password": token_urlsafe(32)}
    descriptor = os.open(
        credentials_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600
    )
    with os.fdopen(descriptor, "w") as output:
        json.dump(credentials, output)

with transaction.atomic():
    company, _ = Company.objects.get_or_create(
        company="PRISM-AI Synthetic HR", defaults={"hq": True}
    )
    department, _ = Department.objects.get_or_create(department="Synthetic Engineering")
    department.company_id.add(company)
    position, _ = JobPosition.objects.get_or_create(
        job_position="Water Systems Engineer", department_id=department
    )
    position.company_id.add(company)
    user, _ = get_user_model().objects.get_or_create(
        username=credentials["username"],
        defaults={
            "email": "prism-horilla@example.test",
            "is_staff": True,
            "is_superuser": True,
        },
    )
    user.set_password(credentials["password"])
    user.save()
    employee, _ = Employee.objects.get_or_create(
        employee_user_id=user,
        defaults={
            "employee_first_name": "Synthetic",
            "employee_last_name": "Recruiter",
        },
    )
    EmployeeWorkInformation.objects.update_or_create(
        employee_id=employee,
        defaults={
            "company_id": company,
            "department_id": department,
            "job_position_id": position,
        },
    )
print(
    json.dumps(
        {
            "company_id": company.pk,
            "position_id": position.pk,
            "employee_id": employee.pk,
        }
    )
)
