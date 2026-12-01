"""
Sessiya tafsilotidagi hodisalar filtri (panel «Hodisalar» tab'i).

* `sessions/{id}/event-types/` — shu sessiyada bor turlar soni bilan;
* `sessions/{id}/events/?type=` — `type=a&type=b` va `type=a,b` (axios
  massivni `type[]` qilib yuboradi, panel shuning uchun vergul ishlatadi);
  noma'lum tur tashlanadi, yaroqsiz `min_severity` — filtrsiz (500 emas);
* viloyat doirasi — boshqa viloyat sessiyasi 404.
"""

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.proctoring.models import ProctoringEvent
from apps.proctoring.tests import factories
from apps.proctoring.tests.test_client_api import bearer


class SessionEventFilterTests(TestCase):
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
        now = timezone.now()
        for index, (kind, severity) in enumerate([
            ("window_blur", 1), ("window_blur", 2), ("window_blur", 1),
            ("navigation_blocked", 2), ("rdp_detected", 4),
        ]):
            ProctoringEvent.objects.create(
                session=self.session, type=kind, severity=severity,
                occurred_at=now - timedelta(seconds=index), payload={},
            )
        # Boshqa sessiya hodisasi hisobga kirmaydi.
        other = factories.make_session(computer=factories.make_computer(zone=self.zone))
        ProctoringEvent.objects.create(
            session=other, type="window_blur", severity=1, occurred_at=now, payload={},
        )

    def _events(self, query=""):
        response = self.client.get(f"/api/v1/sessions/{self.session.pk}/events/{query}")
        self.assertEqual(response.status_code, 200, response.content)
        return [row["type"] for row in response.json()["data"]["results"]]

    def test_event_types_counts_this_session_only(self):
        response = self.client.get(f"/api/v1/sessions/{self.session.pk}/event-types/")
        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()["data"]
        self.assertEqual(data["total"], 5)
        rows = {row["type"]: row for row in data["results"]}
        self.assertEqual(rows["window_blur"]["count"], 3)
        self.assertEqual(rows["window_blur"]["max_severity"], 2)
        self.assertEqual(rows["rdp_detected"]["max_severity"], 4)
        self.assertTrue(rows["rdp_detected"]["label"])
        # Ko'pidan ozigacha.
        self.assertEqual(data["results"][0]["type"], "window_blur")

    def test_type_filter_repeated_and_comma_forms(self):
        self.assertEqual(sorted(set(self._events("?type=rdp_detected"))), ["rdp_detected"])
        both = self._events("?type=rdp_detected,navigation_blocked")
        self.assertEqual(sorted(both), ["navigation_blocked", "rdp_detected"])
        repeated = self._events("?type=rdp_detected&type=navigation_blocked")
        self.assertEqual(sorted(repeated), ["navigation_blocked", "rdp_detected"])

    def test_unknown_type_is_ignored(self):
        """Faqat noma'lum tur — filtrsiz (hamma hodisa), 400 emas."""
        self.assertEqual(len(self._events("?type=no_such_type")), 5)
        self.assertEqual(self._events("?type=no_such_type,rdp_detected"), ["rdp_detected"])

    def test_min_severity_and_invalid_value(self):
        self.assertEqual(sorted(self._events("?min_severity=2")),
                         ["navigation_blocked", "rdp_detected", "window_blur"])
        self.assertEqual(len(self._events("?min_severity=abc")), 5)
        self.assertEqual(self._events("?type=window_blur&min_severity=2"), ["window_blur"])

    def test_other_region_session_is_hidden(self):
        foreign = factories.make_user(
            permissions=["sessions.view"], region=factories.make_region(),
        )
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=bearer(foreign))
        response = client.get(f"/api/v1/sessions/{self.session.pk}/event-types/")
        self.assertEqual(response.status_code, 404, response.content)
