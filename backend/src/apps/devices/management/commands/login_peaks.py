"""
Client login cho'qqisi: parol tekshiruvi bu server protsessoriga qancha yuk beradi.

Nima uchun kerak:
    Login va Ctrl+Q dagi deyarli butun vaqt — parol xeshini tekshirish
    (Django 6: pbkdf2_sha256, 1 200 000 takror; bitta tekshiruv ~0.3-0.8 s
    protsessor vaqti, o'lchangan). U yadrolar bo'ylab parallel ishlaydi
    (`hashlib` GIL'ni qo'yib yuboradi), ya'ni sig'im ~ yadrolar / xesh vaqti
    login/s. Imtihon oldidan yuzlab operator bir daqiqada kirsa navbat paydo
    bo'ladi: client 30 s kutadi (`API_TIMEOUT`), keyin "javob bermadi" deydi
    va operator qayta bosadi, to'lib qolgan protsessor esa ketayotgan
    imtihonlarning heartbeat'ini ham sekinlashtiradi. Bu buyruq haqiqiy
    cho'qqini JURNALDAN o'lchaydi — taxmin emas — va shu server bilan
    solishtiradi.

Manbalar:
    * login — `CLIENT_ACCESS_LOG` (+ aylanma `.1` ... `.N`, `.gz` ham) dagi
      `KIRISH` qatorlari. Qator parol TO'G'RI bo'lgandan keyin yoziladi
      (`devices.services.check_client_login`), IP yoki viloyat bo'yicha rad
      etilgani ham — parol baribir tekshirilgan;
    * Ctrl+Q — `AuditLog` dagi `client_exit` / `client_back` (muvaffaqiyatli).
    Noto'g'ri parol bilan urinishlar va panel login'lari hech birida yo'q
    (ular ham xesh tekshiradi): haqiqiy yuk ko'rsatilgandan biroz yuqori.

Vaqt: login — jurnaldagi kabi (jarayonning soat mintaqasi, sarlavhada
ko'rsatiladi), Ctrl+Q — `TIME_ZONE`.

Ishlatish:
    python manage.py login_peaks
    python manage.py login_peaks --since 2026-11-20 --until 2026-11-27 --top 5
    python manage.py login_peaks --path /tmp/client-logs/   # ko'chirilgan jurnallar
    python manage.py login_peaks --cores 16                 # API boshqa serverda bo'lsa

HECH NARSA YOZMAYDI. Xesh vaqti shu serverda o'lchanadi (~2 xesh, 1-2 s
protsessor); `--hash-ms` berilsa o'lchanmaydi.
"""

from __future__ import annotations

import gzip
import os
import re
import time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

#: `%(asctime)s %(levelname)-7s KIRISH | ... | ruxsat=HA` (`settings.LOGGING`
#: `access` formati). Boshqa qatorlar (`VILOYAT MOS EMAS`) — shu login'ning
#: tafsiloti, ikki marta sanalmaydi.
LINE_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}),\d+\s+\S+\s+KIRISH \|.*\|\s*ruxsat=(\S+)"
)

#: Fayl MUSTAQIL — serverga deploy'siz ko'chirib ishlatish mumkin (faqat
#: Django va `AuditLog`): sozlama nomi yoki audit amallari eski kodda
#: bo'lmasa ham ishlaydi, shuning uchun ular shu yerda satr sifatida.
EXIT_ACTIONS = ("client_exit", "client_back")


def access_log_path() -> Path:
    """`settings.CLIENT_ACCESS_LOG`, eski kodda — standart `backend/logs/`."""
    configured = getattr(settings, "CLIENT_ACCESS_LOG", None)
    if configured:
        return Path(configured)
    return Path(settings.BASE_DIR).resolve().parents[0] / "logs" / "client_access.log"


#: Client so'rovni shuncha kutadi (`client/config.py:API_TIMEOUT`).
CLIENT_TIMEOUT_S = 30

#: Yuk ulushi (kerakli yadro / mavjud yadro) chegaralari.
SAFE_LOAD = 0.5
RISKY_LOAD = 0.8


def parse_access_lines(lines):
    """`KIRISH` qatorlari -> `(vaqt, ruxsat_berildimi)`; qolganlari tashlanadi."""
    for line in lines:
        match = LINE_RE.match(line)
        if match:
            yield datetime.strptime(match.group(1), "%Y-%m-%d %H:%M:%S"), match.group(2) == "HA"


