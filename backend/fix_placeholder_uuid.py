# Kompyuter yozuvlaridagi "to'ldirilmagan" (placeholder) Machine UUID'larni NULL qiladi.
#
# Ishlatish (backend/ papkasidan, production muhitida):
#   python manage.py shell -c "exec(open('fix_placeholder_uuid.py').read())"           # faqat ko'rsatadi
#   APPLY=1 python manage.py shell -c "exec(open('fix_placeholder_uuid.py').read())"   # o'zgartiradi
#
# Nima uchun NULL: client bunday UUID'ni (03000200-0400-0500-0006-000700080009 va h.k.)
# HECH QACHON yubormaydi - uning o'rniga MAC'dan yasalgan zaxira UUID yuboradi. Yozuvda
# placeholder turgan ekan, juftlik hech qachon mos kelmaydi. NULL bo'lsa server mavjud
# qoida bilan (MAC aynan mos) yozuvni topadi va birinchi handshake'da client UUID'ini
# o'zi bog'laydi (`bind_machine_uuid`, auditda `machine_uuid_bound`).
import os

from django.db import IntegrityError, transaction

from apps.common.utils.validators import normalize_mac, normalize_machine_uuid
from apps.devices.models import Computer

APPLY = os.environ.get("APPLY") == "1"

rows = (
    Computer.objects.alive()
    .exclude(machine_uuid__isnull=True)
    .select_related("zone", "zone__region")
    .order_by("zone__region__name", "zone__name", "number")
)
bad = [c for c in rows if not normalize_machine_uuid(c.machine_uuid)]

print("Yaroqsiz/placeholder Machine UUID li kompyuterlar:", len(bad))
by_zone = {}
for c in bad:
    key = "{} / {}".format(c.zone.region.name if c.zone and c.zone.region_id else "-", c.zone or "-")
    by_zone[key] = by_zone.get(key, 0) + 1
for key, count in sorted(by_zone.items()):
    print("  {:<60} {}".format(key, count))

no_mac = [c for c in bad if not normalize_mac(c.mac_address)]
odd_mac = [c for c in bad if normalize_mac(c.mac_address) and normalize_mac(c.mac_address) != c.mac_address]
print("Ulardan MAC'i yo'q/yaroqsiz (tuzatishdan keyin ham tanilmaydi):", len(no_mac))
for c in no_mac[:20]:
    print("   pk={} {} mac={!r}".format(c.pk, c.label, c.mac_address))
print("MAC'i kanonik shaklda emas (masalan EC-D6-...):", len(odd_mac))

if not APPLY:
    print("\nQURUQ REJIM - hech narsa o'zgarmadi. Qo'llash: APPLY=1 bilan qayta ishga tushiring.")
else:
    with transaction.atomic():
        cleared = Computer.objects.filter(pk__in=[c.pk for c in bad]).update(machine_uuid=None)
    print("\nMachine UUID NULL qilindi:", cleared)
    fixed, failed = 0, []
    for c in odd_mac:
        try:
            with transaction.atomic():
                Computer.objects.filter(pk=c.pk).update(mac_address=normalize_mac(c.mac_address))
            fixed += 1
        except IntegrityError:
            failed.append(c)
    print("MAC kanonik shaklga keltirildi:", fixed)
    for c in failed:
        print("   MAC to'qnashdi (shu MAC boshqa yozuvda bor), qo'lda ko'ring: pk={} {} {}".format(
            c.pk, c.label, c.mac_address))
