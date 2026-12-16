"""
Throttling siyosatlari.

Eng muhimi — `PinflLookupThrottle`. JSHSHIR strukturasi ma'lum (tug'ilgan
sana + jins + region), demak qidiruv maydoni kichik. Chegarasiz endpoint
fuqarolarning F.I.Sh. sini ochiq qidirish servisiga aylanadi. Bu texnik
emas, huquqiy xavf.
"""

from __future__ import annotations

import hashlib
import logging
import threading
import time
import uuid
from collections import OrderedDict, deque

from redis.exceptions import RedisError
from rest_framework.exceptions import Throttled
from rest_framework.throttling import SimpleRateThrottle

log = logging.getLogger(__name__)


def client_ip(request) -> str:
    """
    So'rovning MANBA manzili.

    ASOSIY QOIDA: proksi header'lariga FAQAT ishonchli proksi ortida
    ishoniladi. `TRUSTED_PROXY_COUNT=0` (standart) bo'lsa, `X-Real-IP`
    ham, `X-Forwarded-For` ham butunlay e'tiborsiz qoldiriladi va faqat
    `REMOTE_ADDR` ishlatiladi.

    Sabab: bu header'larni ISTALGAN client yozib yuborishi mumkin.
    Ilgari bu yerda XFF ning eng chapdagi qiymati olinardi, ya'ni
    uydan turib `X-Forwarded-For: <ruxsat etilgan IP>` yuborish bilan
    IP allowlist ham, throttling kalitlari ham chetlab o'tilardi.

    Proksi ortida (`TRUSTED_PROXY_COUNT=1`):
      * `X-Real-IP` — nginx uni `$remote_addr` dan qo'yadi va client
        yuborgan qiymatni har doim qayta yozadi;
      * zaxira sifatida XFF zanjirining O'NGDAN N-chi elementi: har bir
        ishonchli proksi zanjir oxiriga o'zi ko'rgan manzilni qo'shadi.
    """
    from django.conf import settings

    remote_addr = request.META.get("REMOTE_ADDR", "0.0.0.0")
    try:
        trusted = int(getattr(settings, "TRUSTED_PROXY_COUNT", 0) or 0)
    except (TypeError, ValueError):
        trusted = 0

    if trusted <= 0:
        return remote_addr

    real_ip = (request.META.get("HTTP_X_REAL_IP") or "").strip()
    if real_ip:
        return real_ip

    forwarded = request.META.get("HTTP_X_FORWARDED_FOR") or ""
    parts = [item.strip() for item in forwarded.split(",") if item.strip()]
    if len(parts) >= trusted:
        return parts[-trusted]
    return remote_addr


#: Ma'lum qurilma keshi. Faqat TOPILGAN qurilma keshlanadi: noma'lum
#: ID'larni keshlash tasodifiy ID yuborib keshni to'ldirish yo'li
#: bo'lardi, ular esa baribir qat'iy IP chegarasiga tushadi.
_KNOWN_DEVICE_CACHE_SECONDS = 300


def known_device_pk(request) -> int | None:
    """
    `X-Device-ID` bazadagi qurilmaniki bo'lsa — uning `pk` si, aks holda `None`.

    Ochiq endpointlarda (`auth/login`, `devices/register`)
    `DeviceResolution` ishlamaydi, shuning uchun qurilma shu yerda
    aniqlanadi. Header'ning O'ZIGA ishonilmaydi: uni istalgan client
    yozadi va har so'rovda yangi ID yuborib chegarani chetlab o'tardi.
    Bazada bor qurilmalar esa soni cheklangan va har birini
    administrator ko'radi (`device_register` chegarasi ostida yaratiladi).
    """
    from django.core.cache import cache

    from apps.devices.models import DeviceToken

    device_id = (request.META.get("HTTP_X_DEVICE_ID") or "").strip()
    max_length = DeviceToken._meta.get_field("device_id").max_length
    if not device_id or len(device_id) > max_length:
        return None

    cache_key = "throttle_known_device:" + hashlib.sha256(device_id.encode()).hexdigest()[:32]
    pk = cache.get(cache_key)
    if pk:
        return pk

    pk = DeviceToken.objects.filter(device_id=device_id).values_list("pk", flat=True).first()
    if pk:
        cache.set(cache_key, pk, _KNOWN_DEVICE_CACHE_SECONDS)
    return pk


