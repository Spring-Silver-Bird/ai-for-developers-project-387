"""In-memory store + validation for call calendar (no DB needed)."""

from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from .guest_token import new_nonce, parse_guest_token, sign_guest_token

MOSCOW_TZ = ZoneInfo("Europe/Moscow")
WORK_START_HOUR = 9
WORK_END_HOUR = 18
WINDOW_DAYS = 14

OWNER_ID = 1

OWNERS = [
    {"id": OWNER_ID, "name": "Алекс", "email": "alex@example.com"},
]

EVENT_TYPES = [
    {
        "id": 1,
        "owner_id": 1,
        "title": "Звонок 30 минут",
        "description": "Стандартный созвон",
        "duration_minutes": 30,
    },
]

_SEED_EVENT_TYPES = [dict(event_type) for event_type in EVENT_TYPES]

_bookings: dict[int, dict] = {}
_guest_nonces: dict[int, str] = {}
_next_id = 1
_next_event_type_id = max(event_type["id"] for event_type in _SEED_EVENT_TYPES) + 1


def reset_store() -> None:
    global _bookings, _guest_nonces, _next_id, _next_event_type_id
    _bookings = {}
    _guest_nonces = {}
    _next_id = 1
    EVENT_TYPES[:] = [dict(event_type) for event_type in _SEED_EVENT_TYPES]
    _next_event_type_id = max(event_type["id"] for event_type in EVENT_TYPES) + 1


def issue_guest_token(booking_id: int) -> str:
    """Issue a signed token for an existing Booking (ADR-0010)."""
    nonce = new_nonce()
    _guest_nonces[booking_id] = nonce
    return sign_guest_token(booking_id, nonce)


def find_bookings_by_tokens(tokens: list[str]) -> list[dict]:
    """Return only Bookings whose presented tokens are valid and still exist."""
    found: dict[int, dict] = {}
    for token in tokens:
        parsed = parse_guest_token(token)
        if parsed is None:
            continue
        booking_id, nonce = parsed
        if _guest_nonces.get(booking_id) != nonce:
            continue
        booking = _bookings.get(booking_id)
        if booking is None:
            continue
        found[booking_id] = booking
    return sorted(found.values(), key=lambda b: b["slotStartAt"])


def is_valid_guest_token(booking_id: int, token: str) -> bool:
    """True when this signed token was issued for exactly this Booking (ADR-0010)."""
    parsed = parse_guest_token(token)
    if parsed is None:
        return False
    parsed_id, nonce = parsed
    return parsed_id == booking_id and _guest_nonces.get(booking_id) == nonce


def list_bookings(owner_id: int | None = None) -> list[dict]:
    items = list(_bookings.values())
    if owner_id is not None:
        items = [b for b in items if b["owner_id"] == owner_id]
    return sorted(items, key=lambda b: b["slotStartAt"])


def get_booking(booking_id: int) -> dict | None:
    return _bookings.get(booking_id)


def cancel_booking(booking_id: int, now: datetime) -> tuple[dict | None, str | None, int]:
    booking = _bookings.get(booking_id)
    if booking is None:
        return None, "not found", 404
    if booking["status"] == "cancelled":
        return booking, None, 200
    if parse_moscow_dt(booking["slotStartAt"]) <= now:
        return None, "cannot cancel past booking", 400
    booking["status"] = "cancelled"
    return booking, None, 200


def get_event_type(event_type_id: int) -> dict | None:
    return next((e for e in EVENT_TYPES if e["id"] == event_type_id), None)


def get_owner(owner_id: int) -> dict | None:
    return next((o for o in OWNERS if o["id"] == owner_id), None)


def list_event_types(owner_id: int | None = None) -> list[dict]:
    if owner_id is None:
        return list(EVENT_TYPES)
    return [e for e in EVENT_TYPES if e["owner_id"] == owner_id]


def create_event_type(
    owner_id: int,
    title: str,
    description: str | None,
    duration_minutes: int,
) -> tuple[dict | None, str | None, int]:
    """Create an owner's EventType for the owner scenario (ADR-0007)."""
    global _next_event_type_id

    if get_owner(owner_id) is None:
        return None, "unknown owner_id", 400
    if duration_minutes != 30:
        return None, "only 30-minute event types supported", 400
    title = title.strip()
    if not title:
        return None, "title required", 400
    event_type = {
        "id": _next_event_type_id,
        "owner_id": owner_id,
        "title": title,
        "duration_minutes": 30,
    }
    if description is not None:
        event_type["description"] = description
    EVENT_TYPES.append(event_type)
    _next_event_type_id += 1
    return event_type, None, 201


