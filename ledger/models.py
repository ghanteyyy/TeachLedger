import uuid
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractUser
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.db.models.functions import Lower
from django.utils import timezone

SEMESTERS = [(number, f"Semester {number}") for number in range(1, 9)]
ACADEMIC_YEAR_PATTERN = r"^(19[0-9]{2}|[2-9][0-9]{3})/[0-9]{2}$"
ACADEMIC_YEAR_ERROR = "Enter an academic year as YYYY/YY, such as 2082/83 or 2025/26."


def profile_image_path(user, _filename):
    return f"{user.id.hex}/Profile/{uuid.uuid4().hex}.webp"


class CustomUser(AbstractUser):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    profile_image = models.ImageField(upload_to=profile_image_path, blank=True)
    academic_year = models.CharField(
        max_length=7, blank=True, validators=[RegexValidator(ACADEMIC_YEAR_PATTERN, ACADEMIC_YEAR_ERROR)]
    )

    class Meta(AbstractUser.Meta):
        constraints = [
            models.UniqueConstraint(
                Lower("email"), condition=~models.Q(email=""), name="ledger_user_login_email_unique"
            ),
        ]

    @classmethod
    def with_email(cls, email):
        return cls.objects.exclude(email="").alias(login_email=Lower("email")).filter(
            login_email=Lower(models.Value(email))
        )

    @property
    def display_name(self):
        return self.get_full_name() or self.username


class LoginSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    expires_at = models.DateTimeField(db_index=True)


class College(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="colleges")
    name = models.CharField(max_length=120)
    period_rate = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.01"))]
    )
    project_rate = models.DecimalField(
        max_digits=10, decimal_places=2, null=True, blank=True,
        validators=[MinValueValidator(Decimal("0.01"))]
    )

    class Meta:
        ordering = [Lower("name"), "pk"]
        constraints = [
            models.UniqueConstraint(Lower("name"), "owner", name="ledger_college_owner_name_unique"),
            models.CheckConstraint(condition=models.Q(period_rate__gt=0), name="ledger_college_rate_positive"),
            models.CheckConstraint(condition=models.Q(project_rate__gt=0), name="ledger_college_project_rate_positive"),
        ]

    def __str__(self):
        return self.name


class Subject(models.Model):
    college = models.ForeignKey(College, on_delete=models.CASCADE, related_name="subjects")
    academic_year = models.CharField(
        max_length=7, validators=[RegexValidator(ACADEMIC_YEAR_PATTERN, ACADEMIC_YEAR_ERROR)]
    )
    semester = models.PositiveSmallIntegerField(choices=SEMESTERS)
    name = models.CharField(max_length=120)

    class Meta:
        ordering = ["-academic_year", "semester", Lower("name")]
        constraints = [
            models.UniqueConstraint(
                "college", "academic_year", "semester", Lower("name"), name="ledger_subject_term_name_unique",
            ),
        ]

    def __str__(self):
        return self.name


class ScheduledClass(models.Model):
    WEEKDAYS = list(enumerate(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")))

    college = models.ForeignKey(College, on_delete=models.CASCADE, related_name="scheduled_classes")
    academic_year = models.CharField(
        max_length=7, validators=[RegexValidator(ACADEMIC_YEAR_PATTERN, ACADEMIC_YEAR_ERROR)]
    )
    semester = models.PositiveSmallIntegerField(choices=SEMESTERS)
    subject = models.ForeignKey(Subject, on_delete=models.RESTRICT, null=True, blank=True)
    weekday = models.PositiveSmallIntegerField(choices=WEEKDAYS)
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        ordering = ["weekday", "start_time", "end_time", "pk"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    academic_year__regex=ACADEMIC_YEAR_PATTERN, semester__range=(1, 8), weekday__range=(0, 6),
                    end_time__gt=models.F("start_time"),
                ),
                name="ledger_scheduled_class_valid_slot",
            ),
            models.UniqueConstraint(
                fields=["college", "academic_year", "semester", "weekday", "start_time", "end_time"],
                name="ledger_scheduled_class_unique_slot",
                violation_error_message="A class already uses this time for this college and semester.",
            ),
        ]


class Earning(models.Model):
    class Basis(models.TextChoices):
        PERIOD = "period", "Per period"
        PROJECT = "project", "Per project"

    college = models.ForeignKey(College, on_delete=models.CASCADE, related_name="earnings")
    subject = models.ForeignKey(Subject, on_delete=models.RESTRICT, null=True, blank=True)
    basis = models.CharField(max_length=7, choices=Basis.choices, default=Basis.PERIOD)
    title = models.CharField(max_length=120, blank=True)
    academic_year = models.CharField(
        max_length=7, validators=[RegexValidator(ACADEMIC_YEAR_PATTERN, ACADEMIC_YEAR_ERROR)]
    )
    semester = models.PositiveSmallIntegerField(choices=SEMESTERS)

    # Keep dates saved before the ledger switched to reporting by semester.
    taught_on = models.DateField(null=True, editable=False)
    calendar_entry = models.BooleanField(default=False)
    revision = models.PositiveIntegerField(default=1)

    # These fields store the count and rate for the selected earnings basis.
    periods = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(1000)])
    period_rate = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))]
    )
    note = models.CharField(max_length=240, blank=True)

    class Meta:
        ordering = ["-pk"]
        indexes = [models.Index(fields=["college", "academic_year", "semester"])]
        constraints = [
            models.UniqueConstraint(
                fields=["college", "academic_year", "semester", "taught_on"],
                condition=models.Q(calendar_entry=True, subject__isnull=True), name="ledger_calendar_day_unique",
            ),
            models.UniqueConstraint(
                fields=["college", "academic_year", "semester", "taught_on", "subject"],
                condition=models.Q(calendar_entry=True, subject__isnull=False), name="ledger_calendar_subject_day_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(calendar_entry=False) | models.Q(taught_on__isnull=False, basis="period"),
                name="ledger_calendar_day_valid",
            ),
            models.CheckConstraint(
                condition=models.Q(basis="period") | (models.Q(basis="project") & ~models.Q(title="")),
                name="ledger_earning_valid_basis",
            ),
            models.CheckConstraint(
                condition=models.Q(academic_year__regex=ACADEMIC_YEAR_PATTERN, semester__range=(1, 8)),
                name="ledger_earning_valid_term",
            ),
            models.CheckConstraint(
                condition=models.Q(periods__range=(1, 1000), period_rate__gt=0),
                name="ledger_earning_positive_periods_and_rate",
            ),
        ]

    @property
    def total(self):
        return self.periods * self.period_rate


class PaymentEntry(models.Model):
    college = models.ForeignKey(College, on_delete=models.CASCADE, related_name="payment_entries")
    academic_year = models.CharField(
        max_length=7, validators=[RegexValidator(ACADEMIC_YEAR_PATTERN, ACADEMIC_YEAR_ERROR)]
    )
    semester = models.PositiveSmallIntegerField(choices=SEMESTERS)
    subject = models.ForeignKey(Subject, on_delete=models.RESTRICT, null=True, blank=True)
    # Corrections to previously paid earnings can offset amounts in a later payment.
    amount = models.DecimalField(max_digits=22, decimal_places=2)
    periods = models.BigIntegerField()
    paid_at = models.DateTimeField(default=timezone.now)

    class Meta:
        indexes = [models.Index(fields=["college", "academic_year"])]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(academic_year__regex=ACADEMIC_YEAR_PATTERN, semester__range=(1, 8)),
                name="ledger_payment_entry_valid_term",
            ),
        ]

