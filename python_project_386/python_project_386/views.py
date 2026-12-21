"""Views: HTML calendar UI + JSON API (no DRF)."""

import json
from datetime import date, datetime
from functools import wraps

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.http import HttpResponse, HttpResponseForbidden, JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt, ensure_csrf_cookie

from .calendar_store import (
    MOSCOW_TZ,
    OWNER_ID,
    OWNERS,
    WINDOW_DAYS,
    build_slots_for_date,
    cancel_booking,
    create_booking,
    create_event_type,
    find_bookings_by_tokens,
    get_booking,
    get_event_type,
    get_owner,
    is_valid_guest_token,
    issue_guest_token,
    list_bookings,
    list_event_types,
    parse_moscow_dt,
)
from .owner_auth import ensure_owner_user


def _as_int(value):
    """Accept only JSON integers; bool and float are not int32 per contract."""
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value


def api_methods(*methods):
    """Allow only the given HTTP methods, answering others with the Error envelope."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.method not in methods:
                response = JsonResponse({"error": "method not allowed"}, status=405)
                response["Allow"] = ", ".join(methods)
                return response
            return view(request, *args, **kwargs)

        return wrapper

    return decorator


def _is_owner_user(user):
    return user.is_authenticated and user.get_username() == settings.OWNER_USERNAME


def _is_owner_request(request):
    return _is_owner_user(request.user)


def _dummy_view(request):
    return HttpResponse()


def _enforce_csrf(request):
    """Run Django CSRF verification for views exempted so anonymous calls get 401 first."""
    middleware = CsrfViewMiddleware(_dummy_view)
    return middleware.process_view(request, _dummy_view, (), {})


def csrf_failure(request, reason=""):
    """Return JSON Error for API CSRF failures; HTML 403 for other endpoints."""
    if request.path.startswith("/api/"):
        return JsonResponse({"error": "CSRF verification failed"}, status=403)
    return HttpResponseForbidden("CSRF verification failed")


@api_methods("GET")
@ensure_csrf_cookie
def index(request):
    """Serve the guest frontend shell; all data comes from the JSON API."""
    return render(request, "index.html")


@api_methods("GET")
@login_required
@ensure_csrf_cookie
def owner_page(request):
    """Serve the owner frontend shell (requires owner session); data comes from the JSON API."""
    return render(request, "owner.html")


@ensure_csrf_cookie
@api_methods("GET", "POST")
def owner_login(request):
    """Owner login form (GET) and Django session login (POST, CSRF-protected)."""
    error = None
    if request.method == "POST":
        ensure_owner_user()
        username = request.POST.get("username", "")
        password = request.POST.get("password", "")
        user = authenticate(request, username=username, password=password)
        if user is not None and _is_owner_user(user):
            login(request, user)
            return redirect("owner")
        error = "Неверный логин или пароль"
    return render(request, "owner_login.html", {"error": error})


@api_methods("POST")
def owner_logout(request):
    """End the owner session (POST with CSRF only)."""
    logout(request)
    return redirect("owner-login")


@api_methods("GET")
def api_owners(request):
    return JsonResponse(OWNERS, safe=False)


@csrf_exempt
@api_methods("GET", "POST")
def api_event_types(request):
    """GET -> public list, POST -> owner-only create with CSRF (ADR-0009)."""
    if request.method == "POST":
        return api_event_types_create(request)
    owner_id = request.GET.get("owner_id")
    items = list_event_types()
    if owner_id is not None:
        try:
            oid = int(owner_id)
        except ValueError:
            return JsonResponse({"error": "invalid owner_id"}, status=400)
        items = list_event_types(oid)
    return JsonResponse(items, safe=False)


def api_event_types_create(request):
    if not _is_owner_request(request):
        return JsonResponse({"error": "owner authentication required"}, status=401)
    csrf_error = _enforce_csrf(request)
    if csrf_error is not None:
        return csrf_error
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "invalid JSON"}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "invalid JSON body"}, status=400)
    owner_id = _as_int(payload.get("owner_id"))
    duration_minutes = _as_int(payload.get("duration_minutes"))
    title = payload.get("title")
    description = payload.get("description")
    if owner_id is None:
        return JsonResponse({"error": "owner_id required"}, status=400)
    if owner_id != OWNER_ID:
        return JsonResponse({"error": "forbidden"}, status=403)
    if not isinstance(title, str):
        return JsonResponse({"error": "title required"}, status=400)
    if duration_minutes is None:
        return JsonResponse({"error": "duration_minutes must be 30"}, status=400)
    if description is not None and not isinstance(description, str):
        return JsonResponse({"error": "description must be a string"}, status=400)
    event_type, err, status = create_event_type(
        owner_id=owner_id,
        title=title,
        description=description,
        duration_minutes=duration_minutes,
    )
    if err:
        return JsonResponse({"error": err}, status=status)
    return JsonResponse(event_type, status=201)


@api_methods("GET")
def api_slots(request):
    try:
        owner_id = int(request.GET.get("owner_id", ""))
    except ValueError:
        return JsonResponse({"error": "owner_id required"}, status=400)
    event_type_raw = request.GET.get("event_type_id")
    event_type_id = None
    if event_type_raw is not None:
        try:
            event_type_id = int(event_type_raw)
        except ValueError:
            return JsonResponse({"error": "invalid event_type_id"}, status=400)
        event = get_event_type(event_type_id)
        if event is None or event["owner_id"] != owner_id:
            return JsonResponse({"error": "unknown event type for owner"}, status=400)
    elif get_owner(owner_id) is None:
        return JsonResponse({"error": "unknown owner_id"}, status=400)
    date_str = request.GET.get("date", "")
    try:
        day_date = date.fromisoformat(date_str)
    except ValueError:
        return JsonResponse({"error": "invalid date, use YYYY-MM-DD"}, status=400)
    today = timezone.now().astimezone(MOSCOW_TZ)
    delta = (day_date - today.date()).days
    if delta < 0 or delta > WINDOW_DAYS:
        return JsonResponse({"error": "date outside 14-day window"}, status=400)
    day = datetime(day_date.year, day_date.month, day_date.day, tzinfo=MOSCOW_TZ)
    return JsonResponse(build_slots_for_date(owner_id, day, today), safe=False)


def api_bookings_list(request):
    if not _is_owner_request(request):
        return JsonResponse({"error": "owner authentication required"}, status=401)
    owner_id = request.GET.get("owner_id")
    if owner_id is None:
        oid = OWNER_ID
    else:
        try:
            oid = int(owner_id)
        except ValueError:
            return JsonResponse({"error": "invalid owner_id"}, status=400)
        if oid != OWNER_ID:
            return JsonResponse({"error": "forbidden"}, status=403)
    return JsonResponse(list_bookings(oid), safe=False)


@csrf_exempt
@api_methods("GET", "POST")
def api_bookings(request):
    """GET /api/bookings/ -> owner list, POST /api/bookings/ -> public create."""
    if request.method == "GET":
        return api_bookings_list(request)
    return api_bookings_create(request)


def api_bookings_create(request):
    try:
        payload = json.loads(request.body.decode("utf-8") or "{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "invalid JSON"}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "invalid JSON body"}, status=400)
    event_type_id = _as_int(payload.get("event_type_id"))
    owner_id = _as_int(payload.get("owner_id"))
    if "event_type_id" in payload and event_type_id is None:
        return JsonResponse({"error": "invalid event_type_id"}, status=400)
    if "owner_id" in payload and owner_id is None:
        return JsonResponse({"error": "invalid owner_id"}, status=400)
    custom_event_type = payload.get("customEventType")
    if custom_event_type is not None:
        if not isinstance(custom_event_type, dict):
            return JsonResponse({"error": "customEventType must be an object"}, status=400)
        title = custom_event_type.get("title")
        description = custom_event_type.get("description")
        if not isinstance(title, str) or not title.strip():
            return JsonResponse({"error": "customEventType.title required"}, status=400)
        if description is not None and not isinstance(description, str):
            return JsonResponse({"error": "customEventType.description must be a string"}, status=400)
    slot_raw = payload.get("slotStartAt", "")
    slot_start = parse_moscow_dt(slot_raw) if isinstance(slot_raw, str) else None
    if slot_start is None:
        return JsonResponse({"error": "invalid slotStartAt"}, status=400)
    guest_name = payload.get("guestName")
    guest_email = payload.get("guestEmail")
    topic = payload.get("conversationTopic")
    if "conversationTopic" in payload and not isinstance(topic, str):
        return JsonResponse({"error": "conversationTopic must be a string"}, status=400)
    if not isinstance(guest_name, str) or not isinstance(guest_email, str):
        return JsonResponse({"error": "guestName/guestEmail required"}, status=400)
    booking, err, status = create_booking(
        slot_start=slot_start,
        guest_name=guest_name,
        guest_email=guest_email,
        now=timezone.now().astimezone(MOSCOW_TZ),
        event_type_id=event_type_id,
        owner_id=owner_id,
        custom_event_type=custom_event_type,
        conversation_topic=topic,
    )
    if err:
        return JsonResponse({"error": err}, status=status)
    payload = dict(booking)
    payload["guestToken"] = issue_guest_token(booking["id"])
    return JsonResponse(payload, status=201)


@csrf_exempt
@api_methods("POST")
def api_bookings_my(request):
    """Guest 'my bookings': return only Bookings whose presented tokens are valid."""
    try:
        raw = request.body.decode("utf-8")
        payload = json.loads(raw) if raw.strip() else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "invalid JSON"}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "invalid JSON body"}, status=400)
    tokens = payload.get("guestTokens", [])
    if tokens is None:
        tokens = []
    if not isinstance(tokens, list) or any(not isinstance(token, str) for token in tokens):
        return JsonResponse({"error": "guestTokens must be a list of strings"}, status=400)
    return JsonResponse(find_bookings_by_tokens(tokens), safe=False)


@csrf_exempt
@api_methods("POST")
def api_booking_cancel(request, booking_id: str):
    """Cancel only for the guest holding this Booking's token or its owner session."""
    try:
        bid = int(booking_id)
    except ValueError:
        return JsonResponse({"error": "not found"}, status=404)
    booking = get_booking(bid)
    if booking is None:
        return JsonResponse({"error": "not found"}, status=404)
    try:
        raw = request.body.decode("utf-8")
    except UnicodeDecodeError:
        return JsonResponse({"error": "invalid JSON"}, status=400)
    if raw.strip() and request.content_type == "application/json":
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            return JsonResponse({"error": "invalid JSON"}, status=400)
    else:
        payload = {}
    if not isinstance(payload, dict):
        return JsonResponse({"error": "invalid JSON body"}, status=400)
    token = payload.get("guestToken")
    if token is not None and not isinstance(token, str):
        return JsonResponse({"error": "guestToken must be a string"}, status=400)
    owner_session = _is_owner_request(request)
    if owner_session:
        csrf_error = _enforce_csrf(request)
        if csrf_error is not None:
            return csrf_error
    owner_authorized = owner_session and booking["owner_id"] == OWNER_ID
    token_authorized = token is not None and is_valid_guest_token(bid, token)
    if not owner_authorized and not token_authorized:
        return JsonResponse({"error": "Можно отменять только свои записи"}, status=403)
    booking, err, status = cancel_booking(bid, timezone.now().astimezone(MOSCOW_TZ))
    if err:
        return JsonResponse({"error": err}, status=status)
    return JsonResponse(booking)