def parse_moscow_dt(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=MOSCOW_TZ)
    return dt.astimezone(MOSCOW_TZ)


def _utc_iso(dt: datetime) -> str:
    """Serialize as utcDateTime per contract (Z suffix)."""
    return dt.astimezone(UTC).isoformat().replace("+00:00", "Z")


def validate_slot_start(dt: datetime, now: datetime) -> str | None:
    if dt.minute not in (0, 30) or dt.second != 0 or dt.microsecond != 0:
        return "slot must start at :00 or :30"
    if dt.hour < WORK_START_HOUR or dt.hour >= WORK_END_HOUR:
        return "slot outside working hours"
    if dt <= now:
        return "slot is in the past"
    today = now.date()
    latest = today + timedelta(days=WINDOW_DAYS)
    if dt.date() < today or dt.date() > latest:
        return "slot outside 14-day window"
    return None


def is_slot_taken(owner_id: int, slot_start: datetime) -> bool:
    for b in _bookings.values():
        if b["status"] != "confirmed":
            continue
        if b["owner_id"] != owner_id:
            continue
        existing = parse_moscow_dt(b["slotStartAt"])
        if existing == slot_start:
            return True
    return False


def create_booking(
    slot_start: datetime,
    guest_name: str,
    guest_email: str,
    now: datetime,
    event_type_id: int | None = None,
    owner_id: int | None = None,
    custom_event_type: dict | None = None,
    conversation_topic: str | None = None,
) -> tuple[dict | None, str | None, int]:
    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email

    if (event_type_id is None) == (custom_event_type is None):
        return None, "provide event_type_id or customEventType", 400

    if event_type_id is not None:
        event = get_event_type(event_type_id)
        if event is None:
            return None, "unknown event_type_id", 400
        if event["duration_minutes"] != 30:
            return None, "only 30-minute event types supported", 400
        if owner_id is not None and owner_id != event["owner_id"]:
            return None, "event type does not belong to owner", 400
        owner_id = event["owner_id"]
        event_type_title = event["title"]
        event_type_description = event.get("description")
    else:
        if owner_id is None or get_owner(owner_id) is None:
            return None, "unknown owner_id", 400
        event_type_title = custom_event_type.get("title")
        if not isinstance(event_type_title, str) or not event_type_title.strip():
            return None, "customEventType.title required", 400
        event_type_title = event_type_title.strip()
        event_type_description = custom_event_type.get("description")

    err = validate_slot_start(slot_start, now)
    if err:
        return None, err, 400
    if not guest_name.strip():
        return None, "guestName required", 400
    try:
        validate_email(guest_email)
    except ValidationError:
        return None, "invalid guestEmail", 400
    if is_slot_taken(owner_id, slot_start):
        return None, "slot already booked", 409
    global _next_id
    booking = {
        "id": _next_id,
        "eventTypeTitle": event_type_title,
        "owner_id": owner_id,
        "slotStartAt": _utc_iso(slot_start),
        "guestName": guest_name.strip(),
        "guestEmail": guest_email.strip(),
        "status": "confirmed",
    }
    if event_type_id is not None:
        booking["event_type_id"] = event_type_id
    if event_type_description is not None:
        booking["eventTypeDescription"] = event_type_description
    if conversation_topic and conversation_topic.strip():
        booking["conversationTopic"] = conversation_topic.strip()
    _bookings[_next_id] = booking
    _next_id += 1
    return booking, None, 201


def build_slots_for_date(owner_id: int, day: datetime, now: datetime) -> list[dict]:
    slots = []
    for hour in range(WORK_START_HOUR, WORK_END_HOUR):
        for minute in (0, 30):
            start = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
            end = start + timedelta(minutes=30)
            taken = is_slot_taken(owner_id, start) or start <= now
            slots.append(
                {
                    "startAt": _utc_iso(start),
                    "endAt": _utc_iso(end),
                    "isAvailable": not taken,
                }
            )
    return slots
