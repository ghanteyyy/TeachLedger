from decimal import Decimal

from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Count, DecimalField, F, Q, Sum
from django.http import FileResponse, Http404
from django.middleware.csrf import rotate_token
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.cache import add_never_cache_headers
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from .authentication import COOKIE, role_required, set_login_cookie
from .forms import EMAIL_IN_USE, CollegeForm, EarningForm, EmailLoginForm, LedgerFilter, ProfileForm, RegistrationForm, SubjectForm
from .models import College, CustomUser, Earning, LoginSession, SEMESTERS, Subject

AMOUNT = F("periods") * F("period_rate")
SEMESTER_LABELS = dict(SEMESTERS)


def home_for(user):
    return "admin_dashboard" if user.is_staff or user.is_superuser else "dashboard"


def constraint_name(error):
    return getattr(getattr(error.__cause__, "diag", None), "constraint_name", None)


@require_safe
def index(request):
    workspace_route = home_for(request.user) if request.user.is_authenticated else None
    return render(request, "index.html", {"workspace_route": workspace_route})


@require_http_methods(["GET", "POST"])
def sign_in(request):
    if request.user.is_authenticated:
        return redirect(home_for(request.user))
    form = EmailLoginForm(request, data=request.POST if request.method == "POST" else None)
    if form.is_valid():
        user = form.user
        rotate_token(request)
        return set_login_cookie(redirect(home_for(user)), user)
    return render(request, "Auth/login.html", {"form": form})


@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect(home_for(request.user))
    form = RegistrationForm(request.POST if request.method == "POST" else None, request.FILES or None)
    if form.is_valid():
        photo = form.cleaned_data["photo"]
        user = None
        created = False
        try:
            with transaction.atomic():
                user = form.save()
                if photo:
                    user.profile_image.save(photo.name, photo, save=False)
                    user.save(update_fields=["profile_image"])
            created = True
        except IntegrityError as error:
            if constraint_name(error) == "ledger_user_login_email_unique":
                form.add_error("email", EMAIL_IN_USE)
            elif CustomUser.objects.filter(username=form.cleaned_data["username"]).exists():
                form.add_error("username", "An account with this username already exists.")
            else:
                raise
        except OSError:
            form.add_error("photo", "The profile photo could not be saved. Try again or continue without it.")
        else:
            rotate_token(request)
            return set_login_cookie(redirect("dashboard"), user)
        finally:
            if not created and user is not None and user.profile_image:
                user.profile_image.delete(save=False)
    return render(request, "Auth/register.html", {"form": form})


@require_POST
def sign_out(request):
    if request.login_session:
        request.login_session.delete()
    rotate_token(request)
    response = redirect("login")
    response.delete_cookie(COOKIE, samesite="Lax")
    add_never_cache_headers(response)
    return response


def filtered_ledger(request):
    filters = LedgerFilter(request.GET, owner=request.user)
    entries = filters.apply(Earning.objects.filter(college__owner=request.user).select_related("college", "subject"))
    return filters, entries


def totals(entries):
    return entries.aggregate(
        amount=Sum(AMOUNT, output_field=DecimalField(), default=Decimal("0")),
        projects=Sum("periods", filter=Q(basis=Earning.Basis.PROJECT), default=0),
        periods=Sum("periods", filter=Q(basis=Earning.Basis.PERIOD), default=0),
        colleges=Count("college", distinct=True),
    )


def semester_chart(entries):
    terms = list(
        entries.values("academic_year", "semester")
        .annotate(amount=Sum(AMOUNT, output_field=DecimalField()))
        .order_by("-amount", "-academic_year", "semester")[:6]
    )
    for term in terms:
        term["height"] = int(term["amount"] * 100 / terms[0]["amount"])
    return terms


@require_safe
@role_required()
def dashboard(request):
    filters, entries = filtered_ledger(request)
    college_totals = list(
        entries.order_by().values("college__name", "college_id").annotate(
            amount=Sum(AMOUNT, output_field=DecimalField())
        ).order_by("-amount", "college__name")[:5]
    )
    for college in college_totals:
        college["width"] = int(college["amount"] * 100 / college_totals[0]["amount"])
    return render(request, "Users/dashboard.html", {
        "filters": filters, "totals": totals(entries), "chart": semester_chart(entries),
        "college_totals": college_totals, "entries": entries[:5], "today": timezone.localdate(),
        "filter_query": request.GET.urlencode(),
    })


@require_safe
@role_required()
def earnings(request):
    filters, entries = filtered_ledger(request)
    semester_totals = entries.order_by().values(
        "college__name", "college_id", "academic_year", "semester"
    ).annotate(
        amount=Sum(AMOUNT, output_field=DecimalField()),
        projects=Sum("periods", filter=Q(basis=Earning.Basis.PROJECT), default=0),
        periods=Sum("periods", filter=Q(basis=Earning.Basis.PERIOD), default=0),
    ).order_by("-academic_year", "semester", "college__name", "college_id")
    summary = Paginator(semester_totals, 10).get_page(request.GET.get("summary_page"))
    for row in summary:
        row["semester_label"] = SEMESTER_LABELS[row["semester"]]
    return render(request, "Users/earnings.html", {
        "filters": filters, "totals": totals(entries), "summary": summary,
        "entries": Paginator(entries, 15).get_page(request.GET.get("page")),
    })


