"""
`manage.py pinfl_unblock` — JSHSHIR qidiruvi chegarasini qo'lda ochish.

Qo'riqlanadigan qoidalar:

  1. Standartda FAQAT O'QIYDI; `--apply` faqat HOZIR TO'LGAN oynalarni
     o'chiradi — boshqalarning hisobiga tegilmaydi;
  2. kalit prefikslari bir-birining ichida (`..._pinfl_lookup_` —
     `..._pinfl_lookup_device_` boshi): operator/qurilma kaliti "JSHSHIR"
     bo'lib ko'rinmaydi va `--scope pinfl` uni o'chirmaydi (qo'lda yozilgan
     birinchi skriptdagi xato);
  3. `--computer` / `--pinfl` — faqat o'sha nishon; JSHSHIR ekranga va
     log'ga ochiq chiqmaydi;
  4. ochilgandan keyin haqiqiy chegara yana so'rovni o'tkazadi.
"""

import time
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import SimpleTestCase, TestCase
from redis.exceptions import ConnectionError as RedisConnectionError

from apps.common import throttling
from apps.common.management.commands import pinfl_unblock
from apps.common.management.commands.pinfl_unblock import parse_ident
from apps.common.redis_client import get_redis
from apps.common.tests.utils import RedisStateMixin
from apps.proctoring.tests.factories import make_device, make_user

PINFL = "31234567890123"
RATES = {
    "pinfl_lookup_device": "3/hour",
    "pinfl_lookup_operator": "50/hour",
    "pinfl_lookup": "2/hour",
}
Device = throttling.PinflLookupDeviceThrottle
Operator = throttling.PinflLookupOperatorThrottle
Pinfl = throttling.PinflLookupThrottle


def cache_key(cls, ident):
    return cls.cache_format % {"scope": cls.scope, "ident": ident}


def fill(cls, ident, count):
    """Oynaga `count` ta so'rov — haqiqiy yo'l bilan (`windows_hit`, Lua)."""
    key = cache_key(cls, ident)
    for _ in range(count):
        throttling.windows_hit([(key, 10_000, 3600)], time.time())
    return key


def is_open(cls, ident):
    limit = int(RATES[cls.scope].split("/")[0])
    return throttling.window_hit(cache_key(cls, ident), limit, 3600, time.time())[0]


