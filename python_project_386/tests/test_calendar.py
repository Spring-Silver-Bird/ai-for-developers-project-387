import json
from datetime import datetime, timedelta

import pytest
from django.conf import settings
from django.contrib.staticfiles import finders
from django.test import Client
from django.utils import timezone
from python_project_386.calendar_store import (
    MOSCOW_TZ,
    find_bookings_by_tokens,
    get_booking,
    reset_store,
    validate_slot_start,
)
from python_project_386.guest_token import parse_guest_token
from python_project_386.owner_auth import ensure_owner_user

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def clean_store():
    reset_store()
    yield
    reset_store()


def login_owner(client):
    client.force_login(ensure_owner_user())


def csrf_login_owner():
    csrf_client = Client(enforce_csrf_checks=True)
    form = csrf_client.get("/owner/login/")
    assert form.status_code == 200
    token = csrf_client.cookies["csrftoken"].value
    response = csrf_client.post(
        "/owner/login/",
        data={
            "username": settings.OWNER_USERNAME,
            "password": settings.OWNER_PASSWORD,
            "csrfmiddlewaretoken": token,
        },
    )
    assert response.status_code == 302
    return csrf_client


def csrf_token(client):
    return client.cookies["csrftoken"].value


def moscow_now():
    return timezone.now().astimezone(MOSCOW_TZ)


def slot_iso(days_ahead=1, hour=10, minute=0):
    day = (moscow_now() + timedelta(days=days_ahead)).date()
    dt = moscow_now().replace(
        year=day.year,
        month=day.month,
        day=day.day,
        hour=hour,
        minute=minute,
        second=0,
        microsecond=0,
    )
    return dt.isoformat()


def book(client, **over):
    payload = {
        "event_type_id": 1,
        "slotStartAt": slot_iso(),
        "guestName": "Гость",
        "guestEmail": "guest@example.com",
    }
    payload.update(over)
    return client.post(
        "/api/bookings/",
        data=json.dumps(payload),
        content_type="application/json",
    )


def cancel(client, booking, guest_token=None, **headers):
    body = {}
    if guest_token is None:
        guest_token = booking.get("guestToken")
    if guest_token is not None:
        body["guestToken"] = guest_token
    return client.post(
        f"/api/bookings/{booking['id']}/cancel/",
        data=json.dumps(body),
        content_type="application/json",
        **headers,
    )


def create_type(client, **over):
    payload = {
        "owner_id": 1,
        "title": "Знакомство",
        "description": "Первая встреча",
        "duration_minutes": 30,
    }
    payload.update(over)
    return client.post(
        "/api/event-types/",
        data=json.dumps(payload),
        content_type="application/json",
    )


def book_custom(client, **over):
    payload = {
        "owner_id": 1,
        "customEventType": {
            "title": "  Свой звонок  ",
            "description": "Обсудить проект",
        },
        "slotStartAt": slot_iso(),
        "guestName": "Гость",
        "guestEmail": "guest@example.com",
    }
    payload.update(over)
    return client.post(
        "/api/bookings/",
        data=json.dumps(payload),
        content_type="application/json",
    )


@pytest.mark.parametrize("create", [book, book_custom])
def test_conversation_topic_survives_booking_responses(client, create):
    response = create(client, conversationTopic="  Обсудить проект  ")
    assert response.status_code == 201
    booking = response.json()
    assert booking["conversationTopic"] == "Обсудить проект"
    mine = client.post(
        "/api/bookings/my/",
        data=json.dumps({"guestTokens": [booking["guestToken"]]}),
        content_type="application/json",
    )
    assert mine.json()[0]["conversationTopic"] == "Обсудить проект"
    login_owner(client)
    assert client.get("/api/bookings/").json()[0]["conversationTopic"] == "Обсудить проект"
    assert cancel(client, booking).json()["conversationTopic"] == "Обсудить проект"


@pytest.mark.parametrize("topic", [None, 42, True, [], {}])
def test_booking_rejects_non_string_conversation_topic(client, topic):
    assert book(client, conversationTopic=topic).status_code == 400


@pytest.mark.parametrize("extra", [{}, {"conversationTopic": "  "}])
def test_booking_omits_empty_conversation_topic(client, extra):
    response = book(client, **extra)
    assert response.status_code == 201
    assert "conversationTopic" not in response.json()


def test_index_renders_frontend_shell_without_seed_data(client):
    r = client.get("/")
    assert r.status_code == 200
    content = r.content.decode()
    assert "Календарь звонков" in content
    assert "calendar-sdk" in content  # фронтенд пользуется сгенерированным SDK
    assert "app.js" in content
    assert 'href="/owner/"' in content
    # UI даёт выбрать владельца/тип/дату/слот, забронировать и увидеть свои записи.
    for element_id in (
        "owner",
        "etype",
        "customTypeFields",
        "customEventTypeTitle",
        "customEventTypeDescription",
        "date",
        "slots",
        "book",
        "guestName",
        "guestEmail",
        "my",
        "msg",
    ):
        assert f'id="{element_id}"' in content
    # Данные приходят только из API, сервер их в HTML не встраивает.
    assert "Алекс" not in content
    assert "alex@example.com" not in content
    assert "Звонок 30 минут" not in content


