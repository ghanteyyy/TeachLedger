from collections import defaultdict
from datetime import date
from decimal import Decimal
from urllib.parse import urlencode

from django import forms
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import DecimalField, F, Q, Sum
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from .authentication import role_required
from .calendar_dates import calendar_month
from .models import ACADEMIC_YEAR_ERROR, ACADEMIC_YEAR_PATTERN, College, CustomUser, Earning, SEMESTERS, Subject


DAY_ENTRY_CONSTRAINTS = {"ledger_calendar_day_unique", "ledger_calendar_subject_day_unique"}


class AcademicYearForm(forms.Form):
    academic_year = forms.RegexField(
        regex=ACADEMIC_YEAR_PATTERN, max_length=7, label="Active academic year",
        error_messages={"invalid": ACADEMIC_YEAR_ERROR},
        widget=forms.TextInput(attrs={"placeholder": "2082/83 or 2025/26"}),
    )


class ClassForm(forms.Form):
    college = forms.ModelChoiceField(queryset=College.objects.none())
    semester = forms.TypedChoiceField(choices=[("", "Select a semester"), *SEMESTERS], coerce=int)
    subject = forms.TypedChoiceField(required=False, coerce=int, empty_value=None)
    periods = forms.IntegerField(label="Classes taken", min_value=0, max_value=1000)
    period_rate = forms.DecimalField(label="Rate per class", min_value=Decimal("0.01"), max_digits=10, decimal_places=2)
    revision = forms.IntegerField(min_value=1, required=False, widget=forms.HiddenInput)

    def __init__(self, *args, owner, subjects, entry=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.entry = entry
        self.fields["college"].queryset = owner.colleges.all()

        if entry:
            self.initial.update(
                college=entry.college_id, semester=entry.semester, subject=entry.subject_id, periods=entry.periods,
                period_rate=entry.period_rate, revision=entry.revision,
            )

            self.fields["college"].disabled = True
            self.fields["semester"].disabled = True
            self.fields["revision"].required = True
            self.fields["subject"].disabled = entry.subject_id is not None

        college = self["college"].value()
        semester = self["semester"].value()
        self.subject_options = subjects.get(f"{college}:{semester}", [])
        self.fields["subject"].choices = [
            ("", "Select a subject"), *((option["id"], option["name"]) for option in self.subject_options),
        ]
        if len(self.subject_options) == 1 and not self.initial.get("subject"):
            self.initial["subject"] = self.subject_options[0]["id"]

    def clean_subject(self):
        subject = self.cleaned_data["subject"]
        if subject is None:
            if len(self.subject_options) == 1:
                return int(self.subject_options[0]["id"])
            if self.subject_options and self.entry is None:
                raise forms.ValidationError("Select the subject you taught.")
        return subject


class NewClassesFormSet(forms.BaseFormSet):
    def clean(self):
        super().clean()

        if any(self.errors):
            return

        pairs = set()

        for form in self.forms:
            data = form.cleaned_data

            if not data or data.get("DELETE"):
                continue

            pair = (data["college"].pk, data["semester"], data["subject"])

            if pair in pairs:
                raise forms.ValidationError("Combine classes for the same college, semester, and subject into one count.")

            pairs.add(pair)

            if data["periods"] == 0:
                form.add_error("periods", "Enter at least one class for a new entry.")


ClassesFormSet = forms.formset_factory(
    ClassForm, formset=NewClassesFormSet, extra=0, min_num=1, validate_min=True, can_delete=True,
)


class DayClassForm(ClassForm):
    entry_id = forms.IntegerField(required=False, min_value=1, widget=forms.HiddenInput)

    def __init__(self, *args, entry=None, **kwargs):
        super().__init__(*args, entry=entry, **kwargs)

        if entry:
            self.initial["entry_id"] = entry.pk

        else:
            self.empty_permitted = True


class DayClassesFormSet(forms.BaseFormSet):
    def __init__(self, *args, entries, **kwargs):
        self.entries = {entry.pk: entry for entry in entries}
        super().__init__(*args, **kwargs)

    def get_form_kwargs(self, index):
        kwargs = super().get_form_kwargs(index)

        if index is None:
            return kwargs

        value = self.data.get(f"{self.prefix}-{index}-entry_id") if self.is_bound else self.initial[index].get("entry_id")

        try:
            kwargs["entry"] = self.entries.get(int(value))

        except (TypeError, ValueError):
            kwargs["entry"] = None

        return kwargs

    def clean(self):
        super().clean()

        if any(self.errors):
            return

        identities, pairs = set(), set()

        for form in self.forms:
            row = form.cleaned_data

            if not row:
                continue

            identity = row.get("entry_id")

            if identity and (identity not in self.entries or identity in identities):
                raise forms.ValidationError("A class entry is invalid. Reload this date and try again.")

            if identity:
                identities.add(identity)

            if row.get("DELETE") or (identity and row["periods"] == 0):
                continue

            pair = (row["college"].pk, row["semester"], row["subject"])

            if pair in pairs:
                raise forms.ValidationError("Use one entry per college, semester, and subject, with its total classes for the day.")

            pairs.add(pair)

            if not identity and row["periods"] == 0:
                form.add_error("periods", "Enter at least one class for a new entry.")


DayEditor = forms.formset_factory(DayClassForm, formset=DayClassesFormSet, extra=0, can_delete=True)


@transaction.atomic
def save_day_editor(editor, owner, day, year):
    rows = [form.cleaned_data for form in editor if form.cleaned_data]
    college_ids = sorted({row["college"].pk for row in rows if row.get("college")})
    list(College.objects.filter(owner=owner, pk__in=college_ids).order_by("pk").select_for_update())

    current = {
        entry.pk: entry for entry in Earning.objects.filter(
            college__owner=owner, calendar_entry=True, taught_on=day, academic_year=year,
            pk__in=[row["entry_id"] for row in rows if row.get("entry_id")],
        )
    }

    changes = []
    for row in rows:
        identity = row.get("entry_id")

        if not identity:
            continue

        entry = current.get(identity)

        if entry is None or entry.revision != row.get("revision"):
            raise forms.ValidationError("An entry changed in another tab. Reload this date before saving.")

        if row.get("DELETE") or row["periods"] == 0:
            entry.delete()
        elif (entry.periods, entry.period_rate, entry.subject_id) != (row["periods"], row["period_rate"], row["subject"]):
            changes.append((entry, row))

    for entry, row in changes:
        entry.periods, entry.period_rate, entry.subject_id = row["periods"], row["period_rate"], row["subject"]
        entry.revision += 1
        entry.save(update_fields=["periods", "period_rate", "subject", "revision"])

    for row in rows:
        if not row.get("entry_id") and not row.get("DELETE"):
            Earning.objects.create(
                college=row["college"], semester=row["semester"], academic_year=year, subject_id=row["subject"],
                taught_on=day, calendar_entry=True, periods=row["periods"], period_rate=row["period_rate"],
            )


def selected_date(request):
    try:
        value = date.fromisoformat(request.GET.get("date", ""))

        if not 1901 <= value.year <= 9998:
            raise ValueError

        return value

    except ValueError:
        return timezone.localdate()


def calendar_system(request):
    value = request.GET.get("system", request.COOKIES.get("teachledger_calendar", "ad"))
    return value if value in {"ad", "bs"} else "ad"


def calendar_url(day, year="", system=None):
    values = {"date": day.isoformat(), "year": year}
    if system:
        values["system"] = system
    return reverse("calendar") + "?" + urlencode(values)


@require_POST
@role_required()
def set_academic_year(request):
    form = AcademicYearForm(request.POST)

    if form.is_valid():
        CustomUser.objects.filter(pk=request.user.pk).update(academic_year=form.cleaned_data["academic_year"])

        return redirect(calendar_url(selected_date(request), form.cleaned_data["academic_year"], calendar_system(request)))

    return calendar_page(request, year_form=form)


@require_http_methods(["GET", "POST"])
@role_required()
def calendar_page(request, year_form=None):
    day = selected_date(request)
    month = calendar_month(day, calendar_system(request))
    system = month["system"]
    year = request.GET.get("year") or request.user.academic_year

    validator = AcademicYearForm({"academic_year": year})

    if year and not validator.is_valid():
        year = request.user.academic_year

    owner_entries = Earning.objects.filter(college__owner=request.user)
    entries = owner_entries.filter(calendar_entry=True, taught_on=day, academic_year=year).select_related("college", "subject")
    available_subjects = Subject.objects.filter(college__owner=request.user)
    subjects = defaultdict(list)
    for subject in available_subjects.filter(academic_year=year):
        subjects[f"{subject.college_id}:{subject.semester}"].append({"id": str(subject.pk), "name": subject.name})
    form_kwargs = {"owner": request.user, "subjects": subjects}
    initial_entries = list(entries.order_by("college__name", "semester", "pk"))
    editor_submitted = request.method == "POST" and year_form is None and "day-TOTAL_FORMS" in request.POST

    editor = DayEditor(
        request.POST if editor_submitted else None, entries=initial_entries, form_kwargs=form_kwargs,
        prefix="day", initial=[{"entry_id": entry.pk} for entry in initial_entries] or [{}],
    )

    bound_form = None
    batch_submitted = request.method == "POST" and year_form is None and "classes-TOTAL_FORMS" in request.POST
    batch = ClassesFormSet(
        request.POST if batch_submitted else None, prefix="classes", form_kwargs=form_kwargs,
    )

    submitted_id = request.POST.get("entry", "") if request.method == "POST" and year_form is None else None

    if batch_submitted or editor_submitted:
        submitted_id = None

    status = 200

    if editor_submitted:
        if editor.is_valid() and year:
            try:
                save_day_editor(editor, request.user, day, year)

            except forms.ValidationError as error:
                editor.non_form_errors().extend(error.messages)

            except IntegrityError as error:
                if getattr(getattr(error.__cause__, "diag", None), "constraint_name", None) not in DAY_ENTRY_CONSTRAINTS:
                    raise

                editor.non_form_errors().append("A class entry already exists for this college, semester, and subject. Check the saved entries for this date.")

            else:
                return redirect(calendar_url(day, year, system) + "&saved=1")

        if not year:
            editor.non_form_errors().append("Set your active academic year before recording classes.")

        status = 422

    if batch_submitted:
        if batch.is_valid() and year:
            new_rows = [form.cleaned_data for form in batch if form.cleaned_data and not form.cleaned_data.get("DELETE")]

            try:
                with transaction.atomic():
                    college_ids = sorted({row["college"].pk for row in new_rows})
                    list(College.objects.filter(owner=request.user, pk__in=college_ids).order_by("pk").select_for_update())

                    for row in new_rows:
                        Earning.objects.create(
                            college=row["college"], semester=row["semester"], academic_year=year, subject_id=row["subject"],
                            taught_on=day, calendar_entry=True, periods=row["periods"], period_rate=row["period_rate"],
                        )

            except IntegrityError as error:
                if getattr(getattr(error.__cause__, "diag", None), "constraint_name", None) not in DAY_ENTRY_CONSTRAINTS:
                    raise

                batch.non_form_errors().append(
                    "A college, semester, and subject in these rows already has an entry for this date."
                )

            else:
                return redirect(calendar_url(day, year, system) + "&saved=1")

        if not year:
            batch.non_form_errors().append("Set your active academic year before recording classes.")

        status = 422

    if submitted_id is not None:
        entry = None

        if submitted_id:
            if not submitted_id.isdigit():
                raise Http404

            entry = get_object_or_404(entries, pk=int(submitted_id))

        prefix = f"entry-{entry.pk}" if entry else "new"
        bound_form = ClassForm(request.POST, entry=entry, prefix=prefix, **form_kwargs)

        if not year:
            bound_form.add_error(None, "Set your active academic year before recording classes.")

        elif bound_form.is_valid():
            data = bound_form.cleaned_data

            try:
                with transaction.atomic():
                    # Serialize additions and edits for this college.
                    College.objects.select_for_update().get(pk=data["college"].pk, owner=request.user)
                    current = Earning.objects.filter(pk=entry.pk).first() if entry else None

                    if entry and (not current or current.revision != data["revision"]):
                        bound_form.add_error(None, "This entry changed in another tab. Reload this date before editing it.")

                    elif entry:
                        if data["periods"] == 0:
                            current.delete()

                        else:
                            current.periods = data["periods"]
                            current.period_rate = data["period_rate"]
                            current.subject_id = data["subject"]
                            current.revision += 1
                            current.save(update_fields=["periods", "period_rate", "subject", "revision"])

                    elif not data["periods"]:
                        bound_form.add_error("periods", "Enter at least one class for a new entry.")

                    else:
                        Earning.objects.create(
                            college=data["college"], semester=data["semester"], academic_year=year, subject_id=data["subject"],
                            taught_on=day, calendar_entry=True, periods=data["periods"], period_rate=data["period_rate"],
                        )

            except IntegrityError as error:
                if getattr(getattr(error.__cause__, "diag", None), "constraint_name", None) not in DAY_ENTRY_CONSTRAINTS:
                    raise

                bound_form.add_error(None, "This college, semester, and subject already have an entry for this date.")

            if not bound_form.errors:
                return redirect(calendar_url(day, year, system) + "&saved=1")

        status = 422

    day_entries = list(entries.order_by("college__name", "semester", "pk"))
    rows = []

    for entry in day_entries:
        form = bound_form if str(entry.pk) == submitted_id else ClassForm(
            entry=entry, prefix=f"entry-{entry.pk}", **form_kwargs
        )
        rows.append({"entry": entry, "form": form})

    month_counts = dict(
        owner_entries.filter(calendar_entry=True, academic_year=year, taught_on__gte=month["start"], taught_on__lt=month["end"])
        .order_by().values("taught_on").annotate(count=Sum("periods")).values_list("taught_on", "count")
    )

    for week in month["weeks"]:
        for cell in week:
            cell["count"] = month_counts.get(cell["date"], 0)

    year_entries = owner_entries.filter(academic_year=year)
    summaries = year_entries.order_by().values("college__name", "semester", "subject__name").annotate(
        amount=Sum(F("periods") * F("period_rate"), output_field=DecimalField()),
        periods=Sum("periods", filter=Q(basis=Earning.Basis.PERIOD), default=0),
    ).order_by("college__name", "semester", "subject__name")

    years = set(owner_entries.order_by().values_list("academic_year", flat=True).distinct())
    years.update(available_subjects.order_by().values_list("academic_year", flat=True).distinct())
    years.update(value for value in (year, request.user.academic_year) if value)

    response = render(request, "Users/calendar.html", {
        **month,
        "day": day, "year": year, "years": sorted(years, reverse=True), "rows": rows,
        "today": timezone.localdate(),
        "year_form": year_form if year_form is not None else AcademicYearForm(initial={"academic_year": request.user.academic_year}),
        "class_batch": batch, "day_college_count": len({entry.college_id for entry in day_entries}),
        "day_editor": editor,
        "day_classes": sum(entry.periods for entry in day_entries),
        "day_total": sum((entry.total for entry in day_entries), Decimal("0")),
        "year_total": year_entries.aggregate(amount=Sum(F("periods") * F("period_rate"), output_field=DecimalField(), default=0))["amount"],
        "summaries": summaries,
        "calendar_subjects": subjects,
        "college_rates": {str(college.pk): str(college.period_rate) if college.period_rate else "" for college in request.user.colleges.all()},
    }, status=status)

    response.set_cookie(
        "teachledger_calendar", system, max_age=365 * 24 * 60 * 60,
        httponly=True, secure=not settings.DEBUG, samesite="Lax",
    )

    return response