def device_or_ip_ident(request) -> str:
    """
    Ochiq endpointlar kaliti: ma'lum qurilma — o'z byudjeti, qolgani — IP.

    Server internetda turganda butun bino bitta NAT manzili bilan
    keladi. Faqat IP bo'yicha chegarada imtihon boshida 500 mashina
    bitta byudjetni bo'lishardi va ~94% i 429 olardi. Ro'yxatdagi
    qurilma shuning uchun o'z kalitini oladi (IP ham kalitda: ID
    boshqa tarmoqdan ishlatilsa, bino byudjetiga tegmaydi). Noma'lum
    yoki header'siz so'rov esa avvalgidek qat'iy IP chegarasida.
    """
    ip = client_ip(request)
    pk = known_device_pk(request)
    if pk:
        return f"dev:{pk}:{ip}"
    return f"ip:{ip}"


class BaseScopedThrottle(SimpleRateThrottle):
    """Berilgan `scope` va ident bo'yicha cheklaydi."""

    scope = "anon"
    #: Client'ga aytiladigan nom (`error.details.scope`, `ScopeDetailsThrottleMixin`).
    #: Ichki `scope` emas: u sozlama kaliti va o'zgarishi mumkin, client esa
    #: shu qiymatga qarab operatorga NIMA to'silganini aytadi.
    public_scope = ""

    def get_ident_value(self, request, view) -> str | None:  # pragma: no cover
        raise NotImplementedError

    def get_cache_key(self, request, view):
        ident = self.get_ident_value(request, view)
        if ident is None:
            return None
        return self.cache_format % {"scope": self.scope, "ident": ident}


# --------------------------------------------------------------------------
# Atomik sirpanuvchi oyna (Redis) + Redis o'chganda zaxira (jarayon xotirasi)
# --------------------------------------------------------------------------
#: Redis kalitlari prefiksi (holat Redis'i, `get_redis`; kesh EMAS).
RATE_KEY_PREFIX = "rl:"

#: Redis xatosidan keyin shuncha soniya unga urinilmaydi — zaxira ishlaydi.
#: Usiz Redis o'chgan paytda HAR so'rov ulanish timeout'ini (2-4 s) kutardi.
_REDIS_RETRY_S = 10.0

#: Sirpanuvchi oynalar — BIR NECHTA kalit, BITTA atomik amal, "HAMMASI YOKI
#: HECH BIRI". `KEYS` — oynalar; `ARGV`: hozir (ms), yozuvning noyob nomi,
#: keyin har kalit uchun juftlik: oyna uzunligi (ms), chegara.
#: Qaytadi: `{o'tdimi(1/0), kutish_ms_1, kutish_ms_2, ...}`; kutish 0 —
#: shu oyna to'lmagan, >0 — to'lgan va shuncha ms dan keyin joy ochiladi.
#:
#: So'rov FAQAT HAMMA oyna o'tkazsa, hammasiga yoziladi; bittasi rad etsa
#: HECH QAYSIGA yozilmaydi. DRF har chegarani alohida tekshiradi va
#: o'tkazgani so'rovni yozadi — boshqasi rad etgan bo'lsa ham: o'z
#: chegarasiga yetgan kompyuterning har rad etilgan so'rovi BUTUN BINONING
#: (bitta operator hisobi) byudjetini yeyardi va bitta kompyuter 500 tasini
#: bir soatga to'xtata olardi (o'lchangan: 4000 so'rov -> 2-kompyuter rad).
#:
#: Kutish ANIQ: chegaradan ortgan eng eski yozuv (`count - limit` indeksi)
#: oynadan chiqqan payt (DRF'ning `wait()` i taxminiy edi). Kalitlar bitta
#: Redis'da (klaster emas) — ko'p kalitli skript uchun shart.
_WINDOWS_LUA = """
local now = tonumber(ARGV[1])
local member = ARGV[2]
local waits = {}
local blocked = false
for i = 1, #KEYS do
    local window = tonumber(ARGV[1 + 2 * i])
    local limit = tonumber(ARGV[2 + 2 * i])
    redis.call('ZREMRANGEBYSCORE', KEYS[i], '-inf', now - window)
    local count = redis.call('ZCARD', KEYS[i])
    if count >= limit then
        blocked = true
        if limit <= 0 then
            waits[i] = window
        else
            local edge = redis.call('ZRANGE', KEYS[i], count - limit, count - limit, 'WITHSCORES')
            waits[i] = math.max(1, tonumber(edge[2]) + window - now)
        end
    else
        waits[i] = 0
    end
end
if blocked then
    return {0, unpack(waits)}
end
for i = 1, #KEYS do
    redis.call('ZADD', KEYS[i], now, member)
    redis.call('PEXPIRE', KEYS[i], tonumber(ARGV[1 + 2 * i]))
end
return {1, unpack(waits)}
"""


