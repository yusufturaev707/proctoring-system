"""Test sozlamalari — tez va tashqi bog'liqliklarsiz."""

import tempfile
from pathlib import Path

from .base import *  # noqa: F403
from .base import REST_FRAMEWORK

DEBUG = False
ALLOWED_HOSTS = ["*"]

# `python manage.py test` ni argumentsiz ishlatish uchun
# (sabab `config/test_runner.py` da).
TEST_RUNNER = "config.test_runner.ProctoringTestRunner"

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# Testlar xato yo'llarini ATAYLAB bosib o'tadi (buzilgan IntegrityError,
# xavfli fayl yo'li, tashlab yuborilgan hodisa) va ularning har biri
# `WARNING`/`ERROR` yozadi. Bu yozuvlar test chiqishini to'ldirib,
# HAQIQIY nosozlikni ko'rinmas qiladi. Yozuv kerak bo'lsa testda
# `assertLogs` ishlatiladi — u bu sozlamadan qat'i nazar ishlaydi.
LOGGING["root"]["level"] = "CRITICAL"  # noqa: F405
LOGGING["loggers"]["apps"]["level"] = "CRITICAL"  # noqa: F405

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "test",
    }
}
SESSION_ENGINE = "django.contrib.sessions.backends.db"

CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}

# Sessiya holati va event stream uchun ALOHIDA Redis bazasi.
#
# Xom Redis'ni (cache'dan farqli) soxtalashtirib bo'lmaydi: kod
# `XADD`, `XAUTOCLAIM` va Lua skriptlariga tayanadi. Shuning uchun
# testlar haqiqiy Redis'da ishlaydi, LEKIN alohida bazada: `TestCase`
# DB tranzaksiyasini qaytaradi, Redis esa qaytarmaydi va testlar dev
# muhitidagi jonli sessiyalarni o'chirib yuborardi.
#
# 15-baza faqat testlar uchun; `RedisStateMixin` uni har testdan oldin
# tozalaydi.
REDIS_STATE_URL = f"{REDIS_URL}/15"  # noqa: F405

CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"] = {
    key: None for key in REST_FRAMEWORK["DEFAULT_THROTTLE_RATES"]
}

PROCTORING["REQUIRE_DEVICE_ID"] = False  # noqa: F405
# `.env` dagi qiymat testlarga O'TMASIN: dasturchining lokal sozlamasi
# (`REQUIRE_COMPUTER_BOOKING=true`, `ALLOW_PRIVATE_SOURCE_IP=true`) ilgari
# sessiya va IP ro'yxati testlarini yiqitardi. Bu qoidalarni tekshiradigan
# testlar ularni `override_settings` bilan o'zi yoqadi.
PROCTORING["REQUIRE_COMPUTER_BOOKING"] = False  # noqa: F405
PROCTORING["ALLOW_PRIVATE_SOURCE_IP"] = False  # noqa: F405
# Production standarti: mashina mos kelmasa handshake to'sadi va JSHSHIR
# tekshiruvi rad etadi (`session.require_machine_match`).
PROCTORING["REQUIRE_MACHINE_MATCH"] = True  # noqa: F405
# Production standarti: operator faqat o'z viloyati mashinasida ishlaydi
# (`devices.services.operator_region_problem`); `false` rejimi testda
# `override_settings` bilan sinaladi.
PROCTORING["REQUIRE_OPERATOR_REGION_MATCH"] = True  # noqa: F405
# Dashboard keshi testlar orasida locmem'da qolib, keyingi testga eski
# sonlarni berardi. Keshning o'zi `test_dashboard.py` da yoqib sinaladi.
PROCTORING["DASHBOARD_CACHE_SECONDS"] = 0  # noqa: F405
EXTERNAL_PLATFORM["MOCK"] = True  # noqa: F405
# Production standarti: natija ntest'ga yuborilmaydi (`exam_platform`);
# yoqilgan yo'l `test_exam_platform.py` da `override_settings` bilan.
EXTERNAL_PLATFORM["REPORT_RESULT"] = False  # noqa: F405
STORAGE["ENABLED"] = False  # noqa: F405

# Testlar repo ichiga fayl yozmasin — har bir yurish o'z katalogida.
SCREENSHOT_STORAGE["ROOT"] = Path(  # noqa: F405
    tempfile.mkdtemp(prefix="proctoring-screenshots-")
)
SCREENSHOT_STORAGE["SERVE_DIRECTLY"] = True  # noqa: F405

# Server holati: middleware va Celery signallari har so'rov/vazifada
# Redis'ga yozadi — testlarda bu shovqin va (Redis yo'q bo'lsa) kechikish.
# Monitoring testlari o'zi `override_settings` bilan yoqadi.
SYSTEM_MONITOR["ENABLED"] = False  # noqa: F405

# BBA Console: dev `.env` dagi haqiqiy Console testga tushmasin. Testlar
# client'ni `mock` bilan almashtiradi va kerak bo'lsa `override_settings`
# bilan yoqadi; pauza — testni sekinlashtirmasin.
BBA_CONSOLE = {  # noqa: F405
    **BBA_CONSOLE,  # noqa: F405
    "ENABLED": False,
    "BASE_URL": "https://bba.test",
    "USERNAME": "proctoring",
    "PASSWORD": "test-password",
    "CA_FILE": "",
    "VERIFY_TLS": True,
    "INVENTORY_PAUSE": 0.0,
}
