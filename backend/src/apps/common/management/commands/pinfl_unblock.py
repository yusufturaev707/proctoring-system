"""
JSHSHIR qidiruvi chegarasiga yetgan kompyuter / hisob / JSHSHIR: ko'rish va ochish.

Nima uchun kerak:
    Chegaralar (`common/throttling.py`: `PinflLookup*Throttle`) holat
    Redis'ida, sirpanuvchi oynada. Ular o'zi ochiladi (ko'pi bilan oyna
    uzunligida), lekin imtihon kuni operator kuta olmaydi. Qo'lda ochish
    uchun esa Redis kalitini topish kerak edi: nomi `rl:` + DRF
    `cache_format`, qurilma — `DeviceToken.pk`, JSHSHIR — kalitli HMAC.

Ishlatish:
    python manage.py pinfl_unblock                          # kim bloklangan (FAQAT O'QIYDI)
    python manage.py pinfl_unblock --apply                  # hammasini ochish
    python manage.py pinfl_unblock --computer INV-001 --apply
    python manage.py pinfl_unblock --pinfl 31234567890123 --apply
    python manage.py pinfl_unblock --scope device --apply

Faqat HOZIR TO'LGAN oyna (son >= chegara) ko'rsatiladi va ochiladi.
Ochish — kalitni o'chirish: o'sha kompyuter/hisob/JSHSHIR uchun yangi oyna
boshlanadi, himoya O'CHMAYDI, boshqalarning hisobiga tegilmaydi. Har
ochilgan blok WARNING log'ga yoziladi (JSHSHIR'siz).

Kalit prefikslari bir-birining ichida (`..._pinfl_lookup_` —
`..._pinfl_lookup_device_` ning boshi): kalit ENG UZUN mos prefiksga
tegishli (`_scope_of`), aks holda qurilma va operator kalitlari "JSHSHIR"
bo'lib ko'rinardi va `--scope pinfl` ularni o'chirardi.

Redis o'chgan paytdagi bloklar jarayon xotirasida (`_LocalWindows`, har
gunicorn worker'da alohida) — buyruq ularga yetmaydi:
`sudo systemctl restart proctoring-api`.
"""

import logging
import os
import time

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db.models import Q
from redis.exceptions import RedisError

from apps.common import throttling
from apps.common.redis_client import get_redis
from apps.devices.models import Computer, DeviceToken

log = logging.getLogger(__name__)

#: `--scope` -> chegara sinfi. Nom — `public_scope`, ya'ni operator ekranidagi
#: sarlavha bilan bir xil (`device` — «Bu kompyuterdan qidiruv chegarasi»).
SCOPES = {
    cls.public_scope: cls
    for cls in (
        throttling.PinflLookupDeviceThrottle,
        throttling.PinflLookupOperatorThrottle,
        throttling.PinflLookupThrottle,
    )
}
_TITLES = {"device": "kompyuter", "operator": "hisob (bino)", "pinfl": "JSHSHIR"}

_RESTART_HINT = (
    "Redis ishlamagan paytdagi bloklar API jarayoni xotirasida qoladi - "
    "`sudo systemctl restart proctoring-api` ularni tozalaydi."
)


def key_prefix(cls) -> str:
    return throttling.RATE_KEY_PREFIX + cls.cache_format % {"scope": cls.scope, "ident": ""}


def _scope_of(key: str) -> str | None:
    """Kalit qaysi chegaraniki — ENG UZUN mos prefiks bo'yicha."""
    best, best_len = None, -1
    for name, cls in SCOPES.items():
        prefix = key_prefix(cls)
        if key.startswith(prefix) and len(prefix) > best_len:
            best, best_len = name, len(prefix)
    return best