class _LocalWindows:
    """
    ZAXIRA: Redis ishlamaganda sirpanuvchi oynalar JARAYON XOTIRASIDA.

    Ilgari kesh `IGNORE_EXCEPTIONS=True` bilan Redis o'chganda bo'sh tarix
    qaytarardi va chegara JIMGINA OCHILARDI — JSHSHIR'larni cheksiz sanab
    chiqish mumkin edi. Endi chegara saqlanadi, lekin har jarayonda
    alohida: amaldagi chegara ≈ qiymat × gunicorn worker'lari soni
    (`deploy/gunicorn.conf.py`, ≤ 10). Imtihon TO'XTAMAYDI (CLAUDE.md:
    "Redis o'chsa imtihon to'xtamaydi") — faqat cheksiz emas. Qoida Redis
    yo'li bilan bir xil: "hammasi yoki hech biri" (`_WINDOWS_LUA`).

    Kalitlar soni cheklangan (`MAX_KEYS`, eng eskisi chiqadi): har yangi
    JSHSHIR yangi kalit va ularni cheksiz yaratib xotirani to'ldirish
    mumkin bo'lmasligi kerak.
    """

    MAX_KEYS = 100_000

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._data: OrderedDict = OrderedDict()

    def hit_many(self, specs: list, now: float) -> tuple:
        """`specs`: `[(kalit, chegara, oyna_s)]` -> `(o'tdimi, [kutish_s])`."""
        with self._lock:
            histories, waits, blocked = [], [], False
            for key, limit, window in specs:
                history = self._data.get(key)
                if history is None:
                    history = deque()
                    self._data[key] = history
                else:
                    self._data.move_to_end(key)
                while history and history[0] <= now - window:
                    history.popleft()
                if limit <= 0:
                    blocked = True
                    waits.append(float(window))
                elif len(history) >= limit:
                    blocked = True
                    edge = history[len(history) - limit]
                    waits.append(max(0.001, edge + window - now))
                else:
                    waits.append(0.0)
                histories.append(history)
            if blocked:
                return False, waits
            for history in histories:
                history.append(now)
            while len(self._data) > self.MAX_KEYS:
                self._data.popitem(last=False)
            return True, waits

    def hit(self, key: str, limit: int, window: float, now: float) -> tuple:
        allowed, waits = self.hit_many([(key, limit, window)], now)
        return allowed, waits[0]

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


_local_windows = _LocalWindows()
#: Redis holati (jarayon bo'yicha): qachongacha urinilmaydi, ogohlantirildimi.
_redis_state = {"down_until": 0.0, "warned": False, "script": None}


def clear_local_windows() -> None:
    """Zaxira oynalar va Redis holati — faqat testlar uchun."""
    _local_windows.clear()
    _redis_state.update(down_until=0.0, warned=False, script=None)


def _redis_hit_many(specs: list, now: float) -> tuple:
    from apps.common.redis_client import get_redis

    client = get_redis()
    script = _redis_state["script"]
    if script is None:
        script = client.register_script(_WINDOWS_LUA)
        _redis_state["script"] = script
    now_ms = int(now * 1000)
    args = [now_ms, f"{now_ms}-{uuid.uuid4().hex[:12]}"]
    for _key, limit, window in specs:
        args.extend([int(window * 1000), int(limit)])
    result = script(
        keys=[RATE_KEY_PREFIX + key for key, _limit, _window in specs],
        args=args,
        client=client,
    )
    return bool(int(result[0])), [max(0.0, int(value) / 1000.0) for value in result[1:]]


def _redis_hit(key: str, limit: int, window: float, now: float) -> tuple:
    allowed, waits = _redis_hit_many([(key, limit, window)], now)
    return allowed, waits[0]