class PinflUnblockTests(RedisStateMixin, TestCase):
    def setUp(self):
        super().setUp()
        throttling.clear_local_windows()
        patcher = mock.patch.object(throttling.BaseScopedThrottle, "THROTTLE_RATES", RATES)
        patcher.start()
        self.addCleanup(patcher.stop)

        self.user = make_user(username="op_tashkent")
        self.blocked = make_device()
        self.busy = make_device()
        self.blocked_ident = f"dev:{self.blocked.pk}:user:{self.user.pk}"
        self.busy_ident = f"dev:{self.busy.pk}:user:{self.user.pk}"
        fill(Device, self.blocked_ident, 3)        # to'lgan
        fill(Device, self.busy_ident, 2)           # to'lmagan
        # Operator kaliti JSHSHIR chegarasidan (2) ko'p, o'zinikidan (50) kam —
        # "JSHSHIR" bo'lib ko'rinmasligi va o'chmasligi kerak.
        self.operator_key = fill(Operator, f"user:{self.user.pk}", 5)

    def run_command(self, *args):
        out = StringIO()
        call_command("pinfl_unblock", *args, stdout=out)
        return out.getvalue()

    def test_default_only_lists(self):
        output = self.run_command()

        self.assertIn(self.blocked.computer.label, output)
        self.assertIn("op_tashkent", output)
        self.assertNotIn(self.busy.computer.label, output)
        self.assertNotIn("JSHSHIR", output)  # operator kaliti "JSHSHIR" bo'lib chiqmaydi
        self.assertIn("--apply", output)
        self.assertFalse(is_open(Device, self.blocked_ident))

    def test_apply_opens_only_full_windows(self):
        with self.assertLogs(pinfl_unblock.log, "WARNING"):
            output = self.run_command("--apply")

        self.assertIn("1 ta blok ochildi", output)
        self.assertTrue(is_open(Device, self.blocked_ident))
        # Boshqalarning hisobi joyida: to'lmagan kompyuter 3-so'rovni oladi, 4-ni emas.
        self.assertTrue(is_open(Device, self.busy_ident))
        self.assertFalse(is_open(Device, self.busy_ident))
        self.assertEqual(get_redis().zcard(throttling.RATE_KEY_PREFIX + self.operator_key), 5)

    def test_scope_pinfl_does_not_touch_other_scopes(self):
        output = self.run_command("--scope", "pinfl", "--apply")

        self.assertIn("Bloklangan yo'q", output)
        self.assertFalse(is_open(Device, self.blocked_ident))
        self.assertEqual(get_redis().zcard(throttling.RATE_KEY_PREFIX + self.operator_key), 5)

    def test_computer_filter_by_inventory_code(self):
        other_ident = f"dev:{make_device().pk}:user:{self.user.pk}"
        fill(Device, other_ident, 3)

        with self.assertLogs(pinfl_unblock.log, "WARNING"):
            self.run_command("--computer", self.blocked.computer.inventory_code, "--apply")

        self.assertTrue(is_open(Device, self.blocked_ident))
        self.assertFalse(is_open(Device, other_ident))

    def test_unknown_computer_is_error(self):
        with self.assertRaises(CommandError):
            self.run_command("--computer", "NO-SUCH-PC")

    def test_pinfl_target_is_masked(self):
        ident = throttling.pinfl_ident(PINFL)
        fill(Pinfl, ident, 2)
        other = throttling.pinfl_ident("39999999999999")
        fill(Pinfl, other, 2)

        with self.assertLogs(pinfl_unblock.log, "WARNING") as logs:
            output = self.run_command("--pinfl", PINFL, "--apply")

        self.assertIn("JSHSHIR ...0123", output)
        self.assertNotIn(PINFL, output + "\n".join(logs.output))
        self.assertTrue(is_open(Pinfl, ident))
        self.assertFalse(is_open(Pinfl, other))
        self.assertFalse(is_open(Device, self.blocked_ident))

    def test_disabled_rates_report_nothing(self):
        with mock.patch.object(
            throttling.BaseScopedThrottle, "THROTTLE_RATES", dict.fromkeys(RATES)
        ):
            output = self.run_command("--apply")

        self.assertIn("Bloklangan yo'q", output)
        self.assertFalse(is_open(Device, self.blocked_ident))


class RedisDownTests(SimpleTestCase):
    def test_redis_error_points_to_restart(self):
        client = mock.Mock()
        client.scan_iter.side_effect = RedisConnectionError("down")
        rates = mock.patch.object(throttling.BaseScopedThrottle, "THROTTLE_RATES", RATES)
        with rates, mock.patch.object(pinfl_unblock, "get_redis", return_value=client):
            with self.assertRaisesMessage(CommandError, "proctoring-api"):
                call_command("pinfl_unblock", stdout=StringIO())


class ParseIdentTests(SimpleTestCase):
    def test_shapes(self):
        cases = {
            "dev:5:user:7": {"device": 5, "user": 7},
            "dev:5:10.0.0.1": {"device": 5, "ip": "10.0.0.1"},
            "dev:5:::1": {"device": 5, "ip": "::1"},
            "user:7:ip:10.0.0.1": {"user": 7, "ip": "10.0.0.1"},
            "user:7:ip:fe80::1": {"user": 7, "ip": "fe80::1"},
            "user:7": {"user": 7},
            "ip:8.8.8.8": {"ip": "8.8.8.8"},
        }
        for ident, expected in cases.items():
            with self.subTest(ident=ident):
                self.assertEqual(parse_ident(ident), expected)
