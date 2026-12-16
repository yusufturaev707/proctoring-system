"""
PyQt6 desktop client API.

Barcha endpointlar xodim JWT'si ostida (`client.operate` ruxsati);
imtihon boshlangandan keyingilar qo'shimcha `X-Proctoring-Session` talab qiladi.
Qurilma imzosi YO'Q — `X-Device-ID` kredensial emas, identifikator.

Yuklama nuqtai nazaridan muhim qarorlar:
  * event va screenshot metadata Redis Stream'ga tushadi, DB'ga emas;
  * heartbeat DB'ga tegmaydi (faqat Redis).

Skrinshot uchun IKKI yo'l bor va o'rnatish profiliga qarab bittasi
tanlanadi:

  * `screenshots/presign/` + `commit/` — binary MinIO/S3 ga to'g'ridan
    to'g'ri ketadi, backend'dan O'TMAYDI. Yuqori yuklama uchun yagona
    variant (10 000 client ≈ 120 MB/s).
  * `screenshots/upload/` — binary shu worker orqali diskka yoziladi.
    Obyekt storage'i yo'q, bitta serverli o'rnatishlar uchun.
"""

import logging

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from redis.exceptions import RedisError
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.authentication import JWTAuthentication

from apps.common.exceptions import (
    ExitRegionMismatch,
    IpNotAllowed,
    OperatorRegionNotAssigned,
    SessionNotFound,
    TechnicalProblemDisabled,
    TechnicalProblemLimit,
)
from apps.common.permissions import HasRolePermission
from apps.common.utils.crypto import mask_pinfl
from apps.common.storage import build_object_key, presign_put
from apps.common.throttling import (
    ClientIngestThrottle,
    ExitVerifyDeviceBurstThrottle,
    ExitVerifyDeviceThrottle,
    ExitVerifyThrottle,
    FaceAttemptThrottle,
    FaceVerifyThrottle,
    PinflLookupDeviceThrottle,
    PinflLookupOperatorThrottle,
    PinflLookupThrottle,
    ScopeDetailsThrottleMixin,
    SessionStartThrottle,
    client_ip,
)
from apps.controls import services as controls_services
from apps.devices import services as device_services
from apps.exams import bookings
from apps.integrations import platform_push
from apps.proctoring.api.v1.client_serializers import (
    CameraCheckSerializer,
    CameraStreamSerializer,
    CandidateLookupSerializer,
    EventBatchSerializer,
    EvidenceUploadSerializer,
    LocalRecordingSerializer,
    ExitVerifySerializer,
    FaceAttemptSerializer,
    FaceVerifySerializer,
    HandshakeSerializer,
    HeartbeatSerializer,
    IdentityConfirmSerializer,
    PeriodicFaceSerializer,
    PresenceSerializer,
    PresignRequestSerializer,
    ProctoringStartSerializer,
    ProctoringStopSerializer,
    ScreenshotCommitBatchSerializer,
    ScreenshotUploadSerializer,
    SessionFinishSerializer,
    TechnicalProblemReportSerializer,
)
from apps.proctoring.authentication import (
    DeviceResolution,
    LenientSessionTokenAuthentication,
    SessionTokenAuthentication,
)
from apps.proctoring.models import ExamSession, ProctoringEvent, ScreenshotMeta, TechnicalProblem
from apps.proctoring.services import camera_check as camera_check_service
from apps.proctoring.services import commands as command_service
from apps.proctoring.services import evidence as evidence_service
from apps.proctoring.services import face_images as face_images_service
from apps.proctoring.services import ingest, proctoring as proctoring_service
from apps.proctoring.services import recordings as recordings_service
from apps.proctoring.services import risk as risk_service
from apps.proctoring.services import screenshots as screenshot_service
from apps.proctoring.services import session as session_service
from apps.proctoring.services import state as session_state
from apps.proctoring.services.audit import record_audit

logger = logging.getLogger(__name__)


class OperatorRegionPermission(BasePermission):
    """
    Xodim faqat O'Z viloyati mashinasida ishlaydi (`REQUIRE_OPERATOR_REGION_MATCH`).

    Login'dagi tekshiruv YETMAYDI: JWT mashinaga bog'lanmagan, `X-Device-ID`
    kredensial emas, JSHSHIR qidiruvi va FaceID esa alohida endpointlar —
    o'zgartirilgan client handshake'ni chetlab o'tib ularga to'g'ridan-
    to'g'ri borardi. Shuning uchun HAR sessiyasiz client so'rovi (qoida
    `devices.services.operator_region_problem`, login va Ctrl+Q bilan bitta).
    Narxi nol: `DeviceResolution` viloyatni JOIN bilan allaqachon olgan,
    rol esa `HasRolePermission` da keshlangan.

    OCHIQ IMTIHON (sessiya tokeni) tekshirilmaydi: sessiya faqat shu
    tekshiruvdan o'tgan FaceID'da yaratiladi, keyin esa administrator
    qurilmani boshqa viloyatga ko'chirsa ham ketayotgan imtihon uzilmasligi
    kerak (heartbeat, hodisalar, yakun).
    """

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return True  # autentifikatsiyani boshqa klass hal qiladi
        if getattr(request, "exam_session", None) is not None:
            return True
        device_services.require_operator_region(
            user,
            device=getattr(request, "device", None),
            ip_address=client_ip(request),
            where=type(view).__name__,
        )
        return True


class ClientBaseView(APIView):
    """
    Client endpointlari uchun umumiy asos.

    Desktop ilovaga xodim (operator) login/parol bilan kiradi, shuning
    uchun bu yerda ham admin panel bilan BIR XIL JWT ishlatiladi.
    Qurilma imzosi yo'q — `X-Device-ID` faqat "qaysi kompyuter" degan
    savolga javob beradi.

    Zanjir tartibi muhim: `DeviceResolution` va `SessionTokenAuthentication`
    `None` qaytaradi (ular faqat `request.device` / `request.exam_session`
    ni to'ldiradi), shuning uchun DRF ularni o'tib `JWTAuthentication` ga
    yetadi. JWT oxirida turishi SHART.
    """

    authentication_classes = [DeviceResolution, JWTAuthentication]
    # Tartib: `HasRolePermission` rolni yuklaydi, viloyat tekshiruvi
    # uni qayta ishlatadi (qo'shimcha so'rovsiz).
    permission_classes = [IsAuthenticated, HasRolePermission, OperatorRegionPermission]
    required_permission = "client.operate"

    @property
    def device(self):
        return getattr(self.request, "device", None)

    def check_source_ip(self, zone_id=None) -> str:
        """
        Haqiqiy IP tekshiruvi — FAQAT server ko'rgan manzil bo'yicha
        (TCP ulanishi kelgan manzil). Client login'i ham AYNAN shu qoida
        (`devices.services.check_client_login`).

        Xato XABARI muhim: xususiy manzil rad etilsa sabab deyarli har
        doim konfiguratsiyada — bino tarmog'i ro'yxatga kiritilmagan
        yoki nginx ortida `TRUSTED_PROXY_COUNT` noto'g'ri.
        """
        from apps.common.utils.network import is_private_ip

        ip_address = client_ip(self.request)
        if controls_services.is_ip_allowed(ip_address, zone_id):
            return ip_address

        if is_private_ip(ip_address):
            # Bu konfiguratsiya xatosi, hujum emas: xususiy manzilni
            # ommaviy IP ro'yxati bo'yicha baholab bo'lmaydi.
            logger.warning(
                "Manba manzili XUSUSIY (%s, zone=%s) va u `AllowedPublicIp` "
                "da yo'q. Server bino ichida yoki yopiq kanalda bo'lsa, "
                "binoning TARMOG'INI (CIDR) binoga bog'lab qo'shing; nginx "
                "ortida bo'lsa `TRUSTED_PROXY_COUNT` ni to'g'ri sozlang.",
                ip_address, zone_id,
            )
        else:
            logger.warning(
                "Ruxsat etilmagan IP: %s (zone=%s). Manzil `AllowedPublicIp` "
                "ro'yxatida yo'q yoki boshqa binoga biriktirilgan.",
                ip_address, zone_id,
            )
        raise IpNotAllowed()


class SessionRequiredView(ClientBaseView):
    """Faol imtihon sessiyasi talab qilinadigan endpointlar."""

    authentication_classes = [
        DeviceResolution,
        SessionTokenAuthentication,
        JWTAuthentication,
    ]

    @property
    def session(self) -> ExamSession:
        exam_session = getattr(self.request, "exam_session", None)
        if exam_session is None:
            raise SessionNotFound("X-Proctoring-Session header'i yo'q yoki yaroqsiz")
        return exam_session


