# UUID'i NULL bo'lgan kompyuterlarda yangi client ro'yxatdan o'tganda nima bo'lishini tekshiradi.
#
#   python manage.py shell -c "exec(open('check_null_uuid_tokens.py').read())"           # faqat ko'rsatadi
#   APPLY=1 python manage.py shell -c "exec(open('check_null_uuid_tokens.py').read())"   # eski izni ko'chiradi
#
# Placeholder plata'li mashinada yangi client UUID'ni MAC'dan yasaydi
# (client/services/system_info.py:_derived_uuid) va izni `muid:<o'sha UUID>|mac:<MAC>`
# shaklida yuboradi. Kompyuterda eski versiyadan FAOL token qolgan bo'lsa, server
# `devices/register/` da shu izni eski token izi bilan solishtiradi:
#   * mos kelsa - eski device_id qaytadi (qayta tasdiq kerak emas);
#   * mos kelmasa - 409 "Bu kompyuter boshqa mashinaga biriktirilgan".
# 409 faqat client o'z device_id'sini yo'qotgan bo'lsa chiqadi (%APPDATA% tozalangan,
# boshqa Windows foydalanuvchisi). device_id saqlangan bo'lsa register chaqirilmaydi.
#
# APPLY=1: eski izi `muid:<placeholder>|mac:<AYNAN yozuvdagi MAC>` bo'lgan tokenlarning
# izini yangi shaklga ko'chiradi. Isbot - MAC (u tizim bo'ylab unikal): eng eski
# `MAC|host|...` izidan o'tish ham faqat MAC bilan tan olinadi. Boshqa izlarga tegilmaydi.
import os
import uuid

from django.db import transaction

from apps.common.utils.validators import normalize_mac
from apps.devices import services
from apps.devices.models import Computer, DeviceToken

APPLY = os.environ.get("APPLY") == "1"
#: client/services/system_info.py:_DERIVED_NAMESPACE bilan AYNAN bir xil.
DERIVED_NS = uuid.UUID("6f1d2c1e-5b8a-4c3e-9f47-0a1b2c3d4e5f")


def client_fingerprint(mac):
    derived = str(uuid.uuid5(DERIVED_NS, "mac:" + mac)).upper()
    return services.fingerprint_for(derived, mac)


def placeholder_fp_mac(fingerprint):
    """`muid:<istalgan>|mac:<MAC>` izidagi MAC (UUID qismi tekshirilmaydi)."""
    text = fingerprint or ""
    if not text.startswith(services.FINGERPRINT_UUID_PREFIX) or services.FINGERPRINT_MAC_MARKER not in text:
        return ""
    return normalize_mac(text.split(services.FINGERPRINT_MAC_MARKER, 1)[1]) or ""


computers = list(
    Computer.objects.alive().filter(is_active=True, machine_uuid__isnull=True)
    .select_related("zone", "zone__region").order_by("zone__name", "number")
)
active = {}
for token in DeviceToken.objects.filter(computer__in=computers, status=DeviceToken.Status.ACTIVE):
    active.setdefault(token.computer_id, []).append(token)

fresh, ok, movable, risky, no_mac = [], [], [], [], []
for c in computers:
    mac = normalize_mac(c.mac_address)
    if not mac:
        no_mac.append(c)
        continue
    tokens = active.get(c.pk)
    if not tokens:
        fresh.append(c)
        continue
    fp = client_fingerprint(mac)
    if any(services.fingerprint_matches(t.hardware_fingerprint, fp, mac, c.mac_address) for t in tokens):
        ok.append(c)
    elif any(placeholder_fp_mac(t.hardware_fingerprint) == mac for t in tokens):
        movable.append((c, tokens, fp))
    else:
        risky.append((c, tokens))

print("UUID'i NULL kompyuterlar:", len(computers))
print("  A) faol tokeni yo'q - ro'yxatdan o'tadi, panelda TASDIQ kerak:   ", len(fresh))
print("  B) faol tokeni bor, izi mos - eski device_id qaytadi:            ", len(ok))
print("  C) faol tokeni bor, placeholder izi (APPLY=1 tuzatadi):          ", len(movable))
print("  D) faol tokeni bor, izi boshqa - device_id yo'qolsa 409 beradi:  ", len(risky))
print("  E) MAC yo'q/yaroqsiz - umuman tanilmaydi, MAC kiritish kerak:    ", len(no_mac))
for c, tokens in risky[:30]:
    for t in tokens:
        print("     D: pk={} {} | {} | {} | iz={} | oxirgi={}".format(
            c.pk, c.zone, c.label, t.device_id, (t.hardware_fingerprint or "-")[:24], t.last_used_at))
for c in no_mac[:30]:
    print("     E: pk={} {} | {} | mac={!r}".format(c.pk, c.zone, c.label, c.mac_address))

if not APPLY:
    print("\nQURUQ REJIM - hech narsa o'zgarmadi.")
else:
    moved = 0
    with transaction.atomic():
        for c, tokens, fp in movable:
            mac = normalize_mac(c.mac_address)
            for t in tokens:
                if placeholder_fp_mac(t.hardware_fingerprint) == mac:
                    moved += DeviceToken.objects.filter(pk=t.pk).update(hardware_fingerprint=fp)
    print("\nToken izi yangi shaklga ko'chirildi:", moved)
