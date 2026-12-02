from django.urls import path

from ledger import calendar_views, timetable_views, views

handler400 = "ledger.errors.bad_request"
handler403 = "ledger.errors.forbidden"
handler404 = "ledger.errors.not_found"
handler500 = "ledger.errors.server_error"

urlpatterns = [
    path("", views.index, name="index"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("calendar/", calendar_views.calendar_page, name="calendar"),
    path("calendar/colleges/<int:pk>/paid/", calendar_views.mark_college_paid, name="mark_college_paid"),
    path("calendar/colleges/<int:pk>/semesters/<int:semester>/paid/", calendar_views.mark_college_paid, name="mark_semester_paid"),
    path("timetable/", timetable_views.timetable, name="timetable"),
    path("timetable/<int:pk>/edit/", timetable_views.timetable, name="timetable_edit"),
    path("academic-year/", calendar_views.set_academic_year, name="set_academic_year"),
    path("login/", views.sign_in, name="login"),
    path("register/", views.register, name="register"),
    path("logout/", views.sign_out, name="logout"),
    path("earnings/", views.earnings, name="earnings"),
    path("earnings/new/", views.edit_earning, name="earning_create"),
    path("earnings/<int:pk>/edit/", views.edit_earning, name="earning_edit"),
    path("colleges/", views.colleges, name="colleges"),
    path("colleges/new/", views.edit_college, name="college_create"),
    path("colleges/<int:pk>/edit/", views.edit_college, name="college_edit"),
    path("colleges/<int:pk>/subjects/", views.subjects, name="college_subjects"),
    path("subjects/", views.subjects, name="subjects"),
    path("profile/", views.profile, name="profile"),
    path("profile/photo/", views.profile_photo, name="profile_photo"),
    path("admin/", views.admin_dashboard, name="admin_dashboard"),
    path("admin/users/", views.admin_users, name="admin_users"),
    path("admin/users/<uuid:pk>/status/", views.admin_user_status, name="admin_user_status"),
]