# --------------------------------------------------------------------------
# 1. Handshake — client konfiguratsiyani oladi
# --------------------------------------------------------------------------
class HandshakeView(ClientBaseView):
    @staticmethod
    def _machine_allowed(machine: dict) -> bool:
        """
        Tekshiruv natijasidan QAROR chiqaradi.

        Ajratish ataylab: `verify_machine` faqat tavsiflaydi
        ("UUID mos kelmadi"), ruxsat esa o'rnatish sozlamasiga ham
        bog'liq (`REQUIRE_MACHINE_MATCH`). Ikkalasini birlashtirish
        tekshiruv mantig'ini sozlamaga bog'lab qo'yardi va uni
        alohida sinab bo'lmasdi.

        `unknown` (client identifikator yubormadi) ham to'siq: aks
        holda tekshiruvni chetlab o'tish uchun maydonni bo'sh yuborish
        yetarli bo'lardi. Yumshatish - `REQUIRE_MACHINE_MATCH=false`.
        """
        if machine.get("status") == device_services.MACHINE_OK:
            return True
        return not settings.PROCTORING["REQUIRE_MACHINE_MATCH"]

    @extend_schema(request=HandshakeSerializer, responses={200: None})
    def post(self, request):
        device = self.device
        serializer = HandshakeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        computer = device.computer if device else None
        zone = computer.zone if computer else None
        ip_address = self.check_source_ip(zone.pk if zone else None)

        if device is not None:
            anomalies = device_services.record_handshake(
                device,
                ip_address=ip_address,
                app_version=data.get("app_version", ""),
                app_hash=data.get("app_hash", ""),
                hardware_fingerprint=data.get("hardware_fingerprint", ""),
                # Client aytgan LAN manzili: panelda sessiya kartochkasida
                # aynan shu ko'rsatiladi (server ko'rgan manzil NAT
                # ortida butun bino uchun bitta bo'lishi mumkin).
                reported_lan_ip=data.get("ip_address", ""),
                # Panelda kompyuter yozuvidagi UUID yonida ko'rinadi -
                # administrator nomuvofiqlikda to'g'ri qiymatni shu
                # yerdan oladi.
                reported_machine_uuid=data.get("machine_uuid", ""),
                # Apparat izi formati o'tishi (MAC -> UUID) shu bilan
                # isbotlanadi (`is_fingerprint_upgrade`).
                reported_mac=data.get("mac_address", ""),
                gpu_name=data.get("gpu_name", ""),
                performance_profile=data.get("performance_profile", ""),
            )
            # Ilgari bu faqat log'ga tushardi, ya'ni panelda hech kim
            # ko'rmasdi. Hodisa (`ProctoringEvent`) yozib bo'lmaydi —
            # handshake paytida sessiya hali yo'q; audit izi esa aynan
            # shunday "qurilma darajasidagi" holatlar uchun.
            for anomaly in anomalies:
                record_audit(
                    actor=request.user,
                    action="client_anomaly",
                    object_type="DeviceToken",
                    object_id=device.pk,
                    meta={"device_id": device.device_id, **anomaly},
                    request=request,
                )

        # Mashina tekshiruvi: client ishlab turgan ona plata (Machine
        # UUID) qurilma biriktirilgan kompyutermi. Natija HAR
        # handshake'da qayta hisoblanadi - administrator yozuvni
        # to'g'rilagach, operator "Yangilash" ni bosib darhol davom
        # etishi kerak.
        machine = device_services.verify_machine(
            device,
            machine_uuid=data.get("machine_uuid", ""),
            mac_address=data.get("mac_address", ""),
        )
        if machine.get("bound") and computer is not None:
            # UUID'ni bir martalik bog'lash - kompyuter yozuvining
            # O'ZGARISHI, ya'ni auditda qolishi shart ("bu UUID qayerdan
            # paydo bo'ldi?" degan savolga javob).
            record_audit(
                actor=request.user,
                action="update",
                object_type="Computer",
                object_id=computer.pk,
                meta={
                    "machine_uuid_bound": machine["machine_uuid"],
                    "by_mac": machine["mac_address"],
                    "device_id": device.device_id if device else "",
                },
                request=request,
            )
        # Kompyuter yozuvidagi IP — mashina aytgan JORIY manzil (DHCP): faqat
        # juftlik tasdiqlanganda (`sync_computer_ip`). O'zgarish auditda —
        # "bu IP qayerdan keldi, avval nima edi?" (UUID bog'lash bilan bir xil).
        ip_change = device_services.sync_computer_ip(
            computer, reported_ip=data.get("ip_address", ""), machine=machine
        )
        if ip_change is not None:
            record_audit(
                actor=request.user,
                action="update",
                object_type="Computer",
                object_id=computer.pk,
                meta={
                    "ip_address": {"old": ip_change["old"], "new": ip_change["new"]},
                    "by": "handshake",
                    "device_id": device.device_id if device else "",
                },
                request=request,
            )
            if ip_change["taken_from"] is not None:
                # DHCP manzilni boshqa mashinaga bergan — eski egasidan olindi.
                record_audit(
                    actor=request.user,
                    action="update",
                    object_type="Computer",
                    object_id=ip_change["taken_from"].pk,
                    meta={
                        "ip_address": {"old": ip_change["new"], "new": ""},
                        "by": "handshake",
                        "moved_to_computer": computer.pk,
                    },
                    request=request,
                )

        machine["allowed"] = self._machine_allowed(machine)
        if not machine["allowed"]:
            # Audit yozuvi bu yerda YOZILMAYDI va bu ataylab:
            # ko'chirilgan qurilma `record_handshake` da allaqachon
            # `fingerprint_changed` anomaliyasini beradi (iz - Machine
            # UUID va MAC juftligi), operator esa
            # nosozlikni ko'rib "Yangilash" ni ketma-ket bosadi -
            # har bosishda audit yozuvi qoldirish jurnalni
            # foydasiz qilardi.
            logger.warning(
                "Mashina tekshiruvidan o'tmadi (%s): device=%s uuid=%s mac=%s",
                machine["status"],
                device.device_id if device else "-",
                machine.get("machine_uuid") or "-",
                machine.get("mac_address") or "-",
            )

        if computer is not None:
            # `info_pc` faqat handshake'da yangilanadi: ro'yxatdan
            # o'tish BIR MARTA bo'ladi va o'sha paytdagi tavsif
            # mashina yangilangach eskiradi (RAM qo'shildi,
            # videokarta almashtirildi, drayver o'rnatildi).
            device_services.mark_online(computer, info_pc=data.get("info_pc") or None)

        from apps.exams import selectors as exam_selectors
        from apps.exams.models import Exam

        # Ro'yxat `candidate/lookup/` bilan BIR XIL selektordan olinadi —
        # aks holda client'ga ko'rsatilgan imtihon keyingi qadamda rad
        # etilishi mumkin.
        now = timezone.now()
        schedules = list(
            exam_selectors.schedules_for_date(
                exam_date=timezone.localdate(now), zone_id=zone.pk if zone else None
            ).select_related("exam__exam_type")
        )

        # Fallback ro'yxati uchun: qaysi imtihonlarda umuman faol jadval
        # bor. Bitta so'rov — har bir imtihon uchun alohida tekshirish
        # 50 ta so'rovga aylanardi.
        fallback_exams = []
        scheduled_exam_ids = set()
        if not schedules:
            from apps.exams.models import ExamSchedule

            fallback_exams = list(
                Exam.objects.filter(is_active=True, deleted_at__isnull=True)
                .select_related("exam_type")[:50]
            )
            scheduled_exam_ids = set(
                ExamSchedule.objects.filter(
                    exam_id__in=[item.pk for item in fallback_exams],
                    is_active=True,
                    deleted_at__isnull=True,
                ).values_list("exam_id", flat=True)
            )

        available_exams = (
            [
                {
                    "id": item.exam.pk,
                    "name": item.exam.name,
                    # Client "test turi -> test" ikki bosqichli tanlov
                    # qiladi, shuning uchun tur ham ro'yxat bilan keladi.
                    "exam_type_id": item.exam.exam_type_id,
                    "exam_type_name": (
                        item.exam.exam_type.name if item.exam.exam_type_id else ""
                    ),
                    "schedule_id": item.pk,
                    "opens_at": item.opens_at,
                    "starts_at": item.starts_at,
                    "ends_at": item.ends_at,
                    # Client yopiq seansni tanlashga ruxsat bermasligi kerak.
                    "is_open": item.is_open(now),
                }
                for item in schedules
            ]
            if schedules
            else [
                # Bugunga jadval yo'q. Bu ikki xil holat bo'lishi mumkin:
                #
                #   * imtihon uchun jadval UMUMAN tuzilmagan — tekshiruv
                #     o'chirilgan hisoblanadi va kirish ochiq
                #     (`REQUIRE_EXAM_SCHEDULE` ni qarang);
                #   * jadval bor, lekin boshqa sanaga — bugun kirish yopiq.
                #
                # Farqlash SHART: aks holda handshake imtihonni "ochiq" deb
                # ko'rsatadi, `candidate/lookup/` esa uni `exam_not_open`
                # bilan rad etadi. Operator uchun bu tushunarsiz holat
                # (`exams/selectors.py` docstring'i aynan bundan ogohlantiradi).
                {
                    "id": exam.pk,
                    "name": exam.name,
                    "exam_type_id": exam.exam_type_id,
                    "exam_type_name": exam.exam_type.name if exam.exam_type_id else "",
                    "schedule_id": None,
                    "is_open": exam.pk not in scheduled_exam_ids,
                }
                for exam in fallback_exams
            ]
        )

        return Response(
            {
                "server_time": now,
                "device": {
                    "device_id": device.device_id if device else None,
                    "status": device.status if device else "unregistered",
                },
                "computer": (
                    {
                        # RAQAM HAM KETADI. Client uni sarlavhada
                        # ko'rsatadi: operator bir necha mashinani
                        # navbat bilan sozlaydi va qaysisida
                        # turganini aynan shu raqamdan biladi -
                        # inventar kodi stikerning orqasida.
                        "number": computer.number,
                        "inventory_code": computer.inventory_code,
                        "label": computer.label,
                        "zone_id": zone.pk if zone else None,
                        "zone_name": zone.name if zone else "",
                    }
                    if computer
                    else None
                ),
                # Mashina tekshiruvi natijasi. `allowed=False` bo'lsa
                # client imtihonni boshlashga ruxsat bermaydi va
                # `message` ni ko'rsatadi - matn SERVERDAN keladi,
                # chunki qoida ham shu yerda.
                "machine": machine,
                "config": controls_services.get_client_config(),
                "exams": available_exams,
                # Shu ish stantsiyasini kuzatuvchi IP kameralar.
                #
                # RTSP kredensiallari ATAYLAB berilmaydi (`build_rtsp_url`
                # docstring'iga qarang): client kompyuterida saqlangan parol
                # barcha kameralarga kirish demakdir. Bu ro'yxat operatorga
                # "shu joyni qaysi kameralar ko'radi" ni ko'rsatish va
                # kamera oflayn bo'lsa ogohlantirish uchun.
                "cameras": (
                    [
                        {
                            "id": camera.pk,
                            "name": camera.name,
                            "ip_address": camera.ip_address,
                            "status": camera.status,
                            "is_active": camera.is_active,
                        }
                        for camera in computer.cameras.all()
                        if camera.deleted_at is None
                    ]
                    if computer is not None
                    else []
                ),
            }
        )


