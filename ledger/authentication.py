from datetime import datetime, timezone
from functools import wraps
from uuid import UUID

from django.conf import settings
from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.shortcuts import redirect
from django.utils import timezone as django_timezone
from django.utils.cache import add_never_cache_headers
from django.utils.crypto import constant_time_compare
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken

from .errors import admin_required
from .models import CustomUser, LoginSession

COOKIE = "teachledger_access"


class EmailBackend(ModelBackend):
    def authenticate(self, request, email=None, password=None):
        if not email or password is None:
            return None

        try:
            user = CustomUser.with_email(email.strip()).get()

        except (CustomUser.DoesNotExist, CustomUser.MultipleObjectsReturned):
            CustomUser().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user

        return None


class JWTAuthenticationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.user = AnonymousUser()
        request.login_session = None

        raw_token = request.COOKIES.get(COOKIE)

        if raw_token:
            self.authenticate(request, raw_token)

        response = self.get_response(request)

        if raw_token or request.user.is_authenticated:
            add_never_cache_headers(response)

        return response

    def authenticate(self, request, raw_token):
        try:
            token = AccessToken(raw_token)
            session_id = UUID(token["sid"])
            user_id = UUID(token["user_id"])
            password_hash = token["auth"]

        except (TokenError, KeyError, ValueError, TypeError, AttributeError):
            return

        session = LoginSession.objects.select_related("user").filter(
            pk=session_id, user_id=user_id, expires_at__gt=django_timezone.now(), user__is_active=True
        ).first()

        if session and constant_time_compare(password_hash, session.user.get_session_auth_hash()):
            request.user = session.user
            request.login_session = session


def set_login_cookie(response, user):
    with transaction.atomic():
        account = CustomUser.objects.select_for_update().filter(pk=user.pk, is_active=True).first()

        if account is None or account.email != user.email or not constant_time_compare(account.password, user.password):
            return redirect("login")

        token = AccessToken.for_user(account)

        account.last_login = django_timezone.now()
        account.save(update_fields=["last_login"])

        LoginSession.objects.filter(user=account, expires_at__lte=account.last_login).delete()

        session = LoginSession.objects.create(user=account, expires_at=datetime.fromtimestamp(token["exp"], tz=timezone.utc))

        token["sid"] = str(session.id)
        token["auth"] = account.get_session_auth_hash()

    response.set_cookie(
        COOKIE, str(token), max_age=int(token.lifetime.total_seconds()),
        secure=not settings.DEBUG, httponly=True, samesite="Lax",
    )

    add_never_cache_headers(response)
    return response


def role_required(*, admin=False):
    def decorator(view):
        @wraps(view)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect("login")

            if admin and not (request.user.is_staff or request.user.is_superuser):
                return admin_required(request)

            return view(request, *args, **kwargs)

        return wrapped

    return decorator
