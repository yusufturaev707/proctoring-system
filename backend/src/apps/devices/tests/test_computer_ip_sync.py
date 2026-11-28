"""
Kompyuter yozuvidagi IP — mashina handshake'da aytgan JORIY LAN manzil
(`devices.services.sync_computer_ip`).

Kompyuterlar IP'siz yuklanadi, manzil DHCP'dan keladi va o'zgaradi.
Qo'riqlanadigan narsalar:

  * IP faqat mashina tekshiruvidan TO'LIQ o'tganda yoziladi (juftlik mos);
  * o'zgarish auditda (eski -> yangi);
  * yaroqsiz manzil (loopback, APIPA) yozilmaydi;
  * bino ichida to'qnashuv: oflayn eski egasidan olinadi, onlayn
    ikkinchi da'vogar bo'lsa hech kim o'zgartirilmaydi;
  * boshqa binodagi bir xil IP — to'qnashuv emas.
"""

from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.controls.models import AllowedPublicIp
from apps.devices import services
from apps.proctoring.models import AuditLog
from apps.proctoring.tests import factories
from apps.proctoring.tests.test_client_api import bearer

SOURCE_IP = "8.8.8.8"


class ComputerIpSyncTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.client = APIClient()
        self.zone = factories.make_zone()
        AllowedPublicIp.objects.create(ip_address=SOURCE_IP, zone=self.zone)
        # Oldindan yuklangan kompyuter — IP'siz.
        self.computer = factories.make_computer(zone=self.zone, ip_address=None)
        self.device = factories.make_device(computer=self.computer)
        self.operator = factories.make_user(permissions=["client.operate"])

    def handshake(self, ip, *, computer=None, device=None, **machine):
        computer = computer or self.computer
        device = device or self.device
        payload = {
            "app_version": "1.0.0",
            "machine_uuid": computer.machine_uuid,
            "mac_address": computer.mac_address,
            "ip_address": ip,
            **machine,
        }
        response = self.client.post(
            reverse("client-handshake"),
            payload,
            format="json",
            HTTP_AUTHORIZATION=bearer(self.operator),
            HTTP_X_DEVICE_ID=device.device_id,
            REMOTE_ADDR=SOURCE_IP,
        )
        self.assertEqual(response.status_code, 200, response.content)
        computer.refresh_from_db()
        return response

    def ip_audits(self, computer):
        return list(
            AuditLog.objects.filter(
                action="update", object_type="Computer", object_id=str(computer.pk),
                meta__has_key="ip_address",
            ).order_by("id")
        )

    def test_preloaded_computer_gets_its_ip(self):
        self.handshake("10.10.0.15")
        self.assertEqual(self.computer.ip_address, "10.10.0.15")
        audit = self.ip_audits(self.computer)
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0].meta["ip_address"], {"old": "", "new": "10.10.0.15"})
        self.assertEqual(audit[0].meta["by"], "handshake")

    def test_changed_ip_is_updated_and_unchanged_is_not_rewritten(self):
        self.handshake("10.10.0.15")
        self.handshake("10.10.0.15")
        self.handshake("10.10.0.77")
        self.assertEqual(self.computer.ip_address, "10.10.0.77")
        audit = self.ip_audits(self.computer)
        self.assertEqual(len(audit), 2)  # takroriy handshake yozuv qoldirmaydi
        self.assertEqual(audit[-1].meta["ip_address"], {"old": "10.10.0.15", "new": "10.10.0.77"})

    def test_admin_entered_ip_follows_the_machine(self):
        self.computer.ip_address = "10.10.0.5"
        self.computer.save(update_fields=["ip_address"])
        self.handshake("10.10.0.6")
        self.assertEqual(self.computer.ip_address, "10.10.0.6")

    def test_not_written_without_full_machine_match(self):
        """Juftlik mos emas (boshqa MAC) — boshqa mashinaning manzili bo'lishi mumkin."""
        self.handshake("10.10.0.15", mac_address="AA:BB:CC:DD:EE:01")
        self.assertIsNone(self.computer.ip_address)
        self.assertEqual(self.ip_audits(self.computer), [])

    def test_unusable_addresses_are_ignored(self):
        for ip in ("127.0.0.1", "169.254.10.20", "0.0.0.0", ""):
            with self.subTest(ip=ip):
                self.handshake(ip)
                self.assertIsNone(self.computer.ip_address)

    def test_dhcp_reassignment_takes_ip_from_offline_holder(self):
        """Eski egasi oflayn (oxirgi signali eskirgan) — undan olinadi, ikkalasi auditda."""
        old_owner = factories.make_computer(zone=self.zone, ip_address="10.10.0.15")
        factories.make_device(
            computer=old_owner, reported_lan_ip="10.10.0.15",
            last_used_at=timezone.now() - timedelta(hours=3),
        )
        self.handshake("10.10.0.15")
        old_owner.refresh_from_db()
        self.assertEqual(self.computer.ip_address, "10.10.0.15")
        self.assertIsNone(old_owner.ip_address)
        moved = self.ip_audits(old_owner)
        self.assertEqual(moved[0].meta["moved_to_computer"], self.computer.pk)

    def test_online_holder_with_same_ip_is_a_real_conflict(self):
        """Ikki onlayn mashina bir xil IP aytyapti — hech kim o'zgartirilmaydi."""
        other = factories.make_computer(zone=self.zone, ip_address="10.10.0.15")
        factories.make_device(
            computer=other, reported_lan_ip="10.10.0.15", last_used_at=timezone.now()
        )
        with self.assertLogs("apps.devices.services", level="WARNING") as logs:
            self.handshake("10.10.0.15")
        other.refresh_from_db()
        self.assertIsNone(self.computer.ip_address)
        self.assertEqual(other.ip_address, "10.10.0.15")
        self.assertIn("IP to'qnashuvi", "\n".join(logs.output))

    def test_same_ip_in_another_building_is_not_a_conflict(self):
        elsewhere = factories.make_computer(zone=factories.make_zone(), ip_address="10.10.0.15")
        self.handshake("10.10.0.15")
        elsewhere.refresh_from_db()
        self.assertEqual(self.computer.ip_address, "10.10.0.15")
        self.assertEqual(elsewhere.ip_address, "10.10.0.15")


class UsableLanIpTests(TestCase):
    def test_rules(self):
        self.assertEqual(services.usable_lan_ip(" 10.0.0.5 "), "10.0.0.5")
        self.assertEqual(services.usable_lan_ip("192.168.1.20"), "192.168.1.20")
        for bad in ("127.0.0.1", "169.254.1.1", "0.0.0.0", "255.255.255.255",
                    "224.0.0.1", "fe80::1", "", None, "abc"):
            with self.subTest(bad=bad):
                self.assertEqual(services.usable_lan_ip(bad), "")