def parse_ident(ident: str) -> dict:
    """
    Qurilma/operator kaliti -> `{"device", "user", "ip"}` (bori).

    Shakllar (`throttling.device_user_ident`, `PinflLookupOperatorThrottle`):
    `dev:<pk>:user:<pk>`, `dev:<pk>:<ip>`, `user:<pk>:ip:<ip>`, `user:<pk>`,
    `ip:<ip>`. IPv6 manzilida ham `:` bor — IP doim oxirida, qolgani bilan.
    """
    parts = ident.split(":")
    result = {}
    if parts[0] == "ip":
        result["ip"] = ":".join(parts[1:])
        return result
    if parts[0] in ("dev", "user") and len(parts) > 1 and parts[1].isdigit():
        result["device" if parts[0] == "dev" else "user"] = int(parts[1])
        rest = parts[2:]
    else:
        return result
    if rest[:1] == ["user"] and len(rest) > 1 and rest[1].isdigit():
        result["user"] = int(rest[1])
        rest = rest[2:]
    if rest[:1] == ["ip"]:
        rest = rest[1:]
    if rest:
        result["ip"] = ":".join(rest)
    return result


def _format_wait(seconds: float) -> str:
    seconds = max(1, int(round(seconds)))
    if seconds < 60:
        return f"{seconds} s"
    minutes, rest = divmod(seconds, 60)
    if minutes < 60:
        return f"{minutes} daq {rest:02d} s"
    return f"{minutes // 60} soat {minutes % 60} daq"


