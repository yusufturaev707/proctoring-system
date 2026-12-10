"""
Sessiya yakunini ntest'ga yuborish (`integrations/exam_platform.py`).

Qo'riqlanadigan qoidalar:

  1. Kalit o'chiq (`BASE_REPORT_RESULT`, standart) — HTTP so'rov yo'q,
     vazifa navbatga ham qo'yilmaydi.
  2. 4xx (ntest endpointni bilmasa — 405) — yakuniy: qayta urinilmaydi
     va breaker'ni OCHMAYDI (aks holda Dashboard "platforma ishlamayapti"
     derdi, JSHSHIR tekshiruvi esa ishlab turardi).
  3. Tarmoq/408/429/5xx va ochiq breaker — vaqtinchalik, qayta urinish.
  4. Urinishlar tugasa — WARNING va qaytish, `MaxRetriesExceededError` emas.
"""

from unittest import mock

import requests
from celery.exceptions import Retry
from django.conf import settings
from django.test import TestCase, override_settings

from apps.common.tests.utils import RedisStateMixin
from apps.integrations import exam_platform
from apps.proctoring import tasks
from apps.proctoring.services import session as session_service


def platform(**overrides):
    conf = {
        **settings.EXTERNAL_PLATFORM,
        "MOCK": False,
        "REPORT_RESULT": True,
        "BASE_URL": "https://ntest.example.uz/",
        **overrides,
    }
    return override_settings(EXTERNAL_PLATFORM=conf)


def response(status: int, text: str = "") -> mock.Mock:
    return mock.Mock(status_code=status, text=text)


class ReportResultTests(RedisStateMixin, TestCase):
    def report(self, side_effect):
        http = mock.Mock()
        http.post.side_effect = side_effect
        with mock.patch.object(exam_platform, "_get_session", return_value=http):
            outcome = exam_platform.get_client().report_result(
                session_id="s-1", status="finished", meta={"reason": "done"},
            )
        return outcome, http

    @platform()
    def test_success_posts_result(self):
        outcome, http = self.report([response(200)])

        self.assertEqual(outcome, exam_platform.REPORT_SENT)
        args, kwargs = http.post.call_args
        self.assertEqual(args[0], "https://ntest.example.uz/api/v1/exam/session-result")
        self.assertEqual(
            kwargs["json"],
            {"session_id": "s-1", "status": "finished", "meta": {"reason": "done"}},
        )

    @platform()
    def test_client_error_is_final_and_keeps_breaker_closed(self):
        """405 — har sessiyada takrorlansa ham breaker yopiq qoladi."""
        threshold = settings.EXTERNAL_PLATFORM["CB_FAIL_THRESHOLD"]
        with self.assertLogs("apps.integrations.exam_platform", "ERROR"):
            for _ in range(threshold + 2):
                outcome, _http = self.report([response(405)])
                self.assertEqual(outcome, exam_platform.REPORT_REJECTED)

        health = exam_platform.platform_health()
        self.assertEqual(health["state"], "closed")
        self.assertEqual(health["failures"], 0)

    @platform()
    def test_transient_errors_are_retried(self):
        for side_effect in ([response(503)], [response(429)], requests.ConnectionError("x")):
            with self.subTest(side_effect=side_effect):
                self.assertEqual(self.report(side_effect)[0], exam_platform.REPORT_RETRY)

    @platform(CB_FAIL_THRESHOLD=2)
    def test_open_breaker_skips_the_request(self):
        # Ikkitasi breaker'ni ochadi, uchinchisi — bitta sinov chaqiruvi
        # (probe), u ham yiqiladi; to'rtinchisi tashqi API'ga tegmaydi.
        for _ in range(3):
            self.report([response(503)])

        outcome, http = self.report([response(200)])

        self.assertEqual(outcome, exam_platform.REPORT_RETRY)
        http.post.assert_not_called()


class ReportDisabledTests(TestCase):
    @platform(REPORT_RESULT=False)
    def test_disabled_makes_no_request(self):
        with mock.patch.object(exam_platform, "_get_session") as get_session:
            outcome = exam_platform.get_client().report_result(
                session_id="s-1", status="finished", meta={},
            )
        self.assertEqual(outcome, exam_platform.REPORT_DISABLED)
        get_session.assert_not_called()

    def test_disabled_is_the_default(self):
        """`settings/test.py` production standartini mahkamlaydi."""
        self.assertFalse(exam_platform.report_enabled())

    def test_disabled_task_is_not_queued(self):
        with mock.patch.object(tasks.report_session_result, "delay") as delay:
            session_service._notify_external(mock.Mock(public_id="s-1"), "finished", {})
        delay.assert_not_called()

    @platform()
    def test_enabled_task_is_queued(self):
        with mock.patch.object(tasks.report_session_result, "delay") as delay:
            session_service._notify_external(mock.Mock(public_id="s-1"), "finished", {})
        delay.assert_called_once_with("s-1", "finished", {})


class ReportTaskTests(TestCase):
    ARGS = ("s-1", "finished", {})

    def patched(self, outcome):
        return mock.patch.object(
            exam_platform.ExamPlatformClient, "report_result", return_value=outcome
        )

    def test_rejected_is_not_retried(self):
        with self.patched(exam_platform.REPORT_REJECTED) as report:
            result = tasks.report_session_result.apply(args=self.ARGS, throw=True)
        self.assertEqual(result.result["outcome"], exam_platform.REPORT_REJECTED)
        report.assert_called_once()

    def test_transient_error_is_retried(self):
        with self.patched(exam_platform.REPORT_RETRY):
            with self.assertRaises(Retry):
                tasks.report_session_result.apply(args=self.ARGS, throw=True)

    def test_gives_up_quietly_after_last_retry(self):
        task = tasks.report_session_result
        task.push_request(retries=tasks.REPORT_MAX_RETRIES)
        try:
            with self.patched(exam_platform.REPORT_RETRY), \
                    self.assertLogs("apps.proctoring.tasks", "WARNING"):
                result = task.run(*self.ARGS)
        finally:
            task.pop_request()
        self.assertEqual(result["outcome"], "failed")
