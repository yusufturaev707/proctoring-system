"""
Kirishdagi LIVENESS: server tomoni (`services/liveness.py`, `verify_initial_face`,
`record_entry_face_failure`, `Setting.is_faceid_liveness`).

Server client natijasini QAYTA HISOBLAY OLMAYDI (ML runtime yo'q) — bu yerda:

  * panel kaliti yoqilgan profilda liveness'siz / `status != live` / bosh
    burilmagan `face/verify/` sessiya OCHMAYDI (eski yoki liveness o'chirilgan
    client'dan talabgor o'tmaydi);
  * kalit o'chiq bo'lsa eski client avvalgidek ishlaydi;
  * natija `FaceVerificationLog.liveness` da (audit) va qisqasi
    `ExamSession.meta["liveness"]` da qoladi;
  * payload tozalanadi: noma'lum kalit (masalan `pinfl`) tushadi, shakli
    buzilgan maydon 400, multipart JSON satr ham qabul qilinadi;
  * `face/attempt/` ESCALATED sababini ballsiz saqlaydi.
"""

import json

from django.core.cache import cache
from django.test import TestCase

from apps.common.exceptions import FaceVerificationFailed
from apps.common.tests.utils import RedisStateMixin
from apps.controls import services as controls_services
from apps.proctoring.api.v1.client_serializers import FaceAttemptSerializer, FaceVerifySerializer
from apps.proctoring.models import ExamSession, FaceVerificationLog
from apps.proctoring.services import liveness as liveness_service
from apps.proctoring.services import session as session_service
from apps.proctoring.tests import factories

LIVE = {
    "status": "live", "score": 0.93, "real_ratio": 1.0, "frames_used": 8,
    "per_model": {"MiniFASNetV2": 0.94, "MiniFASNetV1SE": 0.92},
    "challenge_passed": True, "yaw_delta": 18.2, "elapsed_ms": 2400,
    "attempts": 1, "match_attempts": 0, "reasons": [], "similarity": 0.61,
    "verify_threshold": 0.4, "camera": "Integrated Webcam", "virtual_camera": False,
    "multiple_faces": 0, "app_version": "1.0.5", "bbox": [210.2, 80.0, 410.5, 290.0],
    "frame_size": [640, 360], "models": {"MiniFASNetV2": "b3" * 32},
}


class LivenessTestCase(RedisStateMixin, TestCase):
    required = True

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        setting = factories.make_setting(is_faceid_liveness=self.required)
        self.exam = factories.make_exam(setting=setting)
        factories.make_schedule(exam=self.exam)
        self.device = factories.make_device()

    def _challenge(self, pinfl="30000000000001"):
        return session_service.lookup_candidate(
            pinfl=pinfl, exam=self.exam, device=self.device,
            zone=self.device.computer.zone, **factories.machine_of(self.device),
        )["challenge"]

    def _verify(self, liveness, **kwargs):
        return session_service.verify_initial_face(
            challenge=self._challenge(), device=self.device, computer=self.device.computer,
            embedding=[0.1] * 512, score=90, faces_detected=1, liveness=liveness, **kwargs,
        )


class RequiredLivenessTests(LivenessTestCase):
    def test_config_tells_client(self):
        config = controls_services.get_client_config(self.exam)
        self.assertIs(config["face"]["liveness_required"], True)

    def test_live_with_head_turn_opens_session_and_is_stored(self):
        session = self._verify(liveness_service.clean(LIVE))
        log_row = FaceVerificationLog.objects.get(session=session)
        self.assertEqual(log_row.liveness["status"], "live")
        self.assertEqual(log_row.liveness["bbox"], [210.2, 80.0, 410.5, 290.0])
        self.assertEqual(session.meta["liveness"]["camera"], "Integrated Webcam")
        self.assertTrue(session.meta["liveness"]["challenge_passed"])

    def test_missing_liveness_is_refused(self):
        with self.assertRaises(FaceVerificationFailed):
            self._verify({})
        self.assertFalse(ExamSession.objects.exists())

    def test_spoof_or_no_head_turn_is_refused(self):
        for bad in ({**LIVE, "status": "spoof"}, {**LIVE, "challenge_passed": False}):
            with self.subTest(bad=bad["status"]):
                with self.assertRaises(FaceVerificationFailed):
                    self._verify(liveness_service.clean(bad))
        self.assertFalse(ExamSession.objects.exists())


