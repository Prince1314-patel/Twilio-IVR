"""
Sarvam Voice Agent Tool API
===========================

HTTPS endpoints that a Sarvam Voice Agent (Samvaad) calls mid-call through its
"API tool" feature. Each endpoint is a thin adapter over the existing,
already-validated appointment tools in ``app.database.tools.appointment_tools``,
so booking rules (business hours, slot granularity, double-booking, caller
ownership checks) stay in exactly one place.

Request flow::

    Caller -> Sarvam number -> Sarvam agent (STT + LLM + TTS)
                                   |  API tool (HTTPS POST, Bearer auth)
                                   v
                         /api/sarvam/tools/<tool_name>  -> appointment_tools -> DB

Security notes:
    * Every request must carry ``Authorization: Bearer <SARVAM_TOOL_TOKEN>``.
      If the token is not configured the endpoints refuse all traffic.
    * ``caller_number`` must be mapped to Sarvam's *User Identifier* call-context
      variable in the tool's body. It is injected by the platform, not chosen by
      the LLM, which is what makes the ownership checks on cancel/reschedule
      meaningful. Never map it to a value the caller can speak.
    * Responses always return HTTP 200 with ``success`` / ``code`` / ``message``
      so the agent can speak the outcome; only auth failures use 401/503.
"""

import hmac
import json
import re
from typing import Any, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.logger_config import get_application_logger
from app.database.tools import appointment_tools as tools

router = APIRouter()
logger = get_application_logger()


# ---------------------------------------------------------------------------
# Auth
# ---------------------------------------------------------------------------

def require_sarvam_token(authorization: Optional[str] = Header(default=None)) -> None:
    """Reject requests that do not carry the shared Sarvam tool bearer token."""
    expected = settings.SARVAM_TOOL_TOKEN
    if not expected:
        # Fail closed: an unconfigured token must never mean "open".
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="SARVAM_TOOL_TOKEN is not configured",
        )
    scheme, _, supplied = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not hmac.compare_digest(supplied.strip(), expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing bearer token",
        )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def normalize_indian_mobile(raw: Optional[str]) -> str:
    """
    Turn a telephony caller ID into the E.164 form the backend stores
    (``+919876543210``). Accepts ``+919876543210``, ``919876543210``,
    ``09876543210``, ``98765 43210`` and similar. Anything that does not look
    like an Indian number is returned with only separators removed, so the
    downstream validator rejects it with a clear message.
    """
    cleaned = re.sub(r"[\s\-().]", "", raw or "")
    if cleaned.startswith("+"):
        return cleaned
    digits = re.sub(r"\D", "", cleaned)
    if len(digits) == 10:
        return "+91" + digits
    if len(digits) == 11 and digits.startswith("0"):
        return "+91" + digits[1:]
    if len(digits) == 12 and digits.startswith("91"):
        return "+" + digits
    return digits


_E164 = re.compile(r"^\+[1-9]\d{9,14}$")

CALLER_ID_MISSING = {
    "success": False,
    "code": "CALLER_ID_MISSING",
    "message": (
        "I could not identify the number you are calling from, so I cannot look up "
        "or change appointments on this call. Please call from your registered mobile number."
    ),
}


def caller_mobile(raw: Optional[str]) -> Optional[str]:
    """The caller's number in E.164 form, or None when it is missing or unusable
    (an unresolved template placeholder, a withheld number, a web test chat)."""
    number = normalize_indian_mobile(raw)
    return number if _E164.match(number) else None


def _run(tool: Any, **kwargs: Any) -> dict:
    """
    Call an appointment tool function and shape its JSON-string result for the voice agent.

    Adds a human-readable ``message`` (the tool's ``payload`` when it is text)
    so a Sarvam response template can simply say ``{{message}}``.
    """
    try:
        raw = tool(**kwargs)
        data = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except Exception:  # never leak internals to the caller
        logger.exception("Sarvam tool %s failed", getattr(tool, "__name__", tool))
        return {
            "success": False,
            "code": "ERROR",
            "message": "Something went wrong on our side. Please try again in a moment.",
        }
    payload = data.get("payload")
    data["message"] = payload if isinstance(payload, str) else data.get("message", "")
    return data


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------