def test_owner_page_renders_shell_without_seed_data(client):
    login_owner(client)
    r = client.get("/owner/")
    assert r.status_code == 200
    content = r.content.decode()
    assert "Календарь звонков" in content
    assert "calendar-sdk" in content
    assert "owner.js" in content
    assert 'href="/"' in content
    assert '<option value="30">' in content
    assert 'action="/owner/logout/"' in content
    assert "Выйти" in content
    for element_id in (
        "owner",
        "ownerTypes",
        "createType",
        "eventTypeTitle",
        "eventTypeDescription",
        "eventTypeDuration",
        "ownerBookings",
        "msg",
    ):
        assert f'id="{element_id}"' in content
    assert "Алекс" not in content
    assert "alex@example.com" not in content
    assert "Звонок 30 минут" not in content


def test_pages_are_served_as_html(client):
    r = client.get("/")
    assert r.status_code == 200
    assert r["Content-Type"].startswith("text/html")
    login_owner(client)
    r = client.get("/owner/")
    assert r.status_code == 200
    assert r["Content-Type"].startswith("text/html")


def test_pages_only_allow_get(client):
    for url in ("/", "/owner/"):
        r = client.post(url)
        assert r.status_code == 405
        assert set(r.json()) == {"error"}


def test_frontend_assets_are_discoverable():
    for asset in ("app.js", "owner.js", "common.js", "app.css"):
        assert finders.find(asset) is not None


def test_sdk_bundle_exposes_calendar_operations():
    path = finders.find("js/calendar-sdk.js")
    assert path is not None
    with open(path, encoding="utf-8") as bundle_file:
        bundle = bundle_file.read()
    operations = (
        "ownersList",
        "eventTypesList",
        "eventTypesCreate",
        "slotsList",
        "bookingsCreate",
        "bookingsCancel",
    )
    for operation in operations:
        assert operation in bundle


def test_frontend_app_wires_sdk_operations():
    path = finders.find("app.js")
    assert path is not None
    with open(path, encoding="utf-8") as app_file:
        script = app_file.read()
    operations = (
        "ownersList",
        "eventTypesList",
        "slotsList",
        "bookingsCreate",
        "bookingsCancel",
    )
    for operation in operations:
        assert operation in script
    assert "fetch(" not in script
    assert "XMLHttpRequest" not in script


def test_frontend_owner_wires_sdk_operations():
    path = finders.find("owner.js")
    assert path is not None
    with open(path, encoding="utf-8") as app_file:
        script = app_file.read()
    operations = (
        "ownersList",
        "eventTypesList",
        "eventTypesCreate",
        "bookingsList",
        "bookingsCancel",
    )
    for operation in operations:
        assert operation in script
    assert "fetch(" not in script
    assert "XMLHttpRequest" not in script


def test_frontend_owner_scenario_fields():
    path = finders.find("owner.js")
    assert path is not None
    with open(path, encoding="utf-8") as app_file:
        script = app_file.read()
    for fragment in (
        "eventType.title",
        "eventType.description",
        "eventType.duration_minutes",
        'Number($("eventTypeDuration").value)',
        "booking.guestName",
        "booking.guestEmail",
        "booking.slotStartAt",
        "booking.eventTypeTitle",
        "eventTypeTitle(booking.event_type_id)",
        "statusLabel(booking.status)",
        "подтверждена",
        "Записей пока нет",
    ):
        assert fragment in script, fragment


def test_frontend_owner_sends_csrf_header():
    path = finders.find("owner.js")
    assert path is not None
    with open(path, encoding="utf-8") as app_file:
        script = app_file.read()
    for fragment in ("csrftoken", '"X-CSRFToken"', "headers:", "bookingsCancel"):
        assert fragment in script, fragment


def test_frontend_guest_shows_conflict_message():
    path = finders.find("app.js")
    assert path is not None
    with open(path, encoding="utf-8") as app_file:
        script = app_file.read()
    assert '"slot already booked": "слот уже занят"' in script
    assert '"Ошибка: "' in script


def test_frontend_guest_wires_custom_event_type():
    path = finders.find("app.js")
    assert path is not None
    with open(path, encoding="utf-8") as app_file:
        script = app_file.read()
    for fragment in (
        'CUSTOM_TYPE = "custom"',
        "customTypeFields.hidden",
        "customEventTypeTitle",
        "customEventType",
        "Свой вариант",
    ):
        assert fragment in script, fragment


def test_frontend_reports_booking_success_after_reloading_slots():
    path = finders.find("app.js")
    assert path is not None
    with open(path, encoding="utf-8") as app_file:
        script = app_file.read()
    submit = script.split("form.onsubmit", 1)[1]
    assert "Запись №" in submit
    assert submit.index("Готово!") > submit.index("await loadSlots()")


def test_owners_and_event_types(client):
    assert client.get("/api/owners/").status_code == 200
    r = client.get("/api/event-types/?owner_id=1")
    assert r.status_code == 200
    assert r.json()[0]["duration_minutes"] == 30


def test_timestamps_are_utc(client):
    today = moscow_now().date().isoformat()
    slots = client.get(f"/api/slots/?owner_id=1&event_type_id=1&date={today}").json()
    assert all(s["startAt"].endswith("Z") and s["endAt"].endswith("Z") for s in slots)
    assert book(client).json()["slotStartAt"].endswith("Z")


