"""
`manage.py login_peaks` — client login cho'qqisi va parol tekshiruvi yuki.

Qo'riqlanadigan narsalar: faqat `KIRISH` qatorlari sanaladi (rad etilgani
ham — parol baribir tekshirilgan), aylanma va `.gz` jurnallar o'qiladi,
10 soniyalik to'lqin client timeout'idan oshsa XAVF deyiladi, Ctrl+Q
cho'qqisi audit'dan, buyruq hech narsa yozmaydi.
"""

import gzip
import tempfile
from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from django.utils import timezone

from apps.devices.management.commands import login_peaks
from apps.proctoring.models import AuditLog


def kirish(moment: datetime, allowed=True) -> str:
    return "{},123 INFO    KIRISH | xodim=op qurilma=dev_1 manba_ip=10.0.0.1 bino=1 | ruxsat={}\n".format(
        moment.strftime("%Y-%m-%d %H:%M:%S"), "HA" if allowed else "YO'Q"
    )


class PureTests(TestCase):
    def test_only_login_lines_are_counted(self):
        moment = datetime(2026, 11, 20, 8, 0, 5)
        lines = [
            kirish(moment),
            kirish(moment, allowed=False),
            "2026-11-20 08:00:05,1 WARNING VILOYAT MOS EMAS | joy=login xodim=op | RAD\n",
            "buzilgan qator\n",
        ]
        self.assertEqual(
            list(login_peaks.parse_access_lines(lines)), [(moment, True), (moment, False)]
        )

    def test_floor_time(self):
        moment = datetime(2026, 11, 20, 8, 7, 59)
        self.assertEqual(login_peaks.floor_time(moment, 60), datetime(2026, 11, 20, 8, 7))
        self.assertEqual(login_peaks.floor_time(moment, 10), datetime(2026, 11, 20, 8, 7, 50))

    def test_load_label(self):
        self.assertEqual(login_peaks.load_label(0.2), "yetadi")
        self.assertEqual(login_peaks.load_label(0.6), "chegarada")
        self.assertEqual(login_peaks.load_label(0.9), "XAVF")


class CommandTests(TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        calm, storm = datetime(2026, 11, 19, 9, 0), datetime(2026, 11, 20, 8, 0)
        # Tinch kun: 20 login 20 daqiqaga yoyilgan.
        (self.dir / "client_access.log.1").write_text(
            "".join(kirish(calm + timedelta(minutes=i)) for i in range(20)), encoding="utf-8"
        )
        # Bo'ronli kun: 300 login 10 soniyada (4 yadro, 0.5 s — navbat 37.5 s > 30 s),
        # bir qismi arxivlangan (.gz), 5 tasi rad etilgan.
        burst = [kirish(storm + timedelta(seconds=i % 10), allowed=i >= 5) for i in range(300)]
        (self.dir / "client_access.log").write_text("".join(burst[:200]), encoding="utf-8")
        with gzip.open(self.dir / "client_access.log.2.gz", "wt", encoding="utf-8") as handle:
            handle.write("".join(burst[200:]))
        (self.dir / "boshqa.log").write_text(kirish(storm), encoding="utf-8")

    def run_command(self, *extra):
        out = StringIO()
        call_command(
            "login_peaks", "--path", str(self.dir), "--hash-ms", "500", "--cores", "4",
            *extra, stdout=out,
        )
        return out.getvalue()

    def test_storm_day_is_flagged_and_calm_day_is_fine(self):
        text = self.run_command("--no-exit")
        self.assertIn("3 fayl, 320 ta KIRISH", text)  # boshqa.log o'qilmaydi
        storm = next(line for line in text.splitlines() if line.strip().startswith("2026-11-20"))
        calm = next(line for line in text.splitlines() if line.strip().startswith("2026-11-19"))
        self.assertIn("XAVF (30 s timeout)", storm)
        self.assertIn(" 300 ", storm)
        self.assertIn("yetadi", calm)
        self.assertIn("2026-11-20 08:00    300 ta", text)
        self.assertIn("rad etilgan: 5", text)

    def test_date_filter(self):
        text = self.run_command("--no-exit", "--since", "2026-11-20", "--until", "2026-11-20")
        self.assertIn("300 ta KIRISH", text)
        self.assertNotIn("2026-11-19", text)

    def test_exit_peak_comes_from_audit(self):
        for _ in range(3):
            AuditLog.objects.create(action=AuditLog.Action.CLIENT_EXIT, actor_username="op")
        AuditLog.objects.create(action=AuditLog.Action.LOGIN, actor_username="op")
        # `auto_now_add` — daqiqa chegarasida yiqilmasligi uchun aniq vaqt.
        AuditLog.objects.update(created_at=timezone.now().replace(second=30, microsecond=0))
        text = self.run_command()
        self.assertIn("Ctrl+Q (audit, muvaffaqiyatli): jami 3", text)
        self.assertIn("3 ta/daqiqa", text)

    def test_writes_nothing(self):
        before = AuditLog.objects.count()
        self.run_command()
        self.assertEqual(AuditLog.objects.count(), before)

    def test_missing_path(self):
        with self.assertRaises(CommandError):
            call_command("login_peaks", "--path", str(self.dir / "yoq"), "--hash-ms", "500",
                         stdout=StringIO())
