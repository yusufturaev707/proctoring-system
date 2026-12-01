"""
JSHSHIR qidiruvi chegaralari: atomik oyna, Redis o'chganda zaxira, kalitli hash.

Qo'riqlanadi (`common/throttling.py`):

  1. ATOMIKLIK — bir kalitga parallel so'rovlar chegaradan oshib o'tmaydi
     (DRF kesh orqali "o'qi → qo'sh → yoz" qilardi va bir-birining yozuvini
     bosardi; butun bino bitta operator hisobida ishlaydi);
  2. REDIS O'CHSA chegara OCHILMAYDI — jarayon xotirasidagi zaxira ishlaydi
     (ilgari kesh `IGNORE_EXCEPTIONS` bilan bo'sh tarix qaytarardi), Redis
     esa har so'rovda qayta urilmaydi;
  3. JSHSHIR kaliti — kalitli HMAC (`TOKEN_HASH_KEY`), oddiy SHA-256 emas;
  4. ma'no DRF bilan bir xil: N so'rov / sirpanuvchi oyna, rad etilgani
     sanalmaydi, kutish — aniq.
"""

import hashlib
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, SimpleTestCase, override_settings
from redis.exceptions import ConnectionError as RedisConnectionError
from rest_framework.parsers import JSONParser
from rest_framework.request import Request

from apps.common import throttling
from apps.common.tests.utils import RedisStateMixin, clear_throttle_windows
from apps.common.throttling import (
    AtomicScopedThrottle,
    PinflLookupDeviceThrottle,
    PinflLookupOperatorThrottle,
    PinflLookupThrottle,
    ScopedThrottled,
    ScopeDetailsThrottleMixin,
    _LocalWindows,
    window_hit,
)
from apps.common.utils.crypto import _KeyCache

PINFL = "31234567890123"


def _lookup_request(pinfl):
    django_request = RequestFactory().post(
        "/api/v1/client/candidate/lookup/",
        data=json.dumps({"pinfl": pinfl, "exam_id": 1}),
        content_type="application/json",
        REMOTE_ADDR="8.8.8.8",
    )
    return Request(django_request, parsers=[JSONParser()])


class LocalWindowTests(SimpleTestCase):
    def test_limit_exact_wait_and_sliding(self):
        windows = _LocalWindows()
        self.assertEqual([windows.hit("k", 3, 60, t)[0] for t in (0, 10, 20)], [True] * 3)
        allowed, wait = windows.hit("k", 3, 60, 30)
        self.assertFalse(allowed)
        self.assertEqual(wait, 30)  # eng eski yozuv (0) 60 da chiqadi
        # Rad etilgani SANALMADI: 60 dan keyin bitta joy ochiladi.
        self.assertTrue(windows.hit("k", 3, 60, 60.5)[0])
        self.assertFalse(windows.hit("k", 3, 60, 61)[0])

    def test_keys_are_independent_and_capped(self):
        windows = _LocalWindows()
        windows.MAX_KEYS = 3
        for name in "abcd":
            windows.hit(name, 1, 60, 0)
        self.assertEqual(list(windows._data), ["b", "c", "d"])
        self.assertTrue(windows.hit("a", 1, 60, 1)[0])  # eng eskisi chiqarilgan edi


class FallbackTests(SimpleTestCase):
    def setUp(self):
        throttling.clear_local_windows()
        self.addCleanup(throttling.clear_local_windows)

    def test_redis_down_keeps_limit_closed(self):
        """Ilgari Redis o'chsa chegara jimgina OCHILARDI."""
        broken = mock.patch.object(
            throttling, "_redis_hit_many", side_effect=RedisConnectionError("down")
        )
        with broken as redis_hit, self.assertLogs("apps.common.throttling", "WARNING") as logs:
            results = [window_hit("k", 2, 3600, 100.0 + i)[0] for i in range(4)]
        self.assertEqual(results, [True, True, False, False])
        # Redis bir marta urildi, keyin `_REDIS_RETRY_S` davomida — zaxira.
        self.assertEqual(redis_hit.call_count, 1)
        self.assertEqual(len(logs.records), 1)

    def test_redis_is_retried_after_pause(self):
        with mock.patch.object(throttling, "_redis_hit_many", side_effect=OSError("down")):
            with self.assertLogs("apps.common.throttling", "WARNING"):
                window_hit("k", 5, 60, 1.0)
        throttling._redis_state["down_until"] = 0.0  # pauza o'tdi
        with mock.patch.object(throttling, "_redis_hit_many", return_value=(True, [0.0])) as redis_hit:
            with self.assertLogs("apps.common.throttling", "INFO") as logs:
                self.assertEqual(window_hit("k", 5, 60, 2.0), (True, 0.0))
        redis_hit.assert_called_once()
        self.assertIn("tiklandi", logs.output[0])

    def test_zero_limit_blocks(self):
        self.assertEqual(window_hit("k", 0, 60, 1.0), (False, 60.0))