def test_create_event_type_for_owner(client):
    login_owner(client)
    r = create_type(client, title="  Консультация  ")
    assert r.status_code == 201
    created = r.json()
    assert created == {
        "id": 2,
        "owner_id": 1,
        "title": "Консультация",
        "description": "Первая встреча",
        "duration_minutes": 30,
    }
    listed = client.get("/api/event-types/?owner_id=1").json()
    assert listed[-1] == created
    assert client.get("/api/event-types/?owner_id=2").json() == []


@pytest.mark.parametrize(
    "payload",
    [
        {"owner_id": 1, "title": "   ", "duration_minutes": 30},
        {"owner_id": 1, "duration_minutes": 30},
        {"owner_id": 1, "title": "Сорок пять", "duration_minutes": 45},
        {"owner_id": 1, "title": "Дробная длительность", "duration_minutes": 30.0},
        {"owner_id": 1, "title": 123, "duration_minutes": 30},
        {"owner_id": 1, "title": "Плохое описание", "description": 123, "duration_minutes": 30},
        {"owner_id": True, "title": "Bool вместо id", "duration_minutes": 30},
    ],
)
def test_create_event_type_rejects_invalid_payload(client, payload):
    login_owner(client)
    r = client.post("/api/event-types/", data=json.dumps(payload), content_type="application/json")
    assert r.status_code == 400
    assert set(r.json()) == {"error"}
    assert len(client.get("/api/event-types/?owner_id=1").json()) == 1


def test_create_event_type_rejects_non_object_json(client):
    login_owner(client)
    r = client.post("/api/event-types/", data=json.dumps([1, 2]), content_type="application/json")
    assert r.status_code == 400
    assert set(r.json()) == {"error"}


@pytest.mark.parametrize("event_type_id", [1.5, True, "1"])
def test_booking_requires_integer_event_type(client, event_type_id):
    r = book(client, event_type_id=event_type_id)
    assert r.status_code == 400
    assert set(r.json()) == {"error"}


def test_slots_require_14d_window(client):
    today = moscow_now().date().isoformat()
    r = client.get(f"/api/slots/?owner_id=1&event_type_id=1&date={today}")
    assert r.status_code == 200
    assert len(r.json()) == 18  # 9:00-18:00 по 30 мин
    far = (moscow_now().date() + timedelta(days=30)).isoformat()
    r = client.get(f"/api/slots/?owner_id=1&event_type_id=1&date={far}")
    assert r.status_code == 400


def test_booking_ok_then_conflict(client):
    assert book(client).status_code == 201
    r = book(client)
    assert r.status_code == 409
    assert set(r.json()) == {"error"}


def test_booking_rejects_bad_grid(client):
    r = book(client, slotStartAt=slot_iso(minute=15))
    assert r.status_code == 400


def test_booking_rejects_outside_window(client):
    far = (moscow_now() + timedelta(days=30)).replace(hour=10, minute=0, second=0, microsecond=0).isoformat()
    assert book(client, slotStartAt=far).status_code == 400


def test_booking_rejects_bad_email(client):
    assert book(client, guestEmail="not-an-email").status_code == 400


def test_cancel_frees_slot(client):
    booking = book(client).json()
    assert cancel(client, booking).status_code == 200
    # повторная бронь того же слота после отмены — ок
    assert book(client).status_code == 201


def test_slots_mark_past_today_as_taken(client):
    now = moscow_now()
    today = now.date().isoformat()
    r = client.get(f"/api/slots/?owner_id=1&event_type_id=1&date={today}")
    assert r.status_code == 200
    assert len(r.json()) == 18
    for s in r.json():
        start = datetime.fromisoformat(s["startAt"])
        if start <= now:
            assert s["isAvailable"] is False


def test_booking_window_is_calendar_days():
    now = moscow_now()
    edge = (now + timedelta(days=14)).replace(hour=10, minute=0, second=0, microsecond=0)
    assert validate_slot_start(edge, now) is None
    far = (now + timedelta(days=15)).replace(hour=10, minute=0, second=0, microsecond=0)
    assert validate_slot_start(far, now) is not None
    base = now - timedelta(hours=2)
    past = base.replace(minute=0 if base.minute < 30 else 30, second=0, microsecond=0)
    assert validate_slot_start(past, now) is not None


def test_booking_window_http(client):
    assert book(client, slotStartAt=slot_iso(days_ahead=14, hour=10)).status_code == 201
    assert book(client, slotStartAt=slot_iso(days_ahead=15, hour=11)).status_code == 400
    assert book(client, slotStartAt=slot_iso(days_ahead=-1)).status_code == 400


def test_booking_accepts_naive_moscow_datetime(client):
    naive = slot_iso(days_ahead=2).split("+")[0]
    assert "Z" not in naive
    assert book(client, slotStartAt=naive).status_code == 201


def test_cancel_unknown_returns_404(client):
    r = client.post("/api/bookings/999/cancel/")
    assert r.status_code == 404
    assert set(r.json()) == {"error"}


@pytest.mark.parametrize("booking_id", ["-1", "not-an-int"])
def test_cancel_malformed_id_returns_error_envelope(client, booking_id):
    r = client.post(f"/api/bookings/{booking_id}/cancel/")
    assert r.status_code == 404
    assert set(r.json()) == {"error"}