def windows_hit(specs: list, now: float) -> tuple:
    """
    Bir nechta oynaga BITTA urinish: `(o'tdimi, [kutish_s])` — hammasi yoki hech biri.

    Asosiy yo'l — Redis'da ATOMIK (Lua). Redis xato bersa — zaxira
    (`_LocalWindows`) va `_REDIS_RETRY_S` davomida Redis'ga urinilmaydi.
    """
    if not specs:
        return True, []
    if time.monotonic() >= _redis_state["down_until"]:
        try:
            result = _redis_hit_many(specs, now)
        except (RedisError, OSError) as exc:
            _redis_state["down_until"] = time.monotonic() + _REDIS_RETRY_S
            _redis_state["script"] = None
            if not _redis_state["warned"]:
                _redis_state["warned"] = True
                log.warning(
                    "Throttle: Redis ishlamayapti (%s) — chegaralar vaqtincha jarayon "
                    "xotirasida (har worker'da alohida)", type(exc).__name__,
                )
        else:
            if _redis_state["warned"]:
                _redis_state["warned"] = False
                log.info("Throttle: Redis tiklandi — chegaralar yana umumiy")
            return result
    return _local_windows.hit_many(specs, now)


def window_hit(key: str, limit: int, window: float, now: float) -> tuple:
    """Bitta oyna: `(o'tdimi, kutish_s)`. Rad etilgani yozilmaydi."""
    allowed, waits = windows_hit([(key, limit, window)], now)
    return allowed, waits[0]


class AtomicScopedThrottle(BaseScopedThrottle):
    """
    `SimpleRateThrottle` o'rniga ATOMIK sirpanuvchi oyna.

    DRF'niki kesh orqali "o'qi → ro'yxatga qo'sh → yoz" qiladi:
      * parallel so'rovlar bir-birining yozuvini bosadi — butun bino bitta
        operator hisobida ishlaganda hisob kam chiqadi, chegara taxminiy;
      * 4000/soat da har so'rov 4000 elementli ro'yxatni o'qib-yozardi;
      * kesh `IGNORE_EXCEPTIONS=True` — Redis o'chsa tarix bo'sh, chegara
        jimgina OCHIQ;
      * har chegara ALOHIDA yoziladi — to'silgan kompyuter binoning umumiy
        byudjetini yeyardi.
    Bu yerda oynalar Redis sorted set'ida va bitta Lua amali (`_WINDOWS_LUA`):
    tozalash, sanash va yozish ajralmas, bir view'ning barcha atomik
    chegaralari BIRGA tekshiriladi (`check_all`, `ScopeDetailsThrottleMixin`).
    Redis xatosida — zaxira (`windows_hit`). Ma'no DRF bilan bir xil
    ("N so'rov / oyna", rad etilgani sanalmaydi), kutish esa aniq.
    """

    def window_spec(self, request, view):
        """`(kalit, chegara, oyna_s)` yoki `None` (chegara o'chiq / kalit yo'q)."""
        if self.rate is None:
            return None
        self.key = self.get_cache_key(request, view)
        if self.key is None:
            return None
        return (self.key, int(self.num_requests), float(self.duration))

    @staticmethod
    def check_all(throttles, request, view) -> list:
        """
        Bir nechta atomik chegara — BITTA urinish, "hammasi yoki hech biri".

        Qaytadi: rad etgan chegaralar `[(public_scope, kutish_s)]` (bo'sh —
        so'rov o'tdi va HAMMA oynaga yozildi). Bittasi rad etsa hech qaysi
        oynaga yozilmaydi.
        """
        owners, specs = [], []
        for throttle in throttles:
            spec = throttle.window_spec(request, view)
            if spec is not None:
                owners.append(throttle)
                specs.append(spec)
        if not specs:
            return []
        allowed, waits = windows_hit(specs, owners[0].timer())
        for throttle, wait in zip(owners, waits):
            throttle._wait = wait
        if allowed:
            return []
        return [
            (getattr(throttle, "public_scope", ""), wait)
            for throttle, wait in zip(owners, waits)
            if wait > 0
        ]

    def allow_request(self, request, view):
        return not self.check_all([self], request, view)

    def wait(self):
        wait = getattr(self, "_wait", None)
        return wait if wait else None