# --------------------------------------------------------------------------
# 1b. Kamera konfiguratsiyasi va oqimi
# --------------------------------------------------------------------------
def _camera_entry(camera) -> dict:
    """
    Bino kamerasining client uchun tavsifi.

    KREDENSIAL YO'Q. Bu ro'yxat "qanday kameralar bor" ni aytadi;
    parol esa faqat `camera/stream/` orqali va faqat aynan o'sha
    kamera uchun beriladi. Ikkalasini bitta javobda berish
    kredensialni har bir handshake'da tarqatish demak bo'lardi.
    """
    return {
        "id": camera.pk,
        "name": camera.name,
        "ip_address": camera.ip_address,
        "port": camera.port,
        "vendor": camera.vendor,
        "transport": camera.transport,
        "status": camera.status,
        "is_active": camera.is_active,
    }


class CameraConfigView(ClientBaseView):
    """
    Kamera tekshiruvi sahifasi uchun konfiguratsiya.

    QAYSI SIYOSAT QAYTADI: `?exam=<id>` berilsa o'sha imtihonniki,
    aks holda GLOBAL standart. Bu bo'shliq ataylab ochiq qoldirilgan
    va uni bilish kerak:

    Kamera tekshiruvi oqimda LOGIN'dan keyin, imtihon tanlashdan
    OLDIN turadi - ya'ni o'sha paytda qaysi imtihon bo'lishi hali
    ma'lum emas. Shuning uchun tekshiruv global siyosat bo'yicha
    o'tadi, imtihon siyosati esa `proctoring/start/` da QAYTA
    tekshiriladi. Imtihon siyosati qattiqroq bo'lsa (masalan
    ikkinchi kamerani talab qilsa), start `camera_check_required`
    qaytaradi va client tekshiruvni takrorlaydi.

    Muqobili - kamera tekshiruvini imtihon tanlashdan keyinga
    surish edi, lekin unda operator talabgorni chaqirib, JSHSHIR
    kiritib, faqat o'sha yerda "kamera ishlamayapti" xabarini
    olardi. Nosozlik oqimning eng boshida ko'rinishi kerak.
    """

    @extend_schema(responses={200: None})
    def get(self, request):
        device = self.device
        computer = device.computer if device else None
        zone = computer.zone if computer else None
        self.check_source_ip(zone.pk if zone else None)

        exam = None
        raw_exam_id = request.query_params.get("exam")
        if raw_exam_id:
            from apps.exams.models import Exam

            exam = (
                Exam.objects.select_related("setting")
                .filter(pk=raw_exam_id, is_active=True, deleted_at__isnull=True)
                .first()
            )

        config = controls_services.get_client_config(exam)

        return Response(
            {
                "policy": config.get("proctoring", {}),
                # Obyekt aniqlash sozlamalari ALOHIDA blokda qoladi
                # (`Setting` da) va client ikkalasini birga o'qiydi -
                # `controls.services._serialize_proctoring` izohiga
                # qarang.
                "detection": config.get("detection", {}),
                # ROLLAR SERVERDAN KELMAYDI. Ilgari bu yerda ikkita
                # slot turardi (`CameraAssignment`) va administrator
                # har bir kompyuter uchun qaysi kamera qaysi rolda
                # ishlashini qo'lda yozardi. Amalda u hech qachon
                # to'ldirilmasdi: 500 mashinani biriktirib chiqish
                # kunlab vaqt oladi va natijada client baribir zaxira
                # qoidaga tushardi. Rolni endi OPERATOR tanlaydi -
                # u ikkala kadrni ekranda ko'rib turibdi.
                #
                # Server esa faqat SHU KOMPYUTERGA panelda biriktirilgan
                # kameralar ro'yxatini beradi (`Computer.cameras`;
                # biriktirilmagan bo'lsa - bo'sh): client ulardan birini
                # tanlab, oqim uchun kredensial so'raydi (`camera/stream/`).
                "cameras": [
                    _camera_entry(camera)
                    for camera in device_services.cameras_for_computer(computer)
                ],
                "exam_id": exam.pk if exam is not None else None,
            }
        )


class CameraStreamView(ClientBaseView):
    """
    IP kamera oqimi uchun RTSP manzili (kredensial bilan).

    NIMA UCHUN BU ENDPOINT UMUMAN BOR. Handshake javobida kameralar
    ro'yxati bor, lekin kredensialsiz (`HandshakeView` izohiga
    qarang): "client kompyuterida saqlangan parol barcha kameralarga
    kirish demakdir". Bu qoida KUCHDA QOLADI - o'zgargan narsa
    shuki, endi client kameradan KADR OLISHI kerak va bunga
    kredensialsiz erishib bo'lmaydi.

    Uch muqobil ko'rildi:
      A) parolni handshake'da berish - rad etildi, u har bir
         mashinaga barcha kameralar kalitini tarqatadi;
      B) serverda RTSP relay - rad etildi, 500 oqim uchun alohida
         media server infratuzilmasi kerak;
      C) (tanlandi) tor doiradagi, jurnalga tushadigan berish.

    C NIMANI BERADI VA NIMANI BERMAYDI - buni aniq aytish kerak:

      BERADI: kredensial faqat SHU KOMPYUTERGA biriktirilgan kamera
        uchun beriladi (`cameras_for_computer`); har bir berish
        audit izida qoladi; client uni faqat xotirada saqlaydi.

      BERMAYDI: kredensialning O'ZI muddatsiz. RTSP paroli
        kameraning ichida yashaydi va uni serverdan bekor qilib
        bo'lmaydi. Buzilgan mashinadan olingan parol kamera
        paroli almashtirilgunga qadar amal qiladi.

    Shuning uchun ekspluatatsiya qoidasi kodning bir qismi
    hisoblanadi: kameralarda FAQAT O'QISH huquqiga ega alohida
    hisob bo'lishi va u davriy almashtirilishi kerak. Administrator
    hisobi ishlatilsa, bu endpoint uni butun binoga tarqatadi.
    """

    @extend_schema(request=CameraStreamSerializer, responses={200: None})
    def post(self, request):
        serializer = CameraStreamSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        camera_id = serializer.validated_data["camera_id"]
        role = serializer.validated_data.get("role") or "primary"

        device = self.device
        computer = device.computer if device else None
        zone = computer.zone if computer else None
        self.check_source_ip(zone.pk if zone else None)

        if device is None or computer is None:
            raise SessionNotFound("Qurilma aniqlanmadi")

        # DOIRA - SHU KOMPYUTERGA BIRIKTIRILGAN kamera (ro'yxat bilan
        # bir qoida). Boshqa joyning kamerasini bu yerdan ochish bitta
        # buzilgan mashinadan binoning barcha kameralarini ko'rish
        # imkonini berardi.
        camera = device_services.camera_for_computer(computer, camera_id)
        if camera is None:
            return Response(
                {
                    "success": False,
                    "data": None,
                    "error": {
                        "code": "camera_not_available",
                        "message": "Bu kamera shu kompyuterga biriktirilmagan",
                        "details": {"camera_id": camera_id},
                    },
                },
                status=status.HTTP_404_NOT_FOUND,
            )

        grant = device_services.issue_camera_stream(device=device, camera=camera)

        if grant.pop("is_new", True):
            # Audit izi FAQAT yangi berishda. Client oqim uzilganda
            # qayta so'raydi va har bir qayta ulanish alohida yozuv
            # bo'lsa, jurnal shovqinga aylanib "kim, qachon,
            # birinchi marta oldi" degan savolga javob bermay
            # qolardi.
            record_audit(
                actor=request.user,
                action="camera_credential_issue",
                object_type="Camera",
                object_id=camera.pk,
                meta={
                    "device_id": device.device_id,
                    "computer": computer.inventory_code,
                    "role": role,
                    "camera": camera.name,
                    "ttl": grant["ttl"],
                },
                request=request,
            )

        return Response({"source": "ip", "local_index": None, **grant})


class ExamConfigView(ClientBaseView):
    """
    Tanlangan imtihonning TO'LIQ client sozlamasi.

    NIMA UCHUN HANDSHAKE YETMAYDI. Handshake login paytida, imtihon
    tanlashdan OLDIN bajariladi va u GLOBAL standart profilni qaytaradi
    (`get_client_config()` argumentsiz). Imtihonning o'z profili
    (`Exam.setting`) esa boshqacha bo'lishi mumkin va odatda
    boshqacha bo'ladi - loyihaning butun `Setting` modeli aynan shu
    uchun qurilgan: "matematika uchun kalkulyator ruxsat etilib, chet
    tili uchun quloqchin bloklanadi".

    Bu bo'shliq JIMGINA ishlardi va eng yomon tarzda: server har bir
    tekshiruvda imtihon profilini ishlatardi (`verify_periodic_face`
    `get_client_config(session.exam)` ni chaqiradi), client esa global
    profil bo'yicha - ya'ni client 70 ball chegarasini kutib turar,
    server esa 85 bilan rad etardi. Farqni faqat log'dan topish mumkin
    edi.

    `camera/config/` dan FARQI: u faqat kamera slotlari va kuzatuv
    siyosati bilan shug'ullanadi va imtihon tanlashdan OLDIN
    chaqiriladi. Bu esa imtihon TANLANGANDAN keyin, "Davom etish"
    bosilganda chaqiriladi va butun profilni beradi (FaceID chegarasi,
    skrinshot oralig'i, tezkor tugmalar, obyekt klasslari).
    """

    @extend_schema(responses={200: None})
    def get(self, request):
        device = self.device
        computer = device.computer if device else None
        zone = computer.zone if computer else None
        self.check_source_ip(zone.pk if zone else None)

        from apps.exams.models import Exam

        raw_exam_id = request.query_params.get("exam")
        if not raw_exam_id:
            raise ValidationError({"exam": "Imtihon ID'si ko'rsatilishi shart"})
        try:
            exam_id = int(raw_exam_id)
        except (TypeError, ValueError):
            raise ValidationError({"exam": "Imtihon ID'si butun son bo'lishi kerak"})

        exam = (
            Exam.objects.select_related("setting")
            .filter(pk=exam_id, is_active=True, deleted_at__isnull=True)
            .first()
        )
        if exam is None:
            return Response(
                {"detail": "Imtihon topilmadi yoki faol emas"},
                status=status.HTTP_404_NOT_FOUND,
            )

        config = controls_services.get_client_config(exam)
        return Response(
            {
                "exam": {"id": exam.pk, "name": exam.name},
                # Qaysi profil ishlagani javobda KO'RINADI: client uni
                # log'ga yozadi va nosozlikda "qaysi sozlama bilan
                # ishladi?" degan savolga javob topiladi.
                "setting": {
                    "id": config.get("setting_id"),
                    "name": config.get("name", ""),
                    "is_exam_specific": bool(exam.setting_id),
                },
                "config": config,
            }
        )