def test_cancel_is_idempotent(client):
    booking = book(client).json()
    first = cancel(client, booking)
    second = cancel(client, booking)
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["status"] == "cancelled"
    assert second.json()["status"] == "cancelled"


def test_cancel_foreign_booking_forbidden(client):
    booking = book(client).json()
    stranger = Client()
    r = stranger.post(f"/api/bookings/{booking['id']}/cancel/")
    assert r.status_code == 403
    assert r.json() == {"error": "Можно отменять только свои записи"}
    login_owner(client)
    assert client.get("/api/bookings/?owner_id=1").json()[0]["status"] == "confirmed"


def test_cancel_with_foreign_or_tampered_token_forbidden(client):
    mine = book(client).json()
    other = book(client, slotStartAt=slot_iso(days_ahead=1, hour=11)).json()
    raw_id, nonce, signature = mine["guestToken"].split(".")
    forged = f"{raw_id}.{nonce}.{'0' * len(signature)}"
    for token in (other["guestToken"], forged, "not-a-token"):
        r = cancel(client, mine, guest_token=token)
        assert r.status_code == 403, token
        assert r.json() == {"error": "Можно отменять только свои записи"}
    assert get_booking(mine["id"])["status"] == "confirmed"


def test_guest_cancel_by_token_needs_no_csrf():
    guest = Client(enforce_csrf_checks=True)
    booking = book(guest).json()
    r = cancel(guest, booking)
    assert r.status_code == 200
    assert r.json()["status"] == "cancelled"


def test_cancel_past_booking_forbidden(client, monkeypatch):
    booking = book(client, slotStartAt=slot_iso(days_ahead=1, hour=10)).json()
    later = datetime.fromisoformat(booking["slotStartAt"]) + timedelta(hours=1)
    monkeypatch.setattr("python_project_386.views.timezone.now", lambda: later)
    r = cancel(client, booking)
    assert r.status_code == 400
    assert set(r.json()) == {"error"}
    login_owner(client)
    assert client.get("/api/bookings/?owner_id=1").json()[0]["status"] == "confirmed"


def test_owner_cancels_booking_with_session_and_csrf():
    owner = csrf_login_owner()
    booking = book(owner).json()
    r = owner.post(
        f"/api/bookings/{booking['id']}/cancel/",
        HTTP_X_CSRFTOKEN=csrf_token(owner),
    )
    assert r.status_code == 200
    assert r.json()["status"] == "cancelled"


def test_owner_cancel_without_csrf_is_forbidden():
    owner = csrf_login_owner()
    booking = book(owner).json()
    r = owner.post(f"/api/bookings/{booking['id']}/cancel/")
    assert r.status_code == 403
    assert set(r.json()) == {"error"}
    assert owner.get("/api/bookings/?owner_id=1").json()[0]["status"] == "confirmed"


def test_owner_cannot_cancel_foreign_owner_booking():
    owner = csrf_login_owner()
    booking = book(owner).json()
    get_booking(booking["id"])["owner_id"] = 2
    r = owner.post(
        f"/api/bookings/{booking['id']}/cancel/",
        HTTP_X_CSRFTOKEN=csrf_token(owner),
    )
    assert r.status_code == 403
    assert r.json() == {"error": "Можно отменять только свои записи"}


def test_bookings_list_includes_cancelled_and_sorted(client):
    later = book(client, slotStartAt=slot_iso(days_ahead=2, hour=12)).json()
    earlier = book(client, slotStartAt=slot_iso(days_ahead=1, hour=10)).json()
    assert cancel(client, earlier).status_code == 200
    login_owner(client)
    items = client.get("/api/bookings/?owner_id=1").json()
    assert [b["id"] for b in items] == [earlier["id"], later["id"]]
    assert [b["status"] for b in items] == ["cancelled", "confirmed"]


def test_list_filters_reject_non_integer_owner(client):
    assert client.get("/api/event-types/?owner_id=abc").status_code == 400
    login_owner(client)
    for url in ("/api/event-types/?owner_id=abc", "/api/bookings/?owner_id=abc"):
        r = client.get(url)
        assert r.status_code == 400, url
        assert set(r.json()) == {"error"}, url


def test_slots_reject_invalid_params(client):
    today = moscow_now().date().isoformat()
    urls = [
        "/api/slots/",
        "/api/slots/?owner_id=1&event_type_id=1",
        f"/api/slots/?owner_id=abc&event_type_id=1&date={today}",
        "/api/slots/?owner_id=1&event_type_id=1&date=not-a-date",
        f"/api/slots/?owner_id=1&event_type_id=999&date={today}",
        f"/api/slots/?owner_id=2&event_type_id=1&date={today}",
    ]
    for url in urls:
        r = client.get(url)
        assert r.status_code == 400, url
        assert set(r.json()) == {"error"}, url


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("post", "/api/owners/"),
        ("put", "/api/event-types/"),
        ("post", "/api/slots/"),
        ("put", "/api/bookings/"),
        ("get", "/api/bookings/1/cancel/"),
    ],
)
def test_wrong_method_returns_error_envelope(client, method, url):
    r = getattr(client, method)(url)
    assert r.status_code == 405
    assert set(r.json()) == {"error"}


