"""
Markazlashgan tashqi platforma (ntest) bilan integratsiya.

Bu modulda faqat sessiya yakunini xabar qilish (`report_result`) va
salomatlik (`platform_health`) qoldi.

TALABGORNI TEKSHIRISH BU YERDA EMAS. U `exam_site.py` ga ko'chirildi,
chunki so'rov endi HAR IMTIHONNING o'z manzili va o'z sarlavhasi bilan
ketadi (`Exam.site_url` + `Exam.site_header_encrypted`), bu yerda esa
bitta markazlashgan `BASE_URL` va global kalit bor. Ikkita tekshiruvni
saqlab qolish ikkita talqinga olib kelardi va ular albatta ajralib
ketardi. Platformaga FaceID natijasi va skrinshot ham bu yerdan EMAS —
`platform_push.py` (har imtihonning o'z manzili).

NATIJA YUBORISH STANDART O'CHIQ (`BASE_REPORT_RESULT`). ntest'da
`/api/v1/exam/session-result` yo'q — production'da har sessiya 405 olardi:
1 + 5 qayta urinish (~15 daqiqa), har birida `exam_platform` breaker'i
ochilib, Dashboard "tashqi platforma ishlamayapti" derdi (JSHSHIR
tekshiruvi esa ishlab turardi — uning breaker'i alohida), oxirida
`MaxRetriesExceededError` traceback. `BASE_API_URL` bo'sh bo'lsa ham
standart qiymat production ntest — shuning uchun "manzil yo'q = o'chiq"
qoidasi ishlamasdi va alohida kalit kerak bo'ldi.

Yuborish `exam_site.post_json` qoidasida: BITTA urinish (qayta urinishni
Celery boshqaradi — worker process'i tarmoq timeout'larida osilib
qolmaydi), 4xx — yakuniy javob, breaker'ga sanalmaydi (host tirik, bu
sozlama xatosi), tarmoq/408/429/5xx — vaqtinchalik.
"""

from __future__ import annotations

import logging
import threading

import requests
from django.conf import settings
from requests.adapters import HTTPAdapter

from apps.common.circuit_breaker import CircuitBreaker, CircuitOpenError

logger = logging.getLogger(__name__)

RESULT_PATH = "/api/v1/exam/session-result"

#: `report_result` natijasi (`exam_site.PUSH_*` bilan bir xil ma'no).
REPORT_SENT = "sent"
#: Vaqtinchalik (tarmoq, timeout, 408/429/5xx, breaker ochiq) — keyinroq qayta.
REPORT_RETRY = "retry"
#: Platforma rad etdi (boshqa 4xx, masalan 405) — qayta urinish tuzatmaydi.
REPORT_REJECTED = "rejected"
#: `BASE_REPORT_RESULT=false` — yuborilmaydi.
REPORT_DISABLED = "disabled"

_session_lock = threading.Lock()
_session: requests.Session | None = None


def _get_session() -> requests.Session:
    """
    Process bo'yicha yagona `requests.Session`.

    Har chaqiruvda yangi sessiya = har safar yangi TCP + TLS handshake
    (~100-200 ms). Pool bilan bu bir marta bo'ladi.
    """
    global _session
    if _session is None:
        with _session_lock:
            if _session is None:
                conf = settings.EXTERNAL_PLATFORM
                sess = requests.Session()
                adapter = HTTPAdapter(
                    pool_connections=conf["POOL_SIZE"],
                    pool_maxsize=conf["POOL_SIZE"],
                    # Qayta urinishni Celery boshqaradi (backoff bilan),
                    # urllib3 avtomatik retry qilmasin.
                    max_retries=0,
                )
                sess.mount("https://", adapter)
                sess.mount("http://", adapter)
                sess.headers.update(
                    {
                        "User-Agent": "ProctoringSystem/1.0",
                        "Accept": "application/json",
                    }
                )
                if conf["API_KEY"]:
                    sess.headers["Authorization"] = f"Bearer {conf['API_KEY']}"
                _session = sess
    return _session


def _breaker() -> CircuitBreaker:
    conf = settings.EXTERNAL_PLATFORM
    return CircuitBreaker(
        name="exam_platform",
        fail_threshold=conf["CB_FAIL_THRESHOLD"],
        window=conf["CB_WINDOW"],
        reset_timeout=conf["CB_RESET_TIMEOUT"],
    )


def report_enabled() -> bool:
    """Natija yuborish yoqilganmi (`BASE_REPORT_RESULT`)."""
    return bool(settings.EXTERNAL_PLATFORM.get("REPORT_RESULT"))


class _TransientReport(Exception):
    """Breaker hisoblaydigan vaqtinchalik xato (408/429/5xx)."""


class ExamPlatformClient:
    """Tashqi platforma API'si uchun yagona kirish nuqtasi."""

    def __init__(self):
        self.conf = settings.EXTERNAL_PLATFORM
        self.base_url = self.conf["BASE_URL"].rstrip("/")

    def report_result(self, *, session_id: str, status: str, meta: dict) -> str:
        """
        Sessiya yakunini tashqi platformaga xabar qiladi — BITTA urinish.

        KRITIK YO'LDA EMAS: Celery'dan chaqiriladi, talabgorning imtihoni
        tashqi API javobini kutmaydi. Istisno tashlamaydi — natija
        `REPORT_*` dan biri, qayta urinish qarori chaqiruvchida.
        """
        if not report_enabled():
            return REPORT_DISABLED
        if self.conf["MOCK"]:
            return REPORT_SENT
        try:
            return _breaker().call(
                self._post_once,
                {"session_id": session_id, "status": status, "meta": meta},
            )
        except CircuitOpenError:
            logger.info("ntest circuit ochiq — natija keyinroq yuboriladi: %s", session_id)
            return REPORT_RETRY
        except (requests.RequestException, _TransientReport) as exc:
            logger.warning("Natijani yuborib bo'lmadi (%s): %s", session_id, exc)
            return REPORT_RETRY

    def _post_once(self, payload: dict) -> str:
        response = _get_session().post(
            f"{self.base_url}{RESULT_PATH}",
            json=payload,
            timeout=(self.conf["CONNECT_TIMEOUT"], self.conf["READ_TIMEOUT"]),
        )
        status = response.status_code
        if 200 <= status < 300:
            return REPORT_SENT
        if status in (408, 429) or status >= 500:
            raise _TransientReport(f"HTTP {status}")
        # Javob boshi log'da: platforma odatda sababini yozadi. 405/404 —
        # endpoint yo'q: `BASE_REPORT_RESULT` ni o'chiring yoki manzilni
        # tuzating.
        logger.error(
            "ntest natijani rad etdi (%s) %s: %s",
            status, RESULT_PATH, (response.text or "")[:300],
        )
        return REPORT_REJECTED


def get_client() -> ExamPlatformClient:
    return ExamPlatformClient()


def platform_health() -> dict:
    """Dashboard'da tashqi platforma holatini ko'rsatish uchun."""
    return _breaker().snapshot()
