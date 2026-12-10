from django.db.models import Count, F, OuterRef, Q, Subquery, Sum
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.permissions import SAFE_METHODS, IsAuthenticated
from rest_framework.response import Response

from apps.common.mixins import (
    AuditLogMixin,
    BulkSelectionMixin,
    PermissionRequiredMixin,
    SoftDeleteRestoreMixin,
)
from apps.common.exceptions import SeatUnavailable
from apps.common.permissions import HasRolePermission
from apps.common.utils.crypto import mask_pinfl
from apps.exams import bookings
from apps.exams.api.v1.serializers import (
    BookingAssignSerializer,
    BookingBulkAssignSerializer,
    BookingBulkReleaseSerializer,
    BookingGenerateSerializer,
    ComputerBookingSerializer,
    ExamScheduleSerializer,
    ExamSerializer,
    ExamTypeSerializer,
    SessionComputersSerializer,
)
from apps.exams.models import ComputerBooking, Exam, ExamSchedule, ExamType
from apps.proctoring.services.audit import record_audit


class ExamTypeViewSet(
    PermissionRequiredMixin, AuditLogMixin, SoftDeleteRestoreMixin, viewsets.ModelViewSet
):
    """
    Imtihon turlari ma'lumotnomasi.

    Alohida ruxsat kiritilmadi — tur imtihon domenining bir qismi, ya'ni
    `exams.view` / `exams.manage` bilan boshqariladi. Aks holda rol
    matritsasiga hech qanday yangi qaror bermaydigan yana ikkita kalit
    qo'shilardi.
    """

    queryset = (
        ExamType.objects
        # Turga bog'langan imtihonlar soni — o'chirishdan oldin
        # "bu tur ishlatilyaptimi" degan savolga javob beradi. Yumshoq
        # o'chirilgan imtihonlar hisobga olinmaydi.
        .annotate(
            exams_count=Count(
                "exams", filter=Q(exams__deleted_at__isnull=True), distinct=True
            )
        )
        .order_by("name")  # annotate() Meta.ordering ni bekor qiladi
    )
    serializer_class = ExamTypeSerializer
    permission_classes = [IsAuthenticated, HasRolePermission]
    required_permission = "exams.manage"
    required_read_permission = "exams.view"
    audit_object_type = "ExamType"
    # Imtihon barcha viloyatlar uchun bitta yozuv (`RepublicLevelWrite`).
    republic_write_only = True
    filterset_fields = ["is_active"]
    search_fields = ["name", "key"]
    ordering_fields = ["name", "created_at"]

    def get_queryset(self):
        return self.apply_deleted_filter(super().get_queryset())


class ExamViewSet(
    PermissionRequiredMixin, AuditLogMixin, SoftDeleteRestoreMixin, viewsets.ModelViewSet
):
    queryset = (
        Exam.objects
        .select_related("setting", "exam_type", "offer")
        .annotate(sessions_count=Count("sessions", distinct=True))
        .order_by("name")  # annotate() Meta.ordering ni bekor qiladi
    )
    serializer_class = ExamSerializer
    permission_classes = [IsAuthenticated, HasRolePermission]
    required_permission = "exams.manage"
    required_read_permission = "exams.view"
    audit_object_type = "Exam"
    # Imtihon barcha viloyatlar uchun bitta yozuv (`RepublicLevelWrite`).
    republic_write_only = True
    filterset_fields = ["is_active", "setting", "exam_type", "offer"]
    # Tur nomi bo'yicha ham qidiriladi: ro'yxatda ustun sifatida
    # ko'rinib turgan qiymat qidiruvga tushmasligi kutilmagan xulq.
    search_fields = ["name", "key", "external_code", "exam_type__name"]
    ordering_fields = ["name", "created_at"]

    def get_queryset(self):
        return self.apply_deleted_filter(super().get_queryset())