class PinflLookupThrottle(AtomicScopedThrottle):
    """
    Bitta JSHSHIR uchun soatiga N urinish.

    Kalitda ochiq JSHSHIR ham, uning ODDIY hash'i ham yo'q — KALITLI HMAC
    (`crypto.opaque_key`, `TOKEN_HASH_KEY` dan). JSHSHIR tuzilishi ma'lum
    (tug'ilgan sana, jins, hudud) va kalitsiz SHA-256 ni Redis nusxasidan
    (`dump.rdb`, `SCAN`) sanab chiqib, kim qidirilganini tiklash mumkin
    edi. Raqam avval normallashtiriladi: bo'shliq yoki ortiqcha belgi
    qo'shib yangi byudjet olinmaydi. `TOKEN_HASH_KEY` almashsa hisoblagichlar
    nolga qaytadi (oyna 1 soat — zarar yo'q).
    """

    scope = "pinfl_lookup"
    public_scope = "pinfl"

    def get_ident_value(self, request, view):
        pinfl = (request.data or {}).get("pinfl")
        if not pinfl:
            return None
        return pinfl_ident(pinfl)


def pinfl_ident(pinfl) -> str:
    """
    `PinflLookupThrottle` kalitidagi JSHSHIR identifikatori.

    Alohida funksiya: `manage.py pinfl_unblock --pinfl` aynan shu kalitni
    hisoblab topadi — qoida ikki joyda yozilsa, buyruq jimgina boshqa
    kalitni o'chirardi.
    """
    from apps.common.utils.crypto import normalize_pinfl, opaque_key

    digits = normalize_pinfl(pinfl) or str(pinfl).strip()
    # Domen prefiksi: sessiya qulflaridagi `opaque_key(pinfl)` bilan bir xil
    # identifikator chiqmasin.
    return opaque_key("throttle:pinfl:" + digits)


def device_user_ident(request) -> str:
    """
    Kalit: ro'yxatdagi QURILMA + xodim — har mashinaga o'z byudjeti.

    Nima uchun xodimning o'zi yetmaydi: operator hisobi REGIONGA bitta
    (bino ~500 mashina) va `user:{pk}` kaliti bilan butun bino bitta
    soatlik byudjetni bo'lishardi — kirish to'lqinida talabgorlarning
    yarmi 429 olardi. Chegarani oshirish esa himoyani butun region uchun
    bo'shatardi.

    Qurilma `request.device` dan (`DeviceResolution` uni bazadan topib,
    holatini tekshirgan) yoki, u yo'q yuzalarda (`exit/verify/` faqat JWT
    oladi), `known_device_pk` orqali — ikkalasida ham faqat BAZADAGI
    qurilma: soxta `X-Device-ID` yangi byudjet bermaydi, IP kalitiga
    tushadi. Xodim + qurilmasiz so'rov bino IP'si bo'yicha.
    """
    device = getattr(request, "device", None)
    device_pk = device.pk if device is not None else known_device_pk(request)
    user = getattr(request, "user", None)
    if user is not None and user.is_authenticated:
        if device_pk:
            return f"dev:{device_pk}:user:{user.pk}"
        return f"user:{user.pk}:ip:{client_ip(request)}"
    if device_pk:
        return f"dev:{device_pk}:{client_ip(request)}"
    return f"ip:{client_ip(request)}"


class PinflLookupOperatorThrottle(AtomicScopedThrottle):
    """
    Bitta OPERATOR HISOBI soatiga nechta JSHSHIR qidira oladi — KENG chegara.

    JSHSHIR bo'yicha chegara enumeration'ni to'xtatmaydi (hujumchi har safar
    yangi raqam sinaydi). Bu chegara xodimga bog'langan: o'g'irlangan hisob
    bilan ko'p mashinadan qidirish shu bilan yopiladi va chegaraga
    yetilganda kim ekani ham ma'lum.

    Hisob regionga bitta, ya'ni bu butun binoning byudjeti — u bino
    hajmiga moslab KENG qo'yiladi (`THROTTLE_PINFL_OPERATOR`). Bitta
    mashinaning qat'iy chegarasi alohida: `PinflLookupDeviceThrottle`.
    """

    scope = "pinfl_lookup_operator"
    public_scope = "operator"

    def get_ident_value(self, request, view):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            return f"user:{user.pk}"
        return f"ip:{client_ip(request)}"