def floor_time(moment: datetime, seconds: int) -> datetime:
    """Vaqtni `seconds` lik oraliq boshiga tushiradi (sutka ichida)."""
    offset = (moment.hour * 3600 + moment.minute * 60 + moment.second) % seconds
    return moment.replace(microsecond=0) - timedelta(seconds=offset)


def load_label(load: float) -> str:
    if load < SAFE_LOAD:
        return "yetadi"
    if load < RISKY_LOAD:
        return "chegarada"
    return "XAVF"


def log_files(paths) -> list[Path]:
    """
    O'qiladigan fayllar. Yo'l berilmasa — `CLIENT_ACCESS_LOG` va uning
    aylanmalari; katalog — ichidagi `client_access.log*`; fayl — o'zi.
    """
    base = access_log_path()
    pattern = re.compile(r"^" + re.escape(base.name) + r"(\.\d+)?(\.gz)?$")
    found: list[Path] = []
    for raw in paths or [base.parent]:
        path = Path(raw)
        if path.is_dir():
            found.extend(item for item in path.iterdir() if pattern.match(item.name))
        elif path.is_file():
            found.append(path)
    return sorted(set(found))


def _open(path: Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8", errors="replace")
    return open(path, encoding="utf-8", errors="replace")


def measure_hash_seconds() -> float:
    """Joriy xesh algoritmi bilan BITTA parol tekshiruvi shu serverda (soniya)."""
    from django.contrib.auth.hashers import check_password, make_password

    sample = "olchov-uchun-parol"
    encoded = make_password(sample)
    start = time.perf_counter()
    check_password(sample, encoded)
    return time.perf_counter() - start


def available_cores() -> int:
    """Jarayonga ajratilgan yadrolar (konteyner/affinity cheklovi bilan)."""
    try:
        return len(os.sched_getaffinity(0))
    except AttributeError:  # Windows
        return os.cpu_count() or 1


class Command(BaseCommand):
    help = "Client login (va Ctrl+Q) cho'qqisi va parol tekshiruvi yuki (faqat o'qiydi)"

    def add_arguments(self, parser):
        parser.add_argument("--path", nargs="+", help="Jurnal fayli yoki katalog (standart: CLIENT_ACCESS_LOG)")
        parser.add_argument("--since", type=date.fromisoformat, help="YYYY-MM-DD dan (shu kun ham)")
        parser.add_argument("--until", type=date.fromisoformat, help="YYYY-MM-DD gacha (shu kun ham)")
        parser.add_argument("--top", type=int, default=10, help="Eng band daqiqalar soni (10)")
        parser.add_argument("--cores", type=int, help="API serverining yadrolari (standart: shu mashina)")
        parser.add_argument("--hash-ms", type=float, help="Bitta parol tekshiruvi, ms (berilsa o'lchanmaydi)")
        parser.add_argument("--no-exit", action="store_true", help="Ctrl+Q (audit) bo'limisiz")

    def handle(self, *args, **options):
        since, until = options.get("since"), options.get("until")
        files = log_files(options.get("path"))
        if not files:
            raise CommandError("Jurnal topilmadi: {}".format(
                ", ".join(options.get("path") or [str(access_log_path())])
            ))

        logins: list[tuple[datetime, bool]] = []
        for path in files:
            with _open(path) as handle:
                for moment, allowed in parse_access_lines(handle):
                    day = moment.date()
                    if (since and day < since) or (until and day > until):
                        continue
                    logins.append((moment, allowed))

        hash_s = (options["hash_ms"] / 1000.0) if options.get("hash_ms") else measure_hash_seconds()
        cores = options.get("cores") or available_cores()
        self._header(files, logins, hash_s, cores, measured=not options.get("hash_ms"))
        if logins:
            self._daily(logins, hash_s, cores)
            self._busiest(logins, hash_s, cores, options["top"])
        else:
            self.stdout.write(self.style.WARNING("Tanlangan oraliqda KIRISH qatori yo'q"))
        if not options.get("no_exit"):
            self._exits(since, until, hash_s, cores)
        self.stdout.write(
            "\nEslatma: noto'g'ri parol bilan urinishlar va panel login'lari hisobga "
            "kirmaydi (ular ham parol tekshiradi) — haqiqiy yuk biroz yuqori. Yadrolar "
            "DB/Celery bilan umumiy bo'lsa, haqiqiy zaxira kamroq."
        )

    # ------------------------------------------------------------------
    def _header(self, files, logins, hash_s, cores, *, measured):
        from django.contrib.auth.hashers import get_hasher

        hasher = get_hasher()
        span = (
            "{} ... {}".format(
                min(m for m, _ in logins).strftime("%Y-%m-%d %H:%M"),
                max(m for m, _ in logins).strftime("%Y-%m-%d %H:%M"),
            )
            if logins else "-"
        )
        self.stdout.write("Jurnal: {} fayl, {} ta KIRISH qatori ({})".format(len(files), len(logins), span))
        self.stdout.write("Jurnal vaqti — jarayon soat mintaqasi (UTC{})".format(time.strftime("%z")))
        self.stdout.write(
            "Parol tekshiruvi: {:.2f} s ({}) · {}, {} takror · yadro: {} · sig'im ~{:.1f} login/s".format(
                hash_s, "shu serverda o'lchandi" if measured else "--hash-ms",
                hasher.algorithm, getattr(hasher, "iterations", "-"), cores, cores / hash_s,
            )
        )

    def _daily(self, logins, hash_s, cores):
        by_day = defaultdict(list)
        for moment, allowed in logins:
            by_day[moment.date()].append((moment, allowed))

        self.stdout.write("\nKunlar bo'yicha:")
        self.stdout.write(
            "  {:<10}  {:>6}  {:>6}  {:<8} {:>5}  {:>8}  {:>12}  {:>10}  {}".format(
                "sana", "jami", "rad", "cho'qqi", "soni", "10 s max",
                "yadro kerak", "navbat", "holat",
            )
        )
        for day in sorted(by_day):
            rows = by_day[day]
            minutes = Counter(floor_time(m, 60) for m, _ in rows)
            bursts = Counter(floor_time(m, 10) for m, _ in rows)
            peak_at, peak = minutes.most_common(1)[0]
            burst = bursts.most_common(1)[0][1]
            need = peak / 60.0 * hash_s
            # Eng band 10 soniyadagi login'lar bir lahzada kelsa, oxirgisi
            # shuncha kutadi — client timeout'idan oshsa, javob kelmaydi.
            queue_s = burst * hash_s / cores
            label = load_label(need / cores)
            if queue_s >= CLIENT_TIMEOUT_S:
                label = "XAVF ({} s timeout)".format(CLIENT_TIMEOUT_S)
            line = "  {:<10}  {:>6}  {:>6}  {:<8} {:>5}  {:>8}  {:>5.1f} / {:<4}  {:>8.1f} s  {}".format(
                day.isoformat(), len(rows), sum(1 for _, ok in rows if not ok),
                peak_at.strftime("%H:%M"), peak, burst, need, cores, queue_s, label,
            )
            style = self.style.ERROR if label.startswith("XAVF") else (
                self.style.WARNING if label == "chegarada" else self.style.SUCCESS
            )
            self.stdout.write(style(line))

    def _busiest(self, logins, hash_s, cores, top):
        minutes = Counter(floor_time(m, 60) for m, _ in logins)
        rejected = Counter(floor_time(m, 60) for m, ok in logins if not ok)
        self.stdout.write("\nEng band {} daqiqa (barcha kunlar):".format(top))
        for moment, count in minutes.most_common(top):
            need = count / 60.0 * hash_s
            self.stdout.write(
                "  {}  {:>5} ta  ({:.1f}/s, ~{:.1f} yadro, {:.0%} yuk){}".format(
                    moment.strftime("%Y-%m-%d %H:%M"), count, count / 60.0, need, need / cores,
                    "  rad etilgan: {}".format(rejected[moment]) if rejected[moment] else "",
                )
            )

    def _exits(self, since, until, hash_s, cores):
        from django.db.models import Count
        from django.db.models.functions import TruncMinute
        from django.utils import timezone

        from apps.proctoring.models import AuditLog

        rows = AuditLog.objects.filter(
            action__in=EXIT_ACTIONS
        )
        if since:
            rows = rows.filter(created_at__date__gte=since)
        if until:
            rows = rows.filter(created_at__date__lte=until)
        peak = (
            rows.annotate(minute=TruncMinute("created_at"))
            .values("minute").annotate(n=Count("id")).order_by("-n", "-minute").first()
        )
        if peak is None:
            self.stdout.write("\nCtrl+Q (audit): yozuv yo'q")
            return
        need = peak["n"] / 60.0 * hash_s
        self.stdout.write(
            "\nCtrl+Q (audit, muvaffaqiyatli): jami {}, cho'qqi {} — {} ta/daqiqa "
            "(~{:.1f} yadro, {:.0%} yuk, {})".format(
                rows.count(),
                timezone.localtime(peak["minute"]).strftime("%Y-%m-%d %H:%M"),
                peak["n"], need, need / cores, load_label(need / cores),
            )
        )
