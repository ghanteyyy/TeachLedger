import csv
import re
from collections import defaultdict
from datetime import timedelta
from urllib.parse import urlencode

from django.db import IntegrityError, transaction
from django.http import HttpResponse, QueryDict
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .authentication import role_required
from .calendar_views import selected_date
from .forms import AddScheduledClassesForm, ScheduledClassForm
from .models import ACADEMIC_YEAR_PATTERN, ScheduledClass, Subject
from .views import constraint_name


def timetable_url(day, year):
    return reverse("timetable", query={"date": day.isoformat(), "year": year}, fragment="day-schedule")


def timetable_csv(year, slots, rows):
    suffix = f"-{year.replace('/', '-')}" if year else ""
    response = HttpResponse(content_type="text/csv; charset=utf-8", headers={
        "Content-Disposition": f'attachment; filename="TeachLedger-Timetable{suffix}.csv"',
    })
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["Day", *(f"{start:%H:%M} to {end:%H:%M}" for start, end in slots)])
    for row in rows:
        cells = []
        for cell in row["cells"]:
            classes = []
            for item in cell:
                details = [item.get_semester_display(), item.college.name]
                if item.subject:
                    details.append(item.subject.name)
                classes.append(" | ".join(details))
            cells.append("\n".join(classes))
        writer.writerow([row["date"].strftime("%A"), *cells])
    return response


@require_http_methods(["GET", "POST"])
@role_required()
def timetable(request, pk=None):
    owner = request.user
    entries = ScheduledClass.objects.filter(college__owner=owner)
    entry = get_object_or_404(entries, pk=pk) if pk is not None else None
    today = timezone.localdate()
    day = selected_date(request)
    week_start = day - timedelta(days=(day.weekday() + 1) % 7)
    years = set(entries.order_by().values_list("academic_year", flat=True).distinct())
    default_year = entry.academic_year if entry else owner.academic_year or max(years, default="")
    year = request.GET.get("year", default_year)
    if not re.fullmatch(ACADEMIC_YEAR_PATTERN, year):
        year = default_year

    data = request.POST if request.method == "POST" else None
    if entry is None:
        form = AddScheduledClassesForm(data, owner=owner, initial={"academic_year": year, "weekday": [day.weekday()]})
    else:
        form = ScheduledClassForm(data, owner=owner, instance=entry)
    if request.method == "POST":
        if entry and request.POST.get("action") == "remove":
            entry.delete()
            return redirect(timetable_url(day, year))

        if form.is_valid():
            try:
                with transaction.atomic():
                    if entry:
                        get_object_or_404(entries.select_for_update(of=("self",)), pk=pk)
                        saved = [form.save()]
                    else:
                        saved = form.save_slots()
            except IntegrityError as error:
                if constraint_name(error) != "ledger_scheduled_class_unique_slot":
                    raise
                form.add_error(None, "A class already uses this time for this college and semester.")
            else:
                weekday = day.weekday() if any(slot.weekday == day.weekday() for slot in saved) else saved[0].weekday
                saved_day = week_start + timedelta(days=(weekday + 1) % 7)
                return redirect(timetable_url(saved_day, saved[0].academic_year))

    classes = list(entries.filter(academic_year=year).select_related("college", "subject"))
    slots = sorted({(item.start_time, item.end_time) for item in classes})
    by_slot = defaultdict(list)
    for item in classes:
        by_slot[item.weekday, item.start_time, item.end_time].append(item)

    rows = []
    for offset in range(7):
        row_day = week_start + timedelta(days=offset)
        rows.append({
            "date": row_day, "iso": row_day.isoformat(),
            "cells": [by_slot[row_day.weekday(), start, end] for start, end in slots],
        })

    if request.method == "GET" and request.GET.get("export") == "csv":
        return timetable_csv(year, slots, rows)

    subjects = defaultdict(list)
    for subject in Subject.objects.filter(college__owner=owner):
        years.add(subject.academic_year)
        subjects[f"{subject.college_id}:{subject.academic_year}:{subject.semester}"].append(
            {"id": subject.pk, "name": subject.name}
        )
    years.update(value for value in (year, owner.academic_year) if value)

    return render(request, "Users/timetable.html", {
        "form": form,
        "editing": entry is not None,
        "has_colleges": owner.colleges.exists(),
        "day": day,
        "today": today,
        "year": year,
        "years": sorted(years, reverse=True),
        "view_query": QueryDict(urlencode({"date": day.isoformat(), "year": year})),
        "slots": slots,
        "rows": rows,
        "day_classes": [item for item in classes if item.weekday == day.weekday()],
        "subjects": dict(subjects),
    })