class PinflLookupDeviceThrottle(AtomicScopedThrottle):
    """
    Bitta MASHINA soatiga nechta JSHSHIR qidira oladi — QAT'IY chegara.

    Mashina smenada bir necha talabgorni qidiradi, ya'ni qonuniy ish bu
    chegaraga yetmaydi; bitta mashinadan JSHSHIR'larni sanab chiqish esa
    shu yerda to'xtaydi. Region bo'yicha keng chegara bilan BIRGA ishlaydi.
    """

    scope = "pinfl_lookup_device"
    public_scope = "device"

    def get_ident_value(self, request, view):
        return device_user_ident(request)


#: Bir nechta chegara birdan to'lsa client'ga ENG KENGI aytiladi: u ko'proq
#: narsani to'sadi va operatorning harakati shunga bog'liq (boshqa talabgorni
#: qidirish ham yordam bermaydi). `exit` — chiqish paroli (boshqa endpoint,
#: qolganlari bilan birga kelmaydi).
_SCOPE_BREADTH = ("operator", "device", "pinfl", "exit")


class ScopedThrottled(Throttled):
    """429, `error.details` da qaysi chegara to'lgani va haqiqiy kutish."""

    def __init__(self, wait=None, *, scope: str = ""):
        super().__init__(wait)
        # `api_exception_handler` `extra` ni `error.details` ga qo'yadi.
        self.extra = {"scope": scope, "wait": self.wait}


class ScopeDetailsThrottleMixin:
    """
    429 javobiga `details.scope` va `details.wait` qo'shadi.

    NIMA UCHUN. DRF faqat "kuting" deydi, qaysi chegara to'lganini emas.
    JSHSHIR qidiruvida bu operator uchun ikki boshqa vaziyat: bitta
    JSHSHIR to'silgan bo'lsa keyingi talabgorni bemalol qidirsa bo'ladi,
    mashina yoki hisob chegarasi to'lgan bo'lsa — yo'q. `wait` —
    serverning haqiqiy muddati: client `Retry-After` ni 300 s bilan
    cheklaydi (`client/services/net_policy.py`) va operatorga "5 daqiqa"
    deb, keyin yana rad etardi.

    ATOMIK chegaralar (`AtomicScopedThrottle`, JSHSHIR qidiruvi) BIRGA,
    "hammasi yoki hech biri" (`check_all`): bittasi rad etsa so'rov hech
    qaysisiga yozilmaydi — o'z chegarasiga yetgan kompyuter binoning umumiy
    (operator hisobi) byudjetini yemaydi. Ular rad etsa oddiy chegaralar
    umuman tekshirilmaydi (ular ham yozmasin). Oddiylari (login, chiqish
    paroli) DRF'dagidek: har biri tekshiriladi, o'tgani yozadi.
    `Retry-After` — eng uzun kutish.
    """

    def check_throttles(self, request):
        throttles = self.get_throttles()
        atomic = [item for item in throttles if isinstance(item, AtomicScopedThrottle)]
        blocked: list[tuple[str, float | None]] = (
            AtomicScopedThrottle.check_all(atomic, request, self) if atomic else []
        )
        if not blocked:
            for throttle in throttles:
                if isinstance(throttle, AtomicScopedThrottle):
                    continue
                if not throttle.allow_request(request, self):
                    blocked.append((getattr(throttle, "public_scope", ""), throttle.wait()))
        if not blocked:
            return
        durations = [wait for _, wait in blocked if wait is not None]
        scopes = {scope for scope, _ in blocked}
        scope = next((name for name in _SCOPE_BREADTH if name in scopes), "")
        raise ScopedThrottled(max(durations, default=None), scope=scope)


