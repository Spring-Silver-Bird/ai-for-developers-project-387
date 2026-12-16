"""Signed opaque guest tokens bound to a Booking (ADR-0010)."""

import hashlib
import hmac
import secrets

from django.conf import settings


def new_nonce() -> str:
    """Random per-booking nonce; invalidated when the in-memory store resets."""
    return secrets.token_urlsafe(16)


def _signature(booking_id: int, nonce: str) -> str:
    message = f"{booking_id}.{nonce}".encode()
    return hmac.new(
        settings.GUEST_TOKEN_SECRET.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()


def sign_guest_token(booking_id: int, nonce: str) -> str:
    """Opaque signed token: booking id + per-booking nonce + HMAC signature."""
    return f"{booking_id}.{nonce}.{_signature(booking_id, nonce)}"


def parse_guest_token(token) -> tuple[int, str] | None:
    """Return (booking_id, nonce) when the signature is valid, else None."""
    if not isinstance(token, str):
        return None
    parts = token.split(".")
    if len(parts) != 3:
        return None
    raw_id, nonce, signature = parts
    # isdigit() is True for some Unicode digits that int() rejects, so require ASCII.
    if not raw_id.isascii() or not raw_id.isdigit() or not nonce:
        return None
    try:
        booking_id = int(raw_id)
    except ValueError:
        return None
    if not hmac.compare_digest(_signature(booking_id, nonce), signature):
        return None
    return booking_id, nonce
