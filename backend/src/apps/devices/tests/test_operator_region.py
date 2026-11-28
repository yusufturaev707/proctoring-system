"""
Operator faqat O'Z viloyati mashinasida ishlaydi (`REQUIRE_OPERATOR_REGION_MATCH`).

Qoida — `devices.services.operator_region_problem`; uch kirish nuqtasi:

  * login (`check_client_login`) — IP'dan keyin, aniq xabar bilan;
  * har sessiyasiz client so'rovi (`client_views.OperatorRegionPermission`) —
    JWT mashinaga bog'lanmagan, ya'ni login'ni chetlab o'tgan token ham
    JSHSHIR qidiruvi/FaceID'ga yetmasligi kerak;
  * Ctrl+Q dagi xodimning o'z paroli (`ExitVerifyView`).

Ochiq imtihon (sessiya tokeni) tekshirilmaydi — ketayotgan imtihon uzilmaydi.
"""

from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.common.exceptions import CandidateNotFound
from apps.common.tests.utils import RedisStateMixin
from apps.controls.models import AllowedPublicIp, ClientExitPassword
from apps.devices import services
from apps.proctoring.tests import factories
from apps.proctoring.tests.test_client_api import bearer

HOME_IP = "8.8.8.8"
PASSWORD = "parol-123"


def soft_mode():
    """`REQUIRE_OPERATOR_REGION_MATCH=false` — rad etmaydi, faqat log."""
    return override_settings(
        PROCTORING={**settings.PROCTORING, "REQUIRE_OPERATOR_REGION_MATCH": False}
    )


