from django.shortcuts import render


def render_error(request, status, title, message, destination="index", action="Back to homepage"):
    return render(request, "error.html", {
        "error_code": status,
        "error_title": title,
        "error_message": message,
        "error_destination": destination,
        "error_action": action,
    }, status=status)


def bad_request(request, exception):
    return render_error(request, 400, "Invalid request", "Check the address or go back and submit the form again.")


def forbidden(request, exception):
    return render_error(request, 403, "Access denied", "Your account does not have permission to open this page.")


def admin_required(request):
    return render_error(
        request, 403, "Access denied", "This page requires an administrator account.",
        destination="dashboard", action="Back to overview",
    )


def csrf_failure(request, reason=""):
    return render_error(
        request, 403, "Request could not be verified", "Return to the form, refresh the page, and try again."
    )


def not_found(request, exception):
    return render_error(request, 404, "Page not found", "Check the address or return to the TeachLedger homepage.")


def server_error(request):
    return render_error(request, 500, "Something went wrong", "TeachLedger hit an error. Please try again shortly.")