class CameraCheckView(ClientBaseView):
    """
    Kamera tekshiruvi natijasini qabul qiladi va BAHOLAYDI.

    Sessiya TALAB QILINMAYDI: tekshiruv oqimda login'dan keyin,
    talabgor tanlanishidan oldin o'tadi va o'sha paytda sessiya hali
    yo'q. Shuning uchun natija qurilma bo'yicha Redis'da saqlanadi va
    `proctoring/start/` da o'qiladi.

    Client XOM O'LCHOVLARNI yuboradi, xulosani server chiqaradi -
    sabab `services/camera_check.py` docstring'ida.
    """

    @extend_schema(request=CameraCheckSerializer, responses={200: None})
    def post(self, request):
        serializer = CameraCheckSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        device = self.device
        computer = device.computer if device else None
        zone = computer.zone if computer else None
        self.check_source_ip(zone.pk if zone else None)

        exam = None
        if data.get("exam_id"):
            from apps.exams.models import Exam

            exam = (
                Exam.objects.select_related("setting")
                .filter(pk=data["exam_id"], is_active=True, deleted_at__isnull=True)
                .first()
            )

        config = controls_services.get_client_config(exam)
        # Oldingi suratcha KERAK: operator kameralarni alohida
        # tekshiradi va bu so'rovda ulardan faqat bittasi bo'lishi
        # mumkin. Usiz har tekshiruv ikkinchi kamerani
        # "tekshirilmagan" holatiga qaytarardi.
        previous = (
            camera_check_service.load(device.device_id) if device is not None else None
        )
        result = camera_check_service.evaluate(
            cameras=data["cameras"],
            policy=config.get("proctoring") or {},
            previous=previous,
        )
        result["exam_id"] = exam.pk if exam is not None else None
        result["checked_at"] = timezone.now().isoformat()

        stored = device is not None and camera_check_service.store(device.device_id, result)

        logger.info(
            "Kamera tekshiruvi: qurilma=%s holat=%s boshlash=%s to'siqlar=%s",
            device.device_id if device else "-",
            result["status"],
            result["can_start"],
            ",".join(result["blockers"]) or "-",
        )
        # MUDDAT JAVOBDA, SURATCHADA EMAS: muddat suratcha yozilgan
        # paytdan sanaladi va uni dalilga (`ExamSession.camera_check`)
        # ko'chirish ma'nosiz. Client undan foydalanib operatorni
        # JSHSHIR sahifasida ogohlantiradi — aks holda eskirgan natija
        # faqat `proctoring/start/` da, talabgor yuzdan o'tib bo'lgach
        # `camera_check_required` bo'lib chiqardi. Soniya, vaqt belgisi
        # emas: client soati server soatiga mos kelmasligi mumkin.
        return Response(
            {**result, "expires_in": camera_check_service.snapshot_ttl() if stored else 0}
        )


class ProctoringStartView(SessionRequiredView):
    """
    Kuzatuvni ishga tushiradi — "START EXAM" nuqtasi.

    OQIMDAGI O'RNI. Bu chaqiruv `exam/access/` dan KEYIN va WebView
    ochilishidan OLDIN turadi. Aynan shu yerda kamera tekshiruvi
    majburlanadi, chunki:

      * undan oldingi qadamlarni (FaceID, shaxs tasdig'i) to'sish
        operatorga nosozlikni KO'RSATADIGAN ekranga yetib borishga
        ham imkon bermasdi;
      * undan keyin to'sish kech: talabgor allaqachon testni
        ko'rgan bo'ladi.

    Sozlama SERVERDA qayta o'qiladi. Client `exam/config/` orqali uni
    allaqachon olgan, lekin qaror client aytganiga tayanmasligi kerak.
    """

    @extend_schema(request=ProctoringStartSerializer, responses={200: None})
    def post(self, request):
        serializer = ProctoringStartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        session = self.session
        device = self.device
        config = controls_services.get_client_config(session.exam)
        snapshot = (
            camera_check_service.load(device.device_id) if device is not None else None
        )

        # ERKIN JOYLASHUV: joy shu yerda — kamera darvozasidan o'tgach —
        # talabgor o'tirgan kompyuterga yoziladi (`bookings.claim_for_session`).
        # Bitta tranzaksiya: joy olinmasa kuzatuv holati ham qaytadi va
        # sessiya kamera rad javobidagidek tirik qoladi.
        with transaction.atomic():
            result = proctoring_service.start(
                session, snapshot=snapshot, policy=config.get("proctoring") or {}
            )
            claimed = bookings.claim_for_session(session)
        if claimed is not None and not (session.meta or {}).get("seat_assigned"):
            # Birinchi start — iz sessiyada va auditda (takroriy start
            # yozmaydi). Panel bronni `booked_by` siz ko'radi; kim va
            # qachon degan savolga javob shu yerda. Joy shu mashinada
            # tashlab ketilgan sessiyadan OLINGAN bo'lsa
            # (`bookings._take_over`) — kimdan olingani ham.
            took_over = getattr(claimed, "takeover", None)
            assigned = {
                "by": "session_start",
                "at": timezone.now().isoformat(),
                "booking_id": claimed.pk,
            }
            audit_meta = {
                "action": "assign",
                "by": "session_start",
                "pinfl": mask_pinfl(session.pinfl),
                "session": str(session.public_id),
                "schedule": session.schedule_id,
                "computer": claimed.computer_id,
            }
            if took_over:
                assigned["took_over"] = took_over
                audit_meta["took_over"] = took_over
            session.meta = {**(session.meta or {}), "seat_assigned": assigned}
            session.save(update_fields=["meta", "updated_at"])
            record_audit(
                actor=request.user,
                action="update",
                object_type="ComputerBooking",
                object_id=claimed.pk,
                meta=audit_meta,
                request=request,
            )
        if claimed is not None:
            result["seat"] = bookings.computer_payload(claimed.computer)

        profile = serializer.validated_data.get("ai_profile", "")
        if profile and profile != session.ai_profile:
            session.ai_profile = profile[:8]
            session.save(update_fields=["ai_profile", "updated_at"])

        record_audit(
            actor=request.user,
            action="proctoring_start",
            object_type="ExamSession",
            object_id=session.pk,
            meta={
                "camera_check": result["camera_check"]["status"],
                "ai_profile": profile or "-",
                "policy_enabled": (config.get("proctoring") or {}).get("enabled"),
            },
            request=request,
        )
        return Response(result)


class ProctoringStopView(SessionRequiredView):
    """
    Kuzatuvni yakunlaydi.

    Sessiyani YAKUNLAMAYDI - u alohida amal (`session/finish/`).
    Ikkalasi ataylab ajratilgan: kuzatuv imtihondan oldin
    to'xtashi mumkin (texnik muammo, proktor to'xtatishi), imtihon
    esa davom etadi.
    """

    @extend_schema(request=ProctoringStopSerializer, responses={200: None})
    def post(self, request):
        serializer = ProctoringStopSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        session = proctoring_service.stop(
            self.session, reason=serializer.validated_data.get("reason", "")
        )
        return Response({"state": session.proctoring_state})

# --------------------------------------------------------------------------
# 2. JSHSHIR bo'yicha talabgorni aniqlash
# --------------------------------------------------------------------------
class CandidateLookupView(ScopeDetailsThrottleMixin, ClientBaseView):
    """
    Eng nozik endpoint butun tizimda.

    JSHSHIR strukturasi ma'lum (tug'ilgan sana + jins + hudud kodi), demak
    qidiruv maydoni kichik. Chegarasiz bu endpoint fuqarolarning F.I.Sh. sini
    ochiq qidirish servisiga aylanadi. Shuning uchun uch qavat himoya:
      1. Qurilma imzosi (ro'yxatdan o'tgan client bo'lishi shart)
      2. IP allowlist (imtihon markazi tarmog'i)
      3. Uch xil throttle: JSHSHIR bo'yicha, mashina bo'yicha (qat'iy) va
         operator hisobi bo'yicha (keng — hisob regionga bitta); 429 da
         qaysi biri to'lgani `details.scope` da (operator shunga qarab
         keyingi talabgorni qidiradi yoki kutadi)
    """

    throttle_classes = [PinflLookupThrottle, PinflLookupDeviceThrottle, PinflLookupOperatorThrottle]

    @extend_schema(request=CandidateLookupSerializer, responses={200: None})
    def post(self, request):
        device = self.device
        serializer = CandidateLookupSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        computer = device.computer if device else None
        zone = computer.zone if computer else None
        ip_address = self.check_source_ip(zone.pk if zone else None)

        from apps.exams.models import Exam

        exam = Exam.objects.filter(
            pk=serializer.validated_data["exam_id"], is_active=True, deleted_at__isnull=True
        ).first()
        if exam is None:
            return Response(
                {"detail": "Imtihon topilmadi yoki faol emas"}, status=status.HTTP_404_NOT_FOUND
            )

        result = session_service.lookup_candidate(
            pinfl=serializer.validated_data["pinfl"],
            exam=exam,
            device=device,
            # Zona kerak: bino jadvali global jadvaldan ustun bo'ladi.
            zone=zone,
            ip_address=ip_address,
            # Jismoniy mashina — kompyuter broni shu bilan solishtiriladi.
            machine_uuid=serializer.validated_data.get("machine_uuid", ""),
            mac_address=serializer.validated_data.get("mac_address", ""),
            # Mashina tekshiruvi UUID'ni bog'lasa — auditda kim nomidan.
            actor=request.user,
        )
        return Response(result)