class OperatorRegionBase(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient()
        self.home = factories.make_region()
        self.away = factories.make_region()
        self.zone = factories.make_zone(region=self.home)
        self.away_zone = factories.make_zone(region=self.away)
        AllowedPublicIp.objects.create(ip_address=HOME_IP, zone=self.zone)
        self.computer = factories.make_computer(zone=self.zone)
        self.device = factories.make_device(computer=self.computer)

        self.local = self.operator(region=self.home)
        self.stranger = self.operator(region=self.away)
        self.republic = self.operator()  # viloyatsiz -> respublika roli
        self.orphan = self.operator(global_role=False)  # viloyat roli, viloyatsiz

    @staticmethod
    def operator(**kwargs):
        user = factories.make_user(permissions=["client.operate"], **kwargs)
        user.set_password(PASSWORD)
        user.save()
        return user


class RuleTests(OperatorRegionBase):
    """Sof qoida — sozlamasiz tavsif."""

    def problem(self, user, *, device=None, ip=HOME_IP):
        return services.operator_region_problem(user, device=device, ip_address=ip)

    def test_same_region_is_fine(self):
        self.assertIsNone(self.problem(self.local, device=self.device))

    def test_other_region(self):
        problem = self.problem(self.stranger, device=self.device)
        self.assertEqual(problem["reason"], "other_region")
        self.assertEqual(problem["user_region"], self.away)
        self.assertEqual(problem["machine_region"], self.home)

    def test_republic_role_and_superuser_work_everywhere(self):
        self.assertIsNone(self.problem(self.republic, device=self.device))
        boss = factories.make_user(region=self.away, is_superuser=True)
        self.assertIsNone(self.problem(boss, device=self.device))

    def test_regional_role_without_region_works_nowhere(self):
        self.assertTrue(self.orphan.lacks_region)
        self.assertEqual(self.problem(self.orphan, device=self.device)["reason"], "no_region")
        self.assertEqual(self.problem(self.orphan, ip="1.1.1.1")["reason"], "no_region")

    def test_without_device_the_server_seen_address_decides(self):
        self.assertEqual(self.problem(self.stranger)["reason"], "other_region")
        self.assertIsNone(self.problem(self.local))

    def test_device_wins_over_address(self):
        """Qurilma zanjiri ishonchliroq — u serverdagi yozuvga bog'langan."""
        AllowedPublicIp.objects.create(ip_address="8.8.4.4", zone=self.away_zone)
        self.assertIsNone(self.problem(self.local, device=self.device, ip="8.8.4.4"))

    def test_unknown_machine_region_is_not_refused(self):
        """Ro'yxatdan o'tmagan mashina + binoga bog'lanmagan manzil — boshqa darvozalar to'sadi."""
        AllowedPublicIp.objects.create(ip_address="9.9.9.9", zone=None)
        self.assertIsNone(self.problem(self.stranger, ip="9.9.9.9"))

    def test_user_zone_is_not_a_restriction(self):
        """Bino (`User.zone`) ATAYLAB tekshirilmaydi — hisob viloyatga bitta."""
        other_building = factories.make_zone(region=self.home)
        self.local.zone = other_building
        self.local.save(update_fields=["zone"])
        self.assertIsNone(self.problem(self.local, device=self.device))


class LoginTests(OperatorRegionBase):
    def login(self, user, ip=HOME_IP, *, device=True):
        headers = {"HTTP_X_DEVICE_ID": self.device.device_id} if device else {}
        return self.client.post(
            "/api/v1/auth/login/",
            {"username": user.username, "password": PASSWORD},
            format="json",
            REMOTE_ADDR=ip,
            **headers,
        )

    def test_own_region_logs_in(self):
        self.assertEqual(self.login(self.local).status_code, 200)

    def test_other_region_is_refused_with_both_names(self):
        with self.assertLogs("client_access", level="INFO") as logs:
            response = self.login(self.stranger)
        self.assertEqual(response.status_code, 403)
        error = response.json()["error"]
        self.assertEqual(error["code"], "region_mismatch")
        self.assertEqual(error["details"]["user_region"], self.away.name)
        self.assertEqual(error["details"]["machine_region"], self.home.name)
        text = "\n".join(logs.output)
        self.assertIn("VILOYAT MOS EMAS", text)
        self.assertIn("RAD", text)
        self.assertIn("ruxsat=YO'Q", text)
        # Rad etilgan login "kirdi" deb yozilmaydi.
        self.stranger.refresh_from_db()
        self.assertIsNone(self.stranger.last_login_at)

    def test_republic_role_logs_in_anywhere(self):
        self.assertEqual(self.login(self.republic).status_code, 200)

    def test_regional_role_without_region_is_refused(self):
        response = self.login(self.orphan)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "region_not_assigned")

    def test_ip_refusal_comes_first(self):
        """Ruxsatsiz tarmoq — asosiy sabab: operator server ko'rgan IP'ni ko'radi."""
        response = self.login(self.stranger, ip="1.1.1.1")
        self.assertEqual(response.json()["error"]["code"], "ip_not_allowed")

    def test_without_device_the_building_of_the_address_decides(self):
        response = self.login(self.stranger, device=False)
        self.assertEqual(response.json()["error"]["code"], "region_mismatch")

    def test_soft_mode_lets_in_and_logs(self):
        with soft_mode(), self.assertLogs("client_access", level="WARNING") as logs:
            response = self.login(self.stranger)
        self.assertEqual(response.status_code, 200)
        self.assertIn("O'TKAZILDI", "\n".join(logs.output))


class ClientEndpointTests(OperatorRegionBase):
    """Login'ni chetlab o'tgan token (boshqa joyda olingan) — har so'rovda."""

    def call(self, name, user, payload=None):
        return self.client.post(
            reverse(name),
            payload or {},
            format="json",
            HTTP_AUTHORIZATION=bearer(user),
            HTTP_X_DEVICE_ID=self.device.device_id,
            REMOTE_ADDR=HOME_IP,
        )

    def test_handshake(self):
        self.assertEqual(self.call("client-handshake", self.local, {"app_version": "1"}).status_code, 200)
        response = self.call("client-handshake", self.stranger, {"app_version": "1"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "region_mismatch")

    def test_candidate_lookup_never_reaches_the_platform(self):
        exam = factories.make_exam()
        with patch(
            "apps.integrations.exam_site.check_candidate", side_effect=CandidateNotFound()
        ) as check:
            response = self.call(
                "client-candidate-lookup", self.stranger,
                {"pinfl": "12345678901234", "exam_id": exam.pk},
            )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "region_mismatch")
        check.assert_not_called()

    def test_face_verify_and_presence(self):
        for name in ("client-face-verify", "client-face-attempt", "client-presence"):
            with self.subTest(name):
                response = self.call(name, self.stranger)
                self.assertEqual(response.json()["error"]["code"], "region_mismatch")

    def test_orphan_account(self):
        response = self.call("client-presence", self.orphan)
        self.assertEqual(response.json()["error"]["code"], "region_not_assigned")

    def test_soft_mode_lets_requests_through(self):
        with soft_mode():
            response = self.call("client-handshake", self.stranger, {"app_version": "1"})
        self.assertEqual(response.status_code, 200)

    def test_rebinding_the_device_to_another_region_takes_effect_immediately(self):
        """Administrator qurilmani boshqa viloyat kompyuteriga ko'chirdi."""
        self.device.computer = factories.make_computer(zone=self.away_zone)
        self.device.save(update_fields=["computer"])
        response = self.call("client-presence", self.local)
        self.assertEqual(response.json()["error"]["code"], "region_mismatch")


