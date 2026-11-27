from datetime import date
from decimal import Decimal
from io import BytesIO
from tempfile import TemporaryDirectory

import nepali_datetime
from PIL import Image

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, SimpleTestCase, TestCase
from django.urls import reverse

from .authentication import COOKIE
from .calendar_dates import calendar_month
from .models import College, CustomUser, Earning, Subject


class LedgerFlowTests(TestCase):
    password = "Passphrase#420-Teaching"

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    @classmethod
    def setUpTestData(cls):
        cls.teacher = CustomUser.objects.create_user("teacher", email="teacher@example.com", password=cls.password)
        cls.other = CustomUser.objects.create_user("another", email="another@example.com", password=cls.password)
        cls.admin = CustomUser.objects.create_superuser("admin", email="admin@example.com", password=cls.password)

    def post(self, client, name, payload, pk=None):
        payload = {"csrfmiddlewaretoken": client.cookies["csrftoken"].value, **payload}
        return client.post(reverse(name, args=[pk] if pk else None), payload)

    def sign_in(self, client, user):
        client.get(reverse("login"))
        response = self.post(client, "login", {"email": user.email.upper(), "password": self.password})
        self.assertRedirects(response, reverse("admin_dashboard" if user.is_staff else "dashboard"))
        self.assertTrue(response.cookies[COOKIE]["httponly"])

    def entry_data(self, **updates):
        return {
            "college": "", "new_college": "North College", "academic_year": "2025/26", "semester": "2",
            "basis": "period", "title": "", "periods": "3", "period_rate": "1249.95", "note": "",
            **updates,
        }

    def test_homepage_shows_links_for_the_current_role(self):
        homepage = reverse("index")
        self.assertEqual(homepage, "/")
        response = self.client.get(homepage)
        self.assertContains(response, f'href="{reverse("login")}"')
        self.assertContains(response, f'href="{reverse("register")}"')
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("login"))

        self.sign_in(self.client, self.teacher)
        self.assertContains(self.client.get(homepage), f'href="{reverse("dashboard")}"')

        admin_client = Client(enforce_csrf_checks=True)
        self.sign_in(admin_client, self.admin)
        self.assertContains(admin_client.get(homepage), f'href="{reverse("admin_dashboard")}"')

    def test_registration_creates_teacher_and_cookie(self):
        self.client.get(reverse("register"))
        response = self.post(self.client, "register", {
            "first_name": "Sam", "last_name": "Shah", "email": "sam@example.com",
            "username": "sam", "password1": self.password, "password2": self.password,
            "is_staff": "true",
        })
        self.assertRedirects(response, reverse("dashboard"))
        self.assertFalse(CustomUser.objects.get(username="sam").is_staff)

    def test_registration_validates_and_saves_a_profile_photo(self):
        self.client.get(reverse("register"))
        details = {
            "first_name": "Sam", "last_name": "Shah", "email": "sam@example.com",
            "username": "sam", "password1": self.password, "password2": self.password,
        }
        with TemporaryDirectory() as media_root, self.settings(MEDIA_ROOT=media_root):
            response = self.post(self.client, "register", {
                **details, "photo": SimpleUploadedFile("photo.png", b"invalid image", "image/png"),
            })
            self.assertFormError(response.context["form"], "photo", "Choose a valid JPEG, PNG, or WebP image.")
            self.assertFalse(CustomUser.objects.filter(username="sam").exists())

            image_bytes = BytesIO()
            with Image.new("RGB", (384, 384), "purple") as image:
                image.save(image_bytes, format="PNG")
            response = self.post(self.client, "register", {
                **details, "photo": SimpleUploadedFile("photo.png", image_bytes.getvalue(), "image/png"),
            })
            self.assertRedirects(response, reverse("dashboard"))
            user = CustomUser.objects.get(username="sam")
            self.assertTrue(user.profile_image.name.startswith(f"{user.pk.hex}/Profile/"))
            response = self.client.get(reverse("profile_photo"))
            self.assertEqual(response["Content-Type"], "image/webp")
            with Image.open(BytesIO(b"".join(response.streaming_content))) as image:
                self.assertEqual((image.format, image.size), ("WEBP", (384, 384)))

    def test_login_requires_email_instead_of_username(self):
        response = self.client.get(reverse("login"))
        self.assertNotIn("username", response.context["form"].fields)
        response = self.post(self.client, "login", {"username": self.teacher.username, "password": self.password})
        self.assertFormError(response.context["form"], "email", "This field is required.")
        self.assertNotIn(COOKIE, response.cookies)

    def test_registration_and_profile_reject_shared_email_addresses(self):
        self.client.get(reverse("register"))
        response = self.post(self.client, "register", {
            "first_name": "Sam", "last_name": "Shah", "email": self.teacher.email.upper(),
            "username": "sam", "password1": self.password, "password2": self.password,
        })
        self.assertFormError(response.context["form"], "email", "This email address is already in use.")

        self.sign_in(self.client, self.teacher)
        response = self.post(self.client, "profile", {"email": self.other.email.upper()})
        self.assertFormError(response.context["form"], "email", "This email address is already in use.")
        updated_email = "updated-teacher@example.com"
        self.assertRedirects(self.post(self.client, "profile", {"email": updated_email}), reverse("profile"))
        self.teacher.refresh_from_db()
        self.assertEqual(self.teacher.email, updated_email)
        self.sign_in(Client(enforce_csrf_checks=True), self.teacher)

    def test_create_college_with_entry_and_group_semester_totals(self):
        self.sign_in(self.client, self.teacher)
        create_form = self.client.get(reverse("earning_create")).context["form"]
        self.assertIsNone(create_form["academic_year"].value())
        self.assertNotIn("taught_on", create_form.fields)

        response = self.post(self.client, "earning_create", self.entry_data())
        self.assertRedirects(response, reverse("earnings"))
        college = College.objects.get(owner=self.teacher)
        entry = Earning.objects.get(college=college)
        self.assertEqual(entry.academic_year, "2025/26")
        self.assertEqual(entry.total, Decimal("3749.85"))
        self.assertEqual(college.period_rate, Decimal("1249.95"))
        self.assertIsNone(entry.taught_on)
        original_date = date(2026, 5, 12)
        Earning.objects.filter(pk=entry.pk).update(taught_on=original_date)

        self.assertRedirects(
            self.post(self.client, "college_edit", {"name": college.name, "period_rate": "1500.00"}, college.pk),
            reverse("colleges"),
        )
        entry.refresh_from_db()
        self.assertEqual(entry.total, Decimal("3749.85"))
        self.assertRedirects(
            self.post(self.client, "earning_edit", self.entry_data(college=college.pk, periods="2"), entry.pk),
            reverse("earnings"),
        )
        entry.refresh_from_db()
        self.assertEqual(entry.taught_on, original_date)
        self.assertRedirects(
            self.post(self.client, "earning_create", self.entry_data(college=college.pk, periods="1", period_rate="1500")),
            reverse("earnings"),
        )
        self.assertRedirects(
            self.post(self.client, "earning_create", self.entry_data(college=college.pk, academic_year="2082/83")),
            reverse("earnings"),
        )
        response = self.client.get(reverse("earnings"), {"academic_year": "2025/26", "semester": "2", "college": college.pk})
        self.assertEqual(response.context["totals"]["amount"], Decimal("3999.90"))
        self.assertEqual(response.context["summary"][0]["periods"], 3)
        self.assertContains(response, f"{response.context['currency']} 3,999.90")
        self.assertEqual(len(response.context["summary"]), 1)
        self.assertEqual(response.context["summary"][0]["academic_year"], "2025/26")
        dashboard = self.client.get(reverse("dashboard"))
        self.assertEqual(
            [(bar["academic_year"], bar["semester"], bar["amount"]) for bar in dashboard.context["chart"]],
            [("2025/26", 2, Decimal("3999.90")), ("2082/83", 2, Decimal("3749.85"))],
        )
        self.assertContains(dashboard, "North College")
        self.assertNotContains(dashboard, "Teaching date")
        self.assertIn(("2082/83", "2082/83"), dashboard.context["filters"].fields["academic_year"].choices)

    def test_academic_year_requires_year_range(self):
        self.sign_in(self.client, self.teacher)
        response = self.post(self.client, "earning_create", self.entry_data(academic_year="2025"))
        self.assertFormError(
            response.context["form"], "academic_year", "Enter an academic year as YYYY/YY, such as 2082/83 or 2025/26."
        )
        self.assertFalse(Earning.objects.exists())

    def test_calendar_classes_update_earnings_and_preserve_earlier_academic_years(self):
        self.sign_in(self.client, self.teacher)
        self.assertContains(self.client.get(reverse("calendar")), "Set your academic year to begin")
        self.assertEqual(self.post(self.client, "set_academic_year", {"academic_year": "2082/83"}).status_code, 302)
        college = College.objects.create(owner=self.teacher, name="Calendar College", period_rate="1500")
        url = reverse("calendar") + "?date=2026-11-18"
        data = {
            "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value,
            "entry": "", "new-college": college.pk, "new-semester": "4", "new-periods": "3",
            "new-period_rate": "1500",
        }
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        entry = Earning.objects.get(calendar_entry=True)
        self.assertEqual(entry.taught_on, date(2026, 11, 18))
        self.assertEqual(entry.academic_year, "2082/83")
        self.assertEqual(entry.total, Decimal("4500"))
        bs_response = self.client.get(url + "&system=bs")
        self.assertEqual(bs_response.context["system"], "bs")
        self.assertEqual(bs_response.context["month_heading"], "Mangsir 2083 BS")
        selected_cell = next(
            cell for week in bs_response.context["weeks"] for cell in week if cell["date"] == entry.taught_on
        )
        self.assertEqual(selected_cell["number"], 2)
        self.assertEqual(selected_cell["count"], 3)
        self.assertContains(bs_response, "system=bs")
        self.assertEqual(self.client.get(url).context["system"], "bs")
        self.assertEqual(self.client.post(url, data).status_code, 422)
        self.assertEqual(Earning.objects.filter(calendar_entry=True).count(), 1)

        prefix = f"entry-{entry.pk}"
        update = {
            "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value, "entry": str(entry.pk),
            f"{prefix}-periods": "5", f"{prefix}-period_rate": "1500", f"{prefix}-revision": "1",
        }
        self.assertEqual(self.client.post(url, update).status_code, 302)
        entry.refresh_from_db()
        self.assertEqual(entry.total, Decimal("7500"))
        self.assertEqual(self.client.post(url, update).status_code, 422)
        self.assertEqual(self.client.get(url).context["day_classes"], 5)
        self.assertEqual(self.client.get(reverse("earnings")).context["totals"]["amount"], Decimal("7500"))
        self.assertEqual(self.client.get(reverse("earning_edit", args=[entry.pk])).status_code, 302)

        self.post(self.client, "set_academic_year", {"academic_year": "2083/84"})
        self.assertEqual(self.client.get(reverse("earning_create")).context["form"]["academic_year"].value(), "2083/84")
        self.assertEqual(self.client.get(url).context["day_classes"], 0)
        old_year = url + "&year=2082%2F83"
        self.assertEqual(self.client.get(old_year).context["day_classes"], 5)
        update[f"{prefix}-periods"] = "0"
        update[f"{prefix}-revision"] = "2"
        self.assertEqual(self.client.post(old_year, update).status_code, 302)
        self.assertFalse(Earning.objects.filter(pk=entry.pk).exists())

    def test_calendar_enforces_owner_and_csrf_and_accepts_multiple_semesters(self):
        self.sign_in(self.client, self.teacher)
        self.post(self.client, "set_academic_year", {"academic_year": "2025/26"})
        college = College.objects.create(owner=self.teacher, name="Own College", period_rate="100")
        other_college = College.objects.create(owner=self.other, name="Other College", period_rate="100")
        url = reverse("calendar") + "?date=2026-12-31"
        data = {"entry": "", "new-college": college.pk, "new-semester": "1", "new-periods": "1", "new-period_rate": "100"}
        self.assertEqual(self.client.post(url, data).status_code, 403)
        data["csrfmiddlewaretoken"] = self.client.cookies["csrftoken"].value
        for semester in ("1", "2"):
            data["new-semester"] = semester
            self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.client.get(url).context["day_total"], Decimal("200"))
        data["new-college"] = other_college.pk
        self.assertEqual(self.client.post(url, data).status_code, 422)
        foreign = Earning.objects.create(
            college=other_college, academic_year="2025/26", semester=1, calendar_entry=True,
            taught_on=date(2026, 12, 31), periods=1, period_rate="100",
        )
        data["entry"] = foreign.pk
        self.assertEqual(self.client.post(url, data).status_code, 404)
        self.assertEqual(self.client.get(reverse("calendar") + "?date=2027-01-01").context["day_classes"], 0)

    def test_calendar_batch_saves_multiple_colleges_and_semesters_atomically(self):
        self.sign_in(self.client, self.teacher)
        self.post(self.client, "set_academic_year", {"academic_year": "2083/84"})
        first = College.objects.create(owner=self.teacher, name="First College", period_rate="1000")
        second = College.objects.create(owner=self.teacher, name="Second College", period_rate="1500")
        url = reverse("calendar") + "?date=2026-11-18&system=bs"
        payload = {
            "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value,
            "classes-TOTAL_FORMS": "3", "classes-INITIAL_FORMS": "0",
        }
        for index, (college, semester, count) in enumerate(((first, 2, 2), (first, 4, 3), (second, 4, 1))):
            payload.update({
                f"classes-{index}-college": college.pk, f"classes-{index}-semester": semester,
                f"classes-{index}-periods": count, f"classes-{index}-period_rate": college.period_rate,
            })
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        response = self.client.get(url)
        self.assertEqual(response.context["day_classes"], 6)
        self.assertEqual(response.context["day_college_count"], 2)
        self.assertEqual(response.context["day_total"], Decimal("6500"))
        self.assertEqual(len(response.context["rows"]), 3)
        self.assertEqual(Earning.objects.filter(calendar_entry=True).count(), 3)
        self.assertEqual(self.client.get(reverse("earnings")).context["totals"]["amount"], Decimal("6500"))

        # A conflicting row rolls back the entire batch, including earlier valid rows.
        payload["classes-0-semester"] = "6"
        self.assertEqual(self.client.post(url, payload).status_code, 422)
        self.assertFalse(Earning.objects.filter(college=first, semester=6).exists())
        self.assertEqual(Earning.objects.filter(calendar_entry=True).count(), 3)

        # Duplicate college/semester rows are caught before saving.
        payload["classes-1-semester"] = "6"
        self.assertEqual(self.client.post(url, payload).status_code, 422)
        self.assertFalse(Earning.objects.filter(college=first, semester=6).exists())

        payload["classes-1-DELETE"] = "on"
        payload["classes-2-DELETE"] = "on"
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertEqual(Earning.objects.get(college=first, semester=6).periods, 2)

    def test_day_editor_saves_reviewed_entries_and_edits_together(self):
        self.sign_in(self.client, self.teacher)
        self.post(self.client, "set_academic_year", {"academic_year": "2083/84"})
        first = College.objects.create(owner=self.teacher, name="First College", period_rate="1000")
        second = College.objects.create(owner=self.teacher, name="Second College", period_rate="2000")
        entry = Earning.objects.create(
            college=first, academic_year="2083/84", semester=2, taught_on=date(2026, 11, 18),
            calendar_entry=True, periods=2, period_rate="1000",
        )
        url = reverse("calendar") + "?date=2026-11-18&system=bs"
        response = self.client.get(url)
        self.assertEqual(response.context["day_editor"].forms[0]["entry_id"].value(), entry.pk)
        payload = {
            "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value,
            "day-TOTAL_FORMS": "3", "day-INITIAL_FORMS": "1",
            "day-0-entry_id": entry.pk, "day-0-revision": "1", "day-0-periods": "4", "day-0-period_rate": "1000",
            "day-1-college": first.pk, "day-1-semester": "4", "day-1-periods": "3", "day-1-period_rate": "1000",
            "day-2-college": second.pk, "day-2-semester": "2", "day-2-periods": "1", "day-2-period_rate": "2000",
        }
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        entry.refresh_from_db()
        self.assertEqual(entry.periods, 4)
        self.assertEqual(entry.revision, 2)
        self.assertEqual(self.client.get(url).context["day_total"], Decimal("9000"))
        self.assertEqual(Earning.objects.filter(calendar_entry=True).count(), 3)

        # A stale entry prevents new drafts and other edits from being saved.
        payload["day-1-semester"] = "6"
        payload["day-0-periods"] = "7"
        self.assertEqual(self.client.post(url, payload).status_code, 422)
        self.assertFalse(Earning.objects.filter(college=first, semester=6).exists())
        entry.refresh_from_db()
        self.assertEqual(entry.periods, 4)

        payload.update({
            "day-TOTAL_FORMS": "2", "day-0-revision": "2", "day-0-periods": "0",
            "day-1-semester": "6", "day-1-periods": "2",
        })
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertFalse(Earning.objects.filter(pk=entry.pk).exists())
        self.assertEqual(Earning.objects.get(college=first, semester=6).periods, 2)

    def test_subjects_sidebar_adds_subject_to_selected_owned_college(self):
        self.sign_in(self.client, self.teacher)
        self.assertContains(self.client.get(reverse("subjects")), "Add a college to start recording subjects.")
        first = College.objects.create(owner=self.teacher, name="First College")
        second = College.objects.create(owner=self.teacher, name="Second College")
        private = College.objects.create(owner=self.other, name="Private College")
        response = self.client.get(reverse("subjects"))
        self.assertContains(response, 'href="/subjects/"')
        self.assertEqual(list(response.context["form"].fields), ["college", "academic_year", "semester", "name"])
        self.assertNotContains(response, private.name)

        data = {"college": second.pk, "academic_year": "2083/84", "semester": "7", "name": "E-Governance"}
        self.assertRedirects(self.post(self.client, "subjects", data), reverse("subjects"))
        subject = second.subjects.get()
        self.assertEqual((subject.name, subject.semester, subject.academic_year), ("E-Governance", 7, "2083/84"))
        self.assertFalse(first.subjects.exists())
        response = self.post(self.client, "subjects", {**data, "college": private.pk})
        self.assertTrue(response.context["form"]["college"].errors)
        self.assertFalse(private.subjects.exists())

    def test_calendar_subjects_follow_college_semester_and_year(self):
        self.sign_in(self.client, self.teacher)
        college = College.objects.create(owner=self.teacher, name="Arunima College", period_rate="1500")
        other_college = College.objects.create(owner=self.other, name="Other College", period_rate="1000")
        subjects_url = reverse("college_subjects", args=[college.pk])
        data = {"academic_year": "2083/84", "semester": "7", "name": "E-Governance"}
        self.assertRedirects(self.post(self.client, "college_subjects", data, college.pk), subjects_url)
        self.assertEqual(self.client.get(reverse("college_subjects", args=[other_college.pk])).status_code, 404)
        duplicate = self.post(self.client, "college_subjects", {**data, "name": "e-governance"}, college.pk)
        self.assertContains(duplicate, "This subject is already listed")
        subject = college.subjects.get()
        old_subject = Subject.objects.create(college=college, academic_year="2082/83", semester=7, name="Data Mining")
        other_subject = Subject.objects.create(
            college=other_college, academic_year="2083/84", semester=7, name="Other Subject",
        )
        wrong_semester = Subject.objects.create(college=college, academic_year="2083/84", semester=8, name="Operations Research")
        second_subject = Subject.objects.create(college=college, academic_year="2083/84", semester=7, name="Networking")
        url = reverse("calendar") + "?date=2026-11-18&year=2083/84"
        response = self.client.get(url)
        self.assertEqual(
            [option["name"] for option in response.context["calendar_subjects"][f"{college.pk}:7"]],
            ["E-Governance", "Networking"],
        )
        self.assertNotContains(response, old_subject.name)
        self.assertNotContains(response, other_subject.name)
        self.assertContains(self.client.get(url.replace("2083/84", "2082/83")), old_subject.name)

        payload = {
            "csrfmiddlewaretoken": self.client.cookies["csrftoken"].value,
            "day-TOTAL_FORMS": "2", "day-INITIAL_FORMS": "0",
        }
        for index, choice in enumerate((subject, second_subject)):
            payload.update({
                f"day-{index}-college": college.pk, f"day-{index}-semester": "7",
                f"day-{index}-subject": choice.pk, f"day-{index}-periods": "2",
                f"day-{index}-period_rate": "1500",
            })
        for invalid in (old_subject, other_subject, wrong_semester):
            invalid_payload = {**payload, "day-1-subject": invalid.pk}
            self.assertEqual(self.client.post(url, invalid_payload).status_code, 422)
            self.assertFalse(Earning.objects.exists())
        response = self.client.post(url, {**payload, "day-1-subject": ""})
        self.assertContains(response, "Select the subject you taught.", status_code=422)
        self.assertFalse(Earning.objects.exists())
        self.assertEqual(self.client.post(url, payload).status_code, 302)
        self.assertEqual(set(Earning.objects.values_list("subject_id", flat=True)), {subject.pk, second_subject.pk})
        Earning.objects.create(
            college=college, academic_year="2083/84", semester=7, basis=Earning.Basis.PROJECT,
            title="Project I", periods=1, period_rate="2000",
        )
        response = self.client.get(url)
        self.assertEqual(response.context["day_classes"], 4)
        self.assertEqual(response.context["year_total"], Decimal("8000"))
        self.assertEqual(
            {row["subject__name"]: (row["periods"], row["amount"]) for row in response.context["summaries"]},
            {"E-Governance": (2, Decimal("3000")), "Networking": (2, Decimal("3000")), None: (0, Decimal("2000"))},
        )
        self.assertContains(response, '<th scope="col">Subject</th>', html=True)
        self.assertContains(response, '<td>Unassigned</td>', html=True)
        single_subject_entry = {
            "csrfmiddlewaretoken": payload["csrfmiddlewaretoken"],
            "day-TOTAL_FORMS": "1", "day-INITIAL_FORMS": "0",
            "day-0-college": college.pk, "day-0-semester": "8", "day-0-periods": "3", "day-0-period_rate": "1500",
        }
        self.assertEqual(self.client.post(url, single_subject_entry).status_code, 302)
        self.assertEqual(Earning.objects.get(college=college, semester=8).subject, wrong_semester)
        self.assertEqual(self.client.get(url).context["day_classes"], 7)

    def test_project_earnings_share_semester_totals_without_counting_as_periods(self):
        self.sign_in(self.client, self.teacher)
        data = self.entry_data(basis="project", title="Project I", semester="4", periods="5", period_rate="2000")
        self.assertRedirects(self.post(self.client, "earning_create", data), reverse("earnings"))
        project = Earning.objects.get()
        college = project.college
        self.assertIsNone(college.period_rate)
        self.assertEqual(college.project_rate, Decimal("2000"))
        self.assertEqual(project.total, Decimal("10000"))
        self.assertRedirects(self.post(self.client, "college_edit", {
            "name": college.name, "period_rate": "1000", "project_rate": "2500",
        }, college.pk), reverse("colleges"))
        college.refresh_from_db()
        self.assertEqual(college.project_rate, Decimal("2500"))
        project.refresh_from_db()
        self.assertEqual(project.period_rate, Decimal("2000"))
        form_response = self.client.get(reverse("earning_create"), {"college": college.pk})
        self.assertEqual(form_response.context["college_rates"][college.pk]["project"], "2500.00")
        edit_response = self.client.get(reverse("earning_edit", args=[project.pk]))
        self.assertEqual(edit_response.context["form"]["period_rate"].value(), Decimal("2000"))
        self.assertRedirects(self.post(self.client, "earning_create", self.entry_data(
            college=college.pk, semester="4", periods="3", period_rate="1000"
        )), reverse("earnings"))
        response = self.client.get(reverse("earnings"))
        self.assertEqual(response.context["totals"]["amount"], Decimal("13000"))
        self.assertEqual(response.context["totals"]["periods"], 3)
        self.assertEqual(response.context["totals"]["projects"], 5)
        self.assertEqual(response.context["summary"][0]["projects"], 5)
        self.assertContains(response, "Project I")
        self.assertContains(response, "5 projects")
        data.update(college=college.pk, periods="6")
        self.assertRedirects(self.post(self.client, "earning_edit", data, project.pk), reverse("earnings"))
        project.refresh_from_db()
        self.assertEqual(project.total, Decimal("12000"))
        data["title"] = ""
        response = self.post(self.client, "earning_create", data)
        self.assertIn("title", response.context["form"].errors)

    def test_teacher_cannot_access_another_teachers_ledger_or_admin(self):
        self.sign_in(self.client, self.teacher)
        college = College.objects.create(owner=self.other, name="Private College", period_rate="100")
        entry = Earning.objects.create(
            college=college, periods=1, period_rate="100", academic_year="2025/26", semester=1
        )
        self.assertNotContains(self.client.get(reverse("earnings")), "Private College")
        self.assertEqual(self.client.get(reverse("earning_edit", args=[entry.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("college_edit", args=[college.pk])).status_code, 404)
        response = self.post(self.client, "earning_create", self.entry_data(college=college.pk))
        self.assertFormError(response.context["form"], "college", "Select a valid choice. That choice is not one of the available choices.")
        self.assertEqual(self.client.get(reverse("admin_dashboard")).status_code, 403)

    def test_admin_deactivation_revokes_access_even_after_reactivation(self):
        self.sign_in(self.client, self.teacher)
        admin_client = Client(enforce_csrf_checks=True)
        self.sign_in(admin_client, self.admin)
        self.assertContains(admin_client.get(reverse("admin_users"), {"q": "teacher"}), "@teacher")
        self.post(admin_client, "admin_user_status", {"action": "deactivate"}, self.teacher.pk)
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("login"))
        self.post(admin_client, "admin_user_status", {"action": "activate"}, self.teacher.pk)
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("login"))
        self.assertEqual(self.post(admin_client, "admin_user_status", {"action": "deactivate"}, self.admin.pk).status_code, 404)

    def test_logout_requires_csrf_and_revokes_the_jwt(self):
        self.sign_in(self.client, self.teacher)
        token = self.client.cookies[COOKIE].value
        self.assertEqual(self.client.post(reverse("logout")).status_code, 403)
        self.assertRedirects(self.post(self.client, "logout", {}), reverse("login"))
        self.client.cookies[COOKIE] = token
        self.assertRedirects(self.client.get(reverse("dashboard")), reverse("login"))