# --------------------------------------------------------------------------
# 3. Kirishdagi FaceID -> sessiya
# --------------------------------------------------------------------------
def _face_image_bytes(upload):
    """
    Yuklangan kadrni baytga o'giradi. Xato TASHLAMAYDI.

    Rasm DALIL, to'siq emas: hajmi oshib ketgan yoki buzilgan fayl
    tufayli tekshiruvni rad etish talabgorni imtihonga qo'ymasdi.
    Sabab log'da qoladi, qator esa rasmsiz yoziladi.
    """
    if upload is None:
        return None
    try:
        return face_images_service.read_upload(upload)
    except Exception:
        logger.warning("FaceID kadri qabul qilinmadi", exc_info=True)
        return None


class FaceVerifyView(ClientBaseView):
    """
    Kirishdagi FaceID — MOSLIK TASDIQLANGAN holat.

    Solishtirishni client bajaradi (ikkala embedding ham o'sha
    yerda: etalon pasport rasmidan, jonli vektor kadrdan). Bu yerga
    natija keladi va sessiya ochiladi.

    So'rov `multipart/form-data` da: jonli kadr ham shu bilan
    yuboriladi. JSON ham qabul qilinadi — rasmsiz (enrollment)
    holatda client uni oddiy so'rov sifatida yuborishi mumkin.
    """

    parser_classes = [MultiPartParser, FormParser, JSONParser]
    throttle_classes = [SessionStartThrottle]

    @extend_schema(request=FaceVerifySerializer, responses={201: None})
    def post(self, request):
        device = self.device
        serializer = FaceVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        computer = device.computer if device else None
        zone = computer.zone if computer else None
        ip_address = self.check_source_ip(zone.pk if zone else None)

        # Konfiguratsiya ATAYLAB bu yerda olinmaydi: qaysi imtihon ekani
        # faqat `challenge` ichida, uni esa `verify_initial_face` ochadi.
        # Bu yerda `get_client_config()` chaqirilsa, imtihonga biriktirilgan
        # sozlama e'tiborsiz qolib, global chegara qo'llanilardi.
        session = session_service.verify_initial_face(
            challenge=data["challenge"],
            embedding=data.get("embedding"),
            score=data.get("score"),
            image=_face_image_bytes(data.get("image")),
            reference_image=_face_image_bytes(data.get("reference_image")),
            image_key=data.get("image_key", ""),
            faces_detected=data["faces_detected"],
            device=device,
            computer=computer,
            ip_address=ip_address,
            liveness=data.get("liveness") or {},
        )

        raw_token = session_service.issue_session_token(session)
        if computer is not None:
            device_services.mark_online(computer, in_exam=True)

        return Response(
            {
                "proctoring_session_token": raw_token,
                "session": {
                    "public_id": str(session.public_id),
                    "status": session.status,
                    "attempt_no": session.attempt_no,
                    "exam": {"id": session.exam_id, "name": session.exam.name},
                },
                "expires_in": settings.PROCTORING["SESSION_TOKEN_TTL"],
            },
            status=status.HTTP_201_CREATED,
        )


class FaceAttemptView(ClientBaseView):
    """
    Kirishda MOS KELMAGAN urinish: rasm va ball.

    SESSIYA YARATILMAYDI va `challenge` sarflanmaydi — talabgor
    qayta urinib ko'radi. Yozuvning o'zi esa qoladi: kadrda boshqa
    odam turgan bo'lishi mumkin va bu keyin izsiz yo'qolmasligi
    kerak.

    Throttle QURILMA bo'yicha (`FaceAttemptThrottle`): client
    urinishni ketma-ket muvaffaqiyatsiz kadrlardan KEYIN bir marta
    yuboradi, lekin o'zgartirilgan nusxa uni har kadrda yuborishi
    mumkin edi. IP bo'yicha cheklash butun binoni bitta byudjetga
    tiqishtirardi.
    """

    parser_classes = [MultiPartParser, FormParser, JSONParser]
    throttle_classes = [FaceAttemptThrottle]

    @extend_schema(request=FaceAttemptSerializer, responses={201: None})
    def post(self, request):
        device = self.device
        serializer = FaceAttemptSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        computer = device.computer if device else None
        zone = computer.zone if computer else None
        self.check_source_ip(zone.pk if zone else None)

        result = session_service.record_entry_face_failure(
            challenge=data["challenge"],
            score=data.get("score"),
            faces_detected=data["faces_detected"],
            image=_face_image_bytes(data.get("image")),
            reference_image=_face_image_bytes(data.get("reference_image")),
            device=device,
            computer=computer,
            liveness=data.get("liveness") or {},
        )
        return Response(result, status=status.HTTP_201_CREATED)


# --------------------------------------------------------------------------
# 4. Tashqi platformaga kirish (WebView)
# --------------------------------------------------------------------------
class ExamAccessView(SessionRequiredView):
    @extend_schema(responses={200: None})
    def post(self, request):
        session = self.session
        ip_address = client_ip(request)
        access = session_service.issue_exam_access(session, ip_address=ip_address)
        config = controls_services.get_client_config(session.exam)

        # WebView'ni qulflash ko'rsatmalari. `allowed_domains` — domen
        # FILTRI EMAS (client istalgan domenni ochadi): platformaga
        # beriladigan imtiyozlar (lokal xizmat `Origin`, kamera/mikrofon,
        # localStorage) faqat shu domenga.
        access["webview_policy"] = {
            # Platformaning `getUserMedia` so'roviga ruxsat — imtihon
            # profilidan (`Setting.is_platform_camera` / `is_platform_microphone`).
            # Client faqat `allowed_domains` dagi manbaga beradi; ekran,
            # joylashuv va boshqa ruxsatlar doim rad.
            "allow_camera": bool(config["webview"]["camera"]),
            "allow_microphone": bool(config["webview"]["microphone"]),
            # Qaysi mikrofon: naushnik afzal / faqat naushnik (client tanlaydi).
            "microphone_source": config["webview"]["microphone_source"],
            "allowed_domains": access.pop("allowed_domains", []),
            "block_devtools": True,
            "block_context_menu": True,
            "block_new_windows": True,
            "block_downloads": True,
            "block_print": True,
            "off_the_record": True,
        }
        return Response(access)


# --------------------------------------------------------------------------
# 4b. Operator shaxsni tasdiqlaydi
# --------------------------------------------------------------------------
class IdentityConfirmView(SessionRequiredView):
    """
    Talabgor shaxsini hujjat bo'yicha tasdiqlash — `exam/access/` dan OLDIN.

    Alohida ruxsat talab qiladi: oddiy operator imtihonni olib borishi
    mumkin (`client.operate`), lekin shaxsni tasdiqlash — alohida
    javobgarlik va uni istalgan xodimga berib bo'lmaydi.
    """

    required_permission = "client.identity"

    @extend_schema(request=IdentityConfirmSerializer, responses={200: None})
    def post(self, request):
        serializer = IdentityConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        session = self.session

        if data["decision"] == "reject":
            reason = data["reason"].strip()
            session_service.reject_identity(session, actor=request.user, reason=reason)
            record_audit(
                actor=request.user,
                action="identity_reject",
                object_type="ExamSession",
                object_id=session.pk,
                meta={"reason": reason, "pinfl": session.pinfl},
                request=request,
            )
            return Response(
                {
                    "decision": "reject",
                    "status": session.status,
                    "detail": "Shaxs tasdiqlanmadi — sessiya chetlashtirildi",
                }
            )

        session = session_service.confirm_identity(
            session,
            actor=request.user,
            document_type=data["document_type"],
            document_number=data["document_number"].strip(),
            note=data.get("note", ""),
        )
        record_audit(
            actor=request.user,
            action="identity_confirm",
            object_type="ExamSession",
            object_id=session.pk,
            meta={
                "pinfl": session.pinfl,
                "full_name": session.full_name,
                "document_type": data["document_type"],
                "document_number": data["document_number"].strip(),
            },
            request=request,
        )
        return Response(
            {
                "decision": "confirm",
                "identity": session.identity,
                "detail": "Shaxs tasdiqlandi, imtihonni boshlash mumkin",
            }
        )


# --------------------------------------------------------------------------
# 5. Davriy FaceID
# --------------------------------------------------------------------------
class PeriodicFaceView(SessionRequiredView):
    """
    Test davomidagi FaceID — FAQAT MUVAFFAQIYATSIZ tekshiruv.

    Client har `faceid_interval` da solishtiradi va o'tgan
    tekshiruvlar haqida SUKUT SAQLAYDI: ularning soni heartbeat
    bilan keladi (`face_checks`). Bu yerga faqat "mos kelmadi"
    xabari va o'sha paytdagi kadr tushadi.
    """

    parser_classes = [MultiPartParser, FormParser, JSONParser]
    throttle_classes = [FaceVerifyThrottle]

    @extend_schema(request=PeriodicFaceSerializer, responses={200: None})
    def post(self, request):
        serializer = PeriodicFaceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        session = self.session
        # Imtihonning o'z sozlamasi — chegara va `max_fail` shundan olinadi.
        config = controls_services.get_client_config(session.exam)
        result = session_service.verify_periodic_face(
            session=session,
            score=data["score"],
            faces_detected=data["faces_detected"],
            image=_face_image_bytes(data.get("image")),
            passed_since_last=data.get("passed_since_last", 0),
            config=config,
            occurred_at=data.get("occurred_at"),
        )

        # SESSIYA TO'XTATILMAYDI. Chegaraga yetish faqat XABAR:
        # `verify_periodic_face` kritik hodisa yuboradi va u panelda
        # darhol ko'rinadi. Chetlashtirish proktorning ochiq amali
        # bo'lib qoladi (`sessions/{id}/terminate/`) — u kadrni ham,
        # dalil rasmlarini ham ko'rib turibdi, client esa faqat
        # ballni biladi.
        return Response(result)