class RedisWindowTests(RedisStateMixin, SimpleTestCase):
    def setUp(self):
        super().setUp()
        clear_throttle_windows()

    def test_semantics_match_drf(self):
        hits = [throttling._redis_hit("k", 3, 60, t) for t in (0, 10, 20, 30)]
        self.assertEqual([allowed for allowed, _ in hits], [True, True, True, False])
        self.assertEqual(hits[-1][1], 30.0)
        self.assertTrue(throttling._redis_hit("k", 3, 60, 60.5)[0])

        from apps.common.redis_client import get_redis

        key = throttling.RATE_KEY_PREFIX + "k"
        self.assertEqual(get_redis().zcard(key), 3)  # rad etilganlar yozilmagan
        self.assertLessEqual(get_redis().pttl(key), 60_000)

    def test_parallel_requests_never_exceed_limit(self):
        """Butun bino bitta hisob: 60 ta parallel so'rov, chegara 25 — aynan 25 o'tadi."""
        barrier = threading.Barrier(12)

        def attempt(index):
            if index < 12:
                barrier.wait()
            return throttling._redis_hit("building", 25, 3600, 1000.0 + index / 1000)[0]

        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(attempt, range(60)))
        self.assertEqual(sum(results), 25)


class _PinflTwoPerHour(PinflLookupThrottle):
    THROTTLE_RATES = {"pinfl_lookup": "2/hour"}


class PinflKeyTests(SimpleTestCase):
    def setUp(self):
        throttling.clear_local_windows()
        self.addCleanup(throttling.clear_local_windows)
        _KeyCache.reset()
        self.addCleanup(_KeyCache.reset)

    def ident(self, pinfl):
        return PinflLookupThrottle().get_ident_value(_lookup_request(pinfl), None)

    def test_key_is_keyed_hmac_not_plain_hash(self):
        ident = self.ident(PINFL)
        self.assertNotIn(PINFL, ident)
        self.assertNotEqual(ident, hashlib.sha256(PINFL.encode()).hexdigest()[:32])
        _KeyCache.reset()
        with override_settings(TOKEN_HASH_KEY="boshqa-kalit"):
            self.assertNotEqual(self.ident(PINFL), ident)

    def test_padding_does_not_give_new_budget(self):
        self.assertEqual(self.ident(" " + PINFL + " "), self.ident(PINFL))
        self.assertIsNone(self.ident(""))

    def test_throttle_counts_per_pinfl(self):
        with mock.patch.object(throttling, "_redis_hit_many", side_effect=RedisConnectionError("x")), \
                self.assertLogs("apps.common.throttling", "WARNING"):
            results = [_PinflTwoPerHour().allow_request(_lookup_request(PINFL), None) for _ in range(3)]
            other = _PinflTwoPerHour().allow_request(_lookup_request("41234567890123"), None)
            throttle = _PinflTwoPerHour()
            throttle.allow_request(_lookup_request(PINFL), None)
        self.assertEqual(results, [True, True, False])
        self.assertTrue(other)
        self.assertGreater(throttle.wait(), 3500)

    def test_disabled_rate_never_touches_store(self):
        """Test sozlamalarida chegara o'chiq (`None`) — oyna umuman ochilmaydi."""
        with mock.patch.object(throttling, "window_hit") as hit:
            self.assertTrue(PinflLookupThrottle().allow_request(_lookup_request(PINFL), None))
        hit.assert_not_called()

    def test_all_lookup_layers_are_atomic(self):
        for cls in (PinflLookupThrottle, PinflLookupDeviceThrottle, PinflLookupOperatorThrottle):
            with self.subTest(cls=cls.__name__):
                self.assertTrue(issubclass(cls, AtomicScopedThrottle))


