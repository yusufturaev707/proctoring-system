"""
Proktor buyruqlari navbati (`services/commands.py`) — WebSocket'ning zaxira yo'li.

Channel layer xabarni saqlamaydi: talabgor kompyuterida kanal qayta
ulanayotgan lahzada yuborilgan ogohlantirish ilgari izsiz yo'qolardi, panel
esa «Ogohlantirish yuborildi» derdi. Endi buyruq tasdiqlanguncha heartbeat
javobida qaytadi.
"""

from unittest import mock

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from redis.exceptions import ConnectionError as RedisConnectionError
from rest_framework.test import APIClient

from apps.common.tests.utils import RedisStateMixin
from apps.proctoring.services import commands
from apps.proctoring.services import state as session_state
from apps.proctoring.services.realtime import send_client_command
from apps.proctoring.tests import factories
from apps.proctoring.tests.test_client_api import bearer


class CommandQueueTests(RedisStateMixin, TestCase):
    def setUp(self):
        super().setUp()
        self.session = factories.make_session()

    def test_ids_grow_and_pending_is_ordered(self):
        first = commands.enqueue(self.session.pk, "warning", {"message": "a"})
        second = commands.enqueue(self.session.pk, "resume", {"overtime_minutes": 5})

        self.assertEqual(second, first + 1)
        items = commands.pending(self.session.pk)
        self.assertEqual([item["id"] for item in items], [first, second])
        self.assertEqual(items[1], {"overtime_minutes": 5, "command": "resume", "id": second})

    def test_ack_removes_only_the_acked(self):
        first = commands.enqueue(self.session.pk, "warning", {"message": "a"})
        second = commands.enqueue(self.session.pk, "warning", {"message": "b"})

        items = commands.pending(self.session.pk, ack=[first])
        self.assertEqual([item["id"] for item in items], [second])

    def test_payload_cannot_forge_id_or_command(self):
        command_id = commands.enqueue(self.session.pk, "warning", {"id": 999, "command": "x"})
        (item,) = commands.pending(self.session.pk)
        self.assertEqual((item["id"], item["command"]), (command_id, "warning"))

    def test_terminate_is_not_queued(self):
        """Chetlashtirishning o'z kafolat yo'li bor: token bekor, heartbeat 404."""
        self.assertIsNone(commands.enqueue(self.session.pk, "terminate", {"reason": "x"}))
        self.assertEqual(commands.pending(self.session.pk), [])

    def test_stale_warning_is_dropped(self):
        """Soatlab oflayn turgan mashinada eski ogohlantirish chiqmasin."""
        import time

        commands.enqueue(self.session.pk, "warning", {"message": "eski"})
        resume = commands.enqueue(self.session.pk, "resume", {"overtime_minutes": 3})
        with mock.patch("apps.proctoring.services.commands.time.time",
                        return_value=time.time() + 3600):
            items = commands.pending(self.session.pk)
        self.assertEqual([item["id"] for item in items], [resume])

    def test_queue_is_capped(self):
        ids = [
            commands.enqueue(self.session.pk, "warning", {"message": str(index)})
            for index in range(commands.MAX_PENDING + 5)
        ]
        items = commands.pending(self.session.pk)
        self.assertEqual(len(items), commands.MAX_PENDING)
        self.assertEqual(items[0]["id"], ids[5])  # eng eskilari tushdi

    def test_finished_session_queue_is_cleared(self):
        commands.enqueue(self.session.pk, "warning", {"message": "a"})
        session_state.clear_state(self.session.pk, self.session.zone_id)
        self.assertEqual(commands.pending(self.session.pk), [])

    def test_redis_down_still_sends_over_websocket(self):
        """Navbat yozilmasa ham WebSocket urinishi bo'ladi (id siz)."""
        from apps.proctoring.services import realtime

        with mock.patch("apps.proctoring.services.commands.get_redis",
                        side_effect=RedisConnectionError("down")), \
                mock.patch.object(realtime, "_send") as sent:
            command_id = send_client_command(
                session_id=self.session.pk, command="warning", payload={"message": "a"}
            )
        self.assertIsNone(command_id)
        payload = sent.call_args.args[1]["payload"]
        self.assertEqual(payload, {"command": "warning", "message": "a"})

    def test_websocket_payload_carries_the_id(self):
        from apps.proctoring.services import realtime

        with mock.patch.object(realtime, "_send") as sent:
            command_id = send_client_command(
                session_id=self.session.pk, command="warning", payload={"message": "a"}
            )
        self.assertEqual(sent.call_args.args[1]["payload"]["id"], command_id)


class HeartbeatDeliveryTests(RedisStateMixin, TestCase):
    """Panel ogohlantiradi -> WebSocket yo'q -> heartbeat yetkazadi -> tasdiq."""

    def setUp(self):
        super().setUp()
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient()
        self.device = factories.make_device()
        self.session = factories.make_session(device=self.device)
        self.operator = factories.make_user(permissions=["client.operate"])
        self.proctor = factories.make_user(permissions=["sessions.view", "sessions.warn"])

        from apps.proctoring.services import session as session_service

        self.raw_token = session_service.issue_session_token(self.session)

    def _heartbeat(self, **body):
        response = self.client.post(
            reverse("client-heartbeat"),
            {"network_ok": True, **body},
            format="json",
            HTTP_AUTHORIZATION=bearer(self.operator),
            HTTP_X_DEVICE_ID=self.device.device_id,
            HTTP_X_PROCTORING_SESSION=self.raw_token,
        )
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["data"]

    def test_warning_reaches_the_client_through_heartbeat(self):
        warn = APIClient()
        warn.credentials(HTTP_AUTHORIZATION=bearer(self.proctor))
        response = warn.post(
            f"/api/v1/sessions/{self.session.pk}/warn/",
            {"message": "Telefonni oling", "severity": 3},
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)

        (command,) = self._heartbeat()["commands"]
        self.assertEqual(command["command"], "warning")
        self.assertEqual(command["message"], "Telefonni oling")

        # Tasdiqlanmaguncha qaytadi; tasdiqdan keyin — yo'q.
        self.assertEqual(len(self._heartbeat()["commands"]), 1)
        self.assertEqual(self._heartbeat(ack_commands=[command["id"]])["commands"], [])

    def test_acks_are_not_written_into_the_session_state(self):
        command_id = commands.enqueue(self.session.pk, "warning", {"message": "a"})
        self._heartbeat(ack_commands=[command_id])
        self.assertNotIn("ack_commands", session_state.get_state(self.session.pk))

    def test_old_client_without_acks_keeps_working(self):
        self.assertEqual(self._heartbeat()["commands"], [])