class ExamScheduleViewSet(
    PermissionRequiredMixin, AuditLogMixin, SoftDeleteRestoreMixin, viewsets.ModelViewSet
):
    queryset = (
        ExamSchedule.objects
        .select_related("exam", "zone", "zone__region")
    )
    serializer_class = ExamScheduleSerializer
    permission_classes = [IsAuthenticated, HasRolePermission]
    required_permission = "exams.manage"
    required_read_permission = "exams.view"
    audit_object_type = "ExamSchedule"
    filterset_fields = ["exam", "zone", "zone__region", "exam_date", "is_active"]
    ordering_fields = ["exam_date", "starts_at"]

    def get_queryset(self):
        queryset = self.apply_deleted_filter(super().get_queryset())
        user = self.request.user
        if user.is_region_scoped:
            region = Q(zone__region_id=user.region_id)
            # UMUMIY sessiya (`zone=NULL`) viloyat binolariga HAM amal
            # qiladi va viloyat administratori uni KO'RISHI kerak — aks
            # holda u o'z kompyuterlariga bron qila olmasdi (sessiya
            # tanlash ro'yxatida umuman chiqmasdi). O'zgartirish esa
            # faqat respublika darajasida: bitta viloyat hamma uchun
            # vaqtni surib qo'ymasligi kerak.
            if self.request.method in SAFE_METHODS:
                region |= Q(zone__isnull=True)
            queryset = queryset.filter(region)
        return queryset

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        """
        Tiklash serializer'dan o'tmaydi — kesishma tekshiruvi shu yerda ham
        (`exams/schedules.py`): o'chirilgan seans o'rniga yangisi tuzilgan
        bo'lsa, eskisini qaytarish ikki ochiq oyna berardi.
        """
        from apps.exams import schedules

        self._include_deleted_override = True
        try:
            instance = self.get_object()
        finally:
            self._include_deleted_override = False
        other = schedules.overlap_of(instance) if instance.deleted_at is not None else None
        if other is not None:
            raise ValidationError({"starts_at": schedules.overlap_message(
                other, starts_at=instance.starts_at, ends_at=instance.ends_at,
                lead_minutes=instance.checkin_lead_minutes,
            )})
        return super().restore(request, pk)


