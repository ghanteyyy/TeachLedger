from io import BytesIO

from django import forms
from django.contrib.auth import authenticate
from django.contrib.auth.forms import UserCreationForm
from django.core.files.base import ContentFile
from django.db import transaction
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import College, CustomUser, Earning, ScheduledClass, SEMESTERS, Subject

EMAIL_IN_USE = "This email address is already in use."


class EmailLoginForm(forms.Form):
    email = forms.EmailField(
        label="Email address", max_length=254,
        widget=forms.EmailInput(attrs={"autocomplete": "username", "autofocus": True}),
    )

    password = forms.CharField(
        strip=False, widget=forms.PasswordInput(attrs={"autocomplete": "current-password"})
    )

    def __init__(self, request, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.request = request
        self.user = None

    def clean(self):
        cleaned = super().clean()
        email, password = cleaned.get("email"), cleaned.get("password")

        if email and password:
            self.user = authenticate(self.request, email=email, password=password)

            if self.user is None:
                raise forms.ValidationError("The email address or password is incorrect.", code="invalid_login")

        return cleaned


class UniqueEmailMixin:
    def clean_email(self):
        email = self.cleaned_data["email"]

        if CustomUser.with_email(email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError(EMAIL_IN_USE, code="duplicate_email")

        return email


class ProfilePhotoField(forms.FileField):
    def __init__(self):
        super().__init__(
            required=False, label="Profile photo",
            widget=forms.ClearableFileInput(attrs={"accept": "image/jpeg,image/png,image/webp"}),
            help_text="Choose a JPEG, PNG, or WebP image up to 4 MB.",
        )

    def clean(self, data, initial=None):
        photo = super().clean(data, initial)

        if not photo:
            return None

        if photo.size > 4 * 1024 * 1024:
            raise forms.ValidationError("Your photo must be 4 MB or smaller.")

        try:
            with Image.open(photo, formats=("JPEG", "PNG", "WEBP")) as image:
                if image.width * image.height > 24_000_000:
                    raise forms.ValidationError("Choose an image smaller than 24 megapixels.")

                oriented = ImageOps.exif_transpose(image)
                oriented.thumbnail((384, 384))

                output = BytesIO()
                oriented.convert("RGB").save(output, format="WEBP", quality=85)

        except (UnidentifiedImageError, OSError, Image.DecompressionBombError, ValueError) as error:
            raise forms.ValidationError("Choose a valid JPEG, PNG, or WebP image.") from error

        return ContentFile(output.getvalue(), name="profile.webp")


class RegistrationForm(UniqueEmailMixin, UserCreationForm):
    first_name = forms.CharField(label="First name", max_length=150)
    last_name = forms.CharField(label="Last name", max_length=150)
    email = forms.EmailField(max_length=254)
    photo = ProfilePhotoField()

    class Meta:
        model = CustomUser
        fields = ["first_name", "last_name", "email", "username", "photo"]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.pop("autofocus", None)


class CollegeForm(forms.ModelForm):
    class Meta:
        model = College
        fields = ["name", "period_rate", "project_rate"]
        labels = {"period_rate": "Default rate per period", "project_rate": "Default rate per project"}
        help_texts = {
            "period_rate": "Optional. Prefills entries paid per period. Existing entries keep their saved rates.",
            "project_rate": "Optional. Prefills entries paid per project. Existing entries keep their saved rates.",
        }

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.instance.owner = owner

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())

        if College.objects.filter(owner=self.instance.owner, name__iexact=name).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("A college with this name already exists.")

        return name


class SubjectForm(forms.ModelForm):
    class Meta:
        model = Subject
        fields = ["academic_year", "semester", "name"]
        labels = {"name": "Subject name"}
        widgets = {"academic_year": forms.TextInput(attrs={"placeholder": "2083/84"})}

    def __init__(self, *args, owner, college=None, **kwargs):
        super().__init__(*args, **kwargs)
        if college is None:
            self.fields["college"] = forms.ModelChoiceField(
                queryset=owner.colleges.all(), empty_label="Select a college",
            )
            self.order_fields(["college", *self.Meta.fields])

    def clean_name(self):
        return " ".join(self.cleaned_data["name"].split())


class ScheduledClassForm(forms.ModelForm):
    weekday_choices = (ScheduledClass.WEEKDAYS[-1], *ScheduledClass.WEEKDAYS[:-1])

    class Meta:
        model = ScheduledClass
        fields = ["college", "academic_year", "semester", "subject", "weekday", "start_time", "end_time"]
        widgets = {
            "academic_year": forms.TextInput(attrs={"placeholder": "YYYY/YY"}),
            "start_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
            "end_time": forms.TimeInput(format="%H:%M", attrs={"type": "time"}),
        }
        help_texts = {"subject": "Add missing subjects from the Subjects page."}

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["college"].queryset = owner.colleges.all()
        self.fields["subject"].queryset = Subject.objects.filter(college__owner=owner)
        self.fields["subject"].empty_label = "Select a subject"
        self.fields["weekday"].choices = self.weekday_choices
        for field in ("start_time", "end_time"):
            self.fields[field].input_formats = ["%H:%M"]

    def clean(self):
        data = super().clean()
        start, end = data.get("start_time"), data.get("end_time")
        if start is not None and end is not None and end <= start:
            self.add_error("end_time", "End time must be after start time.")

        if {"college", "academic_year", "semester", "subject"} <= data.keys():
            subjects = self.fields["subject"].queryset.filter(
                college=data["college"], academic_year=data["academic_year"], semester=data["semester"],
            )
            if data["subject"] is not None:
                if not subjects.filter(pk=data["subject"].pk).exists():
                    self.add_error("subject", "Choose a subject for this college, semester, and academic year.")
            else:
                matches = list(subjects[:2])
                if len(matches) == 1:
                    data["subject"] = matches[0]
                elif matches:
                    self.add_error("subject", "Choose the subject for this class.")

        return data


class AddScheduledClassesForm(ScheduledClassForm):
    weekday = forms.TypedMultipleChoiceField(
        label="Days of the week", widget=forms.CheckboxSelectMultiple, coerce=int,
        error_messages={"required": "Select at least one day."},
    )

    class Meta(ScheduledClassForm.Meta):
        # The checked days create separate rows and are assigned when saving.
        fields = ["college", "academic_year", "semester", "subject", "start_time", "end_time"]

    def clean(self):
        data = super().clean()
        if not self.errors:
            occupied = set(ScheduledClass.objects.filter(
                college=data["college"], academic_year=data["academic_year"], semester=data["semester"],
                start_time=data["start_time"], end_time=data["end_time"], weekday__in=data["weekday"],
            ).values_list("weekday", flat=True))
            if occupied:
                days = ", ".join(label for weekday, label in self.weekday_choices if weekday in occupied)
                self.add_error("weekday", f"This time is already scheduled for this college and semester on {days}.")
        return data

    def save_slots(self):
        slot = {field: self.cleaned_data[field] for field in self.Meta.fields}
        days = set(self.cleaned_data["weekday"])
        return ScheduledClass.objects.bulk_create([
            ScheduledClass(**slot, weekday=day) for day, _ in self.weekday_choices if day in days
        ])


class EarningForm(forms.ModelForm):
    college = forms.ModelChoiceField(
        queryset=College.objects.none(), required=False, empty_label="Add a new college"
    )

    new_college = forms.CharField(max_length=120, required=False, label="New college name")

    class Meta:
        model = Earning
        fields = ["college", "new_college", "academic_year", "semester", "basis", "title", "periods", "period_rate", "note"]
        labels = {"basis": "Earnings basis", "title": "Course or activity", "periods": "Quantity", "period_rate": "Rate per unit"}
        help_texts = {"academic_year": "Enter a year range such as 2082/83 or 2025/26."}
        widgets = {
            "academic_year": forms.TextInput(attrs={"placeholder": "YYYY/YY"}),
            "title": forms.TextInput(attrs={"placeholder": "For example, Project I"}),
            "note": forms.Textarea(attrs={"rows": 3, "placeholder": "Add a note (optional)"}),
        }

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner

        if not self.instance.pk and owner.academic_year:
            self.initial.setdefault("academic_year", owner.academic_year)

        self.fields["college"].queryset = owner.colleges.all()
        self.fields["semester"].choices = [("", "Select a semester"), *SEMESTERS]
        basis = self.data.get("basis") if self.is_bound else self.instance.basis
        project = basis == Earning.Basis.PROJECT
        self.fields["periods"].label = "Number of projects" if project else "Number of periods"
        self.fields["period_rate"].label = "Rate per project" if project else "Rate per period"
        self.fields["title"].required = project

        if not self.is_bound and project and not self.instance.pk:
            self.initial.pop("period_rate", None)

    def clean(self):
        cleaned = super().clean()

        if cleaned.get("basis") == Earning.Basis.PROJECT and not cleaned.get("title") and "title" not in self.errors:
            self.add_error("title", "Enter the project or activity name, such as Project I.")

        if "college" not in cleaned or cleaned["college"] or "new_college" not in cleaned:
            return cleaned
        name = " ".join(cleaned["new_college"].split())
        cleaned["new_college"] = name

        if not name:
            self.add_error("new_college", "Enter the name of the college.")

        elif self.owner.colleges.filter(name__iexact=name).exists():
            self.add_error("new_college", "This college is already in your list. Select it above.")

        return cleaned

    @transaction.atomic
    def save(self, commit=True):
        if not commit:
            raise ValueError("An earnings entry and its new college must be saved together.")

        if not self.cleaned_data["college"]:
            self.instance.college = College.objects.create(
                owner=self.owner, name=self.cleaned_data["new_college"],
                period_rate=self.instance.period_rate if self.instance.basis == Earning.Basis.PERIOD else None,
                project_rate=self.instance.period_rate if self.instance.basis == Earning.Basis.PROJECT else None,
            )

        return super().save()


class LedgerFilter(forms.Form):
    academic_year = forms.ChoiceField(label="Academic year", required=False)
    semester = forms.TypedChoiceField(
        required=False, coerce=int, choices=[("", "All semesters"), *SEMESTERS]
    )
    college = forms.ModelChoiceField(queryset=College.objects.none(), required=False, empty_label="All colleges")

    def __init__(self, *args, owner, **kwargs):
        super().__init__(*args, **kwargs)
        years = Earning.objects.filter(college__owner=owner).order_by("-academic_year").values_list(
            "academic_year", flat=True
        ).distinct()

        self.fields["academic_year"].choices = [("", "All years"), *((year, year) for year in years)]
        self.fields["college"].queryset = owner.colleges.all()

    def apply(self, entries):
        if not self.is_valid():
            return entries.none()

        return entries.filter(**{key: value for key, value in self.cleaned_data.items() if value})


class ProfileForm(UniqueEmailMixin, forms.ModelForm):
    email = forms.EmailField(max_length=254, help_text="Use this email address to sign in.")
    photo = ProfilePhotoField()

    class Meta:
        model = CustomUser
        fields = ["first_name", "last_name", "email", "photo"]