class _CallContext(BaseModel):
    caller_number: Optional[str] = Field(None, description="Sarvam 'User Identifier' (caller's phone number)")
    interaction_id: Optional[str] = Field(None, description="Sarvam 'Interaction ID' (call id), for log correlation")


class CheckAvailabilityRequest(_CallContext):
    date: str = Field(..., description="YYYY-MM-DD")
    time: str = Field(..., description="HH:MM:SS, on the hour or half hour")


class AvailableSlotsRequest(_CallContext):
    date: str = Field(..., description="YYYY-MM-DD")


class BookAppointmentRequest(_CallContext):
    name: str
    appointment_type: str = Field(..., description="regular, emergency or followup")
    date: str
    time: str
    notes: str = Field("", description="Symptoms, in English")


class RescheduleRequest(_CallContext):
    appointment_id: int
    date: str
    time: str


class CancelRequest(_CallContext):
    appointment_id: int
    reason: str = "Cancelled by caller"


class MyAppointmentsRequest(_CallContext):
    pass


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

_deps = [Depends(require_sarvam_token)]


@router.post("/check_availability", dependencies=_deps)
async def check_availability(req: CheckAvailabilityRequest) -> dict:
    """Is a specific slot free? Suggests alternatives when it is not."""
    return _run(tools.check_appointment_availability, date=req.date, time=req.time)


@router.post("/available_slots", dependencies=_deps)
async def available_slots(req: AvailableSlotsRequest) -> dict:
    """List free slots on a date."""
    return _run(tools.get_available_slots_for_date, date=req.date)


@router.post("/book_appointment", dependencies=_deps)
async def book_appointment(req: BookAppointmentRequest) -> dict:
    """Book an appointment for the caller (their phone number is the account key)."""
    logger.info("sarvam book_appointment interaction=%s", req.interaction_id)
    mobile = caller_mobile(req.caller_number)
    if mobile is None:
        return dict(CALLER_ID_MISSING)
    return _run(
        tools.create_appointment_in_db,
        name=req.name,
        mobile_number=mobile,
        appointment_type=req.appointment_type,
        date=req.date,
        time=req.time,
        notes=req.notes,
    )


@router.post("/my_appointments", dependencies=_deps)
async def my_appointments(req: MyAppointmentsRequest) -> dict:
    """The caller's upcoming appointments."""
    mobile = caller_mobile(req.caller_number)
    if mobile is None:
        return dict(CALLER_ID_MISSING)
    result = _run(tools.get_upcoming_appointments, mobile_number=mobile)
    if result.get("success") and result.get("code") == "NO_APPOINTMENTS":
        result["message"] = "You have no upcoming appointments."
    elif result.get("success") and isinstance(result.get("payload"), list):
        result["message"] = "; ".join(
            f"ID {a['appointment_id']}: {a['appointment_type']} on {a['date']} at {a['time']}"
            for a in result["payload"]
        )
    return result


@router.post("/reschedule_appointment", dependencies=_deps)
async def reschedule_appointment(req: RescheduleRequest) -> dict:
    """Move one of the caller's appointments. Ownership is checked against the caller ID."""
    logger.info("sarvam reschedule interaction=%s appt=%s", req.interaction_id, req.appointment_id)
    mobile = caller_mobile(req.caller_number)
    if mobile is None:
        return dict(CALLER_ID_MISSING)
    return _run(
        tools.update_appointment_in_db,
        appointment_id=req.appointment_id,
        caller_mobile_number=mobile,
        date=req.date,
        time=req.time,
    )


@router.post("/cancel_appointment", dependencies=_deps)
async def cancel_appointment(req: CancelRequest) -> dict:
    """Cancel one of the caller's appointments. Ownership is checked against the caller ID."""
    logger.info("sarvam cancel interaction=%s appt=%s", req.interaction_id, req.appointment_id)
    mobile = caller_mobile(req.caller_number)
    if mobile is None:
        return dict(CALLER_ID_MISSING)
    return _run(
        tools.cancel_appointment_in_db,
        appointment_id=req.appointment_id,
        reason=req.reason,
        caller_mobile_number=mobile,
    )
