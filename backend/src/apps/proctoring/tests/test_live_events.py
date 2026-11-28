"""
`sessions/live-events/` — jonli lentani uzilishdan keyin to'ldirish.

Channel layer xabarni saqlamaydi: WebSocket uzilgan oraliqdagi hodisa
(banner ham) aks holda panelga hech qachon chiqmasdi. Endpoint WebSocket
`event` xabari bilan BIR XIL shakl va chegarani beradi.
"""

from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.proctoring.api.v1.views import LIVE_EVENTS_BACKFILL_MAX_S
from apps.proctoring.models import ExamSession, ProctoringEvent
from apps.proctoring.tests import factories
from apps.proctoring.tests.test_client_api import bearer

URL = "/api/v1/sessions/live-events/"


class LiveEventsBackfillTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.zone = factories.make_zone()
        self.session = factories.make_session(
            computer=factories.make_computer(zone=self.zone), status="in_progress"
        )
        self.client = APIClient()
        self.client.credentials(
            HTTP_AUTHORIZATION=bearer(factories.make_user(permissions=["sessions.view"]))
        )
        self.now = timezone.now()

    def _event(self, *, severity=4, ago_s=10, type="rdp_detected", payload=None, session=None):
        return ProctoringEvent.objects.create(
            session=session or self.session,
            type=type,
            severity=severity,
            occurred_at=self.now - timedelta(seconds=ago_s),
            payload=payload or {},
        )

    def _get(self, since=None, zones=None):
        params = {
            "zones": str(self.zone.pk) if zones is None else zones,
            "since": (since or self.now - timedelta(minutes=5)).isoformat(),
        }
        response = self.client.get(URL, params)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["data"]["results"]

    def test_shape_matches_the_websocket_event(self):
        """`detail` — WebSocket'dagi oq ro'yxat: begona kalit panelga o'tmaydi."""
        self._event(payload={"processes": ["AnyDesk"], "neutralized": False, "secret": "x" * 500})

        (row,) = self._get()
        self.assertEqual(row["session_id"], self.session.pk)
        self.assertEqual(row["event_type"], "rdp_detected")
        self.assertEqual(row["severity"], 4)
        self.assertEqual(row["detail"], {"processes": ["AnyDesk"], "neutralized": False})
        self.assertIn("occurred_at", row)

    def test_only_events_the_websocket_would_send(self):
        """Chegara `MONITOR_MIN_SEVERITY` — lentada bo'lmaganini to'ldirish ham bermaydi."""
        minimum = settings.PROCTORING["MONITOR_MIN_SEVERITY"]
        self._event(severity=minimum - 1, type="window_blur")
        kept = self._event(severity=minimum, type="hotkey_blocked")

        self.assertEqual([row["id"] for row in self._get()], [kept.pk])

    def test_window_starts_at_since(self):
        self._event(ago_s=600)
        recent = self._event(ago_s=30)

        rows = self._get(since=self.now - timedelta(minutes=2))
        self.assertEqual([row["id"] for row in rows], [recent.pk])

    def test_window_is_capped(self):
        """Juda eski `since` cheklanadi — so'rov partitsiyalar bo'ylab cho'zilmaydi."""
        self._event(ago_s=LIVE_EVENTS_BACKFILL_MAX_S + 120)
        recent = self._event(ago_s=60)

        rows = self._get(since=self.now - timedelta(days=3))
        self.assertEqual([row["id"] for row in rows], [recent.pk])

    def test_finished_session_events_are_included(self):
        """Uzilish paytida yakunlangan sessiyaning hodisasi ham lentaga kerak."""
        self._event()
        ExamSession.objects.filter(pk=self.session.pk).update(status="terminated")

        self.assertEqual(len(self._get()), 1)

    def test_session_finished_before_the_window_is_skipped(self):
        """Oynadan oldin yakunlangan sessiya qidirilmaydi (ertalabki smena)."""
        early = factories.make_session(
            computer=factories.make_computer(zone=self.zone),
            status="finished", finished_at=self.now - timedelta(hours=2),
        )
        self._event(session=early, ago_s=30)  # soati adashgan client — baribir tashlanadi

        self.assertEqual(self._get(since=self.now - timedelta(minutes=5)), [])

    def test_other_zone_is_not_returned(self):
        other = factories.make_session(computer=factories.make_computer(), status="in_progress")
        self._event(session=other)

        self.assertEqual(self._get(), [])

    def test_newest_first(self):
        older = self._event(ago_s=50)
        newer = self._event(ago_s=5)

        self.assertEqual([row["id"] for row in self._get()], [newer.pk, older.pk])

    def test_since_is_required(self):
        response = self.client.get(URL, {"zones": str(self.zone.pk)})
        self.assertEqual(response.status_code, 400, response.content)

    def test_no_zones_returns_nothing(self):
        self._event()
        self.assertEqual(self._get(zones="abc,"), [])
