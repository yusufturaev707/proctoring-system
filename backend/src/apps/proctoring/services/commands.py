"""
Proktor buyruqlari navbati — WebSocket'ning ZAXIRA yo'li.

Buyruq (ogohlantirish, texnik muammodan keyin davom ettirish) ilgari faqat
WebSocket orqali ketardi. Channel layer xabarni SAQLAMAYDI: talabgor
kompyuterida kanal shu lahzada qayta ulanayotgan bo'lsa (tarmoq, uvicorn
qayta ishga tushishi, Redis uzilishi) buyruq izsiz yo'qolardi, proktor esa
panelda «Ogohlantirish yuborildi» ni ko'rardi.

Endi har buyruq:

  1. sessiya ichida TARTIB RAQAMI oladi (`INCR`) va Redis hash'iga yoziladi;
  2. WebSocket'ga o'sha `id` bilan ketadi (tezlik qatlami);
  3. heartbeat javobida (`commands`) client TASDIQLAMAGUNCHA qaytariladi
     (kafolat qatlami, standart 30 s).

Client bajargan `id` larini keyingi heartbeat'da `ack_commands` bilan
tasdiqlaydi va bir `id` ni bir marta bajaradi (WebSocket va heartbeat'dan
kelsa ham). "Oxirgi id" (high-water mark) EMAS, aniq ro'yxat: WebSocket
5-ni o'tkazib 6-ni yetkazsa, "6 gacha hammasi" deyish 5-ni yo'qotardi.

`terminate` navbatga TUSHMAYDI: chetlashtirish tokenni bekor qiladi va
keyingi so'rov baribir `session_not_found` oladi — uning o'z kafolat yo'li
bor. Ogohlantirish `_MAX_AGE_S` dan keyin eskiradi: soatlab oflayn turgan
mashinada eski xabar talabgorni chalg'itardi.
"""

from __future__ import annotations

import json
import logging
import time

from django.conf import settings
from redis.exceptions import RedisError

from apps.common.redis_client import get_redis
from apps.proctoring.services.state import command_queue_key, command_seq_key

logger = logging.getLogger(__name__)

#: O'z kafolat yo'li bor buyruqlar (yuqoridagi izoh).
_NOT_QUEUED = frozenset({"terminate"})

#: Tur bo'yicha yaroqlilik (soniya). Ro'yxatda yo'q tur — sessiya tokeni
#: muddatigacha (kalit TTL'i): `resume` kech yetsa ham kerak (qo'shimcha vaqt).
_MAX_AGE_S = {"warning": 600}

#: Bir sessiyada kutayotgan buyruqlar chegarasi — eng eskisi tushadi.
#: Eski client tasdiqlamaydi va ro'yxat har heartbeat'da qaytadi.
MAX_PENDING = 50

#: Bitta heartbeat'dagi tasdiqlar chegarasi (serializer ham shu).
MAX_ACKS = 100


def enqueue(session_id: int, command: str, payload: dict | None = None) -> int | None:
    """
    Buyruqni navbatga qo'yadi va uning `id` sini qaytaradi.

    `None` — navbatga qo'yilmadi (`terminate` yoki Redis ishlamayapti).
    Xato TASHLANMAYDI: buyruq baribir WebSocket'ga yuboriladi.
    """
    if command in _NOT_QUEUED:
        return None
    ttl = settings.PROCTORING["SESSION_TOKEN_TTL"]
    now = time.time()
    max_age = _MAX_AGE_S.get(command)
    try:
        client = get_redis()
        command_id = int(client.incr(command_seq_key(session_id)))
        record = {
            "item": {**(payload or {}), "command": command, "id": command_id},
            "expires_at": now + max_age if max_age else None,
        }
        key = command_queue_key(session_id)
        pipe = client.pipeline()
        pipe.expire(command_seq_key(session_id), ttl)
        pipe.hset(key, str(command_id), json.dumps(record))
        pipe.expire(key, ttl)
        pipe.hlen(key)
        *_, size = pipe.execute()
        if int(size) > MAX_PENDING:
            _drop_oldest(client, key, int(size) - MAX_PENDING)
        return command_id
    except RedisError as exc:
        logger.error(
            "Proktor buyrug'i navbatga qo'yilmadi (session=%s, %s): %s — faqat WebSocket",
            session_id, command, exc,
        )
        return None


def pending(session_id: int, *, ack=()) -> list[dict]:
    """
    Avval `ack` dagilarni o'chiradi, keyin qolganlarini `id` tartibida beradi.

    Eskirganlari shu yerda tashlanadi. `RedisError` CHAQIRUVCHIGA chiqadi
    (heartbeat uni yutib, bo'sh ro'yxat beradi).
    """
    client = get_redis()
    key = command_queue_key(session_id)
    acked = [str(int(item)) for item in ack]
    if acked:
        client.hdel(key, *acked)

    now = time.time()
    items: list[dict] = []
    stale: list[str] = []
    for field, value in (client.hgetall(key) or {}).items():
        try:
            record = json.loads(value)
            item = record["item"]
            expires_at = record.get("expires_at")
        except (TypeError, ValueError, KeyError):
            stale.append(field)
            continue
        if expires_at and float(expires_at) <= now:
            stale.append(field)
            continue
        items.append(item)
    if stale:
        client.hdel(key, *stale)
    return sorted(items, key=lambda item: int(item.get("id") or 0))


def _drop_oldest(client, key: str, count: int) -> None:
    fields = sorted((int(field) for field in client.hkeys(key) if str(field).isdigit()))
    if fields[:count]:
        client.hdel(key, *[str(field) for field in fields[:count]])
