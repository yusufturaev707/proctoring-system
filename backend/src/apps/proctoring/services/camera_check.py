"""
Kamera tekshiruvi: client O'LCHAYDI, server BAHOLAYDI.

TEKSHIRUV FAQAT BITTA SAVOLGA JAVOB BERADI — "kamera ishlaydimi?"
(foydalanuvchi qarori). Ishlaydi = qurilma topildi, ochildi va undan
TIRIK kadr keldi (client'da o'lik/qora oqim kadr hisoblanmaydi —
`proctoring/camera/liveness.py`). Sifat (FPS, rezolyutsiya, kechikish)
va tasvir (yuz, yorug'lik, burchak) TEKSHIRILMAYDI: ular kun boshida
operatorni ikkilanishga majbur qilardi, haqiqiy shaxs tekshiruvi esa
baribir FaceID sahifasida.

MAS'ULIYAT BO'LINISHI saqlanadi: client "kadr keldi / kelmadi" deb
o'lchaydi, "imtihon boshlansinmi" degan QARORNI server chiqaradi.
Client'ning o'z xulosasiga ishonish o'zgartirilgan nusxaga eshikni
ochib qo'yardi.

QOIDALAR (har rol — `primary`, `secondary` — alohida):

  * kamera yo'q — siyosat uni talab qilsa (`primary_required`,
    `secondary_required`) TO'SIQ, aks holda tekshirilmaydi;
  * kamera bor, lekin ishlamadi (ochilmadi yoki kadr kelmadi) — DOIM
    to'siq, kamera majburiy bo'lmasa ham: imtihonda ishlatiladigan
    kamera ishlamasa kuzatuv yarim bo'ladi;
  * virtual kamera (`allow_virtual` siz) — DOIM to'siq. Bu sifat emas,
    xavfsizlik qoidasi: oldindan yozilgan videoni jonli oqim sifatida
    ko'rsatishning eng oson yo'li.

Client'ning o'zi bundan qat'iyroq: zaxiradagi (rolsiz) kamera ham
ishlamasa «Davom etish» o'chiq. Zaxira serverga kelmaydi — u imtihonda
ishlatilmaydi.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone

from apps.common.redis_client import get_redis

logger = logging.getLogger(__name__)

#: Tekshiruv natijasining darajalari.
READY = "ready"
WARNING = "warning"
FAILED = "failed"

#: Yakuniy holat og'irlik tartibida — eng yomoni yutadi.
_SEVERITY = {READY: 0, WARNING: 1, FAILED: 2}

ROLE_LABEL = {"primary": "Yuz kamerasi", "secondary": "Stol/xona kamerasi"}


def _limits() -> dict:
    return settings.PROCTORING["CAMERA_CHECK"]


# --------------------------------------------------------------------------
# Baholash
# --------------------------------------------------------------------------
def evaluate(*, cameras: list, policy: dict, previous: dict | None = None) -> dict:
    """
    Client o'lchovlaridan tekshiruv natijasini yig'adi.

    `cameras` — client yuborgan o'lchovlar ro'yxati.
    `policy` — `config["proctoring"]` bloki.
    `previous` — shu qurilmaning oldingi suratchasi (Redis'dan). Hozirgi
    client kameralarni doim BIRGA tekshiradi; `previous` eski client
    uchun qoldi — u kameralarni alohida tekshirib, `measured=False`
    yuborardi (`_merge_measurements`).

    Qaytadi: `{status, can_start, checks, blockers, cameras, measurements}`.
    """
    camera_policy = (policy or {}).get("camera") or {}
    by_role = _merge_measurements(cameras or [], previous)

    checks: list[dict] = []
    for role in ("primary", "secondary"):
        required = bool(
            camera_policy.get(
                "primary_required" if role == "primary" else "secondary_required",
                role == "primary",
            )
        )
        checks.extend(
            _check_camera(
                role=role,
                measured=by_role.get(role),
                required=required,
                allow_virtual=bool(camera_policy.get("allow_virtual", False)),
            )
        )

    blockers = [item for item in checks if item["status"] == FAILED and item["blocking"]]
    status = _worst(checks)

    return {
        "status": status,
        # Client'ning o'z xulosasi QABUL QILINMAYDI — bu qiymat faqat
        # shu yerda hisoblanadi va aynan u imtihon boshlanishini hal
        # qiladi (`proctoring.start`).
        "can_start": not blockers,
        "checks": checks,
        "blockers": [item["code"] for item in blockers],
        "cameras": {
            role: _camera_summary(role, by_role.get(role), checks)
            for role in ("primary", "secondary")
        },
        # O'LCHOVLAR SAQLANADI — dalil (`ExamSession.camera_check`):
        # "qaysi kamera bilan boshlandi?" degan savolga ular javob beradi.
        "measurements": by_role,
    }


def _merge_measurements(cameras: list, previous: dict | None) -> dict:
    """
    Yangi o'lchovlarni oldingilari ustiga qo'yadi (eski client uchun).

    UCH QOIDA:

      * `measured=False` — kamera bor, lekin bu safar tekshirilmadi.
        O'shanda oldingi o'lchov ishlatiladi;
      * oldingi o'lchov ESKIRGAN bo'lsa (`SNAPSHOT_TTL` dan katta)
        tashlanadi. Aks holda ikkinchi kamerani qayta-qayta
        tekshirish orqali birinchisining eskirgan natijasini cheksiz
        "yangi" holda ushlab turish mumkin bo'lardi;
      * QURILMA ALMASHGAN bo'lsa ham tashlanadi — eski o'lchovni boshqa
        jismoniy kameraga yopishtirish soxta "tekshirildi" degani.
    """
    now = timezone.now()
    stale_before = now - timedelta(seconds=int(_limits()["SNAPSHOT_TTL"]))
    kept = (previous or {}).get("measurements") or {}

    merged: dict = {}
    for item in cameras:
        role = item.get("role")
        if not role:
            continue
        if item.get("measured", True):
            merged[role] = {**item, "measured": True, "measured_at": now.isoformat()}
            continue

        earlier = kept.get(role)
        if _is_reusable(earlier, item, stale_before):
            merged[role] = earlier
        else:
            # Oldingi natija yaroqsiz — kamera "tekshirilmagan"
            # holatida qoladi. Uni o'lchov sifatida ko'rsatish
            # tekshirilmagan kamerani tekshirilgan qilib ko'rsatardi.
            merged[role] = {**item, "measured": False, "measured_at": ""}
    return merged


def _is_reusable(earlier: dict | None, current: dict, stale_before) -> bool:
    """Oldingi o'lchov shu rolga hali ham tegishlimi."""
    if not earlier or not earlier.get("measured"):
        return False

    stamp = earlier.get("measured_at") or ""
    try:
        measured_at = datetime.fromisoformat(stamp)
    except ValueError:
        return False
    if timezone.is_naive(measured_at):
        measured_at = timezone.make_aware(measured_at)
    if measured_at < stale_before:
        return False

    # Qurilma AYNAN o'shami. Lokal kamerada indeks hal qiladi (nom
    # takrorlanishi mumkin - bir xil modeldagi ikkita kamera), IP
    # kamerada esa nom.
    if earlier.get("source") != current.get("source"):
        return False
    if (current.get("source") or "local") == "local":
        return earlier.get("local_index") == current.get("local_index")
    return (earlier.get("label") or "") == (current.get("label") or "")


def _check_camera(*, role, measured, required, allow_virtual) -> list:
    """
    Bitta rol: topildimi -> ishladimi -> virtualmi.

    Har kamera uchun BITTA asosiy qator (`{rol}_available` yoki
    `{rol}_works`) — operator ro'yxatda bir kameraga bitta javob ko'radi.
    """
    label = ROLE_LABEL.get(role, role)
    checks: list[dict] = []

    def add(code, title, status, detail="", *, blocking):
        checks.append(
            {
                "code": "{}_{}".format(role, code),
                "role": role,
                "title": "{} — {}".format(label, title),
                "status": status,
                "detail": detail,
                "blocking": blocking,
            }
        )

    # --- Topildimi ---
    if measured is None or not measured.get("available"):
        if not required:
            # Siyosat bu kamerani talab qilmaydi — yo'qligi nosozlik emas.
            return []
        add(
            "available",
            "kamera topilmadi",
            FAILED,
            (measured or {}).get("error")
            or "Kamerani ulang yoki administratordan IP kamera biriktirishni so'rang",
            blocking=True,
        )
        return checks

    camera_name = measured.get("label") or "Nomsiz kamera"

    # --- Bu safar tekshirildimi (faqat eski client) ---
    if not measured.get("measured", True):
        add(
            "checked",
            "tekshirilmagan",
            FAILED if required else WARNING,
            "«Tekshirish» tugmasini bosing",
            blocking=required,
        )
        return checks

    # --- Ishladimi: ochildi VA tirik kadr keldi ---
    #
    # To'siq kamera majburiy bo'lmasa ham: u imtihonda ishlatiladi
    # (rol berilgan) va ishlamasa kuzatuv jimgina yarim bo'lardi.
    if not measured.get("opened") or int(measured.get("frames") or 0) <= 0:
        add(
            "works",
            "ishlamadi",
            FAILED,
            "{}: {}".format(
                camera_name,
                measured.get("error") or "kameradan tasvir kelmadi",
            ),
            blocking=True,
        )
        return checks
    add("works", "ishlayapti", READY, camera_name, blocking=False)

    # --- Virtual qurilma — xavfsizlik qoidasi, sifat emas ---
    if measured.get("is_virtual") and not allow_virtual:
        add(
            "virtual",
            "virtual kamera",
            FAILED,
            "«{}» virtual kamera va bu imtihonda taqiqlangan".format(camera_name),
            blocking=True,
        )
    return checks


def _worst(checks: list) -> str:
    if not checks:
        return READY
    return max((item["status"] for item in checks), key=lambda value: _SEVERITY[value])


def _camera_summary(role: str, measured, checks: list) -> dict:
    """
    Bitta kameraning qisqacha holati.

    `checked` — shu kamera O'LCHANDIMI (eski client'da rol baholanib,
    o'lchovi bo'lmasligi mumkin edi).
    """
    role_checks = [item for item in checks if item["role"] == role]
    return {
        "checked": bool((measured or {}).get("measured")),
        "evaluated": bool(role_checks),
        "status": _worst(role_checks) if role_checks else READY,
        "label": (measured or {}).get("label", ""),
        "source": (measured or {}).get("source", ""),
        "measured_at": (measured or {}).get("measured_at", ""),
    }


# --------------------------------------------------------------------------
# Redis'dagi suratcha
# --------------------------------------------------------------------------
def snapshot_key(device_id: str) -> str:
    return "cam:check:{}".format(device_id)


def store(device_id: str, snapshot: dict) -> bool:
    """
    Tekshiruv natijasini saqlaydi.

    NIMA UCHUN REDIS, DB EMAS. Tekshiruv sessiya YARATILISHIDAN oldin
    o'tadi (login'dan keyin, talabgor tanlanishidan oldin), ya'ni uni
    yozib qo'yadigan qator hali yo'q. Qurilmaga bog'lash mumkin
    (`DeviceToken`), lekin bu har bir tekshiruvda UPDATE degani va
    imtihon kunining boshida 500 mashina bir vaqtda uni bajaradi.

    Suratcha `proctoring/start/` da o'qiladi va o'sha yerda
    `ExamSession.camera_check` ga KO'CHIRILADI — dalil sifatida
    doimiy qoladigan nusxa aynan o'sha.

    `False` — saqlanmadi: client'ga muddat 0 deb aytiladi
    (`snapshot_ttl`), aks holda u yo'q natijani "yana 4 soat amal
    qiladi" deb hisoblardi.
    """
    try:
        get_redis().set(
            snapshot_key(device_id),
            json.dumps(snapshot),
            ex=snapshot_ttl(),
        )
    except Exception:
        # Redis yo'q bo'lsa tekshiruv NATIJASI yo'qoladi va
        # `proctoring/start/` uni "eskirgan" deb hisoblaydi. Bu
        # to'g'ri xulq: tekshirilmagan mashinada imtihon boshlanmasin.
        logger.warning("Kamera tekshiruvini saqlab bo'lmadi", exc_info=True)
        return False
    return True


def snapshot_ttl() -> int:
    """Suratcha necha soniya amal qiladi — OXIRGI tekshiruvdan boshlab."""
    return int(_limits()["SNAPSHOT_TTL"])


def load(device_id: str) -> dict | None:
    try:
        raw = get_redis().get(snapshot_key(device_id))
    except Exception:
        logger.warning("Kamera tekshiruvini o'qib bo'lmadi", exc_info=True)
        return None
    return json.loads(raw) if raw else None


def clear(device_id: str) -> None:
    try:
        get_redis().delete(snapshot_key(device_id))
    except Exception:
        logger.debug("Kamera tekshiruvini o'chirib bo'lmadi", exc_info=True)
