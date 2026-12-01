"""
"Talabgor kadrdan chiqdi" tekshiruvi panelda o'chiriladi
(`ProctoringPolicy.enable_left_frame`) va davomiyligi sozlanadi
(`left_frame_s`); talabgorga kamera oynasi — `Setting.is_exam_camera_preview`.

Qo'riqlanadi:

  1. qiymatlar client konfiguratsiyasiga yetadi (`proctoring.checks`,
     `proctoring.temporal.left_frame_s`, `face.preview_in_exam`), siyosatli
     va siyosatsiz profilda kalitlar daraxti BIR XIL;
  2. o'chirilgan tekshiruvning hodisasi ESKI client yuborsa ham qabul
     qilinmaydi (ingest) va dalili saqlanmaydi (evidence upload) —
     administrator kalitni o'chirgan zahoti, mashinalar yangilanishini
     kutmasdan;
  3. panel API chegarani qo'llaydi.
"""

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.common.tests.utils import RedisStateMixin
from apps.controls import services
from apps.controls.models import ProctoringPolicy
from apps.proctoring.models import ProctoringEvent
from apps.proctoring.services import ingest
from apps.proctoring.services import session as session_service
from apps.proctoring.tests import factories
from apps.proctoring.tests.test_client_api import bearer
from apps.proctoring.tests.test_session import SessionFlowTestCase


def _shape(value):
    if isinstance(value, dict):
        return {key: _shape(item) for key, item in value.items()}
    return None


class ClientConfigTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)

    def test_policy_values_reach_client(self):
        setting = factories.make_setting(is_exam_camera_preview=False)
        ProctoringPolicy.objects.create(
            setting=setting, is_enabled=True, enable_left_frame=False, left_frame_s=7
        )
        config = services._serialize(setting)
        self.assertIs(config["proctoring"]["checks"]["left_frame"], False)
        self.assertEqual(config["proctoring"]["temporal"]["left_frame_s"], 7)
        self.assertIs(config["face"]["preview_in_exam"], False)

    def test_defaults_match_model(self):
        setting = factories.make_setting()
        self.assertIs(services._serialize(setting)["face"]["preview_in_exam"], True)
        default = services._default_proctoring()
        self.assertIs(default["checks"]["left_frame"], ProctoringPolicy._meta.get_field(
            "enable_left_frame").default)
        self.assertEqual(default["temporal"]["left_frame_s"], ProctoringPolicy._meta.get_field(
            "left_frame_s").default)

    def test_policy_and_default_shapes_are_identical(self):
        setting = factories.make_setting()
        ProctoringPolicy.objects.create(setting=setting, is_enabled=True)
        serialized = services._serialize_proctoring(setting)
        self.assertEqual(_shape(serialized), _shape(services._default_proctoring()))


class DisabledEventTypesTests(TestCase):
    def test_only_explicit_false_disables(self):
        self.assertEqual(ingest.disabled_event_types(None), frozenset())
        self.assertEqual(ingest.disabled_event_types({}), frozenset())
        self.assertEqual(ingest.disabled_event_types({"checks": {"left_frame": True}}), frozenset())
        self.assertEqual(
            ingest.disabled_event_types({"checks": {"left_frame": False}}),
            frozenset({ProctoringEvent.Type.STUDENT_LEFT_FRAME}),
        )


class IngestDropsDisabledCheckTests(RedisStateMixin, TestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.setting = factories.make_setting()
        self.policy = ProctoringPolicy.objects.create(setting=self.setting, is_enabled=True)
        self.session = factories.make_session(exam=factories.make_exam(setting=self.setting))

    def _batch(self):
        now = timezone.now().isoformat()
        return ingest.push_events_batch(session=self.session, events=[
            {"type": ProctoringEvent.Type.STUDENT_LEFT_FRAME, "severity": 2, "occurred_at": now},
            {"type": ProctoringEvent.Type.WINDOW_BLUR, "severity": 1, "occurred_at": now},
        ])

    def test_enabled_check_is_accepted(self):
        self.assertEqual(self._batch(), 2)

    def test_disabled_check_is_dropped_others_kept(self):
        self.policy.enable_left_frame = False
        self.policy.save()  # kesh tozalanadi (`ProctoringPolicy._invalidate`)
        self.assertEqual(self._batch(), 1)


class EvidenceUploadDisabledCheckTests(SessionFlowTestCase):
    """Eski client o'chirilgan tekshiruv dalilini yuboradi — saqlanmaydi, 200 (xato emas)."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        setting = factories.make_setting()
        ProctoringPolicy.objects.create(setting=setting, is_enabled=True, enable_left_frame=False)
        self.exam.setting = setting
        self.exam.save(update_fields=["setting"])

    def test_disabled_type_is_not_stored(self):
        from apps.proctoring.models import EvidenceArtifact

        session = self._make_session()
        token = session_service.issue_session_token(session)
        operator = factories.make_user(permissions=["client.operate"])
        response = APIClient().post(
            reverse("client-evidence-upload"),
            {
                # Fayl tekshirilmaydi ham: dalil saqlash bosqichiga yetmaydi.
                "file": SimpleUploadedFile("frame.jpg", b"\xff\xd8\xff", content_type="image/jpeg"),
                "kind": "frame",
                "captured_at": timezone.now().isoformat(),
                "event_type": ProctoringEvent.Type.STUDENT_LEFT_FRAME,
            },
            format="multipart",
            HTTP_AUTHORIZATION=bearer(operator),
            HTTP_X_DEVICE_ID=self.device.device_id,
            HTTP_X_PROCTORING_SESSION=token,
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["data"]["skipped"], "check_disabled")
        self.assertEqual(EvidenceArtifact.objects.count(), 0)


class PanelValidationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.policy = ProctoringPolicy.objects.create(setting=factories.make_setting())

    def _serializer(self, **data):
        from apps.controls.api.v1.serializers import ProctoringPolicySerializer

        return ProctoringPolicySerializer(self.policy, data=data, partial=True)

    def test_left_frame_range(self):
        for value, valid in ((0, False), (61, False), (10, True)):
            with self.subTest(value=value):
                serializer = self._serializer(left_frame_s=value)
                self.assertIs(serializer.is_valid(), valid, serializer.errors)

    def test_toggle_is_saved(self):
        serializer = self._serializer(enable_left_frame=False)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        serializer.save()
        self.policy.refresh_from_db()
        self.assertFalse(self.policy.enable_left_frame)
        self.assertIs(services._serialize_proctoring(self.policy.setting)["checks"]["left_frame"], False)
