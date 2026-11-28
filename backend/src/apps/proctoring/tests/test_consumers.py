"""
WebSocket consumer'lari.

Asosiy tekshiruv — **autentifikatsiya**. Ikki consumer ikki xil qoidada
ishlaydi va bu ataylab:

    MonitorConsumer (brauzer) — token query parametrida, chunki brauzer
        WebSocket API'si maxsus header qo'shishga imkon bermaydi.
    ClientConsumer (PyQt6)    — token AVVAL header'da. `QWebSocket`
        header qo'ya oladi, URL'dagi token esa nginx access log'ida
        qoladi.

Ikkinchi tekshiruv — obuna chegarasi: proktor o'z viloyatidan
tashqaridagi binoga obuna bo'la olmaydi (WebSocket orqali ma'lumot
sizib chiqishining oldini oladi).
"""

from unittest import mock

from channels.layers import InMemoryChannelLayer
from django.test import TransactionTestCase
from redis.exceptions import ConnectionError as RedisConnectionError

from apps.common.tests.utils import redis_available
from apps.common.tests.ws import WebsocketCommunicator
from apps.common.utils.crypto import hash_token
from apps.proctoring.consumers import (
    CLOSE_FORBIDDEN,
    CLOSE_LAYER_UNAVAILABLE,
    CLOSE_UNAUTHORIZED,
    ClientConsumer,
    MonitorConsumer,
)
from apps.proctoring.services import state as session_state
from apps.proctoring.tests import factories


def access_token(user) -> str:
    from rest_framework_simplejwt.tokens import AccessToken

    return str(AccessToken.for_user(user))