# --------------------------------------------------------------------------
# 6. Hodisalar (batch)
# --------------------------------------------------------------------------
class EventBatchView(SessionRequiredView):
    throttle_classes = [ClientIngestThrottle]

    @extend_schema(request=EventBatchSerializer, responses={202: None})
    def post(self, request):
        serializer = EventBatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        accepted = ingest.push_events_batch(
            session=self.session, events=serializer.validated_data["events"]
        )
        # 202 Accepted — hodisalar navbatga olindi, hali DB'ga yozilmadi.
        # Client javobni kutmasligi kerak, shuning uchun bu to'g'ri kod.
        return Response({"accepted": accepted}, status=status.HTTP_202_ACCEPTED)


# --------------------------------------------------------------------------
# 6b. Dalil (kadr va video klip)
# --------------------------------------------------------------------------
class EvidenceUploadView(SessionRequiredView):
    """
    Shubhali hodisaning dalili.

    NIMA UCHUN SKRINSHOT ENDPOINTIDAN ALOHIDA. Skrinshot muntazam
    va anonim: u har 10 soniyada keladi va hech qanday kontekstga
    ega emas. Dalil esa hodisaga bog'langan - unda hodisa turi,
    kamera roli, ishonch va ramkalar bor. Ularni bitta endpointga
    qo'shish skrinshotning har bir so'roviga to'ldirilmaydigan
    maydonlar qo'shardi (kuniga yuz minglab marta).

    FAQAT FAYL TIZIMI YO'LI. Presigned URL varianti ataylab
    qo'shilmadi: bu o'rnatishda obyekt storage'i yo'q va ikkinchi
    yo'lni sinovsiz qoldirish uni ishlamaydigan holda saqlash
    degani bo'lardi. Kerak bo'lganda u skrinshotdagi naqsh bo'yicha
    qo'shiladi - `EvidenceArtifact.object_key` maydoni allaqachon
    bor.
    """

    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ClientIngestThrottle]

    @extend_schema(request=EvidenceUploadSerializer, responses={201: None})
    def post(self, request):
        serializer = EvidenceUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        session = self.session
        config = controls_services.get_client_config(session.exam)
        if data.get("event_type") in ingest.disabled_event_types(config.get("proctoring")):
            # Tekshiruv panelda o'chirilgan (eski client hali yuboradi) -
            # dalil SAQLANMAYDI, hodisa ham qabul qilinmaydi
            # (`push_events_batch`). 200, xato emas: client uni qayta
            # yubormasin va "rad etildi" deb ERROR yozmasin.
            return Response({"id": None, "skipped": "check_disabled"}, status=status.HTTP_200_OK)

        artifact = evidence_service.store(
            session=session,
            upload=data["file"],
            kind=data["kind"],
            captured_at=data["captured_at"],
            event_type=data.get("event_type", ""),
            camera_role=data.get("camera_role", ""),
            confidence=data.get("confidence", 0),
            duration_ms=data.get("duration_ms", 0),
            boxes=data.get("boxes") or [],
            policy=config.get("proctoring") or {},
        )
        # 201 va `id`: client uni hodisaning `evidence_id` siga
        # bog'laydi. Bog'lanish FK EMAS (partitsiyalangan jadval),
        # shuning uchun ID client orqali o'tadi.
        return Response(
            {"id": artifact.pk, "kind": artifact.kind, "size": artifact.size_bytes},
            status=status.HTTP_201_CREATED,
        )


class LocalRecordingView(SessionRequiredView):
    """
    Mashinada qolgan yozuvning manzilini qayd etadi.

    FAYL KELMAYDI. Ekran yozuvi va kamera klipi mashinada qoladi -
    ular juda katta (ekran yozuvi ~360 MB) va ularni yuklash
    500 mashinali binoda kuniga yuzlab gigabayt degani. Serverga
    faqat manzil keladi va proktor shu manzil bo'yicha mashinadan
    faylni so'raydi.

    Skrinshot bundan FARQ QILADI va avvalgidek YUKLANADI: u ~60 KB
    va proktorga imtihon davomida, real vaqtda kerak.

    `ClientIngestThrottle` EMAS, oddiy chegara: bu endpoint
    sessiya davomida bir necha marta chaqiriladi (har klip va
    yakunda bitta ekran yozuvi), skrinshot oqimi bilan bitta
    chelakni bo'lishishning ma'nosi yo'q.

    Token tekshiruvi YUMSHOQ (`LenientSessionTokenAuthentication`):
    chetlashtirilgan sessiyaning eski tokeni bilan kelgan so'rov
    rad etilmaydi, sessiya `session_id` bo'yicha topiladi
    (`_resolve_session`).
    """

    authentication_classes = [
        DeviceResolution,
        LenientSessionTokenAuthentication,
        JWTAuthentication,
    ]

    @extend_schema(request=LocalRecordingSerializer, responses={201: None})
    def post(self, request):
        serializer = LocalRecordingSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        session = self._resolve_session(request, data.pop("session_id", None))

        # MAC QURILMAGA BIRIKTIRILGAN KOMPYUTERDAN, client'dan
        # emas: yozuv "qaysi mashinada" degan savolga javob beradi
        # va bu javob inventarizatsiyaga mos bo'lishi kerak.
        # Client aytgan MAC ishonchsiz (`devices/services.py`
        # dagi `verify_machine` izohi) va uni bu yerda takrorlash
        # bazada ikkinchi, tasdiqlanmagan qiymatni yaratardi.
        device = getattr(request, "device", None)
        computer = getattr(device, "computer", None) if device else None
        recording = recordings_service.register(
            session=session,
            device_id=getattr(device, "device_id", "") if device else "",
            machine_mac=getattr(computer, "mac_address", "") or "",
            **data,
        )
        return Response(
            {"id": recording.pk, "kind": recording.kind},
            status=status.HTTP_201_CREATED,
        )

    @staticmethod
    def _resolve_session(request, public_id):
        """
        Yozuv qaysi sessiyaga tegishli.

        ODATDA TOKEN BO'YICHA - boshqa har bir sessiya endpointi
        kabi. Token bekor bo'lgan bo'lsa (chetlashtirish, server
        yopgan sessiya) - `public_id` va qurilma bo'yicha
        (`recordings.session_without_token`): ekran yozuvi aynan
        o'shanda yakunlanadi va boshqa yo'l bilan qayd etilmasdi.

        Ikkalasi ham kelsa, ular MOS bo'lishi shart: aks holda
        tirik sessiya tokeni bilan boshqa sessiyaga yozuv qo'shish
        mumkin bo'lardi.
        """
        session = getattr(request, "exam_session", None)
        if session is not None:
            if public_id and session.public_id != public_id:
                raise SessionNotFound("Sessiya identifikatori tokenga mos emas")
            return session
        return recordings_service.session_without_token(
            public_id=public_id, device=getattr(request, "device", None)
        )