class Command(BaseCommand):
    help = "JSHSHIR qidiruvi chegarasiga yetganlarni ko'rsatadi; --apply bilan ochadi"

    def add_arguments(self, parser):
        parser.add_argument(
            "--scope", action="append", choices=sorted(SCOPES),
            help="Faqat shu chegara: device - kompyuter, operator - hisob (butun bino), "
                 "pinfl - bitta JSHSHIR. Bir necha marta berish mumkin.",
        )
        parser.add_argument(
            "--computer", action="append", metavar="ID|INVENTAR",
            help="Faqat shu kompyuter (ID yoki inventar kodi)",
        )
        parser.add_argument("--pinfl", action="append", help="Faqat shu JSHSHIR")
        parser.add_argument("--apply", action="store_true", help="Ochish (usiz faqat ko'rsatadi)")

    def handle(self, *args, **options):
        scopes = set(options["scope"] or SCOPES)
        device_pks = self._device_pks(options["computer"] or [])
        #: kalit -> JSHSHIR (ekranda faqat oxirgi 4 raqami)
        pinfl_keys = {
            key_prefix(throttling.PinflLookupThrottle) + throttling.pinfl_ident(value): value
            for value in options["pinfl"] or []
        }

        try:
            client = get_redis()
            rows = self._blocked(client, scopes)
        except (RedisError, OSError) as exc:
            raise CommandError(
                f"Redis'ga ulanib bo'lmadi ({type(exc).__name__}). {_RESTART_HINT}"
            ) from exc

        if options["computer"] or options["pinfl"]:
            rows = [
                row for row in rows
                if row["key"] in pinfl_keys
                or (row["scope"] == "device" and row["parsed"].get("device") in device_pks)
            ]

        if not rows:
            self.stdout.write(self.style.SUCCESS("Bloklangan yo'q."))
            self.stdout.write(f"Client baribir rad etsa: {_RESTART_HINT}")
            return

        self._label(rows, pinfl_keys)
        self.stdout.write(f"{'Chegara':<14} {'Son':>11}  {'Ochiladi':<14} Kim")
        for row in rows:
            self.stdout.write(
                f"{_TITLES[row['scope']]:<14} {row['count']:>5}/{row['limit']:<5}  "
                f"{_format_wait(row['wait']):<14} {row['who']}"
            )

        if not options["apply"]:
            self.stdout.write(self.style.WARNING(
                f"\n{len(rows)} ta blok. Ochish uchun shu buyruqni --apply bilan qayta bering."
            ))
            return

        try:
            client.delete(*[row["key"] for row in rows])
        except (RedisError, OSError) as exc:
            raise CommandError(f"Redis'dan o'chirib bo'lmadi ({type(exc).__name__})") from exc
        for row in rows:
            log.warning("JSHSHIR qidiruvi chegarasi qo'lda ochildi: %s - %s", row["scope"], row["who"])
        self.stdout.write(self.style.SUCCESS(f"\n{len(rows)} ta blok ochildi."))

    # ------------------------------------------------------------------
    def _device_pks(self, values) -> set:
        pks = set()
        for value in values:
            query = Q(inventory_code__iexact=value)
            if value.isdigit():
                query |= Q(pk=int(value))
            computers = list(Computer.objects.filter(query).values_list("pk", flat=True))
            if not computers:
                raise CommandError(f"Kompyuter topilmadi: {value}")
            pks.update(
                DeviceToken.objects.filter(computer_id__in=computers).values_list("pk", flat=True)
            )
        return pks

    def _blocked(self, client, scopes) -> list:
        """Hozir to'lgan oynalar. Redis'dan faqat O'QIYDI (oyna tozalanmaydi)."""
        limits = {}
        for name in scopes:
            throttle = SCOPES[name]()
            if throttle.num_requests:  # chegara o'chiq (dev) — hech kim bloklanmagan
                limits[name] = (int(throttle.num_requests), int(throttle.duration * 1000))
        if not limits:
            return []

        common = os.path.commonprefix([key_prefix(cls) for cls in SCOPES.values()])
        now_ms = int(time.time() * 1000)
        rows = []
        for key in client.scan_iter(match=common + "*", count=1000):
            scope = _scope_of(key)
            if scope not in limits:
                continue
            limit, window_ms = limits[scope]
            # `_WINDOWS_LUA` bilan bir xil: oynada — `now - window` dan KATTA belgilar,
            # kutish — chegaradan ortgan eng eski yozuv oynadan chiqquncha.
            entries = client.zrangebyscore(key, f"({now_ms - window_ms}", "+inf", withscores=True)
            if len(entries) < limit:
                continue
            edge = entries[len(entries) - limit][1]
            ident = key[len(key_prefix(SCOPES[scope])):]
            rows.append({
                "key": key,
                "scope": scope,
                "parsed": parse_ident(ident) if scope != "pinfl" else {},
                "count": len(entries),
                "limit": limit,
                "wait": max(1, edge + window_ms - now_ms) / 1000,
            })
        order = list(SCOPES)
        rows.sort(key=lambda row: (order.index(row["scope"]), -row["count"]))
        return rows

    def _label(self, rows, pinfl_keys) -> None:
        """`who` — odam o'qiydigan nom (kompyuter, xodim, IP). JSHSHIR ochiq yozilmaydi."""
        device_pks = {row["parsed"]["device"] for row in rows if "device" in row["parsed"]}
        user_pks = {row["parsed"]["user"] for row in rows if "user" in row["parsed"]}
        tokens = DeviceToken.objects.select_related("computer__zone").in_bulk(device_pks)
        users = get_user_model().objects.in_bulk(user_pks)

        for row in rows:
            if row["scope"] == "pinfl":
                digits = pinfl_keys.get(row["key"], "")
                row["who"] = (
                    f"JSHSHIR ...{digits[-4:]}" if digits else "bitta JSHSHIR (kalitda yashirin)"
                )
                continue
            parsed, bits = row["parsed"], []
            if "device" in parsed:
                token = tokens.get(parsed["device"])
                bits.append(
                    f"{token.computer.label} ({token.computer.zone.name})" if token
                    else f"qurilma #{parsed['device']} (bazada yo'q)"
                )
            if "user" in parsed:
                user = users.get(parsed["user"])
                bits.append(f"xodim {user.get_username() if user else '#' + str(parsed['user'])}")
            if "ip" in parsed:
                bits.append(f"IP {parsed['ip']}")
            row["who"] = ", ".join(bits) or "?"