class FailedAttemptThrottle(BaseScopedThrottle):
    """
    FAQAT MUVAFFAQIYATSIZ urinishlarni sanaydigan chegara (parol tekshiruvi).

    Oddiy chegara har so'rovni sanaydi — to'g'ri parolni ham. Chiqish
    parolida bu operatorni jazolardi: Ctrl+Q oynasidagi har «orqaga
    qaytish» va har chiqish bittadan byudjet yeb, bir-ikki xato bilan
    mashina soatlab yopilmas edi (kioskda chiqishning boshqa yo'li yo'q).

    Urinish avvalgidek KIRISHDA yoziladi (`allow_request`), parol to'g'ri
    chiqsa view uni `forgive` bilan qaytaradi. Teskari tartib ("avval
    tekshir, xato bo'lsa yoz") parallel so'rovlarga ochiq: parol hash'i
    sekin (~0.3 s), shu oraliqda kelgan o'nlab urinishning hammasi
    "hali joy bor" deb o'tib ketardi.

    Blok paytida TO'G'RI parol ham rad etiladi — aks holda 429 va 200
    orasidagi farqning o'zi parol tanlashni davom ettirish yo'li bo'lardi.
    """

    #: To'g'ri parol hisoblagichni TO'LIQ tozalaydi. Faqat mashina kaliti
    #: (`dev:`) uchun: u yerda to'g'ri parol "bu mashinada parolni biladigan
    #: odam bor" degani. Keng kalitlarda (hisob, bino IP'si) boshqa
    #: mashinaning muvaffaqiyati begona urinishlarni kechirmasligi kerak —
    #: u yerda faqat shu so'rovning o'z yozuvi olinadi.
    reset_on_success = False

    def forgive(self, request, view) -> None:
        """Muvaffaqiyatli urinish byudjetni yemaydi."""
        if self.rate is None:
            return
        ident = self.get_ident_value(request, view)
        if ident is None:
            return
        key = self.cache_format % {"scope": self.scope, "ident": ident}
        if self.reset_on_success and ident.startswith("dev:"):
            self.cache.delete(key)
            return
        history = self.cache.get(key, [])
        if history:
            # Eng yangisi boshida (`throttle_success` — `insert(0, ...)`).
            history.pop(0)
            self.cache.set(key, history, self.duration)


class ExitVerifyThrottle(FailedAttemptThrottle):
    """
    Chiqish paroli — ALOHIDA scope, hisob bo'yicha KENG chegara.

    Ilgari u `SessionStartThrottle` bilan bitta byudjetni bo'lishardi:
    10 marta noto'g'ri parol kiritilsa, o'sha kompyuterda bir soat
    davomida hech kim imtihon boshlay olmasdi.

    Hisob regionga bitta, ya'ni bu butun binoning soatlik XATO urinishlari
    (`THROTTLE_EXIT_VERIFY`): to'g'ri parol sanalmaydi, shuning uchun kun
    oxirida 500 mashinaning birdan chiqishi bu chegaraga tegmaydi. Parolni
    bitta mashinada tanlashni `ExitVerifyDevice*Throttle` to'xtatadi.
    """

    scope = "exit_verify"
    public_scope = "exit"

    def get_ident_value(self, request, view):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            return f"user:{user.pk}"
        return f"ip:{client_ip(request)}"


class ExitVerifyDeviceThrottle(FailedAttemptThrottle):
    """
    Chiqish paroli — bitta MASHINADA soatiga nechta XATO urinish.

    Parol tanlashning asosiy chegarasi (`THROTTLE_EXIT_VERIFY_DEVICE`).
    Halol operator bunga yetmaydi: to'g'ri parol hisoblagichni tozalaydi.
    """

    scope = "exit_verify_device"
    public_scope = "exit"
    reset_on_success = True

    def get_ident_value(self, request, view):
        return device_user_ident(request)


class ExitVerifyDeviceBurstThrottle(ExitVerifyDeviceThrottle):
    """
    Chiqish paroli — bitta mashinada KETMA-KET xatolar (qisqa oyna).

    Soatlik chegaraning o'zi yetmaydi: u to'lguncha tanlash to'xtamaydi,
    to'lgach esa mashina bir soatga yopiladi. Qisqa oyna
    (`THROTTLE_EXIT_VERIFY_DEVICE_BURST`) birinchisini sekinlashtiradi,
    adashgan operatorni esa bir daqiqadan ortiq ushlamaydi.
    """

    scope = "exit_verify_device_burst"


class FaceAttemptThrottle(BaseScopedThrottle):
    """
    Kirishda MOS KELMAGAN urinishlar — QURILMA bo'yicha.

    IP bo'yicha bo'lishi mumkin emas: butun bino bitta NAT manzili
    ortida turadi va ommaviy kirish paytida 500 mashinaning
    urinishlari bitta byudjetni yer edi — natijada aybsiz
    operatorning urinishi jimgina yozilmay qolardi.

    Sessiya bu bosqichda hali YO'Q (u moslik tasdiqlangach ochiladi),
    shuning uchun `FaceVerifyThrottle` dagi kalit bu yerda ishlamaydi.
    Chegaraning o'zi o'sha `face_verify` byudjetidan: ikkalasi ham
    bitta oqimning ikki yakuni.
    """

    scope = "face_verify"

    def get_ident_value(self, request, view):
        device = getattr(request, "device", None)
        if device is not None:
            return f"dev:{device.pk}"
        return f"ip:{client_ip(request)}"


