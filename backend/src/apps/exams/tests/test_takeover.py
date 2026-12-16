"""
Erkin rejim: shu mashinada TASHLAB KETILGAN joyni yangi talabgor egallaydi.

A talabgor «Sahifani yopish» ni bosdi (sessiya ochiq, kuzatuv to'xtagan)
yoki Ctrl+Q bilan chiqdi (sessiya yakunlangan, joy band) — ilgari shu
kompyuterga kelgan B `computer_busy` olardi va joyni faqat panel
bo'shatardi (foydalanuvchi qarori, 16.12.2026).

Qo'riqlanadigan qoidalar (`bookings.takeover_plan`, `claim_for_session`):

  * JSHSHIR tekshiruvi joyga TEGMAYDI — faqat `takeover` belgisi;
    egallash `proctoring/start/` da, qulf ostida, shart QAYTA tekshirilib;
  * ochiq sessiya faqat SHU qurilma + shu kompyuterda VA (kuzatuv client
    tomonidan to'xtatilgan YOKI heartbeat eskirgan) bo'lsa yopiladi —
    tirik imtihon (heartbeat yangi, kuzatuv ishlayapti) HECH QACHON;
  * Redis o'qilmasa — tirik deb hisoblanadi;
  * oldindan biriktirilgan, hali kelmagan egasining joyi olinmaydi;
  * belgisiz (tekshiruvda joy bo'sh edi) start — avvalgidek `computer_busy`;
  * egasining sessiyasi `expired` + `taken_over_by`, joy — yakun sifatida
    (`seat_release.by = takeover`); Redis tozalash — `on_commit`, ya'ni
    start yiqilsa egasining sessiyasi va tokeni joyida qoladi.
"""

import time
from datetime import timedelta
from unittest import mock

from django.conf import settings
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone
from redis.exceptions import ConnectionError as RedisConnectionError

from apps.common.exceptions import ComputerBusy
from apps.common.redis_client import get_redis
from apps.common.tests.utils import RedisStateMixin
from apps.common.utils.crypto import mask_pinfl
from apps.exams import bookings
from apps.exams.models import ComputerBooking
from apps.proctoring.models import AuditLog, ExamSession, ProctoringState
from apps.proctoring.services import session as session_service
from apps.proctoring.services import state as session_state
from apps.proctoring.tests import factories
from apps.proctoring.tests.test_camera_api import CameraApiTestCase

A = "30000000000101"
B = "30000000000102"


def free_seat_meta(computer, **extra):
    return {"seat": {**bookings.computer_payload(computer), "auto_assign": True, **extra}}


