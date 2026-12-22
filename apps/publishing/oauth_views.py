from django.http import HttpResponse, HttpResponseBadRequest
from django.shortcuts import redirect
from django.views.decorators.http import require_GET

from apps.publishing.x_oauth_flow import finish_x_oauth


@require_GET
def x_oauth_callback(request):
    error = request.GET.get("error")
    if error:
        description = request.GET.get("error_description") or error
        return HttpResponseBadRequest(f"X authorization failed: {description}")
    state = request.GET.get("state") or ""
    code = request.GET.get("code") or ""
    if not state or not code:
        return HttpResponseBadRequest("X callback is missing state or code.")
    try:
        account = finish_x_oauth(state=state, code=code)
    except ValueError as exc:
        return HttpResponseBadRequest(str(exc))
    except Exception as exe:
        print(exe)
        return HttpResponseBadRequest("X token exchange failed.")
    if request.GET.get("next"):
        return redirect(request.GET["next"])
    return HttpResponse(
        f"Connected X account {account.account_key}. You can close this tab and return to the dashboard.",
        content_type="text/plain",
    )