def test_guest_happy_path_end_to_end(client):
    owner_id = client.get("/api/owners/").json()[0]["id"]
    event_type_id = client.get(f"/api/event-types/?owner_id={owner_id}").json()[0]["id"]
    day = (moscow_now() + timedelta(days=1)).date().isoformat()
    slots_url = f"/api/slots/?owner_id={owner_id}&event_type_id={event_type_id}&date={day}"
    chosen = next(s for s in client.get(slots_url).json() if s["isAvailable"])["startAt"]

    created = book(client, event_type_id=event_type_id, slotStartAt=chosen)
    assert created.status_code == 201
    booking = created.json()
    assert booking["status"] == "confirmed"

    after_booking = {s["startAt"]: s for s in client.get(slots_url).json()}
    assert after_booking[chosen]["isAvailable"] is False
    assert book(client, event_type_id=event_type_id, slotStartAt=chosen).status_code == 409
    login_owner(client)
    assert [b["id"] for b in client.get(f"/api/bookings/?owner_id={owner_id}").json()] == [booking["id"]]

    assert cancel(client, booking).status_code == 200
    after_cancel = {s["startAt"]: s for s in client.get(slots_url).json()}
    assert after_cancel[chosen]["isAvailable"] is True
    assert book(client, event_type_id=event_type_id, slotStartAt=chosen).status_code == 201


def test_slots_available_without_event_type_id(client):
    day = (moscow_now() + timedelta(days=1)).date().isoformat()
    r = client.get(f"/api/slots/?owner_id=1&date={day}")
    assert r.status_code == 200
    assert len(r.json()) == 18
    assert client.get(f"/api/slots/?owner_id=999&date={day}").status_code == 400


def test_guest_books_custom_event_type(client):
    created = book_custom(client)
    assert created.status_code == 201
    booking = created.json()
    assert "event_type_id" not in booking
    assert booking["eventTypeTitle"] == "Свой звонок"
    assert booking["eventTypeDescription"] == "Обсудить проект"
    assert booking["owner_id"] == 1

    types = client.get("/api/event-types/?owner_id=1").json()
    assert all(event_type["title"] != "Свой звонок" for event_type in types)
    login_owner(client)
    listed = client.get("/api/bookings/?owner_id=1").json()
    assert listed[0]["eventTypeTitle"] == "Свой звонок"

    conflict = book(client, slotStartAt=booking["slotStartAt"])
    assert conflict.status_code == 409


def test_custom_booking_omits_event_type_id_in_response(client):
    response = book_custom(client)
    assert response.status_code == 201
    booking = response.json()
    assert "event_type_id" not in booking
    mine = client.post(
        "/api/bookings/my/", data=json.dumps({"guestTokens": [booking["guestToken"]]}), content_type="application/json"
    )
    assert "event_type_id" not in mine.json()[0]
    login_owner(client)
    assert "event_type_id" not in client.get("/api/bookings/?owner_id=1").json()[0]
    assert "event_type_id" not in cancel(client, booking).json()


@pytest.mark.parametrize("invalid_id", [None, "1", 1.5, True])
def test_custom_booking_rejects_invalid_event_type_id(client, invalid_id):
    response = book_custom(client, event_type_id=invalid_id)
    assert response.status_code == 400


@pytest.mark.parametrize("invalid_id", [None, "1", 1.5, True])
def test_booking_rejects_invalid_owner_id_with_valid_event_type(client, invalid_id):
    response = book(client, owner_id=invalid_id)
    assert response.status_code == 400


def test_custom_event_type_without_description(client):
    created = book_custom(
        client,
        customEventType={"title": "Без описания"},
        slotStartAt=slot_iso(days_ahead=2),
    )
    assert created.status_code == 201
    assert "eventTypeDescription" not in created.json()


@pytest.mark.parametrize(
    "overrides",
    [
        {"owner_id": None},
        {"owner_id": 999},
        {"customEventType": None},
        {"customEventType": "not-an-object"},
        {"customEventType": {"title": "   "}},
        {"customEventType": {"title": 123}},
        {"customEventType": {"title": "Свой", "description": 123}},
        {"event_type_id": 1},
        {"event_type_id": 1, "owner_id": 2, "customEventType": None},
    ],
)
def test_custom_booking_rejects_invalid_payload(client, overrides):
    r = book_custom(client, **overrides)
    assert r.status_code == 400
    assert set(r.json()) == {"error"}
    login_owner(client)
    assert client.get("/api/bookings/?owner_id=1").json() == []


def test_slot_is_blocked_across_event_types(client):
    owner_id = client.get("/api/owners/").json()[0]["id"]
    login_owner(client)
    second_type = create_type(client).json()
    day = (moscow_now() + timedelta(days=1)).date().isoformat()
    first_slots_url = f"/api/slots/?owner_id={owner_id}&event_type_id=1&date={day}"
    chosen = next(s for s in client.get(first_slots_url).json() if s["isAvailable"])["startAt"]
    assert book(client, event_type_id=1, slotStartAt=chosen).status_code == 201

    second_slots_url = f"/api/slots/?owner_id={owner_id}&event_type_id={second_type['id']}&date={day}"
    slots = {s["startAt"]: s for s in client.get(second_slots_url).json()}
    assert slots[chosen]["isAvailable"] is False
    assert book(client, event_type_id=second_type["id"], slotStartAt=chosen).status_code == 409