class CalendarConversionTests(SimpleTestCase):
    def test_ad_and_bs_calendars_start_on_sunday_and_mark_weekend_holidays(self):
        for system in ("ad", "bs"):
            with self.subTest(system=system):
                month = calendar_month(date(2026, 11, 22), system)
                for week in month["weeks"]:
                    self.assertEqual([cell["date"].weekday() for cell in week], [6, 0, 1, 2, 3, 4, 5])
                    self.assertEqual([cell["is_holiday"] for cell in week], [True, False, False, False, False, False, True])

    def test_bs_date_matches_the_documented_conversion(self):
        month = calendar_month(date(2018, 11, 7), "bs")
        cell = next(cell for week in month["weeks"] for cell in week if cell["date"] == date(2018, 11, 7))
        self.assertEqual(cell["number"], 21)
        self.assertIn("2075 BS", month["month_heading"])

    def test_bs_months_have_complete_days_and_correct_navigation(self):
        for number in range(1, 13):
            with self.subTest(month=number):
                start = nepali_datetime.date(2083, number, 1).to_datetime_date()
                following = nepali_datetime.date(2083 + (number == 12), number % 12 + 1, 1).to_datetime_date()
                month = calendar_month(start, "bs")
                days = [cell for week in month["weeks"] for cell in week if cell["in_month"]]
                self.assertEqual([cell["number"] for cell in days], list(range(1, (following - start).days + 1)))
                self.assertEqual(month["next_month"], following)
                self.assertEqual(days[0]["date"], start)
                self.assertTrue(all(len(week) == 7 for week in month["weeks"]))

    def test_bs_range_boundaries_have_no_invalid_navigation(self):
        self.assertIsNone(calendar_month(nepali_datetime.date.min.to_datetime_date(), "bs")["previous_month"])
        self.assertIsNone(calendar_month(nepali_datetime.date.max.to_datetime_date(), "bs")["next_month"])
        old_date = calendar_month(date(1901, 1, 1), "bs")
        self.assertEqual(old_date["system"], "ad")
        self.assertTrue(old_date["calendar_notice"])

