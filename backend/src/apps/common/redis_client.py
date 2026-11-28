"""
Xom Redis klienti — django-redis cache'idan alohida.

Nima uchun alohida: sessiya holati, heartbeat, event stream va nonce'lar
cache emas — ular *holat*. Cache `IGNORE_EXCEPTIONS=True` bilan ishlaydi va
jimgina `None` qaytarishi mumkin; holat uchun bu qabul qilib bo'lmaydi.
"""

from __future__ import annotations

import functools
import threading

import redis
from django.conf import settings

_lock = threading.Lock()
_pool: redis.ConnectionPool | None = None


def get_redis() -> redis.Redis:
    """
    Process bo'yicha yagona connection pool.

    Har so'rovda yangi ulanish ochish 1000 rps'da Redis'ni file descriptor
    bilan to'ldiradi — shuning uchun pool majburiy.
    """
    global _pool
    if _pool is None:
        with _lock:
            if _pool is None:
                _pool = redis.ConnectionPool.from_url(
                    settings.REDIS_STATE_URL,
                    max_connections=200,
                    socket_connect_timeout=2,
                    socket_timeout=2,
                    socket_keepalive=True,
                    health_check_interval=30,
                    retry_on_timeout=True,
                    decode_responses=True,
                )
    return redis.Redis(connection_pool=_pool)


def reset_pool() -> None:
    """Testlar va fork'dan keyin (Celery worker) chaqiriladi."""
    global _pool
    with _lock:
        if _pool is not None:
            _pool.disconnect()
        _pool = None


# --------------------------------------------------------------------------
# Lua skriptlari — atomiklik uchun
# --------------------------------------------------------------------------
# Bitta JSHSHIR uchun bitta faol sessiya. SETNX + TTL bitta atomik amalda;
# aks holda ikkita kompyuter bir vaqtda tekshirsa, ikkalasi ham o'tib ketadi.
_ACQUIRE_LOCK_LUA = """
local current = redis.call('GET', KEYS[1])
if current == false then
    redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
    return 1
elseif current == ARGV[1] then
    redis.call('EXPIRE', KEYS[1], ARGV[2])
    return 2
else
    return 0
end
"""

# Faqat EGASI o'chiradi — GET va DEL bitta atomik amalda. Python'da
# `if get(key) == owner: delete(key)` oralig'ida qulf muddati tugab, uni
# boshqa ega olgan bo'lsa, o'sha BEGONA qulf o'chirilardi.
_RELEASE_LOCK_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""

#: `acquire_lock_state` natijalari.
LOCK_ACQUIRED = "acquired"   # qulf YANGI olindi
LOCK_RENEWED = "renewed"     # qulf allaqachon shu egada edi (TTL uzaytirildi)


@functools.lru_cache(maxsize=None)
def _script(source: str):
    return get_redis().register_script(source)


def acquire_lock_state(key: str, owner: str, ttl: int) -> str | None:
    """
    Qulfni egallaydi; `None` — u boshqa egada.

    Yangi olingan (`LOCK_ACQUIRED`) va avvaldan shu egada bo'lgan
    (`LOCK_RENEWED`) qulf FARQLANADI: muvaffaqiyatsiz amaldan keyin faqat
    birinchisini qaytarish mumkin — ikkinchisi hali tirik bo'lgan oldingi
    egalikka (masalan shu mashinadagi ochiq sessiyaga) tegishli.
    """
    result = int(_script(_ACQUIRE_LOCK_LUA)(keys=[key], args=[owner, ttl]))
    return {1: LOCK_ACQUIRED, 2: LOCK_RENEWED}.get(result)


def acquire_lock(key: str, owner: str, ttl: int) -> bool:
    """Qulfni egallaydi yoki o'zi egasi bo'lsa TTL'ni uzaytiradi."""
    return acquire_lock_state(key, owner, ttl) is not None


def release_lock(key: str, owner: str) -> None:
    """Qulfni bo'shatadi — faqat u hali `owner` niki bo'lsa (atomik)."""
    _script(_RELEASE_LOCK_LUA)(keys=[key], args=[owner])