def test_owner_scenario_end_to_end(client):
    login_owner(client)
    owner_id = client.get("/api/owners/").json()[0]["id"]
    created_type = create_type(client, title="Знакомство").json()

    types = client.get(f"/api/event-types/?owner_id={owner_id}").json()
    assert any(event_type["id"] == created_type["id"] for event_type in types)

    day = (moscow_now() + timedelta(days=1)).date().isoformat()
    slots_url = f"/api/slots/?owner_id={owner_id}&event_type_id={created_type['id']}&date={day}"
    chosen = next(s for s in client.get(slots_url).json() if s["isAvailable"])["startAt"]

    created_booking = book(
        client,
        event_type_id=created_type["id"],
        slotStartAt=chosen,
        guestName="Мария",
        guestEmail="maria@example.com",
    )
    assert created_booking.status_code == 201

    bookings = client.get(f"/api/bookings/?owner_id={owner_id}").json()
    booking = next(b for b in bookings if b["id"] == created_booking.json()["id"])
    assert booking["guestName"] == "Мария"
    assert booking["guestEmail"] == "maria@example.com"
    assert booking["slotStartAt"] == chosen
    assert booking["event_type_id"] == created_type["id"]
    assert booking["status"] == "confirmed"


@pytest.mark.parametrize("guest_name", [None, 123])
def test_booking_requires_string_guest_name(client, guest_name):
    r = book(client, guestName=guest_name)
    assert r.status_code == 400
    assert set(r.json()) == {"error"}
    login_owner(client)
    assert client.get("/api/bookings/?owner_id=1").json() == []


@pytest.mark.parametrize("guest_name", ["", "   "])
def test_booking_rejects_blank_guest_name(client, guest_name):
    r = book(client, guestName=guest_name)
    assert r.status_code == 400
    assert set(r.json()) == {"error"}


@pytest.mark.parametrize("guest_email", [None, 123])
def test_booking_requires_string_guest_email(client, guest_email):
    r = book(client, guestEmail=guest_email)
    assert r.status_code == 400
    assert set(r.json()) == {"error"}


def test_booking_rejects_non_object_json(client):
    r = client.post("/api/bookings/", data=json.dumps([1, 2]), content_type="application/json")
    assert r.status_code == 400
    assert set(r.json()) == {"error"}


@pytest.mark.parametrize(("hour", "minute"), [(8, 30), (18, 0), (20, 0)])
def test_booking_rejects_outside_working_hours(client, hour, minute):
    r = book(client, slotStartAt=slot_iso(days_ahead=2, hour=hour, minute=minute))
    assert r.status_code == 400
    assert set(r.json()) == {"error"}


@pytest.mark.parametrize(("hour", "minute"), [(9, 0), (17, 30)])
def test_booking_accepts_working_hours_boundaries(client, hour, minute):
    assert book(client, slotStartAt=slot_iso(days_ahead=2, hour=hour, minute=minute)).status_code == 201


def test_anonymous_bookings_list_returns_401_json_without_booking_data(client):
    created = book(client, guestName="Секрет", guestEmail="secret@example.com")
    assert created.status_code == 201
    for url in ("/api/bookings/?owner_id=1", "/api/bookings/"):
        r = client.get(url)
        assert r.status_code == 401
        assert r["Content-Type"].startswith("application/json")
        assert set(r.json()) == {"error"}
        assert "Секрет" not in r.content.decode()
        assert "secret@example.com" not in r.content.decode()


def test_owner_bookings_list_requires_own_owner_id(client):
    login_owner(client)
    created = book(client, guestName="Своя", guestEmail="own@example.com").json()
    r = client.get("/api/bookings/?owner_id=1")
    assert r.status_code == 200
    assert [b["id"] for b in r.json()] == [created["id"]]
    assert client.get("/api/bookings/").json() == r.json()
    for owner_id in (2, 999):
        r = client.get(f"/api/bookings/?owner_id={owner_id}")
        assert r.status_code == 403
        assert set(r.json()) == {"error"}


def test_anonymous_event_type_create_returns_401_json(client):
    r = create_type(client)
    assert r.status_code == 401
    assert r["Content-Type"].startswith("application/json")
    assert set(r.json()) == {"error"}
    assert len(client.get("/api/event-types/?owner_id=1").json()) == 1


@pytest.mark.parametrize("owner_id", [2, 999])
def test_owner_event_type_create_rejects_foreign_owner_id(client, owner_id):
    login_owner(client)
    r = create_type(client, owner_id=owner_id)
    assert r.status_code == 403
    assert r["Content-Type"].startswith("application/json")
    assert set(r.json()) == {"error"}
    assert len(client.get("/api/event-types/?owner_id=1").json()) == 1


