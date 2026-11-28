"""
Desktop client API yuzasi (`/api/v1/client/...`).

Bu yerdagi testlar HTTP darajasida: javob konverti, status kodlari va
autentifikatsiya qatlamlari. Ular admin API'dan ataylab ajratilgan
yuzani himoya qiladi - u yerda boshqa auth, boshqa throttling va
boshqa xavf profili.
"""

import io
import json
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.common.tests.utils import RedisStateMixin
from PIL import Image

from apps.controls.models import AllowedPublicIp, ClientExitPassword
from apps.devices.models import Computer
from apps.proctoring.models import AuditLog, ExamSession, FaceVerificationLog
from apps.proctoring.tests import factories


def bearer(user) -> str:
    """
    HAQIQIY JWT.

    `APIClient.force_authenticate` bu yerda YARAMAYDI: u view'ning
    `authentication_classes` ro'yxatini `ForcedAuthentication` bilan
    BUTUNLAY almashtiradi. Client yuzasi esa yon ta'sirli
    autentifikatorlarga tayanadi — `DeviceResolution` va
    `SessionTokenAuthentication` `None` qaytaradi va faqat
    `request.device` / `request.exam_session` ni to'ldiradi. Ular
    ishga tushmasa, sessiya tokeni bilan kelgan so'rov ham
    "sessiya yo'q" bo'lib qoladi.
    """
    from rest_framework_simplejwt.tokens import AccessToken

    return f"Bearer {AccessToken.for_user(user)}"


class ClientLoginNetworkTests(TestCase):
    """
    Client login'i: IP tekshiruvi (alohida preflight yo'q) va binoning
    tashqi IP'si — SERVER aniqlaydi, faqat operator login'ida.
    """

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient()
        self.url = "/api/v1/auth/login/"
        self.zone = factories.make_zone()
        self.device = factories.make_device(computer=factories.make_computer(zone=self.zone))
        self.operator = self.user(["client.operate"])

    @staticmethod
    def user(permissions):
        user = factories.make_user(permissions=permissions)
        user.set_password("parol-123")
        user.save()
        return user

    def login(self, user, ip, **extra):
        return self.client.post(
            self.url,
            {"username": user.username, "password": "parol-123", **extra},
            format="json",
            REMOTE_ADDR=ip,
            HTTP_X_DEVICE_ID=self.device.device_id,
        )

    def test_denied_ip_returns_403_with_observed_ip(self):
        AllowedPublicIp.objects.create(ip_address="8.8.8.8", zone=self.zone)
        response = self.login(self.operator, "8.8.4.4")
        self.assertEqual(response.status_code, 403)
        error = response.json()["error"]
        self.assertEqual(error["code"], "ip_not_allowed")
        self.assertEqual(error["details"]["observed_ip"], "8.8.4.4")
        self.assertFalse(error["details"]["allowlist_empty"])
        self.assertIn("8.8.4.4", error["message"])

    def test_empty_allowlist_is_reported_separately(self):
        response = self.login(self.operator, "8.8.8.8")
        self.assertEqual(response.status_code, 403)
        self.assertTrue(response.json()["error"]["details"]["allowlist_empty"])

    def test_other_building_ip_is_denied(self):
        """Qoida `check_source_ip` bilan bitta — qurilma binosiga bog'langan."""
        AllowedPublicIp.objects.create(ip_address="8.8.8.8", zone=factories.make_zone())
        self.assertEqual(self.login(self.operator, "8.8.8.8").status_code, 403)

    def test_panel_login_is_not_checked(self):
        """Panel IP ro'yxatidan o'tmaydi — administrator birinchi IP'ni kiritadi."""
        admin = self.user(["panel.access"])
        response = self.login(admin, "8.8.4.4", surface="panel")
        self.assertEqual(response.status_code, 200)

    def test_operator_login_records_building_public_ip(self):
        AllowedPublicIp.objects.create(ip_address="8.8.8.8", zone=self.zone)
        response = self.login(self.operator, "8.8.8.8", public_ip="1.2.3.4")
        self.assertEqual(response.status_code, 200)
        self.device.refresh_from_db()
        # Client aytgan qiymat emas — server ko'rgan manzil.
        self.assertEqual(self.device.public_ip, "8.8.8.8")

    def test_network_entry_clears_public_ip(self):
        """Tarmoq yozuvi — kompyuterning o'z manzili, tashqi IP emas."""
        self.device.public_ip = "8.8.8.8"
        self.device.save(update_fields=["public_ip"])
        AllowedPublicIp.objects.create(network="10.20.0.0/24", zone=self.zone)
        self.assertEqual(self.login(self.operator, "10.20.0.7").status_code, 200)
        self.device.refresh_from_db()
        self.assertIsNone(self.device.public_ip)

    def test_non_operator_does_not_record_public_ip(self):
        AllowedPublicIp.objects.create(ip_address="8.8.8.8", zone=self.zone)
        staff = self.user(["sessions.view"])
        self.assertEqual(self.login(staff, "8.8.8.8").status_code, 200)
        self.device.refresh_from_db()
        self.assertIsNone(self.device.public_ip)

    def test_preflight_endpoint_is_gone(self):
        response = self.client.post("/api/v1/client/preflight/", {}, format="json")
        self.assertEqual(response.status_code, 404)