# --------------------------------------------------------------------------
# Bitta kompyuter butun binoni to'xtatmaydi ("hammasi yoki hech biri")
# --------------------------------------------------------------------------
class _Device3(PinflLookupDeviceThrottle):
    THROTTLE_RATES = {"pinfl_lookup_device": "3/hour"}


class _Account5(PinflLookupOperatorThrottle):
    THROTTLE_RATES = {"pinfl_lookup_operator": "5/hour"}


class _Pinfl1(PinflLookupThrottle):
    THROTTLE_RATES = {"pinfl_lookup": "1/hour"}


class _LookupView(ScopeDetailsThrottleMixin):
    """`CandidateLookupView` ning chegaralar qismi (tarmoqsiz, bazasiz)."""

    throttle_classes = (_Pinfl1, _Device3, _Account5)

    def get_throttles(self):
        return [cls() for cls in self.throttle_classes]


_ACCOUNT = SimpleNamespace(pk=7, is_authenticated=True)


def _machine_request(computer, pinfl=None):
    return SimpleNamespace(
        device=SimpleNamespace(pk=computer), user=_ACCOUNT,
        META={"REMOTE_ADDR": "8.8.8.8"}, data={"pinfl": pinfl} if pinfl else {},
    )


def _send(computer, pinfl=None, view=None):
    try:
        (view or _LookupView()).check_throttles(_machine_request(computer, pinfl))
    except ScopedThrottled as exc:
        return exc.extra["scope"]
    return True


class _BuildingScenario:
    """Bir bino, bitta operator hisobi: Redis bilan ham, zaxira bilan ham bir xil."""

    def test_blocked_computer_does_not_eat_building_budget(self):
        """Ilgari: 1-kompyuterning rad etilgan so'rovlari hisob byudjetini yeb, 2-sini to'sardi."""
        first = [_send(1) for _ in range(20)]
        self.assertEqual(first.count(True), 3)
        self.assertEqual(set(first[3:]), {"device"})
        # Hisobdan faqat 3 ta ketdi — qolgan kompyuterlar 2 ta qidira oladi.
        self.assertEqual([_send(2), _send(3), _send(4)], [True, True, "operator"])

    def test_blocked_pinfl_is_not_counted_anywhere(self):
        self.assertTrue(_send(1, PINFL))
        for _ in range(5):
            self.assertEqual(_send(1, PINFL), "pinfl")
        # Rad etilgan 5 ta JSHSHIR so'rovi kompyuter va hisobga yozilmagan:
        # shu kompyuter yana 2 ta, bino jami 5 ta.
        self.assertEqual([_send(1), _send(1), _send(1)], [True, True, "device"])

    def test_plain_throttles_not_touched_when_atomic_blocks(self):
        plain = mock.Mock(public_scope="x", allow_request=mock.Mock(return_value=True))

        class View(_LookupView):
            def get_throttles(self):
                return [_Device3(), _Account5(), plain]

        for _ in range(3):
            self.assertTrue(_send(1, view=View()))
        self.assertEqual(_send(1, view=View()), "device")
        self.assertEqual(plain.allow_request.call_count, 3)


class BuildingFallbackTests(_BuildingScenario, SimpleTestCase):
    def setUp(self):
        throttling.clear_local_windows()
        self.addCleanup(throttling.clear_local_windows)
        _KeyCache.reset()
        throttling._redis_state["down_until"] = float("inf")  # faqat zaxira


class BuildingRedisTests(_BuildingScenario, RedisStateMixin, SimpleTestCase):
    def setUp(self):
        super().setUp()
        clear_throttle_windows()
        _KeyCache.reset()

    def test_parallel_machines_respect_both_limits(self):
        """12 kompyuter parallel, hisob 5: aynan 5 o'tadi, hech kim kompyuter limitidan oshmaydi."""
        barrier = threading.Barrier(12)

        def machine(computer):
            barrier.wait()
            return [_send(computer) for _ in range(4)].count(True)

        with ThreadPoolExecutor(max_workers=12) as pool:
            passed = list(pool.map(machine, range(1, 13)))
        self.assertEqual(sum(passed), 5)
        self.assertLessEqual(max(passed), 3)