def test_event_type_create_requires_csrf_with_owner_session():
    csrf_client = csrf_login_owner()
    assert csrf_client.get("/owner/").status_code == 200
    token = csrf_token(csrf_client)
    payload = {
        "owner_id": 1,
        "title": "Без CSRF",
        "duration_minutes": 30,
    }
    r = csrf_client.post("/api/event-types/", data=json.dumps(payload), content_type="application/json")
    assert r.status_code == 403
    assert r["Content-Type"].startswith("application/json")
    assert set(r.json()) == {"error"}
    assert len(csrf_client.get("/api/event-types/?owner_id=1").json()) == 1

    r = csrf_client.post(
        "/api/event-types/",
        data=json.dumps(payload),
        content_type="application/json",
        HTTP_X_CSRFTOKEN=token,
    )
    assert r.status_code == 201
    assert r.json()["title"] == "Без CSRF"


def test_anonymous_owner_page_redirects_to_login(client):
    r = client.get("/owner/")
    assert r.status_code == 302
    assert "/owner/login/" in r["Location"]
    assert "owner.js" not in r.content.decode()


def test_owner_login_form_flow(client):
    form = client.get("/owner/login/")
    assert form.status_code == 200
    content = form.content.decode()
    assert 'name="username"' in content
    assert 'name="password"' in content

    bad = client.post(
        "/owner/login/",
        data={"username": settings.OWNER_USERNAME, "password": "wrong-password"},
    )
    assert bad.status_code == 200
    assert "Неверный логин или пароль" in bad.content.decode()
    assert client.get("/owner/").status_code == 302

    ok = client.post(
        "/owner/login/",
        data={"username": settings.OWNER_USERNAME, "password": settings.OWNER_PASSWORD},
    )
    assert ok.status_code == 302
    assert ok["Location"] == "/owner/"
    page = client.get("/owner/")
    assert page.status_code == 200
    assert 'id="ownerTypes"' in page.content.decode()


def test_owner_logout_ends_session(client):
    login_owner(client)
    assert client.get("/owner/").status_code == 200

    r = client.get("/owner/logout/")
    assert r.status_code == 405
    assert set(r.json()) == {"error"}
    assert client.get("/owner/").status_code == 200

    r = client.post("/owner/logout/")
    assert r.status_code == 302
    assert r["Location"] == "/owner/login/"
    assert client.get("/owner/").status_code == 302


def test_owner_logout_requires_csrf():
    csrf_client = csrf_login_owner()
    assert csrf_client.get("/owner/").status_code == 200

    r = csrf_client.get("/owner/logout/")
    assert r.status_code == 405
    assert csrf_client.get("/owner/").status_code == 200

    r = csrf_client.post("/owner/logout/")
    assert r.status_code == 403
    assert csrf_client.get("/owner/").status_code == 200

    token = csrf_token(csrf_client)
    r = csrf_client.post("/owner/logout/", HTTP_X_CSRFTOKEN=token)
    assert r.status_code == 302
    assert csrf_client.get("/owner/").status_code == 302