@require_http_methods(["GET", "POST"])
@role_required()
def edit_earning(request, pk=None):
    entry = get_object_or_404(Earning, pk=pk, college__owner=request.user) if pk else None
    if entry and entry.calendar_entry:
        from .calendar_views import calendar_url
        return redirect(calendar_url(entry.taught_on, entry.academic_year))
    available_colleges = list(request.user.colleges.all())
    selected = next((college for college in available_colleges if str(college.pk) == request.GET.get("college")), None)
    initial = {"college": selected, "period_rate": selected.period_rate} if not pk and selected else None
    form = EarningForm(
        request.POST if request.method == "POST" else None, instance=entry, owner=request.user,
        initial=initial,
    )
    if form.is_valid():
        try:
            form.save()
        except IntegrityError as error:
            if constraint_name(error) != "ledger_college_owner_name_unique":
                raise
            form.add_error("new_college", "This college is already in your list. Select it above.")
            available_colleges = list(request.user.colleges.all())
        else:
            return redirect("earnings")
    return render(request, "Users/earning_form.html", {
        "form": form, "editing": bool(pk),
        "college_rates": {
            college.pk: {
                "period": str(college.period_rate) if college.period_rate else "",
                "project": str(college.project_rate) if college.project_rate else "",
            }
            for college in available_colleges
        },
    })


@require_safe
@role_required()
def colleges(request):
    colleges = request.user.colleges.annotate(
        entries_count=Count("earnings"),
        amount=Sum(F("earnings__periods") * F("earnings__period_rate"), output_field=DecimalField(), default=0),
    )
    return render(request, "Users/colleges.html", {"colleges": colleges})


@require_http_methods(["GET", "POST"])
@role_required()
def edit_college(request, pk=None):
    college = get_object_or_404(College, pk=pk, owner=request.user) if pk else None
    form = CollegeForm(request.POST if request.method == "POST" else None, instance=college, owner=request.user)
    if form.is_valid():
        try:
            with transaction.atomic():
                form.save()
        except IntegrityError as error:
            if constraint_name(error) != "ledger_college_owner_name_unique":
                raise
            form.add_error("name", "A college with this name already exists.")
        else:
            return redirect("colleges")
    return render(request, "Users/college_form.html", {"form": form, "editing": bool(pk)})


@require_http_methods(["GET", "POST"])
@role_required()
def subjects(request, pk=None):
    college = get_object_or_404(request.user.colleges, pk=pk) if pk is not None else None
    form = SubjectForm(
        request.POST if request.method == "POST" else None,
        owner=request.user, college=college,
        initial={"academic_year": request.user.academic_year},
    )
    if form.is_valid():
        subject = form.save(commit=False)
        subject.college = college or form.cleaned_data["college"]
        try:
            with transaction.atomic():
                subject.save()
        except IntegrityError as error:
            if constraint_name(error) != "ledger_subject_term_name_unique":
                raise
            form.add_error("name", "This subject is already listed for this academic year and semester.")
        else:
            return redirect("college_subjects", pk=college.pk) if college else redirect("subjects")
    subject_list = (
        college.subjects.all() if college
        else Subject.objects.filter(college__owner=request.user).select_related("college")
    )
    return render(request, "Users/college_subjects.html", {
        "college": college, "form": form, "subjects": subject_list,
        "can_add_subject": college is not None or request.user.colleges.exists(),
    })


@require_http_methods(["GET", "POST"])
@role_required()
def profile(request):
    form = ProfileForm(
        request.POST if request.method == "POST" else None, request.FILES or None, instance=request.user
    )
    if form.is_valid():
        updated = form.save(commit=False)
        photo = form.cleaned_data["photo"]
        try:
            with transaction.atomic():
                current = CustomUser.objects.select_for_update().get(pk=updated.pk)
                updated.save(update_fields=["first_name", "last_name", "email"])
                if photo:
                    previous_photo = current.profile_image
                    updated.profile_image = photo
                    updated.save(update_fields=["profile_image"])
                    if previous_photo:
                        transaction.on_commit(lambda: previous_photo.delete(save=False))
        except IntegrityError as error:
            if constraint_name(error) != "ledger_user_login_email_unique":
                raise
            form.add_error("email", EMAIL_IN_USE)
        else:
            return redirect("profile")
    return render(request, "Users/profile.html", {"form": form})


@require_safe
@role_required()
def profile_photo(request):
    photo = request.user.profile_image
    if not photo:
        raise Http404
    try:
        return FileResponse(photo.open("rb"), content_type="image/webp")
    except FileNotFoundError as error:
        raise Http404 from error


@require_safe
@role_required(admin=True)
def admin_dashboard(request):
    teachers = CustomUser.objects.filter(is_staff=False, is_superuser=False)
    return render(request, "Admin/dashboard.html", {
        "admin_area": True,
        "teachers": teachers.count(), "active_teachers": teachers.filter(is_active=True).count(),
        "college_count": College.objects.count(), "entry_count": Earning.objects.count(),
        "accounts": teachers.order_by("-date_joined")[:5],
    })


@require_safe
@role_required(admin=True)
def admin_users(request):
    search = request.GET.get("q", "").strip()[:150]
    accounts = CustomUser.objects.order_by("-date_joined", "username")
    if search:
        accounts = accounts.filter(
            Q(username__icontains=search) | Q(email__icontains=search)
            | Q(first_name__icontains=search) | Q(last_name__icontains=search)
        )
    return render(request, "Admin/users.html", {
        "admin_area": True,
        "accounts": Paginator(accounts, 20).get_page(request.GET.get("page")), "search": search,
    })


@require_POST
@role_required(admin=True)
def admin_user_status(request, pk):
    action = request.POST.get("action")
    if action not in {"activate", "deactivate"}:
        raise Http404
    with transaction.atomic():
        account = get_object_or_404(CustomUser.objects.select_for_update(), pk=pk, is_staff=False, is_superuser=False)
        account.is_active = action == "activate"
        account.save(update_fields=["is_active"])
        if not account.is_active:
            LoginSession.objects.filter(user=account).delete()
    return redirect("admin_users")