class OptionalLivenessTests(LivenessTestCase):
    required = False

    def test_default_is_off(self):
        self.assertIs(controls_services._default_config()["face"]["liveness_required"], False)

    def test_old_client_without_liveness_still_works(self):
        session = self._verify({})
        self.assertNotIn("liveness", session.meta)
        self.assertEqual(FaceVerificationLog.objects.get(session=session).liveness, {})

    def test_failed_attempt_keeps_escalation_without_score(self):
        result = session_service.record_entry_face_failure(
            challenge=self._challenge(), score=None, device=self.device,
            computer=self.device.computer,
            liveness=liveness_service.clean({
                "status": "spoof", "outcome": "escalated", "escalation": "liveness_attempts",
                "reasons": ["liveness_failed"] * 3, "final": True,
            }),
        )
        row = FaceVerificationLog.objects.get(pk=result["id"])
        self.assertEqual(row.score, 0)
        self.assertFalse(row.passed)
        self.assertEqual(row.liveness["escalation"], "liveness_attempts")
        self.assertEqual(row.liveness["reasons"], ["liveness_failed"] * 3)


class PlatformPushTests(LivenessTestCase):
    required = False

    def _attempt(self, liveness, score=None):
        from unittest import mock

        with mock.patch("apps.integrations.platform_push.schedule_face_result") as push:
            session_service.record_entry_face_failure(
                challenge=self._challenge(), score=score, device=self.device,
                computer=self.device.computer, liveness=liveness_service.clean(liveness),
            )
        return push.call_count

    def test_technical_escalations_are_not_pushed_as_failed_face(self):
        for escalation in ("liveness_unavailable", "virtual_camera", "passport_no_face"):
            with self.subTest(escalation=escalation):
                self.assertEqual(self._attempt({"status": "error", "escalation": escalation}), 0)
        # Iz baribir panelda qoladi.
        self.assertEqual(FaceVerificationLog.objects.filter(passed=False).count(), 3)

    def test_spoof_and_mismatch_are_pushed(self):
        self.assertEqual(self._attempt({"status": "spoof", "escalation": "liveness_attempts"}), 1)
        self.assertEqual(self._attempt({**LIVE, "outcome": "mismatch"}, score=12), 1)
        self.assertEqual(self._attempt({}, score=20), 1)  # eski client


class PayloadTests(TestCase):
    def test_unknown_keys_are_dropped(self):
        cleaned = liveness_service.clean({**LIVE, "pinfl": "30000000000001", "name": "X",
                                          "image": "data:image/jpeg;base64,AAAA"})
        for key in ("pinfl", "name", "image"):
            self.assertNotIn(key, cleaned)

    def test_types_are_bounded(self):
        cleaned = liveness_service.clean({
            "status": "live" * 50, "score": float("nan"), "attempts": -5,
            "bbox": [1, 2, 3], "frame_size": [640, 360], "challenge_passed": "yes",
            "reasons": ["a"] * 50,
        })
        self.assertEqual(len(cleaned["status"]), 32)
        self.assertNotIn("score", cleaned)
        self.assertEqual(cleaned["attempts"], 0)
        self.assertNotIn("bbox", cleaned)
        self.assertNotIn("challenge_passed", cleaned)
        self.assertEqual(len(cleaned["reasons"]), 20)

    def test_multipart_json_string_is_parsed(self):
        serializer = FaceVerifySerializer(data={
            "challenge": "abc", "faces_detected": 1, "liveness": json.dumps(LIVE),
        })
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["liveness"]["yaw_delta"], 18.2)

    def test_broken_or_huge_payload_is_rejected(self):
        for value in ("{not json", "[1, 2]", json.dumps({"reasons": ["x" * 9000]}),
                      "[" * 8000, '{"a":' * 1500 + "1" + "}" * 1500):
            with self.subTest(value=value[:12]):
                serializer = FaceAttemptSerializer(data={"challenge": "abc", "liveness": value})
                self.assertFalse(serializer.is_valid())
                self.assertIn("liveness", serializer.errors)

    def test_passed_rule(self):
        self.assertTrue(liveness_service.passed(LIVE))
        self.assertFalse(liveness_service.passed({**LIVE, "challenge_passed": False}))
        self.assertFalse(liveness_service.passed({}))
        self.assertEqual(liveness_service.refusal_reason({}), "liveness:missing")