class ExitVerifyTests(TestCase):
    """
    Chiqish paroli — endpoint AUTENTIFIKATSIYA TALAB QILMAYDI.

    Bu bo'shliq emas: u hech narsa ochmaydi va faqat "parol to'g'rimi"
    degan javobni qaytaradi. Login sahifasida hech qanday xodim yo'q,
    mashinani esa qonuniy yopish kerak bo'lishi mumkin.
    """

    def setUp(self):
        self.client = APIClient()
        self.url = reverse("client-exit-verify")
        self.region = factories.make_region()
        self.zone = factories.make_zone(region=self.region)
        self.computer = factories.make_computer(zone=self.zone)
        self.device = factories.make_device(computer=self.computer)

    def _set_password(self, raw):
        row = ClientExitPassword(region=self.region)
        row.set_password(raw)
        row.save()
        return row

    def test_back_needs_password_and_is_audited_separately(self):
        """
        Ctrl+Q oynasidan orqaga qaytish ham parol bilan; auditda u
        "chiqish" emas — dastur yopilmagan.
        """
        self._set_password("chiqish-paroli")
        headers = {"HTTP_X_DEVICE_ID": self.device.device_id}

        wrong = self.client.post(
            self.url, {"password": "xato", "purpose": "back"}, format="json", **headers
        )
        self.assertEqual(wrong.status_code, 403)

        response = self.client.post(
            self.url, {"password": "chiqish-paroli", "purpose": "back"}, format="json", **headers
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(AuditLog.objects.filter(action="client_back").exists())
        self.assertFalse(AuditLog.objects.filter(action="client_exit").exists())

    def test_unknown_purpose_rejected(self):
        response = self.client.post(
            self.url, {"password": "x", "purpose": "hammasi"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_region_password_allows_exit(self):
        self._set_password("chiqish-paroli")
        response = self.client.post(
            self.url,
            {"password": "chiqish-paroli"},
            format="json",
            HTTP_X_DEVICE_ID=self.device.device_id,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["method"], "region")

    def test_region_found_by_source_address_without_device(self):
        """
        Ro'yxatdan o'tmagan mashina: viloyat so'rov KELGAN manzil
        bo'yicha topiladi — client aytgan manzil endi yuborilmaydi va
        qabul qilinmaydi.
        """
        cache.clear()
        self.addCleanup(cache.clear)
        AllowedPublicIp.objects.create(ip_address="203.0.113.10", zone=self.zone)
        self._set_password("chiqish-paroli")

        other = ClientExitPassword(region=factories.make_region())
        other.set_password("boshqa-viloyat")
        other.save()

        response = self.client.post(
            self.url, {"password": "chiqish-paroli"}, format="json", REMOTE_ADDR="203.0.113.10"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["method"], "region")

        # Viloyat aniqlangach FAQAT uning paroli sinaladi: boshqa
        # viloyat paroli bu binoda ishlamaydi.
        response = self.client.post(
            self.url, {"password": "boshqa-viloyat"}, format="json", REMOTE_ADDR="203.0.113.10"
        )
        self.assertEqual(response.status_code, 403)

    def test_staff_password_allows_exit_and_names_the_person(self):
        """
        Xodim o'z paroli bilan chiqsa - audit izida ISMI qoladi.

        Bu eng yaxshi holat: viloyat paroli faqat "qaysi viloyatning
        kaliti ishlatilgani" ni aytadi.
        """
        user = factories.make_user(permissions=[])
        user.set_password("xodim-paroli")
        user.save()

        response = self.client.post(
            self.url,
            {"password": "xodim-paroli"},
            format="json",
            HTTP_AUTHORIZATION=bearer(user),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["data"]["method"], "staff")
        entry = AuditLog.objects.get(action="client_exit")
        self.assertEqual(entry.actor_id, user.pk)
        self.assertEqual(entry.meta["method"], "staff")

    def test_wrong_password_is_rejected(self):
        self._set_password("to'g'ri")
        response = self.client.post(self.url, {"password": "xato"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "exit_password_invalid")

    def test_unconfigured_password_has_its_own_code(self):
        """
        "Sozlanmagan" va "noto'g'ri" - BOSHQA holatlar.

        Client birinchisini tasdiqlash dialogiga aylantiradi: kiosk
        rejimida chiqishning boshqa yo'li yo'q va sozlanmagan tizim
        mashinani QULFLAB qo'ymasligi kerak.
        """
        response = self.client.post(self.url, {"password": "nimadir"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            response.json()["error"]["code"], "exit_password_not_configured"
        )

    def test_unknown_device_does_not_block_exit(self):
        """
        Noma'lum qurilma bilan ham chiqish mumkin.

        `DeviceResolution` bu yerda ATAYLAB ishlatilmaydi: u
        tasdiqlanmagan qurilmada istisno tashlardi, holbuki aynan
        shunday mashinani yopish kerak bo'ladi.
        """
        self._set_password("parol")
        response = self.client.post(
            self.url,
            {"password": "parol"},
            format="json",
            HTTP_X_DEVICE_ID="umuman-mavjud-emas",
        )
        self.assertEqual(response.status_code, 200)

    def test_audit_records_the_method(self):
        self._set_password("parol")
        self.client.post(
            self.url,
            {"password": "parol"},
            format="json",
            HTTP_X_DEVICE_ID=self.device.device_id,
        )
        entry = AuditLog.objects.get(action="client_exit")
        self.assertEqual(entry.meta["method"], "region")
        self.assertEqual(entry.meta["region"], self.region.name)


class ExitVerifyThrottleTests(TestCase):
    """
    Chiqish paroli chegarasi FAQAT XATO urinishlarni sanaydi.

    Ilgari har so'rov sanalardi (to'g'ri parol va Ctrl+Q oynasidagi
    «orqaga qaytish» ham): soatiga 10 ta so'rovdan keyin mashina ~40
    daqiqa yopilmasdi, kioskda esa chiqishning boshqa yo'li yo'q.
    """

    RIGHT = "chiqish-paroli"

    def setUp(self):
        from rest_framework.throttling import SimpleRateThrottle

        cache.clear()
        self.addCleanup(cache.clear)
        # Test sozlamalarida throttling o'chiq — chegaralar shu yerda.
        rates = patch.dict(
            SimpleRateThrottle.THROTTLE_RATES,
            {
                "exit_verify_device_burst": "3/min",
                "exit_verify_device": "100/hour",
                "exit_verify": "100/hour",
            },
        )
        rates.start()
        self.addCleanup(rates.stop)

        self.client = APIClient()
        self.url = reverse("client-exit-verify")
        self.region = factories.make_region()
        self.zone = factories.make_zone(region=self.region)
        self.device = factories.make_device(computer=factories.make_computer(zone=self.zone))
        row = ClientExitPassword(region=self.region)
        row.set_password(self.RIGHT)
        row.save()

    def _rate(self, **rates):
        from rest_framework.throttling import SimpleRateThrottle

        override = patch.dict(SimpleRateThrottle.THROTTLE_RATES, rates)
        override.start()
        self.addCleanup(override.stop)

    def post(self, password, *, device=None, user=None, purpose="exit"):
        headers = {"HTTP_X_DEVICE_ID": (device or self.device).device_id}
        if user is not None:
            headers["HTTP_AUTHORIZATION"] = bearer(user)
        return self.client.post(
            self.url, {"password": password, "purpose": purpose}, format="json", **headers
        )

    def test_correct_password_is_never_counted(self):
        """Orqaga qaytish va chiqish — nechta bo'lsa ham byudjet yemaydi."""
        for index in range(8):
            response = self.post(self.RIGHT, purpose="back" if index % 2 else "exit")
            self.assertEqual(response.status_code, 200, index)

    def test_wrong_passwords_block_and_say_how_long(self):
        for _ in range(3):
            self.assertEqual(self.post("xato").status_code, 403)

        # Blok paytida TO'G'RI parol ham o'tmaydi: aks holda 429/200 farqi
        # parol tanlashni davom ettirish yo'li bo'lardi.
        response = self.post(self.RIGHT)
        self.assertEqual(response.status_code, 429)
        error = response.json()["error"]
        self.assertEqual(error["code"], "throttled")
        self.assertEqual(error["details"]["scope"], "exit")
        # Qisqa oyna: adashgan operator soat emas, ko'pi bilan bir daqiqa kutadi.
        self.assertTrue(0 < error["details"]["wait"] <= 60, error["details"])

    def test_blocked_attempts_do_not_extend_the_block(self):
        for _ in range(3):
            self.post("xato")
        first = self.post("xato").json()["error"]["details"]["wait"]
        for _ in range(5):
            self.post("xato")
        self.assertLessEqual(self.post("xato").json()["error"]["details"]["wait"], first)

    def test_correct_password_resets_the_machine_counter(self):
        self.post("xato")
        self.post("xato")
        self.assertEqual(self.post(self.RIGHT).status_code, 200)
        # Hisob noldan: yana uchta xato sig'adi (ilgarigi ikkitasi kechirilgan).
        for _ in range(3):
            self.assertEqual(self.post("xato").status_code, 403)
        self.assertEqual(self.post("xato").status_code, 429)

    def test_hourly_window_limits_guessing_on_one_machine(self):
        """Qisqa oynadan sekin o'tib tanlash soatlik chegarada to'xtaydi."""
        self._rate(exit_verify_device_burst="100/min", exit_verify_device="4/hour")
        for _ in range(4):
            self.assertEqual(self.post("xato").status_code, 403)
        response = self.post("xato")
        self.assertEqual(response.status_code, 429)
        self.assertGreater(response.json()["error"]["details"]["wait"], 60)

    def test_one_machine_does_not_block_another(self):
        other = factories.make_device(computer=factories.make_computer(zone=self.zone))
        for _ in range(4):
            self.post("xato")
        self.assertEqual(self.post("xato").status_code, 429)
        self.assertEqual(self.post(self.RIGHT, device=other).status_code, 200)

    def test_building_wide_exit_does_not_touch_the_account_limit(self):
        """Kun oxiri: bitta operator hisobi bilan ko'p mashina — hammasi chiqadi."""
        self._rate(exit_verify="2/hour")
        user = factories.make_user(permissions=["client.operate"])
        user.set_password("xodim-paroli")
        user.save()
        devices = [
            factories.make_device(computer=factories.make_computer(zone=self.zone))
            for _ in range(6)
        ]
        for device in devices:
            response = self.post("xodim-paroli", device=device, user=user)
            self.assertEqual(response.status_code, 200)

    def test_success_elsewhere_does_not_forgive_account_failures(self):
        """Keng kalit tozalanmaydi: boshqa mashinadagi to'g'ri parol begona xatolarni kechirmaydi."""
        self._rate(exit_verify="3/hour", exit_verify_device_burst="100/min")
        user = factories.make_user(permissions=["client.operate"])
        user.set_password("xodim-paroli")
        user.save()
        other = factories.make_device(computer=factories.make_computer(zone=self.zone))

        self.post("xato", user=user)
        self.post("xato", user=user)
        self.assertEqual(self.post("xodim-paroli", device=other, user=user).status_code, 200)
        self.assertEqual(self.post("xato", user=user).status_code, 403)
        self.assertEqual(self.post("xato", user=user).status_code, 429)

    def test_unconfigured_region_without_staff_is_not_counted(self):
        """Tanlanadigan sir yo'q — client parolsiz tasdiqqa o'tishi kerak, 429 emas."""
        ClientExitPassword.objects.all().delete()
        for _ in range(6):
            response = self.post("nimadir")
            self.assertEqual(response.status_code, 403)
            self.assertEqual(response.json()["error"]["code"], "exit_password_not_configured")

    def test_unconfigured_region_with_staff_is_counted(self):
        """Xodim kirgan: javob uning parolini tekshirish yo'li — sanaladi."""
        ClientExitPassword.objects.all().delete()
        user = factories.make_user(permissions=["client.operate"])
        user.set_password("xodim-paroli")
        user.save()
        for _ in range(3):
            self.assertEqual(self.post("xato", user=user).status_code, 403)
        self.assertEqual(self.post("xodim-paroli", user=user).status_code, 429)

    def test_cache_failure_on_forgive_does_not_block_exit(self):
        from apps.common.throttling import FailedAttemptThrottle

        with patch.object(FailedAttemptThrottle, "forgive", side_effect=RuntimeError("redis")):
            self.assertEqual(self.post(self.RIGHT).status_code, 200)


class FaceEndpointTests(RedisStateMixin, TestCase):
    """
    Kirishdagi FaceID yuzasi: MOSLIK va MOS KELMASLIK.

    Ikkalasi ham serverga boradi, lekin natijasi butunlay boshqacha:
    birinchisi sessiya ochadi, ikkinchisi faqat yozuv qoldiradi va
    `challenge` ni sarflamaydi.
    """

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.exam = factories.make_exam()
        self.schedule = factories.make_schedule(exam=self.exam)
        self.device = factories.make_device()
        self.computer = self.device.computer
        self.operator = factories.make_user(permissions=["client.operate"])
        self.auth = bearer(self.operator)
        # Manba IP ro'yxatda bo'lishi shart: `FaceVerifyView`
        # `check_source_ip` dan o'tadi. `8.8.8.8` HAQIQIY ommaviy
        # manzil - RFC 5737 diapazonlarini Python xususiy deb biladi.
        AllowedPublicIp.objects.create(ip_address="8.8.8.8", zone=self.computer.zone)
        cache.clear()
        self.addCleanup(cache.clear)

        from apps.proctoring.services import session as session_service

        self.challenge = session_service.lookup_candidate(
            pinfl="30000000000001",
            exam=self.exam,
            device=self.device,
            zone=self.computer.zone,
            **factories.machine_of(self.device),
        )["challenge"]

    @staticmethod
    def _image() -> SimpleUploadedFile:
        buffer = io.BytesIO()
        Image.new("RGB", (160, 120), "red").save(buffer, format="JPEG")
        return SimpleUploadedFile("face.jpg", buffer.getvalue(), content_type="image/jpeg")

    def _post(self, url_name, payload, *, multipart=False):
        return self.client.post(
            reverse(url_name),
            payload,
            format="multipart" if multipart else "json",
            HTTP_AUTHORIZATION=self.auth,
            HTTP_X_DEVICE_ID=self.device.device_id,
            REMOTE_ADDR="8.8.8.8",
        )

    def test_verify_accepts_multipart_with_image(self):
        """
        Vektor multipart'da JSON SATR sifatida keladi.

        `multipart/form-data` ichma-ich strukturani ko'tarmaydi - 512
        float alohida maydon bo'lib kelardi.
        """
        response = self._post(
            "client-face-verify",
            {
                "challenge": self.challenge,
                "embedding": json.dumps([0.1] * 512),
                "score": "88",
                "faces_detected": "1",
                "image": self._image(),
            },
            multipart=True,
        )

        self.assertEqual(response.status_code, 201, response.content)
        log = FaceVerificationLog.objects.get()
        self.assertEqual(log.score, 88)
        self.assertTrue(log.image_path)

    def test_entry_result_is_forwarded_to_platform(self):
        """`Exam.face_result_url` bo'lsa — o'tgan urinish ham navbatga (rasm bilan)."""
        from apps.integrations import tasks as push_tasks

        self.exam.face_result_url = "https://api.test.uz/faceid"
        self.exam.save(update_fields=["face_result_url"])
        with patch.object(push_tasks.push_face_result, "delay") as delay,                 self.captureOnCommitCallbacks(execute=True):
            response = self._post(
                "client-face-verify",
                {
                    "challenge": self.challenge, "embedding": json.dumps([0.1] * 512),
                    "score": "88", "faces_detected": "1", "image": self._image(),
                },
                multipart=True,
            )
        self.assertEqual(response.status_code, 201, response.content)
        log = FaceVerificationLog.objects.get()
        delay.assert_called_once_with(log.pk)
        self.assertTrue(log.image_path)

    def test_session_keeps_server_determined_public_ip(self):
        """Login'da server aniqlagan tashqi IP sessiya bayonnomasiga ko'chadi."""
        self.device.public_ip = "8.8.8.8"
        self.device.save(update_fields=["public_ip"])
        response = self._post(
            "client-face-verify",
            {"challenge": self.challenge, "embedding": [0.1] * 512, "score": 88, "faces_detected": 1},
        )
        self.assertEqual(response.status_code, 201, response.content)
        self.assertEqual(ExamSession.objects.get().meta["network"]["public_ip"], "8.8.8.8")

    def test_verify_refuses_score_below_threshold(self):
        response = self._post(
            "client-face-verify",
            {
                "challenge": self.challenge,
                "embedding": [0.1] * 512,
                "score": 12,
                "faces_detected": 1,
            },
        )
        # 403: bu ruxsat masalasi, "noto'g'ri so'rov" emas -
        # `FaceVerificationFailed` shu bilan qaytadi.
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "face_verification_failed")
        self.assertFalse(ExamSession.objects.exists())

    def test_attempt_records_failure_without_session(self):
        response = self._post(
            "client-face-attempt",
            {
                "challenge": self.challenge,
                "score": "31",
                "faces_detected": "1",
                "image": self._image(),
            },
            multipart=True,
        )

        self.assertEqual(response.status_code, 201, response.content)
        data = response.json()["data"]
        self.assertEqual(data["attempts"], 1)

        log = FaceVerificationLog.objects.get()
        self.assertIsNone(log.session_id)
        self.assertFalse(log.passed)
        self.assertTrue(log.image_path)
        self.assertFalse(ExamSession.objects.exists())

    def test_attempt_keeps_the_challenge_alive(self):
        """Muvaffaqiyatsiz urinishdan keyin ham sessiya ochilishi mumkin."""
        self._post(
            "client-face-attempt",
            {"challenge": self.challenge, "score": 31, "faces_detected": 1},
        )
        response = self._post(
            "client-face-verify",
            {
                "challenge": self.challenge,
                "embedding": [0.1] * 512,
                "score": 92,
                "faces_detected": 1,
            },
        )
        self.assertEqual(response.status_code, 201, response.content)


class PeriodicFaceEndpointTests(RedisStateMixin, TestCase):
    """Test davomidagi tekshiruv - faqat muvaffaqiyatsiz natija keladi."""

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.url = reverse("client-face-periodic")
        self.device = factories.make_device()
        self.session = factories.make_session(device=self.device)
        self.operator = factories.make_user(permissions=["client.operate"])

        from apps.proctoring.services import session as session_service

        self.raw_token = session_service.issue_session_token(self.session)
        self.auth = bearer(self.operator)

    def _post(self, payload, *, multipart=False):
        return self.client.post(
            self.url,
            payload,
            format="multipart" if multipart else "json",
            HTTP_AUTHORIZATION=self.auth,
            HTTP_X_DEVICE_ID=self.device.device_id,
            HTTP_X_PROCTORING_SESSION=self.raw_token,
        )

    def test_embedding_is_not_accepted_anymore(self):
        """
        `embedding` maydoni YO'Q: server solishtirmaydi.

        Uni jimgina qabul qilish "kim solishtiryapti?" degan savolni
        ochiq qoldirardi. Serializer uni e'tiborsiz qoldiradi, ball
        esa MAJBURIY.
        """
        response = self._post({"faces_detected": 1, "embedding": [0.1] * 512})
        self.assertEqual(response.status_code, 400)

    def test_failed_check_stores_image_and_counts(self):
        buffer = io.BytesIO()
        Image.new("RGB", (160, 120), "blue").save(buffer, format="JPEG")
        response = self._post(
            {
                "score": "10",
                "faces_detected": "1",
                "passed_since_last": "5",
                "image": SimpleUploadedFile(
                    "face.jpg", buffer.getvalue(), content_type="image/jpeg"
                ),
            },
            multipart=True,
        )

        self.assertEqual(response.status_code, 200, response.content)
        data = response.json()["data"]
        self.assertFalse(data["passed"])
        self.assertEqual(data["fail_count"], 1)

        log = FaceVerificationLog.objects.get()
        self.assertEqual(log.stage, FaceVerificationLog.Stage.PERIODIC)
        self.assertEqual(log.source, FaceVerificationLog.Source.CLIENT)
        self.assertTrue(log.image_path)

    def test_heartbeat_carries_the_check_counter(self):
        """
        `face_checks` ni CLIENT yozadi.

        Serverga faqat xatolar keladi, ya'ni jami tekshiruvlar sonini
        u ko'ra olmaydi. Qiymat heartbeat orqali Redis hash'iga
        tushadi va write-behind uni `face_check_count` ga ko'chiradi.
        """
        response = self.client.post(
            reverse("client-heartbeat"),
            {"face_checks": 42, "network_ok": True},
            format="json",
            HTTP_AUTHORIZATION=self.auth,
            HTTP_X_DEVICE_ID=self.device.device_id,
            HTTP_X_PROCTORING_SESSION=self.raw_token,
        )
        self.assertEqual(response.status_code, 200)

        from apps.proctoring.services import state as session_state

        state = session_state.get_state(self.session.pk)
        self.assertEqual(int(state["face_checks"]), 42)

class EventBatchTests(RedisStateMixin, TestCase):
    """Hodisa oqimi — sessiya tokeni talab qilinadigan yuza."""

    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.url = reverse("client-events")
        self.device = factories.make_device()
        self.session = factories.make_session(device=self.device)
        self.operator = factories.make_user(permissions=["client.operate"])

        from apps.proctoring.services import session as session_service

        self.raw_token = session_service.issue_session_token(self.session)
        self.auth = bearer(self.operator)

    def _post(self, events, token=None):
        # `occurred_at` majburiy (`EventItemSerializer`): client uni har
        # doim yuboradi va u partitsiyani tanlaydi.
        moment = timezone.now().isoformat()
        events = [{"occurred_at": moment, **event} for event in events]
        return self.client.post(
            self.url,
            {"events": events},
            format="json",
            HTTP_AUTHORIZATION=self.auth,
            HTTP_X_DEVICE_ID=self.device.device_id,
            HTTP_X_PROCTORING_SESSION=token or self.raw_token,
        )

    def test_accepts_batch_with_202(self):
        """
        202 Accepted — hodisalar navbatga olindi, DB'ga hali yozilmadi.

        Client javobni kutmasligi kerak, shuning uchun bu to'g'ri kod.
        """
        response = self._post(
            [
                {"type": "window_blur", "severity": 2},
                {"type": "hotkey_blocked", "severity": 1, "payload": {"key": "alt+tab"}},
            ]
        )
        self.assertEqual(response.status_code, 202)
        self.assertEqual(response.json()["data"]["accepted"], 2)

    def test_rejects_missing_session_token(self):
        response = self.client.post(
            self.url,
            {
                "events": [
                    {
                        "type": "window_blur",
                        "severity": 1,
                        "occurred_at": timezone.now().isoformat(),
                    }
                ]
            },
            format="json",
            HTTP_AUTHORIZATION=self.auth,
            HTTP_X_DEVICE_ID=self.device.device_id,
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "session_not_found")

    def test_rejects_unknown_session_token(self):
        response = self._post(
            [{"type": "window_blur", "severity": 1}], token="soxta-token"
        )
        self.assertEqual(response.status_code, 404)

    def test_requires_client_operate_permission(self):
        self.auth = bearer(factories.make_user(permissions=[]))
        response = self._post([{"type": "window_blur", "severity": 1}])
        self.assertEqual(response.status_code, 403)

    def test_terminated_session_token_stops_working(self):
        """
        Chetlashtirish DARHOL kuchga kiradi.

        Token Redis'dan o'chadi va keyingi so'rov rad etiladi — bu
        opaque token tanlashning butun sababi.
        """
        from apps.proctoring.services import session as session_service

        session_service.terminate_session(self.session, reason="sinov")
        response = self._post([{"type": "window_blur", "severity": 1}])
        self.assertEqual(response.status_code, 404)


class HandshakeHardwareTests(TestCase):
    """
    Handshake apparat haqida nima yozadi.

    Bu yagona kanal: alohida "hardware report" endpointi YO'Q va
    bo'lmasligi ham kerak - apparat har handshake'da baribir
    xabar qilinadi, ikkinchi endpoint esa faqat ikkinchi
    autentifikatsiya yuzasini ochardi.
    """

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

        self.client = APIClient()
        self.zone = factories.make_zone()
        AllowedPublicIp.objects.create(ip_address="8.8.8.8", zone=self.zone)
        self.computer = factories.make_computer(zone=self.zone)
        self.device = factories.make_device(computer=self.computer)
        self.user = factories.make_user(permissions=["client.operate"])
        self.url = reverse("client-handshake")

    def post(self, payload):
        return self.client.post(
            self.url,
            payload,
            format="json",
            HTTP_AUTHORIZATION=bearer(self.user),
            HTTP_X_DEVICE_ID=self.device.device_id,
            REMOTE_ADDR="8.8.8.8",
        )

    def test_records_gpu_and_profile(self):
        response = self.post(
            {
                "app_version": "1.0.0",
                "gpu_name": "NVIDIA GeForce GTX 1660 SUPER",
                "performance_profile": "medium",
            }
        )

        self.assertEqual(response.status_code, 200)
        self.device.refresh_from_db()
        self.assertEqual(self.device.gpu_name, "NVIDIA GeForce GTX 1660 SUPER")
        self.assertEqual(self.device.performance_profile, "medium")

    def test_accepts_minimal_profile(self):
        """
        `minimal` — client'dagi eng past profil.

        Ro'yxatdan tushib qolsa, aynan eng zaif mashinalarning
        handshake'i 400 olardi va ular umuman ishga tusha
        olmasdi - ya'ni xato eng yomon joyda chiqardi.
        """
        response = self.post({"app_version": "1.0.0", "performance_profile": "minimal"})

        self.assertEqual(response.status_code, 200)
        self.device.refresh_from_db()
        self.assertEqual(self.device.performance_profile, "minimal")

    def test_rejects_unknown_profile(self):
        response = self.post({"app_version": "1.0.0", "performance_profile": "turbo"})

        self.assertEqual(response.status_code, 400)

    def test_missing_hardware_keeps_previous_values(self):
        """
        Eski client (yoki apparat hali aniqlanmagan) mavjud
        qiymatni O'CHIRMAYDI.

        Aniqlash fon thread'ida ketadi va birinchi handshake'ga
        ulgurmasligi mumkin. Bo'sh qiymat yozilsa, panel bir
        marta aniqlangan mashinani "GPU yo'q" deb ko'rsatardi.
        """
        self.device.gpu_name = "NVIDIA RTX 3060"
        self.device.performance_profile = "high"
        self.device.save(update_fields=["gpu_name", "performance_profile"])

        response = self.post({"app_version": "1.0.0"})

        self.assertEqual(response.status_code, 200)
        self.device.refresh_from_db()
        self.assertEqual(self.device.gpu_name, "NVIDIA RTX 3060")
        self.assertEqual(self.device.performance_profile, "high")

    def test_info_pc_is_refreshed(self):
        """
        Tafsilot `Computer.info_pc` ga tushadi.

        Ro'yxatdan o'tish BIR MARTA bo'ladi va o'shandagi tavsif
        eskiradi: RAM qo'shiladi, drayver o'rnatiladi. "Nega bu
        mashinada kuzatuv sekin?" degan savolga javob aynan shu
        yerda.
        """
        self.computer.info_pc = {"os": "Windows-10", "hardware": {}}
        self.computer.save(update_fields=["info_pc"])

        response = self.post(
            {
                "app_version": "1.0.0",
                "info_pc": {
                    "os": "Windows-11",
                    "hardware": {"gpu_warning": "onnxruntime CPU nashri"},
                },
            }
        )

        self.assertEqual(response.status_code, 200)
        self.computer.refresh_from_db()
        self.assertEqual(self.computer.info_pc["os"], "Windows-11")
        self.assertEqual(
            self.computer.info_pc["hardware"]["gpu_warning"], "onnxruntime CPU nashri"
        )

    def test_empty_info_pc_keeps_previous(self):
        self.computer.info_pc = {"os": "Windows-10"}
        self.computer.save(update_fields=["info_pc"])

        response = self.post({"app_version": "1.0.0"})

        self.assertEqual(response.status_code, 200)
        self.computer.refresh_from_db()
        self.assertEqual(self.computer.info_pc, {"os": "Windows-10"})


class HandshakeMachineTests(TestCase):
    """
    Handshake javobidagi `machine` bloki.

    Bu yagona kanal: mashina tekshiruvi natijasi handshake bergan
    kontekstga (bino, kompyuter) bog'liq va alohida endpoint ikkala
    javobning bir-biriga mos kelishini kafolatlay olmasdi —
    oradagi soniyalarda administrator kompyuterni ko'chirishi
    mumkin.
    """

    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

        self.client = APIClient()
        self.zone = factories.make_zone()
        AllowedPublicIp.objects.create(ip_address="8.8.8.8", zone=self.zone)
        self.computer = factories.make_computer(
            zone=self.zone, mac_address="AA:BB:CC:DD:EE:10"
        )
        self.device = factories.make_device(computer=self.computer)
        self.user = factories.make_user(permissions=["client.operate"])
        self.url = reverse("client-handshake")

    def post(self, payload):
        return self.client.post(
            self.url,
            payload,
            format="json",
            HTTP_AUTHORIZATION=bearer(self.user),
            HTTP_X_DEVICE_ID=self.device.device_id,
            REMOTE_ADDR="8.8.8.8",
        )

    def machine(self, payload):
        response = self.post(payload)
        self.assertEqual(response.status_code, 200)
        return response.json()["data"]["machine"]

    def test_matching_mac_is_allowed(self):
        machine = self.machine({"app_version": "1.0.0", "mac_address": "AA:BB:CC:DD:EE:10"})

        self.assertEqual(machine["status"], "ok")
        self.assertTrue(machine["allowed"])

    def test_unknown_mac_blocks_by_default(self):
        """
        `REQUIRE_MACHINE_MATCH` standart qiymati — `true`.

        Ya'ni ro'yxatda yo'q mashina imtihonni BOSHLAY OLMAYDI.
        Sabab client'da emas, shu yerda: qaror serverniki va uni
        client tomonda hisoblash ikkita qoidani yaratardi.
        """
        machine = self.machine({"app_version": "1.0.0", "mac_address": "AA:BB:CC:DD:EE:99"})

        self.assertEqual(machine["status"], "not_found")
        self.assertFalse(machine["allowed"])
        self.assertIn(self.zone.name, machine["message"])

    def test_missing_mac_also_blocks(self):
        """
        MAC yubormaslik tekshiruvni CHETLAB O'TMAYDI.

        Aks holda uni o'chirish uchun maydonni bo'sh qoldirish
        yetarli bo'lardi. Eski client'lar uchun yo'l —
        `REQUIRE_MACHINE_MATCH=false`.
        """
        machine = self.machine({"app_version": "1.0.0"})

        self.assertEqual(machine["status"], "unknown")
        self.assertFalse(machine["allowed"])

    def test_setting_downgrades_block_to_warning(self):
        """
        `REQUIRE_MACHINE_MATCH=false` — natija qaytadi, lekin to'smaydi.

        Dastlabki joylashtirishda inventarizatsiya hali to'liq
        bo'lmasligi mumkin va majburiy tekshiruv butun markazni
        to'xtatardi.
        """
        with patch.dict(settings.PROCTORING, {"REQUIRE_MACHINE_MATCH": False}):
            machine = self.machine(
                {"app_version": "1.0.0", "mac_address": "AA:BB:CC:DD:EE:99"}
            )

        self.assertEqual(machine["status"], "not_found")
        self.assertTrue(machine["allowed"])

    def test_uuid_and_mac_pair_passes(self):
        machine = self.machine({
            "app_version": "1.0.0",
            "machine_uuid": self.computer.machine_uuid.lower(),
            "mac_address": "aa-bb-cc-dd-ee-10",
        })
        self.assertEqual((machine["status"], machine["basis"]), ("ok", "uuid"))
        self.assertTrue(machine["allowed"])
        self.assertFalse(machine["legacy_no_mac"])
        self.device.refresh_from_db()
        self.assertEqual(self.device.reported_machine_uuid, self.computer.machine_uuid)

    def test_foreign_machine_uuid_blocks(self):
        machine = self.machine({
            "app_version": "1.0.0",
            "machine_uuid": "4C4C4544-0038-4A10-805A-C7C04F4B3A55",
            "mac_address": "AA:BB:CC:DD:EE:10",
        })
        self.assertEqual(machine["status"], "not_found")
        self.assertFalse(machine["allowed"])

    def test_same_uuid_other_mac_blocks(self):
        """UUID mos, MAC boshqa - boshqa mashina (UUID bir partiyada takrorlanadi)."""
        machine = self.machine({
            "app_version": "1.0.0",
            "machine_uuid": self.computer.machine_uuid,
            "mac_address": "00-E0-4C-68-01-02",
        })

        self.assertEqual(machine["status"], "not_found")
        self.assertFalse(machine["allowed"])
        self.assertEqual(machine["expected_mac"], "AA:BB:CC:DD:EE:10")
        self.assertIn("aa:bb:cc:dd:ee:10", machine["message"])
        self.assertIn("00:e0:4c:68:01:02", machine["message"])
        self.device.refresh_from_db()
        self.assertEqual(self.device.reported_mac, "00:E0:4C:68:01:02")

    def test_legacy_record_without_mac_passes_with_flag(self):
        """MAC'siz eski yozuv - o'tadi, lekin `legacy_no_mac` bilan (o'tish davri)."""
        Computer.objects.filter(pk=self.computer.pk).update(mac_address="")
        machine = self.machine({
            "app_version": "1.0.0",
            "machine_uuid": self.computer.machine_uuid,
            "mac_address": "00:E0:4C:68:01:02",
        })
        self.assertEqual((machine["status"], machine["legacy_no_mac"]), ("ok", True))
        self.assertTrue(machine["allowed"])

    def test_legacy_computer_binding_is_audited(self):
        Computer.objects.filter(pk=self.computer.pk).update(machine_uuid=None)
        machine = self.machine({
            "app_version": "1.0.0",
            "machine_uuid": "4C4C4544-0038-4A10-805A-C7C04F4B3A56",
            "mac_address": "AA:BB:CC:DD:EE:10",
        })
        self.assertEqual((machine["status"], machine["bound"]), ("ok", True))
        self.computer.refresh_from_db()
        self.assertEqual(self.computer.machine_uuid, "4C4C4544-0038-4A10-805A-C7C04F4B3A56")
        self.assertTrue(
            AuditLog.objects.filter(
                object_type="Computer", object_id=str(self.computer.pk),
                meta__machine_uuid_bound="4C4C4544-0038-4A10-805A-C7C04F4B3A56",
            ).exists()
        )

    def test_placeholder_machine_uuid_is_rejected(self):
        response = self.post({
            "app_version": "1.0.0", "machine_uuid": "00000000-0000-0000-0000-000000000000",
        })
        self.assertEqual(response.status_code, 400)

    def test_mac_is_never_written_to_computer(self):
        """Tekshiruv faqat solishtiradi — inventarizatsiyani o'zgartirmaydi."""
        self.post({"app_version": "1.0.0", "mac_address": "AA:BB:CC:DD:EE:99"})

        self.computer.refresh_from_db()
        self.assertEqual(self.computer.mac_address, "AA:BB:CC:DD:EE:10")

    def test_invalid_mac_is_rejected_by_length(self):
        """Serializer chegarasi: 17 belgidan uzun qiymat qabul qilinmaydi."""
        response = self.post({"app_version": "1.0.0", "mac_address": "A" * 40})

        self.assertEqual(response.status_code, 400)


class TechnicalProblemReportTests(RedisStateMixin, TestCase):
    """
    «Texnik muammo» — imtihon profili bo'yicha (`Setting.is_enable_check_tp`,
    `technical_problem_limit`). Client bandni yashiradi, lekin qaror
    SERVERDA: eski client va ikki marta bosish chegarani chetlab o'tmasin.
    """

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient()
        self.url = reverse("client-technical-problem")
        self.device = factories.make_device()
        self.setting = factories.make_setting(technical_problem_limit=2)
        self.session = factories.make_session(
            device=self.device, exam=factories.make_exam(setting=self.setting)
        )
        self.operator = factories.make_user(permissions=["client.operate"])

        from apps.proctoring.services import session as session_service

        self.raw_token = session_service.issue_session_token(self.session)
        self.auth = bearer(self.operator)

    def _post(self):
        return self.client.post(
            self.url,
            {"kind": "network", "description": "Sahifa ochilmayapti"},
            format="json",
            HTTP_AUTHORIZATION=self.auth,
            HTTP_X_DEVICE_ID=self.device.device_id,
            HTTP_X_PROCTORING_SESSION=self.raw_token,
        )

    def test_limit_counts_down_and_then_rejects(self):
        from apps.proctoring.models import TechnicalProblem

        first = self._post()
        self.assertEqual(first.status_code, 201, first.content)
        self.assertEqual(first.json()["data"]["remaining"], 1)
        second = self._post()
        self.assertEqual(second.json()["data"]["remaining"], 0)

        third = self._post()
        self.assertEqual(third.status_code, 409, third.content)
        self.assertEqual(third.json()["error"]["code"], "technical_problem_limit")
        self.assertEqual(TechnicalProblem.objects.filter(session=self.session).count(), 2)

    def test_zero_limit_means_unlimited(self):
        Setting = type(self.setting)
        Setting.objects.filter(pk=self.setting.pk).update(technical_problem_limit=0)
        for _ in range(3):
            response = self._post()
            self.assertEqual(response.status_code, 201, response.content)
            self.assertIsNone(response.json()["data"]["remaining"])

    def test_termination_during_the_request_is_not_undone(self):
        """
        Autentifikatsiyadan KEYIN chetlashtirilgan sessiya qayta ochilmaydi.

        Ilgari qator qulflanardi, lekin holat eski nusxadan yozilardi:
        `terminated` -> `technical_problem`, ya'ni tokenning DB yo'li uni
        yana qabul qilib, chetlashtirilgan talabgor davom etardi. Poyga
        aniq takrorlanadi: proktor siyosat o'qilayotgan lahzada chetlashtiradi.
        """
        from unittest import mock

        from apps.proctoring.api.v1 import client_views
        from apps.proctoring.models import ExamSession, TechnicalProblem
        from apps.proctoring.services import session as session_service

        real = client_views.controls_services.get_client_config
        done = []

        def terminate_then_read(exam=None):
            if not done:
                done.append(True)
                session_service.terminate_session(
                    ExamSession.objects.get(pk=self.session.pk), reason="telefon"
                )
            return real(exam)

        with mock.patch.object(
            client_views.controls_services, "get_client_config", side_effect=terminate_then_read
        ):
            response = self._post()

        self.assertEqual(response.status_code, 404, response.content)
        self.session.refresh_from_db()
        self.assertEqual(self.session.status, ExamSession.Status.TERMINATED)
        self.assertFalse(TechnicalProblem.objects.filter(session=self.session).exists())

    def test_disabled_profile_rejects(self):
        from apps.proctoring.models import TechnicalProblem

        type(self.setting).objects.filter(pk=self.setting.pk).update(is_enable_check_tp=False)
        response = self._post()
        self.assertEqual(response.status_code, 403, response.content)
        self.assertEqual(response.json()["error"]["code"], "technical_problem_disabled")
        self.assertFalse(TechnicalProblem.objects.filter(session=self.session).exists())