class OpenExamTests(RedisStateMixin, OperatorRegionBase):
    """Ochiq imtihon (sessiya tokeni) tekshirilmaydi — u uzilmasligi kerak."""

    def test_heartbeat_of_open_exam_is_not_checked(self):
        from apps.proctoring.services import session as session_service

        session = factories.make_session(device=self.device)
        token = session_service.issue_session_token(session)
        # Imtihon paytida administrator qurilmani boshqa viloyatga ko'chirdi.
        self.device.computer = factories.make_computer(zone=self.away_zone)
        self.device.save(update_fields=["computer"])
        response = self.client.post(
            reverse("client-heartbeat"),
            {"network_ok": True},
            format="json",
            HTTP_AUTHORIZATION=bearer(self.local),
            HTTP_X_DEVICE_ID=self.device.device_id,
            HTTP_X_PROCTORING_SESSION=token,
            REMOTE_ADDR=HOME_IP,
        )
        self.assertEqual(response.status_code, 200, response.content)


class ExitPasswordTests(OperatorRegionBase):
    """Ctrl+Q: xodimning o'z paroli faqat o'z viloyati mashinasida kalit."""

    def exit(self, user, password=PASSWORD):
        return self.client.post(
            reverse("client-exit-verify"),
            {"password": password},
            format="json",
            HTTP_AUTHORIZATION=bearer(user),
            HTTP_X_DEVICE_ID=self.device.device_id,
            REMOTE_ADDR=HOME_IP,
        )

    def region_password(self, raw="viloyat-paroli"):
        row = ClientExitPassword(region=self.home)
        row.set_password(raw)
        row.save()

    def test_own_region_staff_password(self):
        self.region_password()
        response = self.exit(self.local)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["method"], "staff")

    def test_other_region_staff_password_is_not_a_key(self):
        self.region_password()
        response = self.exit(self.stranger)
        self.assertEqual(response.status_code, 403)
        error = response.json()["error"]
        # "Parol noto'g'ri" emas — operator shu viloyat parolini kiritishi kerak.
        self.assertEqual(error["code"], "exit_region_mismatch")
        self.assertEqual(error["details"]["machine_region"], self.home.name)

    def test_machine_region_password_still_works_for_stranger(self):
        self.region_password()
        response = self.exit(self.stranger, password="viloyat-paroli")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["method"], "region")

    def test_orphan_gets_its_own_text(self):
        self.region_password()
        error = self.exit(self.orphan).json()["error"]
        self.assertEqual(error["code"], "exit_region_mismatch")
        self.assertIn("biriktirilmagan", error["message"])

    def test_unconfigured_region_password_keeps_its_flow(self):
        """Viloyat paroli sozlanmagan — avvalgidek tasdiqlash yo'li (mashina qulflanmaydi)."""
        response = self.exit(self.stranger)
        self.assertEqual(response.json()["error"]["code"], "exit_password_not_configured")

    def test_soft_mode_accepts_staff_password(self):
        self.region_password()
        with soft_mode():
            response = self.exit(self.stranger)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["method"], "staff")
