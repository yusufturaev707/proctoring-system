"""
Kirishdagi LIVENESS natijasi (client) — tozalash va protokol talabi.

Client MiniFASNet ansambli + bosh burish bilan "kamera oldida tirik odam"
ekanini tekshiradi (`client/proctoring/identity/entry_check.py`) va
natijani `face/verify/` / `face/attempt/` ning `liveness` maydonida yuboradi.

SERVER UNGA KO'R-KO'RONA ISHONMAYDI va ishona olmaydi ham: client
o'zgartirilishi mumkin, serverda esa ML runtime yo'q (MiniFASNet'ni qayta
ishlatib bo'lmaydi). Shuning uchun bu yerda ikki narsa:

  * TOZALASH (`clean`) — faqat ma'lum kalitlar, turlar va o'lchamlar; qolgani
    tashlanadi. Qiymat `FaceVerificationLog.liveness` da AUDIT uchun qoladi
    (kadr bilan birga) — dalil emas, iz;
  * PROTOKOL (`passed`) — panel kaliti (`Setting.is_faceid_liveness`) yoqilgan
    bo'lsa sessiya faqat `status == live` VA bosh burilgan natija bilan
    ochiladi. Bu chegarani "oddiy" (o'zgartirilmagan) client bilan majburlaydi:
    eski yoki LIVENESS_ENABLED=false client'dan talabgor o'tolmaydi.

PINFL, ism va rasm bu maydonda BO'LMAYDI (client yubormaydi; tozalash ham
ruxsat bermaydi).
"""

from __future__ import annotations

import json
import math
from typing import Any

#: JSON matni shundan uzun bo'lsa — rad (multipart maydoni ixtiyoriy uzunlikda).
MAX_JSON_CHARS = 8192

_STR_LIMITS = {
    "status": 32,
    "outcome": 32,
    "escalation": 64,
    "camera": 200,
    "app_version": 40,
    "error": 300,
}
_FLOAT_KEYS = ("score", "real_ratio", "similarity", "verify_threshold", "yaw_delta")
_INT_KEYS = (
    "frames_used", "attempts", "rejected_attempts", "match_attempts", "multiple_faces",
    "revoked", "elapsed_ms", "frame_gap_ms", "frame_width",
)
_BOOL_KEYS = ("challenge_passed", "virtual_camera", "final")

LIVE = "live"


class InvalidLiveness(ValueError):
    """Maydon o'qib bo'lmaydigan shaklda (serializer 400 qaytaradi)."""


def parse(value: Any) -> dict:
    """`dict` yoki JSON satr (multipart) -> tozalangan `dict`. Bo'sh — `{}`."""
    if value in (None, ""):
        return {}
    if isinstance(value, (str, bytes)):
        text = value.decode("utf-8", "replace") if isinstance(value, bytes) else value
        if len(text) > MAX_JSON_CHARS:
            raise InvalidLiveness("liveness maydoni juda katta")
        try:
            value = json.loads(text)
        except (ValueError, RecursionError) as exc:
            # RecursionError — chuqur ichma-ich JSON (`[[[[...`): 500 emas, 400.
            raise InvalidLiveness("liveness JSON emas") from exc
    if not isinstance(value, dict):
        raise InvalidLiveness("liveness obyekt bo'lishi kerak")
    try:
        size = len(json.dumps(value, default=str))
    except (ValueError, RecursionError) as exc:
        raise InvalidLiveness("liveness o'qib bo'lmaydigan shaklda") from exc
    if size > MAX_JSON_CHARS:
        raise InvalidLiveness("liveness maydoni juda katta")
    return clean(value)


def clean(raw: dict) -> dict:
    """Faqat ma'lum kalitlar, chegaralangan turlar. Istisno tashlamaydi."""
    data: dict = {}
    for key, limit in _STR_LIMITS.items():
        value = raw.get(key)
        if isinstance(value, str) and value:
            data[key] = value[:limit]
    for key in _FLOAT_KEYS:
        number = _float(raw.get(key))
        if number is not None:
            data[key] = round(number, 4)
    for key in _INT_KEYS:
        number = _float(raw.get(key))
        if number is not None:
            data[key] = max(0, min(10**9, int(number)))
    for key in _BOOL_KEYS:
        if isinstance(raw.get(key), bool):
            data[key] = raw[key]
    per_model = raw.get("per_model")
    if isinstance(per_model, dict):
        data["per_model"] = {
            str(name)[:40]: round(number, 4)
            for name, number in ((name, _float(value)) for name, value in list(per_model.items())[:4])
            if number is not None
        }
    models = raw.get("models")
    if isinstance(models, dict):
        data["models"] = {
            str(name)[:40]: str(value)[:64]
            for name, value in list(models.items())[:4]
            if isinstance(value, str)
        }
    reasons = raw.get("reasons")
    if isinstance(reasons, list):
        data["reasons"] = [str(item)[:40] for item in reasons[:20] if isinstance(item, str)]
    bbox = _numbers(raw.get("bbox"), 4)
    if bbox is not None:
        data["bbox"] = [round(value, 1) for value in bbox]
    size = _numbers(raw.get("frame_size"), 2)
    if size is not None:
        data["frame_size"] = [int(value) for value in size]
    return data


def passed(liveness: dict | None) -> bool:
    """Panel talab qilganda sessiya ochilishi uchun: tirik VA bosh burilgan."""
    data = liveness or {}
    return data.get("status") == LIVE and data.get("challenge_passed") is True


#: ESCALATED sabablari — TALABGORNING YUZI EMAS, tizim/qurilma/platforma
#: muammosi. Ular `FaceVerificationLog` da iz qoldiradi (panel), lekin tashqi
#: platformaga "FaceID o'tmadi, ball 0" bo'lib YUBORILMAYDI
#: (`platform_push.schedule_face_result`) — aks holda platforma texnik
#: nosozlikni talabgorning muvaffaqiyatsiz urinishi deb hisoblardi.
TECHNICAL_ESCALATIONS = frozenset({"liveness_unavailable", "virtual_camera"})


def is_technical(liveness: dict | None) -> bool:
    """Bu urinish yuz natijasi emas, texnik sabab (pasport rasmi ham — platformaniki)."""
    escalation = str((liveness or {}).get("escalation") or "")
    return escalation in TECHNICAL_ESCALATIONS or escalation.startswith("passport_")


def refusal_reason(liveness: dict | None) -> str:
    """Log uchun qisqa sabab (PINFL'siz)."""
    data = liveness or {}
    if not data:
        return "liveness:missing"
    if data.get("status") != LIVE:
        return "liveness:{}".format(data.get("status") or "unknown")
    return "liveness:no_challenge"


def session_meta(liveness: dict) -> dict:
    """`ExamSession.meta["liveness"]` — bayonnoma uchun qisqa iz."""
    keys = ("status", "challenge_passed", "attempts", "match_attempts", "similarity",
            "camera", "virtual_camera", "multiple_faces", "app_version")
    return {key: liveness[key] for key in keys if key in liveness}


def _float(value) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _numbers(value, count: int):
    if not isinstance(value, (list, tuple)) or len(value) != count:
        return None
    numbers = [_float(item) for item in value]
    return None if any(item is None for item in numbers) else numbers