class FaceVerifyThrottle(BaseScopedThrottle):
    scope = "face_verify"

    def get_ident_value(self, request, view):
        session = getattr(request, "exam_session", None)
        if session is not None:
            return f"sess:{session.pk}"
        return f"ip:{client_ip(request)}"


class SessionStartThrottle(BaseScopedThrottle):
    scope = "session_start"

    def get_ident_value(self, request, view):
        device = getattr(request, "device", None)
        return f"dev:{device.pk}" if device else f"ip:{client_ip(request)}"


class ClientIngestThrottle(BaseScopedThrottle):
    """
    Event/screenshot oqimi uchun yuqori, lekin cheksiz bo'lmagan chegara.

    Normal client daqiqasiga ~30 so'rov yuboradi. 600/min chegarasi
    buzilgan yoki cheksiz siklga tushgan clientni ushlaydi.
    """

    scope = "client_ingest"

    def get_ident_value(self, request, view):
        session = getattr(request, "exam_session", None)
        if session is not None:
            return f"sess:{session.pk}"
        device = getattr(request, "device", None)
        return f"dev:{device.pk}" if device else f"ip:{client_ip(request)}"


class DeviceRegisterThrottle(BaseScopedThrottle):
    """
    Qurilmani ro'yxatga qo'yish — OCHIQ endpoint, demak chegara shart.

    Autentifikatsiya bo'shlig'i emas (yangi qurilma `PENDING` da tug'iladi
    va admin tasdig'isiz hech narsa qila olmaydi), lekin chegarasiz u
    ma'lum MAC/IP bo'yicha cheksiz `PENDING` qator yaratish yo'li bo'lib
    qolardi.

    Kalit — `device_or_ip_ident`: qayta ro'yxatdan o'tayotgan ma'lum
    qurilma o'z byudjetini oladi. YANGI qurilma esa ta'rifga ko'ra
    noma'lum va IP bo'yicha cheklanadi — aynan shu chegara `PENDING`
    qatorlarni cheksiz yaratishni to'xtatadi. Server internetda
    bo'lsa bu IP binoning NAT manzili, ya'ni birinchi ommaviy
    o'rnatishda butun bino shu byudjetni bo'lishadi
    (`THROTTLE_DEVICE_REGISTER`).
    """

    scope = "device_register"

    def get_ident_value(self, request, view):
        return device_or_ip_ident(request)


class StaffLoginThrottle(BaseScopedThrottle):
    """
    Xodim login'i — bino (IP) + login bo'yicha KENG chegara.

    Operator hisobi regionga bitta va regionda bitta bino bor, ya'ni bu
    kalit amalda "butun bino": unga kirish to'lqinidagi barcha mashinalar
    sig'ishi kerak (`THROTTLE_STAFF_LOGIN`). Uning vazifasi — binodan
    kelayotgan umumiy hujumni to'xtatish (ro'yxatdagi qurilmalar ID'si
    diskda yotadi va yig'ib olinishi mumkin). Bitta mashinadagi parol
    tanlash — `StaffLoginDeviceThrottle`.
    """

    scope = "staff_login"

    def get_ident_value(self, request, view):
        username = (request.data or {}).get("username", "")
        return f"{client_ip(request)}:{str(username)[:64]}"


class StaffLoginDeviceThrottle(BaseScopedThrottle):
    """
    Xodim login'i — bitta MASHINA (`X-Device-ID`) + login bo'yicha QAT'IY chegara.

    Login'da hali xodim yo'q, shuning uchun kalit `device_or_ip_ident`:
    ro'yxatdagi qurilma — o'z byudjeti, ro'yxatdan o'tmagan yoki soxta
    ID — bino IP'si bo'yicha umumiy byudjet. Client login so'rovida ham
    `X-Device-ID` yuboradi (`client/services/api_client.py:_headers`).
    """

    scope = "staff_login_device"

    def get_ident_value(self, request, view):
        username = (request.data or {}).get("username", "")
        return f"{device_or_ip_ident(request)}:{str(username)[:64]}"