def test_pages_set_csrf_cookie(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "csrftoken" in r.cookies
    login_owner(client)
    r = client.get("/owner/")
    assert r.status_code == 200
    assert "csrftoken" in r.cookies


def test_owner_account_is_provisioned_idempotently():
    first = ensure_owner_user()
    second = ensure_owner_user()
    assert first.pk == second.pk
    assert first.username == settings.OWNER_USERNAME
    assert first.check_password(settings.OWNER_PASSWORD)
    assert type(first).objects.filter(username=settings.OWNER_USERNAME).count() == 1


def test_owner_account_uses_configured_credentials(settings):
    settings.OWNER_USERNAME = "env-owner"
    settings.OWNER_PASSWORD = "env-password"
    user = ensure_owner_user()
    assert user.username == "env-owner"
    assert user.check_password("env-password")
    assert ensure_owner_user().pk == user.pk


def test_public_guest_endpoints_do_not_require_login(client):
    day = (moscow_now() + timedelta(days=1)).date().isoformat()
    assert client.get("/api/owners/").status_code == 200
    assert client.get("/api/event-types/?owner_id=1").status_code == 200
    assert client.get(f"/api/slots/?owner_id=1&date={day}").status_code == 200
    assert book(client).status_code == 201


def my_bookings(client, tokens=None):
    if tokens is None:
        return client.post(
            "/api/bookings/my/",
            data=json.dumps({}),
            content_type="application/json",
        )
    return client.post(
        "/api/bookings/my/",
        data=json.dumps({"guestTokens": tokens}),
        content_type="application/json",
    )


def test_booking_create_returns_signed_guest_token(client):
    created = book(client).json()
    token = created["guestToken"]
    assert isinstance(token, str)
    assert token
    parsed = parse_guest_token(token)
    assert parsed is not None
    assert parsed[0] == created["id"]


def test_guest_token_is_not_echoed_in_lists_or_cancel(client):
    created = book(client).json()
    token = created["guestToken"]
    cancelled = cancel(client, created).json()
    assert "guestToken" not in cancelled
    assert token not in json.dumps(cancelled)

    login_owner(client)
    listed = client.get("/api/bookings/?owner_id=1").json()
    assert listed
    assert "guestToken" not in listed[0]
    assert token not in json.dumps(listed)


def test_my_bookings_returns_own_by_token_sorted_and_deduped(client):
    later = book(client, slotStartAt=slot_iso(days_ahead=2, hour=12)).json()
    earlier = book(client, slotStartAt=slot_iso(days_ahead=1, hour=10)).json()
    token_later = later["guestToken"]
    token_earlier = earlier["guestToken"]

    r = my_bookings(client, [token_later, token_earlier, token_later])
    assert r.status_code == 200
    items = r.json()
    assert [b["id"] for b in items] == [earlier["id"], later["id"]]
    assert all("guestToken" not in b for b in items)
    assert token_later not in r.content.decode()
    assert token_earlier not in r.content.decode()


def test_my_bookings_returns_only_presented_tokens(client):
    own = book(client, slotStartAt=slot_iso(days_ahead=1, hour=10)).json()
    other = book(client, slotStartAt=slot_iso(days_ahead=1, hour=11)).json()
    items = my_bookings(client, [own["guestToken"]]).json()
    assert [b["id"] for b in items] == [own["id"]]
    assert other["id"] not in [b["id"] for b in items]


def test_my_bookings_includes_cancelled_own_booking(client):
    created = book(client).json()
    assert cancel(client, created).status_code == 200
    items = my_bookings(client, [created["guestToken"]]).json()
    assert [b["id"] for b in items] == [created["id"]]
    assert items[0]["status"] == "cancelled"


def test_my_bookings_empty_without_tokens(client):
    book(client)
    r = client.post("/api/bookings/my/", content_type="application/json")
    assert r.status_code == 200
    assert r.json() == []
    for payload in ({"guestTokens": []}, {"guestTokens": None}):
        r = client.post(
            "/api/bookings/my/",
            data=json.dumps(payload),
            content_type="application/json",
        )
        assert r.status_code == 200
        assert r.json() == []
    assert my_bookings(client).json() == []


def test_my_bookings_empty_with_invalid_tokens_and_email_does_not_help(client):
    created = book(client, guestEmail="maria@example.com").json()
    for tokens in (["not-a-token"], ["1.nonce.deadbeef"], [123]):
        if tokens == [123]:
            r = client.post(
                "/api/bookings/my/",
                data=json.dumps({"guestTokens": tokens}),
                content_type="application/json",
            )
            assert r.status_code == 400
            assert set(r.json()) == {"error"}
            continue
        r = my_bookings(client, tokens)
        assert r.status_code == 200
        assert r.json() == []
    assert created["guestToken"] not in json.dumps(my_bookings(client, []).json())


def test_my_bookings_rejects_tampered_token(client):
    created = book(client).json()
    raw_id, nonce, signature = created["guestToken"].split(".")
    forged = f"{raw_id}.{nonce}.{'0' * len(signature)}"
    assert my_bookings(client, [forged]).json() == []


def test_my_bookings_ignores_non_ascii_and_huge_ids(client):
    # "²".isdigit() is True but int("²") raises; huge ASCII ids raise on 3.11+.
    # Either way a malformed token must yield 200 [] rather than a 500.
    for token in ("².nonce.signature", "9" * 5000 + ".nonce.signature"):
        r = my_bookings(client, [token])
        assert r.status_code == 200
        assert r.json() == []


def test_guest_token_invalid_after_store_reset(client):
    created = book(client).json()
    token = created["guestToken"]
    assert [b["id"] for b in find_bookings_by_tokens([token])] == [created["id"]]
    reset_store()
    assert find_bookings_by_tokens([token]) == []
    r = my_bookings(client, [token])
    assert r.status_code == 200
    assert r.json() == []


def test_my_bookings_rejects_non_list_and_non_object(client):
    r = client.post(
        "/api/bookings/my/",
        data=json.dumps({"guestTokens": "token"}),
        content_type="application/json",
    )
    assert r.status_code == 400
    assert set(r.json()) == {"error"}

    r = client.post(
        "/api/bookings/my/",
        data=json.dumps([1]),
        content_type="application/json",
    )
    assert r.status_code == 400
    assert set(r.json()) == {"error"}

    r = client.post(
        "/api/bookings/my/",
        data="{not-json",
        content_type="application/json",
    )
    assert r.status_code == 400
    assert set(r.json()) == {"error"}
    assert client.get("/api/bookings/my/").status_code == 405


def test_my_bookings_requires_no_csrf_and_no_owner_session():
    csrf_client = Client(enforce_csrf_checks=True)
    created = csrf_client.post(
        "/api/bookings/",
        data=json.dumps(
            {
                "event_type_id": 1,
                "slotStartAt": slot_iso(),
                "guestName": "Без CSRF",
                "guestEmail": "guest@example.com",
            }
        ),
        content_type="application/json",
    )
    assert created.status_code == 201
    token = created.json()["guestToken"]
    r = csrf_client.post(
        "/api/bookings/my/",
        data=json.dumps({"guestTokens": [token]}),
        content_type="application/json",
    )
    assert r.status_code == 200
    assert [b["id"] for b in r.json()] == [created.json()["id"]]


def test_frontend_guest_uses_tokens_and_sdk_for_my_bookings():
    path = finders.find("app.js")
    assert path is not None
    with open(path, encoding="utf-8") as app_file:
        script = app_file.read()
    for fragment in (
        "calendar.myBookings",
        "guestToken",
        "bookingsMy",
        "guestTokens",
        "bookingsCancel",
        "forgetBooking",
        "body: { guestToken: guestToken }",
    ):
        assert fragment in script, fragment
    assert "bookingsList" not in script
    assert "fetch(" not in script
    assert "XMLHttpRequest" not in script