class ClientConsumerAuthTests(TransactionTestCase):
    """
    `TransactionTestCase`: consumer o'z thread'ida DB'ga murojaat
    qiladi va oddiy `TestCase` ning tranzaksiyasi u yerdan ko'rinmaydi.
    """

    def setUp(self):
        if not redis_available():
            self.skipTest("Redis mavjud emas")
        self.session = factories.make_session()
        self.raw_token = "test-opaque-token"
        session_state.store_session_token(
            token_hash=hash_token(self.raw_token),
            payload={
                "session_id": self.session.pk,
                "public_id": str(self.session.public_id),
                "exam_id": self.session.exam_id,
                "device_id": None,
                "zone_id": self.session.zone_id,
                "status": self.session.status,
            },
        )
        self.addCleanup(
            session_state.revoke_session_token, hash_token(self.raw_token)
        )

    async def _connect(self, *, header=None, query=""):
        headers = [(b"host", b"testserver")]
        if header is not None:
            headers.append((b"x-proctoring-session", header.encode()))
        return WebsocketCommunicator(
            ClientConsumer.as_asgi(), f"/ws/client/{query}", headers=headers
        )

    async def test_connects_with_header_token(self):
        """Asosiy yo'l: token `X-Proctoring-Session` header'ida."""
        communicator = await self._connect(header=self.raw_token)
        connected, _ = await communicator.connect()
        self.assertTrue(connected)

        message = await communicator.receive_json_from()
        self.assertEqual(message["type"], "connected")
        self.assertEqual(message["session"], str(self.session.public_id))
        await communicator.disconnect()

    async def test_connects_with_query_token_for_backwards_compatibility(self):
        """
        Eski yo'l saqlangan.

        Eski client nusxalari va qo'lda diagnostika shu orqali ulanadi.
        """
        communicator = await self._connect(
            query=f"?proctoring_session={self.raw_token}"
        )
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.disconnect()

    async def test_header_wins_over_query(self):
        """
        Header birinchi o'qiladi.

        Ikkalasi ham berilgan bo'lsa (client yangilanish paytida),
        ishonchliroq manba tanlanadi.
        """
        communicator = await self._connect(
            header=self.raw_token, query="?proctoring_session=xato-token"
        )
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.disconnect()

    async def test_rejects_missing_token(self):
        communicator = await self._connect()
        connected, code = await communicator.connect()
        self.assertFalse(connected)
        self.assertEqual(code, CLOSE_UNAUTHORIZED)

    async def test_rejects_unknown_token(self):
        communicator = await self._connect(header="mavjud-bo'lmagan")
        connected, code = await communicator.connect()
        self.assertFalse(connected)
        self.assertEqual(code, CLOSE_UNAUTHORIZED)

    async def test_heartbeat_is_acknowledged(self):
        communicator = await self._connect(header=self.raw_token)
        await communicator.connect()
        await communicator.receive_json_from()  # "connected"

        await communicator.send_json_to({"action": "heartbeat", "queued_events": 3})
        message = await communicator.receive_json_from()
        self.assertEqual(message["type"], "heartbeat_ack")
        await communicator.disconnect()

    async def test_ping_pong(self):
        communicator = await self._connect(header=self.raw_token)
        await communicator.connect()
        await communicator.receive_json_from()

        await communicator.send_json_to({"action": "ping"})
        self.assertEqual((await communicator.receive_json_from())["type"], "pong")
        await communicator.disconnect()

    async def test_proctor_command_reaches_the_client(self):
        """
        Proktor buyrug'i sessiya guruhi orqali yetadi.

        Aynan shu kanal tufayli chetlashtirish darhol kuchga kiradi -
        heartbeat tsiklini (30 s) kutmasdan.
        """
        from apps.proctoring.services.realtime import send_client_command

        communicator = await self._connect(header=self.raw_token)
        await communicator.connect()
        await communicator.receive_json_from()

        from asgiref.sync import sync_to_async

        await sync_to_async(send_client_command)(
            session_id=self.session.pk,
            command="terminate",
            payload={"reason": "Qoida buzildi"},
        )

        message = await communicator.receive_json_from()
        self.assertEqual(message["type"], "command")
        self.assertEqual(message["payload"]["command"], "terminate")
        self.assertEqual(message["payload"]["reason"], "Qoida buzildi")
        await communicator.disconnect()

    async def test_queued_command_carries_its_id_over_websocket(self):
        """Client WebSocket va heartbeat'dan kelgan BIR buyruqni `id` bo'yicha taniydi."""
        if not redis_available():
            self.skipTest("Redis mavjud emas")
        from asgiref.sync import sync_to_async

        from apps.proctoring.services.realtime import send_client_command

        communicator = await self._connect(header=self.raw_token)
        await communicator.connect()
        await communicator.receive_json_from()

        command_id = await sync_to_async(send_client_command)(
            session_id=self.session.pk, command="warning", payload={"message": "Diqqat"}
        )

        message = await communicator.receive_json_from()
        self.assertEqual(message["payload"]["id"], command_id)
        self.assertEqual(message["payload"]["message"], "Diqqat")
        await communicator.disconnect()