class ComputerBookingViewSet(
    PermissionRequiredMixin, AuditLogMixin, BulkSelectionMixin, viewsets.ModelViewSet
):
    """
    Kompyuter bronlari — panel va tashqi tizim uchun BITTA yuza.

    Tashqi tizim (talabgorlarni taqsimlovchi) oddiy xodim kabi JWT bilan
    kiradi va unga faqat `bookings.manage` beriladi: alohida
    integratsiya kaliti ikkinchi autentifikatsiya yuzasini ochardi va
    uning amallari auditda "kim" siz qolardi.

    Mantiq `apps.exams.bookings` da — view faqat doirani (viloyat) va
    auditni qo'shadi.
    """

    serializer_class = ComputerBookingSerializer
    permission_classes = [IsAuthenticated, HasRolePermission]
    required_permission = "bookings.manage"
    required_read_permission = "bookings.view"
    audit_object_type = "ComputerBooking"
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]
    filterset_fields = [
        "schedule", "is_active", "is_booked", "pinfl",
        "computer", "computer__zone", "computer__zone__region",
    ]
    search_fields = ["pinfl", "computer__number", "computer__inventory_code"]
    ordering_fields = ["computer__number", "booked_at", "updated_at"]

    def get_queryset(self):
        from apps.proctoring.models import ExamSession

        # Talabgor KELDIMI — eng oxirgi urinishining holati. Subquery:
        # 500 qatorli sahifa uchun 500 ta alohida so'rov bo'lmasligi kerak.
        latest_session = (
            ExamSession.objects.filter(
                schedule_id=OuterRef("schedule_id"), pinfl=OuterRef("pinfl")
            )
            .order_by("-created_at")
            .values("status")[:1]
        )
        queryset = (
            ComputerBooking.objects
            .select_related("schedule__exam", "computer__zone__region", "booked_by")
            .annotate(session_status=Subquery(latest_session))
            .order_by(
                "computer__zone__region__name",
                "computer__zone__name",
                F("computer__number").asc(nulls_last=True),
                "computer__inventory_code",
            )
        )
        user = self.request.user
        if user.is_region_scoped:
            queryset = queryset.filter(computer__zone__region_id=user.region_id)
        # «Yakunlagan, lekin band»: talabgorning oxirgi urinishi yakunlangan
        # (dasturdan chiqish, aloqa uzilishi — `expired`), joy esa band
        # qolgan. Panel ularni shu filtr bilan topib, ommaviy bo'shatadi.
        # `get_queryset` da (filterset'da emas): annotatsiyaga tayanadi va
        # ommaviy amalning "filtrga mos hammasi" (`bulk_queryset`) ham
        # aynan shu qatorlarni oladi.
        if self.request.query_params.get("session_ended") in ("1", "true", "True"):
            queryset = queryset.filter(
                is_booked=True, session_status__in=ExamSession.TERMINAL_STATUSES
            )
        return queryset

    # ------------------------------------------------------------------
    def _region_id(self):
        user = self.request.user
        return user.region_id if user.is_region_scoped else None

    def _check_schedule(self, schedule: ExamSchedule) -> None:
        """
        Viloyat administratori faqat O'Z viloyatidagi yoki umumiy
        (`zone=NULL`) sessiyada ishlay oladi. Umumiy sessiyada u baribir
        faqat o'z kompyuterlarini ko'radi (`bookings.schedule_computers`).
        """
        region_id = self._region_id()
        if region_id and schedule.zone_id and schedule.zone.region_id != region_id:
            raise NotFound("Test sessiyasi topilmadi")

    def perform_create(self, serializer):
        self._check_schedule(serializer.validated_data["schedule"])
        return super().perform_create(serializer)

    def perform_update(self, serializer):
        """Yagona yoziladigan maydon — `is_active` (ishchi / buzilgan)."""
        previous = serializer.instance.is_active
        instance = serializer.save()
        if previous != instance.is_active:
            self.log_audit(
                "update", instance,
                {
                    "action": "working" if instance.is_active else "broken",
                    "computer": instance.computer_id,
                    "schedule": instance.schedule_id,
                },
            )
        return instance

    def perform_destroy(self, instance):
        # Band joyni o'chirish talabgorni JIMGINA joysiz qoldirardi va u
        # imtihon kuni `seat_not_booked` bilan qaytarilardi.
        if instance.is_booked:
            raise SeatUnavailable("Band joyni o'chirib bo'lmaydi — avval bo'shating")
        self.log_audit(
            "delete", instance,
            {"computer": instance.computer_id, "schedule": instance.schedule_id},
        )
        instance.delete()

    def _row(self, booking) -> dict:
        """Amaldan keyingi qator — annotatsiyalar bilan (ro'yxatdagi shakl)."""
        return self.get_serializer(self.get_queryset().get(pk=booking.pk)).data

    # ------------------------------------------------------------------
    @extend_schema(request=BookingGenerateSerializer, responses={200: None})
    @action(detail=False, methods=["post"])
    def generate(self, request):
        """
        Sessiya doirasidagi barcha kompyuterlar uchun joy yaratadi.

        Umumiy sessiya — barcha viloyatlarning barcha binolari (viloyat
        administratori uchun — faqat o'z viloyati). Takroriy chaqiruv
        faqat yangi qo'shilgan kompyuterlarni qo'shadi.
        """
        serializer = BookingGenerateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        schedule = serializer.validated_data["schedule"]
        self._check_schedule(schedule)
        result = bookings.generate_seats(
            schedule,
            region_id=self._region_id(),
            zone_id=serializer.validated_data.get("zone"),
        )
        if result["created"]:
            record_audit(
                actor=request.user, action="create", object_type="ExamSchedule",
                object_id=schedule.pk, meta={"action": "generate_seats", **result},
                request=request,
            )
        return Response(result)

    @extend_schema(request=BookingAssignSerializer, responses={200: ComputerBookingSerializer})
    @action(detail=False, methods=["post"])
    def assign(self, request):
        """
        Talabgorni biriktiradi yoki KO'CHIRADI.

        Javob — yangi joy qatori va `moved_from` (oldingi kompyuter ID,
        ko'chirilmagan bo'lsa `null`).
        """
        serializer = BookingAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        schedule = data["schedule"]
        self._check_schedule(schedule)
        booking, previous = bookings.assign(
            schedule,
            data["pinfl"],
            computer=data.get("computer"),
            zone_id=data.get("zone"),
            region_id=self._region_id(),
            user=request.user,
        )
        moved = previous is not None and previous != booking.computer_id
        # Takroriy so'rov (talabgor allaqachon shu joyda) auditga
        # tushmaydi: tashqi tizim qayta yuborganda jurnal to'lmasin.
        if previous != booking.computer_id:
            self.log_audit(
                "update", booking,
                {
                    "action": "move" if moved else "assign",
                    "pinfl": mask_pinfl(booking.pinfl),
                    "computer": booking.computer_id,
                    "computer_from": previous if moved else None,
                    "schedule": schedule.pk,
                },
            )
        return Response({**self._row(booking), "moved_from": previous if moved else None})

    @extend_schema(request=BookingBulkAssignSerializer, responses={200: None})
    @action(detail=False, methods=["post"], url_path="bulk-assign")
    def bulk_assign(self, request):
        """
        Ko'p talabgorni biriktiradi (tashqi tizim uchun).

        Har qator alohida: xato bo'lganlar `ok: false` va sabab bilan
        qaytadi, qolganlari biriktiriladi. Audit bitta yozuv — 500 ta
        alohida yozuv jurnalni o'qib bo'lmas holga keltirardi.
        """
        serializer = BookingBulkAssignSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        schedule = serializer.validated_data["schedule"]
        self._check_schedule(schedule)
        results = bookings.bulk_assign(
            schedule,
            serializer.validated_data["items"],
            region_id=self._region_id(),
            user=request.user,
        )
        assigned = sum(1 for item in results if item["ok"])
        failed = len(results) - assigned
        record_audit(
            actor=request.user, action="update", object_type="ExamSchedule",
            object_id=schedule.pk,
            meta={"action": "bulk_assign", "assigned": assigned, "failed": failed},
            request=request,
        )
        return Response({"assigned": assigned, "failed": failed, "results": results})

    @extend_schema(request=None, responses={200: ComputerBookingSerializer})
    @action(detail=True, methods=["post"])
    def release(self, request, pk=None):
        """
        Joyni bo'shatadi (talabgor biriktiruvi olib tashlanadi).

        Talabgor imtihonni yakunlagan bo'lsa bo'shatish YAKUN sifatida
        qayd etiladi (`bookings._release_locked`) — auditda `finished`.
        """
        booking = self.get_object()
        if booking.is_booked:
            pinfl = booking.pinfl
            finished_before = booking.finished_count
            bookings.release(booking, user=request.user)
            if not booking.is_booked:
                self.log_audit(
                    "update", booking,
                    {
                        "action": "release",
                        "pinfl": mask_pinfl(pinfl),
                        "computer": booking.computer_id,
                        "schedule": booking.schedule_id,
                        "finished": booking.finished_count > finished_before,
                    },
                )
        return Response(self._row(booking))

    @extend_schema(request=BookingBulkReleaseSerializer, responses={200: None})
    @action(detail=False, methods=["post"], url_path="bulk-release")
    def bulk_release(self, request):
        """
        Tanlangan joylarni bo'shatadi: `{"schedule", "ids": [...]}` yoki
        `{"schedule", "all": true}` + ro'yxat query parametrlari.

        Asosiy holat — talabgor imtihonni YAKUNLAGAN, lekin joy band
        qolgan (dasturdan chiqish, aloqa uzilishi): ular yakun sifatida
        qayd etiladi (`finished`). Imtihondagi talabgorning joyi
        bo'shatilmaydi — `skipped` da sabab bilan (yagona yo'l — sessiya).

        `schedule` MAJBURIY va tanlov unga qisqartiriladi: "filtrga mos
        hammasi" seans filtrisiz kelsa BARCHA sessiyalarning bronlari
        bo'shab ketardi. Viloyat chegarasi — `bulk_queryset`
        (`get_queryset`) da, begona viloyatning ID'si jimgina tushadi.
        Audit — BITTA yozuv (bo'shatilgan kompyuterlar bilan).
        """
        serializer = BookingBulkReleaseSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        schedule = serializer.validated_data["schedule"]
        self._check_schedule(schedule)
        ids = list(
            self.bulk_queryset()
            .filter(schedule=schedule, is_booked=True)
            .order_by("pk")
            .values_list("pk", flat=True)[: bookings.BULK_RELEASE_LIMIT + 1]
        )
        if len(ids) > bookings.BULK_RELEASE_LIMIT:
            raise ValidationError({"ids": [
                "Bir martada ko'pi bilan {} ta joy — bino yoki viloyat bo'yicha "
                "toraytiring".format(bookings.BULK_RELEASE_LIMIT)
            ]})
        result = bookings.bulk_release(schedule, ids, user=request.user)
        if result["released"]:
            record_audit(
                actor=request.user, action="update", object_type="ExamSchedule",
                object_id=schedule.pk,
                meta={
                    "action": "bulk_release",
                    "released": result["released"],
                    "finished": result["finished"],
                    "skipped": len(result["skipped"]),
                    "computers": result["computers"][:1000],
                },
                request=request,
            )
        return Response({
            "released": result["released"],
            "finished": result["finished"],
            "skipped": result["skipped"],
        })

    @action(detail=False, methods=["get"])
    def stats(self, request):
        """
        Sessiya bo'yicha sonlar: jami, band, bo'sh, buzilgan.

        "Bo'sh" — ishchi VA band emas, ya'ni talabgor qo'yish mumkin
        bo'lgan joylar. Buzilgan joy band bo'lsa ham "buzilgan" da
        sanaladi — `broken_booked` aynan ko'chirishni kutayotgan
        talabgorlar va panel ular uchun alohida ogohlantirish beradi.
        """
        from apps.proctoring.models import ExamSession

        queryset = self.filter_queryset(self.get_queryset())
        counts = queryset.aggregate(
            total=Count("id"),
            booked=Count("id", filter=Q(is_booked=True)),
            free=Count("id", filter=Q(is_booked=False, is_active=True)),
            broken=Count("id", filter=Q(is_active=False)),
            broken_booked=Count("id", filter=Q(is_active=False, is_booked=True)),
            # Talabgor imtihonni yakunlagan, joy esa band qolgan (dasturdan
            # chiqish, `expired`) — panel ularni ommaviy bo'shatishni taklif
            # qiladi. Annotatsiya (`session_status`) ichida — alohida so'rov yo'q.
            ended_booked=Count(
                "id",
                filter=Q(is_booked=True, session_status__in=ExamSession.TERMINAL_STATUSES),
            ),
            # Joy bir sessiyada bir necha talabgorga xizmat qiladi —
            # "nechta talabgor yakunladi" joylar sonidan mustaqil savol.
            finished=Sum("finished_count"),
        )
        counts["finished"] = counts["finished"] or 0
        return Response(counts)

    # ------------------------------------------------------------------
    # Joylar xaritasi (panel: "vagonlar" va "o'rindiqlar")
    # ------------------------------------------------------------------
    def _schedule_param(self, request) -> ExamSchedule:
        """`?schedule=` — majburiy va doira tekshiruvidan o'tgan."""
        raw = request.query_params.get("schedule")
        if not raw or not str(raw).isdigit():
            raise ValidationError({"schedule": "Test sessiyasi tanlanmagan"})
        schedule = (
            ExamSchedule.objects.alive().select_related("zone").filter(pk=int(raw)).first()
        )
        if schedule is None:
            raise NotFound("Test sessiyasi topilmadi")
        self._check_schedule(schedule)
        return schedule

    @action(detail=False, methods=["get"])
    def zones(self, request):
        """
        Sessiyadagi BINOLAR va har birining sonlari (xaritaning "vagonlari").

        Bitta so'rov, GROUP BY: umumiy sessiyada yuzlab bino bo'ladi va
        ularning har biri uchun alohida `stats/` so'rovi panelni
        sekinlashtirardi. Viloyat foydalanuvchisi faqat o'z binolarini
        oladi — `get_queryset()` dagi chegara shu yerda ham amal qiladi.
        """
        schedule = self._schedule_param(request)
        rows = (
            self.get_queryset()
            .filter(schedule=schedule)
            .order_by()
            .values(
                "computer__zone_id", "computer__zone__name", "computer__zone__number",
                "computer__zone__region_id", "computer__zone__region__name",
                "computer__zone__region__dtm_id",
            )
            .annotate(
                total=Count("id"),
                booked=Count("id", filter=Q(is_booked=True)),
                free=Count("id", filter=Q(is_booked=False, is_active=True)),
                broken=Count("id", filter=Q(is_active=False)),
                broken_booked=Count("id", filter=Q(is_active=False, is_booked=True)),
            )
            # Viloyatlar DTM ID tartibida — panel ularni shu tartibda
            # ko'rsatadi (rasmiy tartib; nom bo'yicha saralash "Andijon"
            # ni "Qoraqalpog'iston" dan oldinga qo'yardi).
            .order_by("computer__zone__region__dtm_id", "computer__zone__number", "computer__zone__name")
        )
        return Response({
            "results": [
                {
                    "zone": row["computer__zone_id"],
                    "zone_name": row["computer__zone__name"],
                    "zone_number": row["computer__zone__number"],
                    "region": row["computer__zone__region_id"],
                    "region_name": row["computer__zone__region__name"] or "",
                    "region_dtm_id": row["computer__zone__region__dtm_id"],
                    "total": row["total"],
                    "booked": row["booked"],
                    "free": row["free"],
                    "broken": row["broken"],
                    "broken_booked": row["broken_booked"],
                }
                for row in rows
            ]
        })

    @action(detail=False, methods=["get", "post"], url_path="zone-computers")
    def zone_computers(self, request):
        """
        Bino kompyuterlari va sessiyadagi holati (GET) / qo'lda tuzish (POST).

        «Kompyuterlarni biriktirish» oynasi: chapda binoning sessiyaga
        hali kiritilmagan ishchi kompyuterlari, o'ngda kiritilganlari.
        POST — `{"schedule", "zone", "add": [...], "remove": [...]}`;
        bajarilmaganlari sababi bilan `skipped` da (band, ishlatilgan,
        imtihonda — `bookings._seat_lock`). Audit bitta yozuv.
        """
        if request.method == "GET":
            schedule = self._schedule_param(request)
            zone = request.query_params.get("zone")
            if not zone or not str(zone).isdigit():
                raise ValidationError({"zone": "Bino tanlanmagan"})
            return Response(
                bookings.zone_computers(schedule, int(zone), region_id=self._region_id())
            )

        serializer = SessionComputersSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        schedule = data["schedule"]
        self._check_schedule(schedule)
        result = bookings.update_session_computers(
            schedule, data["zone"], add=data["add"], remove=data["remove"],
            region_id=self._region_id(),
        )
        if result["added"] or result["removed"]:
            record_audit(
                actor=request.user, action="update", object_type="ExamSchedule",
                object_id=schedule.pk,
                meta={
                    "action": "session_computers", "zone": data["zone"],
                    "added": result["added"], "removed": result["removed"],
                    "skipped": len(result["skipped"]),
                },
                request=request,
            )
        return Response(result)

    #: Bitta binoda bundan ko'p joy — o'rnatish xatosi (bino emas, butun
    #: viloyat bitta zonaga yozilgan). Xarita baribir chiziladi, lekin
    #: cheksiz javob serverni ham, brauzerni ham to'xtatardi.
    SEATS_LIMIT = 2000

    @action(detail=False, methods=["get"])
    def seats(self, request):
        """
        Bitta binoning BARCHA joylari — xaritaning "o'rindiqlari".

        Sahifalanmaydi: xarita butun zalni bir vaqtda ko'rsatadi va 25
        tadan bo'lingan zal ma'nosiz. Ro'yxat bilan bir xil qator shakli
        (`ComputerBookingSerializer`) — panel ikkala ko'rinishda bitta
        komponentlarni ishlatadi.
        """
        schedule = self._schedule_param(request)
        zone = request.query_params.get("zone")
        if not zone or not str(zone).isdigit():
            raise ValidationError({"zone": "Bino tanlanmagan"})
        queryset = self.get_queryset().filter(schedule=schedule, computer__zone_id=int(zone))
        rows = list(queryset[: self.SEATS_LIMIT + 1])
        return Response({
            "truncated": len(rows) > self.SEATS_LIMIT,
            "results": self.get_serializer(rows[: self.SEATS_LIMIT], many=True).data,
        })
