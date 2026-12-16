"""
Yakunlab (yoki chetlashtirilib) chiqqan talabgor QAYTA kiradi (foydalanuvchi qarori).

Ilgari qayta kirish faqat administrator qayta biriktirsa edi: erkin
rejimda `candidate_already_finished`, bron rejimida `seat_not_booked`.

Qo'riqlanadigan qoidalar:

  * BRON rejimi — FAQAT O'Z (biriktirilgan, yakunda bo'shagan) kompyuteriga
    (`bookings._returning_seat`): boshqa stolda — `wrong_computer` + o'z
    joyi; joy oraliqda boshqaga berilgan — `seat_not_booked` (administrator
    yangi joy beradi); buzilgan — `seat_out_of_service`;
  * joy JSHSHIR tekshiruvida BAND QILINMAYDI (`auto_assign`), start'da
    qaytadi (`claim_for_session`) va keyingi yakun yana sanaladi;
  * sessiyasi bo'lmagan bronsiz talabgor avvalgidek `seat_not_booked`;
  * ERKIN rejim — istalgan bo'sh stol (`test_free_seating.py`);
  * JSHSHIR tekshiruvi (API) yakunlagan talabgorni platformagacha o'tkazadi.
"""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from apps.common.exceptions import SeatNotBooked, SeatOutOfService, WrongComputer
from apps.common.tests.utils import RedisStateMixin
from apps.exams import bookings
from apps.exams.models import ComputerBooking
from apps.proctoring.services import session as session_service
from apps.proctoring.tests import factories

PINFL = "30000000000011"
OTHER = "30000000000012"