class MonitorConsumerTests(TransactionTestCase):
    def setUp(self):
        self.region = factories.make_region()
        self.other_region = factories.make_region()
        self.zone = factories.make_zone(region=self.region)
        self.foreign_zone = factories.make_zone(region=self.other_region)
        self.proctor = factories.make_user(
            permissions=["sessions.view"], region=self.region
        )

    async def _connect(self, token):
        communicator = WebsocketCommunicator(
            MonitorConsumer.as_asgi(), f"/ws/monitor/?token={token}"
        )
        return communicator

    async def test_rejects_without_token(self):
        communicator = WebsocketCommunicator(MonitorConsumer.as_asgi(), "/ws/monitor/")
        connected, code = await communicator.connect()
        self.assertFalse(connected)
        self.assertEqual(code, CLOSE_UNAUTHORIZED)

    async def test_rejects_user_without_permission(self):
        from asgiref.sync import sync_to_async

        nobody = await sync_to_async(factories.make_user)(permissions=[])
        communicator = await self._connect(
            await sync_to_async(access_token)(nobody)
        )
        connected, code = await communicator.connect()
        self.assertFalse(connected)
        self.assertEqual(code, CLOSE_FORBIDDEN)

    async def test_subscribes_to_own_region_zone(self):
        from asgiref.sync import sync_to_async

        communicator = await self._connect(
            await sync_to_async(access_token)(self.proctor)
        )
        await communicator.connect()
        await communicator.receive_json_from()  # "connected"

        await communicator.send_json_to(
            {"action": "subscribe", "zones": [self.zone.pk]}
        )
        message = await communicator.receive_json_from()
        self.assertEqual(message["groups"], [f"zone.{self.zone.pk}"])
        await communicator.disconnect()

    async def test_cannot_subscribe_to_foreign_zone(self):
        """
        Hudud chegarasi WebSocket'da ham ishlaydi.

        Aks holda proktor boshqa viloyatning hodisalar oqimiga obuna
        bo'lib, ma'lumotni ko'ra olardi.
        """
        from asgiref.sync import sync_to_async

        communicator = await self._connect(
            await sync_to_async(access_token)(self.proctor)
        )
        await communicator.connect()
        await communicator.receive_json_from()

        await communicator.send_json_to(
            {"action": "subscribe", "zones": [self.foreign_zone.pk]}
        )
        message = await communicator.receive_json_from()
        self.assertEqual(message["groups"], [])
        await communicator.disconnect()

    async def test_malformed_zone_ids_are_ignored(self):
        """Yaroqsiz id consumer'ni yiqitmaydi — faqat to'g'rilari obuna bo'ladi."""
        from asgiref.sync import sync_to_async

        communicator = await self._connect(await sync_to_async(access_token)(self.proctor))
        await communicator.connect()
        await communicator.receive_json_from()

        await communicator.send_json_to(
            {"action": "subscribe", "zones": ["abc", {"x": 1}, None, True, str(self.zone.pk)]}
        )
        message = await communicator.receive_json_from()
        self.assertEqual(message["groups"], [f"zone.{self.zone.pk}"])

        await communicator.send_json_to({"action": "subscribe", "zones": "abc"})
        message = await communicator.receive_json_from()
        self.assertEqual(message["groups"], [f"zone.{self.zone.pk}"])
        await communicator.disconnect()

    async def _open(self, user):
        from asgiref.sync import sync_to_async

        communicator = await self._connect(await sync_to_async(access_token)(user))
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.receive_json_from()  # "connected"
        return communicator

    async def _expect_close(self, communicator, code):
        await communicator.send_json_to({"action": "ping"})
        message = await communicator.receive_output()
        self.assertEqual(message["type"], "websocket.close")
        self.assertEqual(message["code"], code)
        await communicator.disconnect()

    async def test_open_connection_is_closed_when_the_token_expires(self):
        """
        Yangi token kelmasa ochiq ulanish muddat + imkoniyat vaqtidan keyin yopiladi (4401).

        Ilgari ruxsat faqat ulanishda tekshirilardi va 30 daqiqalik token
        bilan ochilgan tab soatlab hodisa olaverardi. Panel 4401 da
        tokenni yangilab qayta ulanadi (`useLiveMonitor`).
        """
        import time as time_module

        communicator = await self._open(self.proctor)
        with mock.patch(
            "apps.proctoring.consumers._now", return_value=time_module.time() + 3600
        ):
            await self._expect_close(communicator, CLOSE_UNAUTHORIZED)

    async def _open_with(self, token: str):
        communicator = await self._connect(token)
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.receive_json_from()  # "connected"
        return communicator

    @staticmethod
    def _short_token(user, seconds: int = 60):
        """Muddati `seconds` dan keyin tugaydigan token va uning `exp` i."""
        from datetime import timedelta

        from rest_framework_simplejwt.tokens import AccessToken

        token = AccessToken.for_user(user)
        token.set_exp(lifetime=timedelta(seconds=seconds))
        return str(token), int(token["exp"])

    async def _ping(self, communicator) -> dict:
        await communicator.send_json_to({"action": "ping"})
        return await communicator.receive_json_from()

    async def test_expired_token_has_a_grace_period(self):
        """
        Muddat tugagan lahzada uzilmaydi — panelga yangi token yuborishga vaqt bor.

        Aks holda har 30 daqiqada qayta ulanish bo'lardi va shu oraliqdagi
        hodisalar lentadan yo'qolardi.
        """
        from asgiref.sync import sync_to_async

        from apps.proctoring.consumers import TOKEN_GRACE_S

        raw, exp = await sync_to_async(self._short_token)(self.proctor)
        communicator = await self._open_with(raw)
        with mock.patch("apps.proctoring.consumers._now", return_value=exp + TOKEN_GRACE_S - 5):
            self.assertEqual((await self._ping(communicator))["type"], "pong")
        await communicator.disconnect()

    async def test_fresh_token_extends_the_open_connection(self):
        """`auth` amali — qayta ulanmasdan: eski token imkoniyat vaqtidan o'tsa ham ulanish tirik."""
        from asgiref.sync import sync_to_async

        from apps.proctoring.consumers import TOKEN_GRACE_S

        raw, exp = await sync_to_async(self._short_token)(self.proctor)
        communicator = await self._open_with(raw)

        await communicator.send_json_to(
            {"action": "auth", "token": await sync_to_async(access_token)(self.proctor)}
        )
        self.assertEqual((await communicator.receive_json_from())["type"], "auth_ok")

        with mock.patch("apps.proctoring.consumers._now", return_value=exp + TOKEN_GRACE_S + 60):
            self.assertEqual((await self._ping(communicator))["type"], "pong")
        await communicator.disconnect()

    async def test_another_users_token_closes_the_connection(self):
        """Tab'da boshqa xodim kirgan — obuna eskisining ko'lamida, qayta ulansin."""
        from asgiref.sync import sync_to_async

        other = await sync_to_async(factories.make_user)(
            permissions=["sessions.view"], region=self.region
        )
        communicator = await self._open(self.proctor)
        await communicator.send_json_to(
            {"action": "auth", "token": await sync_to_async(access_token)(other)}
        )
        message = await communicator.receive_output()
        self.assertEqual(message["type"], "websocket.close")
        self.assertEqual(message["code"], CLOSE_UNAUTHORIZED)
        await communicator.disconnect()

    async def test_invalid_auth_token_keeps_the_connection(self):
        """Yaroqsiz yangi token joriy (hali amaldagi) ulanishni uzmaydi."""
        communicator = await self._open(self.proctor)
        await communicator.send_json_to({"action": "auth", "token": "buzilgan"})
        self.assertEqual((await communicator.receive_json_from())["type"], "auth_failed")
        self.assertEqual((await self._ping(communicator))["type"], "pong")
        await communicator.disconnect()

    async def test_subscribed_carries_server_time(self):
        """Panel uzilish oralig'ini SERVER soatida hisoblaydi (`live-events/?since=`)."""
        communicator = await self._open(self.proctor)
        await communicator.send_json_to({"action": "subscribe", "zones": [self.zone.pk]})
        message = await communicator.receive_json_from()
        self.assertEqual(message["type"], "subscribed")
        self.assertTrue(message["server_time"])
        await communicator.disconnect()

    async def test_deactivated_user_is_disconnected(self):
        from asgiref.sync import sync_to_async

        with mock.patch("apps.proctoring.consumers.REVALIDATE_EVERY_S", 0):
            communicator = await self._open(self.proctor)
            await sync_to_async(
                type(self.proctor).objects.filter(pk=self.proctor.pk).update
            )(is_active=False)
            await self._expect_close(communicator, CLOSE_UNAUTHORIZED)

    async def test_revoked_permission_is_disconnected(self):
        from asgiref.sync import sync_to_async

        with mock.patch("apps.proctoring.consumers.REVALIDATE_EVERY_S", 0):
            communicator = await self._open(self.proctor)
            await sync_to_async(self.proctor.role.permissions.clear)()
            await self._expect_close(communicator, CLOSE_FORBIDDEN)

    async def test_resubscribe_does_not_duplicate_groups(self):
        """Panel zonalar o'zgarganda qayta obuna bo'ladi — ro'yxat o'smasligi kerak."""
        from asgiref.sync import sync_to_async

        communicator = await self._connect(
            await sync_to_async(access_token)(self.proctor)
        )
        await communicator.connect()
        await communicator.receive_json_from()

        for _ in range(2):
            await communicator.send_json_to(
                {"action": "subscribe", "zones": [self.zone.pk]}
            )
            message = await communicator.receive_json_from()
        self.assertEqual(message["groups"], [f"zone.{self.zone.pk}"])
        await communicator.disconnect()


