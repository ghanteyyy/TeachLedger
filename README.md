# TeachLedger

![TeachLedger homepage with an example semester earnings summary](static/images/Readme.png)

<br>

TeachLedger tracks teaching earnings by college and semester. A teacher records the number of periods taught and the rate per period. Enter the academic year as a range such as `2082/83` or `2025/26` and select the semester to identify the reporting term.

Teachers can create colleges, edit their default rates, and edit teaching entries. The default rate prefills new entries for a college. Each saved entry has its own rate, so historical totals are preserved when a college's default changes.

For project earnings, choose **Per project**, enter an activity such as **Project I**, and record the number of projects and rate per project. Project earnings contribute to the college's semester total. Reports show project counts separately from teaching periods.

Open **Calendar** to set an active academic year and record daily classes. Select a date, college, and semester, then enter the class count and rate. One class uses one period rate. The total updates as you type. Saving updates the calendar and semester earnings. Edit a saved day's count, or set it to zero to remove that record. Change the active year manually when the next academic year begins. Use the year selector to view earlier years. The active year also prefills the regular earnings form.

Switch between **AD calendar** and **BS calendar** to view the same records in either calendar. The BS view uses Nepali months and supports 1975 to 2100 BS. The browser remembers your selected calendar. Academic-year labels are managed separately.

For a day with several teaching assignments, use **Add** in the class card to create another entry. Review entries with **Previous** and **Next**, then choose **Save all classes** to save new entries and edits together. Each college and semester has its own daily count and rate. If you taught that semester more than once at the same college, use its total class count for the day.

## Run locally

You'll need Python 3.11 or newer and PostgreSQL. The commands below use Docker Compose to start PostgreSQL. Run them from the project folder in PowerShell.

```bash
python -m venv .venv
python -m pip install -r requirements.txt

copy .env.example .env

docker compose up -d db

python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

If you're using an existing PostgreSQL server, create a database and an application user that owns it, then enter its connection details in `.env` and skip the Docker command. Keep your `.env` file private. The development currency defaults to NPR. Set `LEDGER_CURRENCY` before recording earnings if you use a different currency. TeachLedger uses one currency per installation.

## Accounts and data

- Teachers can access their own entries, colleges, and profile. The Earnings page shows totals grouped by college, academic year, and semester.
- Admins can view aggregate usage counts and search, activate, or deactivate teacher accounts. Deactivation revokes the teacher's current sign-ins.
- The app uses signed JWTs in HTTP-only cookies with an eight-hour session. POST forms use Django's CSRF protection, and signing out revokes the current session.
- Profile photos are stored under `media/<user-uuid-hex>/Profile/` and served through the signed-in user's profile route.

## Run tests

Run `python manage.py test` with the PostgreSQL server available. The configured database user needs permission to create a temporary test database.

For a deployment, set `DJANGO_DEBUG=0`, set a strong `DJANGO_SECRET_KEY`, configure `DJANGO_ALLOWED_HOSTS`, serve the app over HTTPS, and collect static assets with `python manage.py collectstatic`.