class BookingModeReentryTests(RedisStateMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.zone = factories.make_zone()
        self.pc1 = factories.make_computer(zone=self.zone, number=1)
        self.pc2 = factories.make_computer(zone=self.zone, number=2)
        self.device1 = factories.make_device(computer=self.pc1)
        self.device2 = factories.make_device(computer=self.pc2)
        self.schedule = factories.make_schedule(zone=self.zone)
        bookings.generate_seats(self.schedule)
        bookings.assign(self.schedule, PINFL, computer=self.pc1)
        self.session = self._session(attempt_no=1)

    def _session(self, **kwargs):
        return factories.make_session(
            device=self.device1, computer=self.pc1, exam=self.schedule.exam,
            schedule=self.schedule, pinfl=PINFL, **kwargs,
        )

    def _seat(self, computer=None):
        return ComputerBooking.objects.get(schedule=self.schedule, computer=computer or self.pc1)

    def _resolve(self, pinfl=PINFL, computer=None):
        computer = computer or self.pc1
        device = self.device1 if computer == self.pc1 else self.device2
        return bookings.resolve_candidate_seat(
            schedule=self.schedule, pinfl=pinfl, device=device,
            machine_uuid=computer.machine_uuid, mac_address=computer.mac_address,
        )

    def _finish(self):
        session_service.finish_session(self.session, completed=True)
        self.assertFalse(self._seat().is_booked)

    def test_finished_candidate_returns_to_own_seat_without_taking_it(self):
        self._finish()

        seat = self._resolve()

        self.assertEqual((seat["computer_id"], seat["auto_assign"]), (self.pc1.pk, True))
        self.assertFalse(self._seat().is_booked)  # JSHSHIR tekshiruvi band qilmaydi

    def test_start_takes_the_seat_back_and_next_finish_is_counted(self):
        self._finish()
        seat = self._resolve()
        again = self._session(attempt_no=2, meta={"seat": seat})

        claimed = bookings.claim_for_session(again)

        self.assertEqual((claimed.pk, claimed.pinfl, claimed.is_booked), (self._seat().pk, PINFL, True))
        session_service.finish_session(again, completed=True)
        self.assertEqual(self._seat().finished_count, 2)
        again.refresh_from_db()
        self.assertEqual(again.meta["seat_release"]["booking_id"], claimed.pk)

    def test_terminated_candidate_also_returns(self):
        session_service.terminate_session(self.session, reason="test", release_seat=True)

        self.assertEqual(self._resolve()["computer_id"], self.pc1.pk)

    def test_other_desk_is_sent_to_own_seat(self):
        self._finish()

        with self.assertRaises(WrongComputer) as ctx:
            self._resolve(computer=self.pc2)

        self.assertEqual(ctx.exception.extra["seat"]["number"], 1)
        self.assertEqual(ctx.exception.extra["current"]["number"], 2)

    def test_seat_given_to_another_candidate_needs_admin(self):
        self._finish()
        bookings.assign(self.schedule, OTHER, computer=self.pc1)

        with self.assertRaises(SeatNotBooked) as ctx:
            self._resolve()

        self.assertIn(self.pc1.label, str(ctx.exception.detail))
        # Boshqa bo'sh stol ham yordam bermaydi — faqat o'z joyi.
        with self.assertRaises(SeatNotBooked):
            self._resolve(computer=self.pc2)

    def test_broken_seat_is_reported(self):
        self._finish()
        ComputerBooking.objects.filter(pk=self._seat().pk).update(is_active=False)

        with self.assertRaises(SeatOutOfService):
            self._resolve()

    def test_candidate_without_session_still_needs_a_seat(self):
        with self.assertRaises(SeatNotBooked):
            self._resolve(pinfl=OTHER, computer=self.pc2)

    def test_seat_of_the_latest_session_is_used(self):
        """Administrator ko'chirgan bo'lsa — oxirgi yakundagi joy."""
        self._finish()
        bookings.assign(self.schedule, PINFL, computer=self.pc2)
        moved = factories.make_session(
            device=self.device2, computer=self.pc2, exam=self.schedule.exam,
            schedule=self.schedule, pinfl=PINFL, attempt_no=2,
        )
        session_service.finish_session(moved, completed=True)

        self.assertEqual(self._resolve(computer=self.pc2)["computer_id"], self.pc2.pk)
        with self.assertRaises(WrongComputer):
            self._resolve(computer=self.pc1)


class ReentryLookupApiTests(RedisStateMixin, TestCase):
    """JSHSHIR tekshiruvi yakunlagan talabgorni platformagacha o'tkazadi."""

    def setUp(self):
        from rest_framework.test import APIClient

        from apps.controls.models import AllowedPublicIp

        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient()
        self.zone = factories.make_zone()
        self.pc1 = factories.make_computer(zone=self.zone, number=1)
        self.device = factories.make_device(computer=self.pc1)
        AllowedPublicIp.objects.create(ip_address="8.8.8.8", zone=self.zone)
        self.operator = factories.make_user(permissions=["client.operate"])

    def _setup_exam(self, *, is_booking):
        setting = factories.make_setting(is_booking=is_booking)
        self.exam = factories.make_exam(setting=setting)
        self.schedule = factories.make_schedule(exam=self.exam, zone=self.zone)
        bookings.generate_seats(self.schedule)
        if is_booking:
            bookings.assign(self.schedule, PINFL, computer=self.pc1)
        session = factories.make_session(
            device=self.device, computer=self.pc1, exam=self.exam,
            schedule=self.schedule, pinfl=PINFL,
            meta={} if is_booking else {
                "seat": {**bookings.computer_payload(self.pc1), "auto_assign": True},
            },
        )
        if not is_booking:
            bookings.claim_for_session(session)
        session_service.finish_session(session, completed=True)

    def _lookup(self):
        from apps.common.exceptions import CandidateNotFound
        from apps.proctoring.tests.test_client_api import bearer

        with patch(
            "apps.integrations.exam_site.check_candidate", side_effect=CandidateNotFound()
        ) as check:
            response = self.client.post(
                reverse("client-candidate-lookup"),
                {
                    "pinfl": PINFL, "exam_id": self.exam.pk,
                    "machine_uuid": self.pc1.machine_uuid, "mac_address": self.pc1.mac_address,
                },
                format="json",
                HTTP_AUTHORIZATION=bearer(self.operator),
                HTTP_X_DEVICE_ID=self.device.device_id,
                REMOTE_ADDR="8.8.8.8",
            )
        return response, check

    def test_both_modes_reach_the_platform_again(self):
        for is_booking in (True, False):
            with self.subTest(is_booking=is_booking):
                self._setup_exam(is_booking=is_booking)

                response, check = self._lookup()

                self.assertEqual(response.json()["error"]["code"], "candidate_not_found")
                check.assert_called_once()