class _BrokenLayer(InMemoryChannelLayer):
    """Redis'i ishlamay qolgan channel layer: qayta urinishlar ham tugagan."""

    async def group_add(self, group, channel):
        raise RedisConnectionError(
            "Error 22 while writing to socket. The semaphore timeout period has expired."
        )

    async def group_discard(self, group, channel):
        raise RedisConnectionError("Connection closed by server.")


class ConsumerLayerFailureTests(TransactionTestCase):
    """
    Channel layer xatosi consumer'ni YIQITMAYDI — ulanish 1011 bilan
    toza yopiladi va client backoff bilan qayta ulanadi.

    Ilgari istisno to'g'ridan-to'g'ri ASGI'ga chiqardi ("Exception in
    ASGI application") va panel "ulangan" ko'rinib turib hodisa
    olmasdi.
    """

    def setUp(self):
        self.region = factories.make_region()
        self.zone = factories.make_zone(region=self.region)
        self.proctor = factories.make_user(
            permissions=["sessions.view"], region=self.region
        )
        patcher = mock.patch(
            "channels.consumer.get_channel_layer", return_value=_BrokenLayer()
        )
        patcher.start()
        self.addCleanup(patcher.stop)

    async def test_monitor_subscribe_failure_closes_with_1011(self):
        from asgiref.sync import sync_to_async

        token = await sync_to_async(access_token)(self.proctor)
        communicator = WebsocketCommunicator(
            MonitorConsumer.as_asgi(), f"/ws/monitor/?token={token}"
        )
        connected, _ = await communicator.connect()
        self.assertTrue(connected)
        await communicator.receive_json_from()  # "connected"

        await communicator.send_json_to({"action": "subscribe", "zones": [self.zone.pk]})
        message = await communicator.receive_output()
        self.assertEqual(message["type"], "websocket.close")
        self.assertEqual(message["code"], CLOSE_LAYER_UNAVAILABLE)
        # `disconnect` dagi `group_discard` xatosi ham yutiladi.
        await communicator.disconnect()

    async def test_client_connect_failure_closes_with_1011(self):
        if not redis_available():
            self.skipTest("Redis mavjud emas")
        from asgiref.sync import sync_to_async

        session = await sync_to_async(factories.make_session)()
        raw_token = f"layer-failure-{session.pk}"
        await sync_to_async(session_state.store_session_token)(
            token_hash=hash_token(raw_token),
            payload={
                "session_id": session.pk,
                "public_id": str(session.public_id),
                "exam_id": session.exam_id,
                "device_id": None,
                "zone_id": session.zone_id,
                "status": session.status,
            },
        )
        self.addCleanup(session_state.revoke_session_token, hash_token(raw_token))

        communicator = WebsocketCommunicator(
            ClientConsumer.as_asgi(),
            "/ws/client/",
            headers=[(b"x-proctoring-session", raw_token.encode())],
        )
        connected, code = await communicator.connect()
        self.assertFalse(connected)
        self.assertEqual(code, CLOSE_LAYER_UNAVAILABLE)