class TakeoverTests(RedisStateMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.zone = factories.make_zone()
        self.pc = factories.make_computer(zone=self.zone, number=1)
        self.device = factories.make_device(computer=self.pc)
        self.schedule = factories.make_schedule(zone=self.zone)
        bookings.generate_seats(self.schedule)

    # --- yordamchilar ---------------------------------------------------
    def _seat(self):
        return ComputerBooking.objects.get(schedule=self.schedule, computer=self.pc)

    def _session(self, pinfl, *, device=None, **kwargs):
        return factories.make_session(
            device=device or self.device, computer=self.pc, exam=self.schedule.exam,
            schedule=self.schedule, pinfl=pinfl, **kwargs,
        )

    def _a_in_exam(self, *, proctoring_state=ProctoringState.ACTIVE, device=None):
        """A shu kompyuterda imtihonda: joy start'da unga yozilgan."""
        session = self._session(
            A, device=device, proctoring_state=proctoring_state, meta=free_seat_meta(self.pc)
        )
        bookings.claim_for_session(session)
        self.assertEqual(self._seat().pinfl, A)
        return session

    @staticmethod
    def _heartbeat(session, *, age_s=0):
        session_state.touch_heartbeat(session.pk)
        get_redis().hset(session_state.state_key(session.pk), "hb", int(time.time()) - age_s)

    def _lookup(self, pinfl=B):
        return bookings.resolve_candidate_seat(
            schedule=self.schedule, pinfl=pinfl, device=self.device,
            machine_uuid=self.pc.machine_uuid, mac_address=self.pc.mac_address,
            booking_required=False,
        )

    def _start_b(self, seat):
        b_session = self._session(B, meta={"seat": seat})
        return b_session, bookings.claim_for_session(b_session)

    # --- «Sahifani yopish» -----------------------------------------------
    def test_closed_page_seat_goes_to_next_candidate_on_start(self):
        a_session = self._a_in_exam(proctoring_state=ProctoringState.COMPLETED)
        self._heartbeat(a_session)  # hali yangi — kuzatuv to'xtagani yetadi

        seat = self._lookup()

        self.assertEqual((seat["computer_id"], seat["auto_assign"], seat["takeover"]),
                         (self.pc.pk, True, True))
        # JSHSHIR tekshiruvi joyga va A ga TEGMAYDI.
        self.assertEqual(self._seat().pinfl, A)
        a_session.refresh_from_db()
        self.assertEqual(a_session.status, ExamSession.Status.IN_PROGRESS)

        with self.captureOnCommitCallbacks(execute=True):
            b_session, claimed = self._start_b(seat)

        booking = self._seat()
        self.assertEqual((booking.pinfl, booking.is_booked, booking.finished_count), (B, True, 1))
        self.assertEqual(claimed.takeover["pinfl"], mask_pinfl(A))
        self.assertEqual(claimed.takeover["closed"], [str(a_session.public_id)])
        a_session.refresh_from_db()
        self.assertEqual(a_session.status, ExamSession.Status.EXPIRED)
        self.assertEqual(a_session.meta["taken_over_by"], str(b_session.public_id))
        release = a_session.meta["seat_release"]
        self.assertEqual((release["by"], release["session"], release["booking_id"]),
                         ("takeover", str(b_session.public_id), booking.pk))
        # Redis — commit'dan keyin tozalangan.
        self.assertEqual(session_state.get_state(a_session.pk), {})

    def test_live_exam_is_never_taken(self):
        """Kuzatuv ishlayapti va heartbeat yangi — joy band."""
        a_session = self._a_in_exam()
        self._heartbeat(a_session)

        with self.assertRaises(ComputerBusy):
            self._lookup()
        a_session.refresh_from_db()
        self.assertEqual(a_session.status, ExamSession.Status.IN_PROGRESS)

    def test_stale_heartbeat_frees_the_seat(self):
        """Client qulagan / tok o'chgan: kuzatuv `active`, heartbeat eski."""
        a_session = self._a_in_exam()
        self._heartbeat(a_session, age_s=settings.PROCTORING["HEARTBEAT_TIMEOUT"] + 5)

        self.assertTrue(self._lookup()["takeover"])

    def test_session_on_another_device_is_not_taken(self):
        """Shu kompyuterga boshqa qurilma (eski client nusxasi) — isbot yo'q."""
        old_device = factories.make_device(computer=self.pc)
        self._a_in_exam(proctoring_state=ProctoringState.COMPLETED, device=old_device)

        with self.assertRaises(ComputerBusy):
            self._lookup()

    def test_unreadable_redis_counts_as_alive(self):
        self._a_in_exam()
        with mock.patch.object(session_state, "get_state", side_effect=RedisConnectionError("down")):
            with self.assertRaises(ComputerBusy):
                self._lookup()

    # --- Ctrl+Q bilan chiqish (sessiya yakunlangan, joy band) ------------
    def test_exited_candidate_seat_is_recorded_as_a_finish(self):
        a_session = self._a_in_exam()
        session_service.finish_session(a_session, reason="Dasturdan chiqildi")
        self.assertTrue(self._seat().is_booked)

        b_session, claimed = self._start_b(self._lookup())

        self.assertEqual((self._seat().pinfl, self._seat().finished_count), (B, 1))
        self.assertEqual(claimed.takeover["closed"], [])
        a_session.refresh_from_db()
        self.assertEqual(a_session.status, ExamSession.Status.FINISHED)
        self.assertEqual(a_session.meta["seat_release"]["by"], "takeover")
        self.assertNotIn("taken_over_by", a_session.meta)

    # --- oldindan biriktirilgan joy ---------------------------------------
    def test_pre_assigned_seat_is_not_taken(self):
        bookings.assign(self.schedule, A, computer=self.pc)
        with self.assertRaises(ComputerBusy):
            self._lookup()

    def test_pre_assigned_after_an_earlier_attempt_is_not_taken(self):
        """A ning eski urinishi bron YOZILISHIDAN OLDIN tugagan — u hali kelmagan."""
        earlier = self._session(A, status=ExamSession.Status.FINISHED)
        ExamSession.objects.filter(pk=earlier.pk).update(
            finished_at=timezone.now() - timedelta(hours=1)
        )
        bookings.assign(self.schedule, A, computer=self.pc)

        with self.assertRaises(ComputerBusy):
            self._lookup()

    # --- start'dagi qayta tekshiruv ----------------------------------------
    def test_start_without_marker_does_not_take(self):
        """Tekshiruvda joy bo'sh edi, start'gacha band bo'ldi — avvalgidek band."""
        self._a_in_exam(proctoring_state=ProctoringState.COMPLETED)
        with self.assertRaises(ComputerBusy):
            self._start_b(bookings.computer_payload(self.pc) | {"auto_assign": True})
        self.assertEqual(self._seat().pinfl, A)

    def test_owner_back_alive_before_start_keeps_the_seat(self):
        a_session = self._a_in_exam()
        self._heartbeat(a_session, age_s=settings.PROCTORING["HEARTBEAT_TIMEOUT"] + 5)
        seat = self._lookup()
        self._heartbeat(a_session)  # A qaytdi

        with self.assertRaises(ComputerBusy):
            self._start_b(seat)
        a_session.refresh_from_db()
        self.assertEqual(a_session.status, ExamSession.Status.IN_PROGRESS)
        self.assertEqual(self._seat().pinfl, A)

    def test_failed_start_rolls_back_and_keeps_owner_token(self):
        """Joy yozilmasa — A ning sessiyasi ham, Redis'i ham joyida (`on_commit`)."""
        a_session = self._a_in_exam(proctoring_state=ProctoringState.COMPLETED)
        self._heartbeat(a_session)
        seat = self._lookup()
        original = ComputerBooking.save

        def flaky(booking, *args, **kwargs):
            if booking.pinfl == B:
                raise IntegrityError("parallel")
            return original(booking, *args, **kwargs)

        with self.captureOnCommitCallbacks(execute=True) as callbacks:
            with mock.patch.object(ComputerBooking, "save", flaky):
                with self.assertRaises(ComputerBusy), transaction.atomic():
                    self._start_b(seat)

        self.assertEqual(callbacks, [])
        a_session.refresh_from_db()
        self.assertEqual(a_session.status, ExamSession.Status.IN_PROGRESS)
        self.assertNotIn("taken_over_by", a_session.meta)
        self.assertEqual((self._seat().pinfl, self._seat().finished_count), (A, 0))
        self.assertIn("hb", session_state.get_state(a_session.pk))


class TakeoverStartApiTests(CameraApiTestCase):
    """`proctoring/start/` — kimdan olingani sessiyada va auditda."""

    def setUp(self):
        super().setUp()
        self.schedule = factories.make_schedule(zone=self.zone)
        bookings.generate_seats(self.schedule)
        self.a_session = factories.make_session(
            device=self.device, computer=self.computer, exam=self.schedule.exam,
            schedule=self.schedule, pinfl=A, proctoring_state=ProctoringState.COMPLETED,
            meta=free_seat_meta(self.computer),
        )
        bookings.claim_for_session(self.a_session)
        self.b_session = factories.make_session(
            device=self.device, computer=self.computer, exam=self.schedule.exam,
            schedule=self.schedule, pinfl=B, status="ready",
            meta=free_seat_meta(self.computer, takeover=True),
        )
        self.token = session_service.issue_session_token(self.b_session)

    def test_start_records_whose_seat_was_taken(self):
        from django.urls import reverse

        from apps.proctoring.tests.test_client_api import bearer

        with mock.patch.dict(settings.PROCTORING, {"REQUIRE_CAMERA_CHECK": False}):
            response = self.client.post(
                reverse("client-proctoring-start"), {}, format="json",
                HTTP_AUTHORIZATION=bearer(self.user),
                HTTP_X_DEVICE_ID=self.device.device_id,
                HTTP_X_PROCTORING_SESSION=self.token,
                REMOTE_ADDR="8.8.8.8",
            )

        self.assertEqual(response.status_code, 200, response.content)
        self.b_session.refresh_from_db()
        took_over = self.b_session.meta["seat_assigned"]["took_over"]
        self.assertEqual(took_over["session"], str(self.a_session.public_id))
        audit = AuditLog.objects.get(object_type="ComputerBooking", meta__by="session_start")
        self.assertEqual(audit.meta["took_over"]["pinfl"], mask_pinfl(A))
        self.a_session.refresh_from_db()
        self.assertEqual(self.a_session.status, ExamSession.Status.EXPIRED)