# --------------------------------------------------------------------------
# 7. Skrinshotlar
# --------------------------------------------------------------------------
class ScreenshotPresignView(SessionRequiredView):
    """
    Yuklash uchun presigned URL beradi.

    Client faylni TO'G'RIDAN-TO'G'RI MinIO/S3 ga yuboradi. 10 000 talaba
    uchun bu ~120 MB/s trafikni backend'dan butunlay olib tashlaydi.
    """

    throttle_classes = [ClientIngestThrottle]

    @extend_schema(request=PresignRequestSerializer, responses={200: None})
    def post(self, request):
        serializer = PresignRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        session = self.session

        if not settings.STORAGE["ENABLED"]:
            return Response(
                {"detail": "Object storage yoqilmagan", "storage_enabled": False},
                status=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

        uploads = []
        for _ in range(data["count"]):
            object_key = build_object_key(str(session.public_id), data["kind"])
            presigned = presign_put(object_key, data["content_type"])
            if presigned:
                uploads.append(presigned)

        return Response({"uploads": uploads})


class ScreenshotCommitView(SessionRequiredView):
    """Yuklash tugagach metadata'ni tasdiqlaydi (batch)."""

    throttle_classes = [ClientIngestThrottle]

    @extend_schema(request=ScreenshotCommitBatchSerializer, responses={202: None})
    def post(self, request):
        serializer = ScreenshotCommitBatchSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        session = self.session
        for item in serializer.validated_data["screenshots"]:
            ingest.push_screenshot_meta(
                session=session,
                object_key=item["object_key"],
                kind=item["kind"],
                sha256=item.get("sha256", ""),
                size_bytes=item["size_bytes"],
                width=item["width"],
                height=item["height"],
                captured_at=item["captured_at"],
                question_id=item.get("question_id") or "",
                question_number=item.get("question_number"),
            )
            if item["kind"] == ScreenshotMeta.Kind.SCREEN:
                _push_screenshot(
                    platform_push.schedule_s3_screenshot, session,
                    object_key=item["object_key"], captured_at=item["captured_at"],
                    question_id=item.get("question_id") or "",
                    question_number=item.get("question_number"),
                )
        return Response(
            {"accepted": len(serializer.validated_data["screenshots"])},
            status=status.HTTP_202_ACCEPTED,
        )


class ScreenshotUploadView(SessionRequiredView):
    """
    Skrinshotni TO'G'RIDAN-TO'G'RI backend'ga yuklaydi (fayl tizimi yo'li).

    Bu `presign/` + `commit/` juftligining muqobili, ularning o'rniga
    EMAS. Farqi arxitektura darajasida:

        presign  : binary MinIO'ga ketadi, backend faqat metadata ko'radi
        upload   : binary shu worker'dan o'tadi va diskka yoziladi

    Ya'ni bu endpoint yuklamani backend'ga qaytaradi. U obyekt storage'i
    yo'q o'rnatishlar uchun: bitta bino, ~500 client. Undan kattarog'ida
    presigned yo'lini yoqish kerak, aks holda gunicorn worker'lari
    fayl uzatish bilan band bo'lib qoladi.

    Fayl `multipart/form-data` da keladi. Django uni
    `FILE_UPLOAD_MAX_MEMORY_SIZE` gacha xotirada, undan kattasini
    vaqtinchalik faylda ushlaydi — ya'ni 5 MB chegara bilan RAM xavfsiz.
    """

    parser_classes = [MultiPartParser, FormParser]
    throttle_classes = [ClientIngestThrottle]

    @extend_schema(request=ScreenshotUploadSerializer, responses={201: None})
    def post(self, request):
        serializer = ScreenshotUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        screenshot = screenshot_service.screenshot_store(
            session=self.session,
            upload=serializer.validated_data["file"],
            captured_at=serializer.validated_data["captured_at"],
            question_id=serializer.validated_data.get("question_id") or "",
            question_number=serializer.validated_data.get("question_number"),
        )
        _push_screenshot(
            platform_push.schedule_fs_screenshot, screenshot, exam_id=self.session.exam_id
        )

        # `file_path` javobda YO'Q: u serverning ichki katalog
        # strukturasi va client uchun hech qanday ma'no bermaydi.
        return Response(
            {
                "id": screenshot.pk,
                "content_hash": screenshot.content_hash,
                "file_size": screenshot.file_size,
                "mime_type": screenshot.mime_type,
                "captured_at": screenshot.captured_at,
                "question_id": screenshot.question_id,
                "question_number": screenshot.question_number,
            },
            status=status.HTTP_201_CREATED,
        )


def _push_screenshot(schedule, *args, **kwargs) -> None:
    """Test platformasiga (`Exam.screenshot_url`, fonda) — yuklashni to'smaydi."""
    try:
        schedule(*args, **kwargs)
    except Exception:
        logger.warning("Skrinshot platformaga navbatga qo'yilmadi", exc_info=True)


# --------------------------------------------------------------------------
# 8. Heartbeat
# --------------------------------------------------------------------------
class PresenceView(ClientBaseView):
    """
    "Client shu mashinada ishlab turibdi" signali.

    NIMA UCHUN SESSIYA HEARTBEAT'I YETMAYDI. U faqat imtihon
    davomida yuboriladi, client esa kunning katta qismini SESSIYASIZ
    o'tkazadi: operator tizimga kirgan, kamera tekshiruvi bajarilgan
    va keyingi talabgor kutilmoqda. O'sha vaqtda hech kim
    `Computer.last_seen_at` ga tegmasdi va `refresh_device_status`
    120 soniyadan keyin mashinani OFFLINE deb belgilardi — panelda
    ishlab turgan mashina "o'chirilgan" bo'lib ko'rinardi.

    SESSIYA TALAB QILINMAYDI (`ClientBaseView`, `SessionRequiredView`
    emas) — aynan sessiyasiz holat uchun kerak.

    JAVOB YENGIL: server vaqti va qurilma holati. Client vaqtni
    o'zining soati bilan solishtiradi — mashinaning soati
    adashganini aniqlashning eng arzon yo'li.
    """

    throttle_classes = [ClientIngestThrottle]

    @extend_schema(request=PresenceSerializer, responses={200: None})
    def post(self, request):
        serializer = PresenceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        device = self.device
        computer = device.computer if device else None
        zone = computer.zone if computer else None
        self.check_source_ip(zone.pk if zone else None)

        device_services.touch_presence(
            device,
            staff=request.user,
            in_exam=serializer.validated_data.get("in_exam", False),
        )
        return Response(
            {
                "server_time": timezone.now(),
                "device_status": device.status if device else "",
                "computer": computer.inventory_code if computer else "",
            }
        )


class HeartbeatView(SessionRequiredView):
    """
    Faollik signali — DB'ga TEGMAYDI.

    10 000 talaba × 30s = 333 rps. Agar har biri `UPDATE exam_session`
    bo'lsa, bu 333 WAL yozuvi/sekund faqat "men tirikman" degani uchun.
    Redis'da bu amalda bepul; DB'ga Celery 10 soniyada bir marta batch
    bilan ko'chiradi.
    """

    throttle_classes = [ClientIngestThrottle]

    @extend_schema(request=HeartbeatSerializer, responses={200: None})
    def post(self, request):
        serializer = HeartbeatSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        session = self.session
        metrics = dict(serializer.validated_data)
        # Tasdiqlar Redis HOLATIGA yozilmaydi — ular buyruq navbatini tozalaydi.
        acks = metrics.pop("ack_commands", None) or []
        try:
            session_state.touch_heartbeat(session.pk, zone_id=session.zone_id, extra=metrics)
            hot = session_state.get_state(session.pk)
        except RedisError:
            # REDIS ISHLAMAYAPTI — tiriklik belgisi DB'ga to'g'ridan-to'g'ri.
            # Aks holda `last_heartbeat_at` uzilish davomida eskiradi va
            # Redis qaytgan zahoti (holat yo'qolgan, heartbeat hali
            # kelmagan) `close_stale_sessions` sog' sessiyalarni yopardi.
            # Bu qimmat yo'l (5000 x 30 s = ~170 UPDATE/s), lekin faqat
            # uzilish paytida. Ball DB'dagi oxirgi qiymatdan.
            ExamSession.objects.filter(pk=session.pk).update(last_heartbeat_at=timezone.now())
            hot = {"risk": session.risk_score}
        # IMTIHON DAVOMIDA ALOHIDA SIGNAL YUBORILMAYDI: heartbeat
        # baribir kelib turibdi va presence undan olinadi. Yozuv
        # daqiqada bir marta bo'ladi (`PRESENCE_DB_INTERVAL`), ya'ni
        # bu yerdagi qo'shimcha yuk sezilmaydi. Redis'siz ham ishlaydi.
        device_services.touch_presence(self.device, staff=request.user, in_exam=True)

        # Proktor buyruqlarining KAFOLAT yo'li: WebSocket uzilgan lahzada
        # yuborilgan ogohlantirish/davom ettirish shu yerda yetadi
        # (`services/commands.py`). Redis ishlamasa — bo'sh: heartbeat o'zi
        # to'xtamasligi kerak.
        try:
            pending = command_service.pending(session.pk, ack=acks)
        except RedisError:
            pending = []

        return Response(
            {
                "server_time": timezone.now(),
                "status": session.status,
                "risk_score": int(hot.get("risk", 0) or 0),
                # Client shu bayroqni ko'rib imtihonni yopadi.
                "should_stop": session.status in ExamSession.TERMINAL_STATUSES,
                # Tasdiqlanmagan buyruqlar (`id` bo'yicha, bir marta bajariladi).
                "commands": pending,
            }
        )


# --------------------------------------------------------------------------
# 9. Texnik muammo
# --------------------------------------------------------------------------
class TechnicalProblemReportView(SessionRequiredView):
    @extend_schema(request=TechnicalProblemReportSerializer, responses={201: None})
    def post(self, request):
        serializer = TechnicalProblemReportSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        session = self.session
        # Imtihon profili (`Setting.is_enable_check_tp`,
        # `technical_problem_limit`): client bandni yashiradi, lekin qaror
        # shu yerda — eski client va ikki marta bosish ham chetlab o'tmasin.
        rules = controls_services.get_client_config(session.exam).get("technical_problem") or {}
        if not rules.get("enabled", True):
            raise TechnicalProblemDisabled()
        limit = int(rules.get("limit") or 0)

        with transaction.atomic():
            # Sessiya qatori QULFLANADI: ikki parallel so'rov ikkalasi ham
            # "hali chegaraga yetmagan" sanog'ini ko'rib, chegaradan oshardi.
            # Holat ham QULF OSTIDAGI qiymatdan: autentifikatsiyadan keyin
            # proktor chetlashtirgan bo'lsa, eski nusxani `save()` qilish
            # `terminated` ni `technical_problem` ga qaytarardi.
            session.refresh_from_db(from_queryset=ExamSession.objects.select_for_update())
            if session.status in ExamSession.TERMINAL_STATUSES:
                raise SessionNotFound("Sessiya yakunlangan")
            used = TechnicalProblem.objects.filter(session=session).count()
            if limit and used >= limit:
                raise TechnicalProblemLimit(extra={"limit": limit, "used": used})
            problem = TechnicalProblem.objects.create(
                session=session,
                kind=serializer.validated_data["kind"],
                description=serializer.validated_data.get("description", ""),
                started_at=timezone.now(),
            )
            session.status = ExamSession.Status.TECHNICAL_PROBLEM
            session.save(update_fields=["status", "updated_at"])
        used += 1

        ingest.push_event(
            session_id=session.pk,
            zone_id=session.zone_id,
            type=ProctoringEvent.Type.CLIENT_ANOMALY,
            severity=ProctoringEvent.Severity.HIGH,
            occurred_at=timezone.now(),
            payload={"technical_problem_id": problem.pk, "kind": problem.kind},
        )
        return Response(
            {
                "id": problem.pk,
                "status": session.status,
                # `None` — cheklanmagan; client 0 da bandni yashiradi.
                "remaining": max(0, limit - used) if limit else None,
            },
            status=status.HTTP_201_CREATED,
        )


# --------------------------------------------------------------------------
# 10. Dasturdan chiqish
# --------------------------------------------------------------------------
class ExitVerifyView(ScopeDetailsThrottleMixin, APIView):
    """
    Dasturdan chiqishga ruxsat — IKKI xil parol qabul qilinadi.

    1. Xodimning O'Z paroli (JWT bo'lsa). Eng yaxshi holat: audit iziga
       ism yoziladi va parol shu odamning o'ziniki, ya'ni umumiy sir
       emas.
    2. Viloyatning chiqish paroli (`controls.ClientExitPassword`).
       Bu YAGONA yo'l dastur login sahifasida turganda: o'sha paytda
       hech qanday xodim tizimda yo'q, mashinani esa qonuniy yopish
       kerak bo'lishi mumkin (jihoz ko'chirilyapti, kun tugadi,
       login IP sababli rad etilgan).

    Shuning uchun endpoint AUTENTIFIKATSIYANI TALAB QILMAYDI. Bu
    bo'shliq emas: u hech narsa ochmaydi va hech qanday ma'lumot
    bermaydi — faqat "parol to'g'rimi" degan javobni qaytaradi va
    o'sha javob bilan client o'z oynasini yopadi. Brute-force'ga
    qarshi `ExitVerify*Throttle`, har bir urinish esa log'da.

    CHEGARA FAQAT XATO URINISHLARNI SANAYDI (`FailedAttemptThrottle`):
    to'g'ri parol byudjetni yemaydi (`_forgive`), mashina kalitida esa
    hisoblagichni tozalaydi. Ilgari har so'rov sanalardi — Ctrl+Q
    oynasidagi «orqaga qaytish» lar va bir-ikki xato bilan mashina
    ~40 daqiqaga yopilmay qolardi. 429 da `details.scope = "exit"` va
    haqiqiy `details.wait` — client operatorga aniq matn beradi.

    Qurilma `DeviceResolution` orqali ANIQLANMAYDI: u noma'lum yoki
    tasdiqlanmagan qurilmada istisno tashlaydi, holbuki aynan shunday
    mashinani yopish kerak bo'ladi. Qurilma bu yerda ixtiyoriy va
    faqat viloyatni aniqlashga yordam beradi.
    """

    authentication_classes = [JWTAuthentication]
    permission_classes: list = []
    throttle_classes = [
        ExitVerifyDeviceBurstThrottle, ExitVerifyDeviceThrottle, ExitVerifyThrottle,
    ]

    def _forgive(self, request) -> None:
        """
        Bu urinish xato emas — chegaralardan qaytarib olinadi.

        Xatosi YUTILADI: kesh (Redis) shu lahzada javob bermasa ham parol
        to'g'ri va operator chiqishi kerak; eng yomoni — bitta ortiqcha
        yozuv hisoblagichda qoladi.
        """
        for throttle in self.get_throttles():
            forgive = getattr(throttle, "forgive", None)
            if forgive is None:
                continue
            try:
                forgive(request, self)
            except Exception:  # noqa: BLE001 - kesh xatosi chiqishni to'smaydi
                logger.warning("Chiqish paroli chegarasini tozalab bo'lmadi", exc_info=True)

    @staticmethod
    def _device(request):
        """`X-Device-ID` -> `DeviceToken` yoki `None`. Istisno tashlamaydi."""
        device_id = request.META.get("HTTP_X_DEVICE_ID")
        if not device_id:
            return None
        from apps.devices.models import DeviceToken

        return (
            DeviceToken.objects.select_related(
                "computer", "computer__zone", "computer__zone__region"
            )
            .filter(device_id=device_id)
            .first()
        )

    @staticmethod
    def _region_id(device, ip_address: str):
        """Mashina viloyati — `devices.services.machine_region` (qoida bitta)."""
        region = device_services.machine_region(device, ip_address)
        return region.pk if region is not None else None

    @extend_schema(request=ExitVerifySerializer, responses={200: None})
    def post(self, request):
        serializer = ExitVerifySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        password = serializer.validated_data["password"]
        purpose = serializer.validated_data["purpose"]

        device = self._device(request)
        user = request.user if request.user.is_authenticated else None
        ip_address = client_ip(request)

        # 1. Xodimning o'z paroli — faqat O'Z viloyati mashinasida (login
        #    bilan bitta qoida). Boshqa viloyatda u kalit emas: JWT
        #    mashinaga bog'lanmagan, ya'ni boshqa joyda olingan token bilan
        #    begona viloyat mashinasini yopish mumkin bo'lardi. Unda
        #    mashina viloyatining chiqish paroli qoladi (2-qadam).
        staff_password_ok = user is not None and user.check_password(password)
        region_error = (
            device_services.operator_region_error(
                user, device=device, ip_address=ip_address, where="exit", log_soft=True
            )
            if staff_password_ok
            else None
        )
        if staff_password_ok and region_error is None:
            self._forgive(request)
            return self._allow(request, device, method="staff", user=user, purpose=purpose)

        # 2. Viloyatning chiqish paroli.
        region_id = self._region_id(device, ip_address)
        row = controls_services.verify_exit_password(password, region_id=region_id)
        if row is not None:
            self._forgive(request)
            return self._allow(
                request, device, method="region", user=user, region=row.region,
                purpose=purpose,
            )

        # Parol umuman sozlanmaganmi? Bu "noto'g'ri parol" EMAS va
        # client'ga shunday deb aytilsa, operator yo'q parolni
        # qidirib qolardi. Bundan ham yomoni: kiosk rejimida chiqishning
        # boshqa yo'li yo'q va mashina quvvatdan uzilmaguncha ochiq
        # qolardi. Shuning uchun alohida kod - client uni tasdiqlash
        # dialogiga aylantiradi.
        if not controls_services.has_exit_password(region_id=region_id):
            if user is None:
                # Xodim ham, viloyat paroli ham yo'q — tanlanadigan sir
                # umuman yo'q, client esa parolsiz tasdiqqa o'tadi. Bu
                # urinish sanalmaydi: aks holda sozlanmagan viloyatda bir
                # necha Ctrl+Q dan keyin tasdiq oynasi o'rniga 429 chiqardi.
                # Xodim kirgan bo'lsa SANALADI — u yerda javob xodim
                # parolini tekshirish yo'li bo'lib qolardi.
                self._forgive(request)
            logger.error(
                "Chiqish paroli SOZLANMAGAN (viloyat=%s). Administrator uni "
                "panelda yaratishi kerak - shungacha chiqish parolsiz ochiq.",
                region_id or "aniqlanmadi",
            )
            return Response(
                {
                    "success": False,
                    "data": None,
                    "error": {
                        "code": "exit_password_not_configured",
                        "message": "Bu viloyat uchun chiqish paroli sozlanmagan",
                        "details": {"region_id": region_id},
                    },
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        if region_error is not None:
            # Parol TO'G'RI, lekin hisob boshqa viloyatniki: "parol noto'g'ri"
            # deyilsa operator o'z parolini qayta-qayta terardi. Kim
            # ekanini JWT allaqachon aytgan — bu javob parol haqida yangi
            # narsa oshkor qilmaydi. Urinish chegaradan qaytariladi:
            # chegara parol TAXMINIGA qarshi, bu esa taxmin emas (xato
            # parol baribir sanaladi — bu tarmoqqa faqat to'g'ri parol
            # bilan tushiladi).
            self._forgive(request)
            if isinstance(region_error, OperatorRegionNotAssigned):
                raise ExitRegionMismatch(
                    "Hisobingizga viloyat biriktirilmagan. Bu kompyuterdan chiqish "
                    "uchun shu viloyatning chiqish parolini kiriting."
                )
            raise ExitRegionMismatch(extra=region_error.extra)

        logger.warning(
            "Chiqish paroli noto'g'ri: user=%s device=%s viloyat=%s",
            getattr(user, "username", "-"),
            getattr(device, "device_id", "-"),
            region_id or "aniqlanmadi",
        )
        return Response(
            {
                "success": False,
                "data": None,
                "error": {
                    "code": "exit_password_invalid",
                    "message": "Parol noto'g'ri",
                    "details": None,
                },
            },
            status=status.HTTP_403_FORBIDDEN,
        )

    @staticmethod
    def _allow(request, device, *, method: str, user=None, region=None, purpose="exit"):
        """
        Ruxsat berildi — audit iziga QAYSI kalit ishlatilgani yoziladi.

        `purpose="back"` — Ctrl+Q oynasidan oldingi sahifaga qaytish:
        parol bir xil talab qilinadi, lekin auditda alohida amal
        (`client_back`) — dastur yopilmagan.
        """
        record_audit(
            actor=user,
            action="client_back" if purpose == "back" else "client_exit",
            object_type="DeviceToken",
            object_id=getattr(device, "pk", None),
            meta={
                "device_id": getattr(device, "device_id", ""),
                # Xodim paroli bilan chiqish va viloyat paroli bilan
                # chiqish HAR XIL hodisa: birinchisida kim chiqqani
                # ma'lum, ikkinchisida esa faqat qaysi viloyatning
                # kaliti ishlatilgani.
                "method": method,
                "region": getattr(region, "name", ""),
            },
            request=request,
        )
        logger.info(
            "%s ruxsat berildi (%s): user=%s device=%s",
            "Orqaga qaytishga" if purpose == "back" else "Chiqishga",
            method,
            getattr(user, "username", "-"),
            getattr(device, "device_id", "-"),
        )
        return Response({"detail": "Chiqishga ruxsat", "method": method})


# --------------------------------------------------------------------------
# 11. Sessiyani yakunlash
# --------------------------------------------------------------------------
class SessionFinishView(SessionRequiredView):
    @extend_schema(request=SessionFinishSerializer, responses={200: None})
    def post(self, request):
        serializer = SessionFinishSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        session = session_service.finish_session(
            self.session,
            reason=serializer.validated_data.get("reason", ""),
            completed=serializer.validated_data.get("completed", False),
        )
        if session.computer_id:
            device_services.mark_online(session.computer)

        released = (session.meta or {}).get("seat_release")
        if released:
            # Bron panel orqali bo'shatilganda ham audit yoziladi
            # (`ComputerBookingViewSet.release`) — bu yerda ham xuddi
            # shunday: joy egasining almashishi izsiz qolmasligi kerak.
            record_audit(
                actor=request.user,
                action="update",
                object_type="ComputerBooking",
                object_id=released.get("booking_id"),
                meta={
                    "action": "release",
                    "by": "session_finish",
                    "pinfl": mask_pinfl(session.pinfl),
                    "session": str(session.public_id),
                    "schedule": session.schedule_id,
                },
                request=request,
            )

        return Response(
            {
                "status": session.status,
                "finished_at": session.finished_at,
                "duration_seconds": session.duration_seconds,
                # Client operatorga "joy bo'shadi — keyingi talabgor"
                # deydi; `false` — bron yo'q edi yoki bo'shatilmadi.
                "seat_released": bool(released),
                "seat": released.get("seat") if released else None,
            }
        )


class SessionStateView(SessionRequiredView):
    """Client qayta ulanganda holatni tiklash uchun."""

    def get(self, request):
        session = self.session
        hot = session_state.get_state(session.pk)
        return Response(
            {
                "public_id": str(session.public_id),
                "status": session.status,
                "started_at": session.started_at,
                # Pasayish bilan — panel va bayonnoma bilan bir xil qiymat.
                "risk_score": risk_service.current_for_session(
                    session, hot, fallback=session.risk_score
                ),
                "face_fail_count": int(hot.get("face_fails", 0) or 0),
                "config": controls_services.get_client_config(session.exam),
                "should_stop": session.status in ExamSession.TERMINAL_STATUSES,
            }
        )
