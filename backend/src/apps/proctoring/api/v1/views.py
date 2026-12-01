"""Admin / proktor uchun monitoring API."""

import logging

from django.utils import timezone
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.common.exceptions import ScreenshotNotFound
from apps.common.mixins import AuditLogMixin, PermissionRequiredMixin
from apps.common.pagination import (
    AuditCursorPagination,
    EventCursorPagination,
    ScreenshotCursorPagination,
    SessionCursorPagination,
)
from apps.common.permissions import (
    HasPanelAccess,
    HasRegionAssignment,
    HasRolePermission,
    RegionScopedPermission,
    scope_region_id,
)
from apps.proctoring import selectors
from apps.proctoring.api.v1.serializers import (
    EvidenceArtifactSerializer,
    AuditLogSerializer,
    FaceVerificationLogSerializer,
    ProctoringEventSerializer,
    ProctoringScreenshotSerializer,
    ScreenshotMetaSerializer,
    SessionDetailSerializer,
    SessionHistorySerializer,
    SessionListSerializer,
    SessionTerminateSerializer,
    SessionWarnSerializer,
    TechnicalProblemResolveSerializer,
    TechnicalProblemSerializer,
)
from apps.proctoring.models import ExamSession, ProctoringEvent, TechnicalProblem
from apps.proctoring.services import evidence as evidence_service
from apps.proctoring.services import face_images as face_images_service
from apps.proctoring.services import screenshots as screenshot_service
from apps.proctoring.services import session as session_service
from apps.proctoring.services.audit import record_audit
from apps.proctoring.services.realtime import send_client_command

#: `sessions/live-events/`: qancha orqaga to'ldiriladi (soniya). Fondagi
#: tab'da brauzer taymerlarni sekinlashtiradi va uzilish shu tartibda
#: cho'ziladi; undan eski hodisalar sessiya tafsilotida.
LIVE_EVENTS_BACKFILL_MAX_S = 1800
#: Bitta to'ldirishdagi hodisalar — panel lentasi sig'imi (`maxEvents`).
LIVE_EVENTS_LIMIT = 200
#: Binolar soni — WebSocket obunasi bilan bir xil (`consumers._MAX_ZONES`).
LIVE_EVENTS_MAX_ZONES = 50
#: `sessions/{id}/events/?type=` — bir so'rovdagi turlar chegarasi
#: (`ProctoringEvent.Type` dan ko'p bo'lmaydi; begona ro'yxat SQL'ni shishirmasin).
EVENT_TYPE_FILTER_MAX = 64


def _event_types_param(request) -> list[str]:
    """
    `type` filtri: `?type=a&type=b` va `?type=a,b` — ikkalasi.

    Panel (axios) ro'yxatni vergul bilan yuboradi: standart `type[]=a`
    shaklini DRF `getlist("type")` o'qimaydi. Noma'lum tur TASHLANADI
    (eski panel / yangi server) — 400 emas, chunki filtr baribir faqat
    mavjud turlarga tegadi.
    """
    known = set(ProctoringEvent.Type.values)
    types: list[str] = []
    for raw in request.query_params.getlist("type"):
        for part in str(raw).split(","):
            part = part.strip()
            if part in known and part not in types:
                types.append(part)
    return types[:EVENT_TYPE_FILTER_MAX]

logger = logging.getLogger(__name__)


class ExamSessionViewSet(PermissionRequiredMixin, viewsets.ReadOnlyModelViewSet):
    """
    Sessiyalar — faqat o'qish uchun.

    Sessiya API orqali yaratilmaydi/o'chirilmaydi: uni faqat client oqimi
    yaratadi va faqat servis qatlami yakunlaydi. Bu holat mashinasini
    tasodifiy buzilishdan himoya qiladi.
    """

    permission_classes = [IsAuthenticated, HasRolePermission, RegionScopedPermission]
    required_permission = "sessions.terminate"
    required_read_permission = "sessions.view"
    # Ogohlantirish va chetlashtirish — IKKI alohida qaror: Proktor
    # matritsasida ikkalasi bor, lekin faqat ogohlantira oladigan rol
    # (masalan navbatchi kuzatuvchi) `sessions.terminate` siz ham
    # ishlashi kerak.
    action_permissions = {"warn": "sessions.warn", "terminate": "sessions.terminate"}
    pagination_class = SessionCursorPagination

    filterset_fields = [
        "status", "exam", "zone", "zone__region", "exam_date", "computer", "pinfl",
    ]
    search_fields = ["ip_address", "mac_address", "machine_uuid", "pinfl", "last_name", "first_name"]
    ordering_fields = ["risk_score", "started_at", "created_at", "last_heartbeat_at"]

    def get_serializer_class(self):
        return SessionListSerializer if self.action == "list" else SessionDetailSerializer

    def get_queryset(self):
        queryset = selectors.sessions_base()
        user = self.request.user
        if user.is_region_scoped:
            queryset = queryset.filter(zone__region_id=user.region_id)
        if self.action == "retrieve":
            # FAQAT TAFSILOTDA. Ro'yxatda sessiyalar yuzlab bo'ladi
            # va har biriga yozuvlarni tortish `prefetch` ni foydali
            # qiluvchi N+1 dan ham qimmatroq so'rovga aylanardi -
            # ro'yxat ularni ko'rsatmaydi ham.
            queryset = queryset.prefetch_related("local_recordings")
        return queryset.order_by("-created_at")

    @extend_schema(responses=SessionListSerializer(many=True))
    @action(detail=False, methods=["get"])
    def live(self, request):
        """
        Jonli monitoring — faqat faol sessiyalar, xavf bo'yicha tartiblangan.

        Proktor jismonan 20-30 tadan ko'pini kuzata olmaydi, shuning uchun
        standart limit kichik. Bu WebSocket fan-out'ini ham kamaytiradi.
        """
        user = request.user

        # Viloyat: foydalanuvchi o'z viloyatiga biriktirilgan bo'lsa,
        # so'rovdagi qiymat E'TIBORGA OLINMAYDI — aks holda filtr
        # maydoni hudud chegarasini chetlab o'tish vositasiga aylanadi.
        # Viloyatni faqat respublika darajasidagi ko'ruvchi tanlaydi
        # (superuser YOKI `Role.is_global` — ilgari faqat superuser edi
        # va Administrator roli o'z viloyatiga qamalib qolardi).
        region_id = scope_region_id(user)
        if region_id is None:
            region_id = request.query_params.get("region") or None

        queryset = selectors.sessions_for_monitoring(
            region_id=region_id,
            zone_id=request.query_params.get("zone"),
            exam_id=request.query_params.get("exam"),
            exam_date=request.query_params.get("date") or None,
        )

        limit = min(int(request.query_params.get("limit", 50)), 200)
        sessions = list(queryset[:limit])

        # Redis'dagi issiq holatni bitta round-trip'da olamiz.
        from apps.proctoring.services import state as session_state

        hot_states = session_state.get_states([item.pk for item in sessions])

        # Ball PASAYISH bilan (`risk.current_for_session`). Ilgari
        # `max(DB, Redis'dagi xom qiymat)` olinardi — xom qiymat pasaymaydi,
        # ya'ni proktor pasayishni umuman ko'rmasdi. Sozlama imtihon
        # bo'yicha bir marta o'qiladi.
        from apps.proctoring.services import risk as risk_service

        risk_configs: dict[int, dict] = {}
        live_risk: dict[int, int] = {}
        for item in sessions:
            state = hot_states.get(item.pk) or {}
            if not state:
                continue
            config = risk_configs.get(item.exam_id)
            if config is None:
                config = risk_configs[item.exam_id] = risk_service.config_for_exam(item.exam)
            live_risk[item.pk] = risk_service.current_for_session(
                item, state, fallback=item.risk_score, config=config
            )

        data = SessionListSerializer(sessions, many=True, context={"request": request}).data
        for row in data:
            state = hot_states.get(row["id"], {})
            if state:
                row["risk_score"] = live_risk.get(row["id"], row["risk_score"])
                row["event_count"] = int(state.get("events", row["event_count"]) or 0)
                row["face_fail_count"] = int(state.get("face_fails", row["face_fail_count"]) or 0)
        return Response({"count": len(data), "results": data})

    @extend_schema(responses={200: None})
    @action(detail=False, methods=["get"], url_path="live-events")
    def live_events(self, request):
        """
        WebSocket uzilgan oraliqdagi hodisalar — jonli lentani to'ldirish.

        Kanal uzilsa (tarmoq, server qayta ishga tushishi, fondagi tab)
        shu oraliqdagi hodisalar lentaga va qurilma butunligi banneriga
        umuman tushmasdi: channel layer xabarni saqlamaydi, jadval esa
        faqat holat va ballni yangilaydi. Panel qayta obuna bo'lgach shu
        yerdan oladi (`useLiveMonitor`).

        Shakl WebSocket'dagi `event` bilan BIR XIL (`detail` — o'sha oq
        ro'yxat), chegara ham bir xil (`MONITOR_MIN_SEVERITY`). Oyna
        `LIVE_EVENTS_BACKFILL_MAX_S` bilan cheklangan; undan eskisi
        sessiya tafsilotida.

        Parametrlar: `zones=1,2,3` (ko'pi bilan 50 — WebSocket obunasi
        bilan bir xil), `since` (ISO vaqt, server soati).
        """
        from datetime import timedelta

        from django.conf import settings
        from django.utils.dateparse import parse_datetime
        from rest_framework.exceptions import ValidationError

        from apps.proctoring.services.ingest import broadcast_detail

        zone_ids = []
        for raw in request.query_params.getlist("zones"):
            for part in str(raw).split(","):
                part = part.strip()
                if part.isdigit() and int(part) not in zone_ids:
                    zone_ids.append(int(part))
        zone_ids = zone_ids[:LIVE_EVENTS_MAX_ZONES]

        since = parse_datetime(request.query_params.get("since") or "")
        if since is None:
            raise ValidationError({"since": "ISO 8601 vaqt kerak"})
        if timezone.is_naive(since):
            since = timezone.make_aware(since)
        now = timezone.now()
        since = min(max(since, now - timedelta(seconds=LIVE_EVENTS_BACKFILL_MAX_S)), now)

        if not zone_ids:
            return Response({"count": 0, "results": [], "server_time": now})

        rows = selectors.live_events(
            zone_ids=zone_ids,
            since=since,
            min_severity=settings.PROCTORING["MONITOR_MIN_SEVERITY"],
            region_id=scope_region_id(request.user),
            limit=LIVE_EVENTS_LIMIT,
        )
        results = [
            {
                "id": row["id"],
                "session_id": row["session_id"],
                "event_type": row["type"],
                "severity": row["severity"],
                "occurred_at": row["occurred_at"],
                "detail": broadcast_detail(row["payload"]),
            }
            for row in rows
        ]
        return Response({"count": len(results), "results": results, "server_time": now})

    @extend_schema(responses=SessionHistorySerializer(many=True))
    @action(detail=True, methods=["get"])
    def history(self, request, pk=None):
        """
        Shu talabgorning barcha imtihonlari.

        Talabgor bir necha sanada topshirishi odatiy hol (1-sanada bir fan,
        10-sanada boshqasi). Alohida `Candidate` jadvali yo'q, shuning uchun
        tarix JSHSHIR bo'yicha yig'iladi — `idx_session_pinfl` indeksida.
        """
        session = self.get_object()
        if not session.pinfl:
            return Response({"count": 0, "results": []})

        queryset = selectors.sessions_for_pinfl(session.pinfl)
        user = request.user
        if user.is_region_scoped:
            queryset = queryset.filter(zone__region_id=user.region_id)

        rows = list(queryset[:100])
        return Response(
            {
                "count": len(rows),
                "results": SessionHistorySerializer(
                    rows, many=True, context={"request": request}
                ).data,
            }
        )

    @extend_schema(responses=ProctoringEventSerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=EventCursorPagination)
    def events(self, request, pk=None):
        session = self.get_object()
        raw_severity = str(request.query_params.get("min_severity") or "").strip()
        # Yaroqsiz qiymat — filtrsiz (500 emas): URL qo'lda tahrirlanishi mumkin.
        min_severity = int(raw_severity) if raw_severity.isdigit() else None
        queryset = selectors.session_events(
            session.pk,
            min_severity=min_severity,
            types=_event_types_param(request),
        )
        page = self.paginate_queryset(queryset)
        serializer = ProctoringEventSerializer(page, many=True, context={"request": request})
        return self.get_paginated_response(serializer.data)

    @action(detail=True, methods=["get"], url_path="event-types")
    def event_types(self, request, pk=None):
        """
        Sessiyadagi hodisa turlari soni bilan — panel filtri uchun.

        `results`: `[{type, label, count, max_severity}]`, ko'pidan ozigacha.
        Ruxsat va viloyat doirasi `events` bilan bir xil (`get_object`).
        """
        session = self.get_object()
        labels = dict(ProctoringEvent.Type.choices)
        rows = [
            {
                "type": row["type"],
                "label": str(labels.get(row["type"], row["type"])),
                "count": row["count"],
                "max_severity": row["max_severity"],
            }
            for row in selectors.session_event_types(session.pk)
        ]
        return Response({
            "count": len(rows),
            "total": sum(row["count"] for row in rows),
            "results": rows,
        })

    @action(detail=True, methods=["get"], url_path="face-logs", pagination_class=EventCursorPagination)
    def face_logs(self, request, pk=None):
        session = self.get_object()
        queryset = selectors.session_face_logs(
            session.pk, only_failed=request.query_params.get("failed") == "true"
        )
        page = self.paginate_queryset(queryset)
        serializer = FaceVerificationLogSerializer(page, many=True, context={"request": request})
        return self.get_paginated_response(serializer.data)

    @action(detail=True, methods=["get"], pagination_class=ScreenshotCursorPagination)
    def screenshots(self, request, pk=None):
        session = self.get_object()
        queryset = selectors.session_screenshots(session.pk, request.query_params.get("kind"))
        page = self.paginate_queryset(queryset)
        serializer = ScreenshotMetaSerializer(page, many=True, context={"request": request})
        return self.get_paginated_response(serializer.data)

    @extend_schema(responses=EvidenceArtifactSerializer(many=True))
    @action(detail=True, methods=["get"], pagination_class=ScreenshotCursorPagination)
    def evidence(self, request, pk=None):
        """
        Sessiyaning dalillari.

        `ScreenshotCursorPagination` ishlatiladi (`EventCursorPagination`
        EMAS): uning tartibi `captured_at`, hodisalarniki esa
        `occurred_at` - `EvidenceArtifact` da bunday ustun yo'q va
        kursor jimgina ishlamay qolardi.
        """
        session = self.get_object()
        queryset = selectors.session_evidence(
            session.pk,
            kind=request.query_params.get("kind"),
            event_type=request.query_params.get("event_type"),
        )
        page = self.paginate_queryset(queryset)
        serializer = EvidenceArtifactSerializer(
            page, many=True, context={"request": request}
        )
        return self.get_paginated_response(serializer.data)

    @extend_schema(responses=ProctoringScreenshotSerializer(many=True))
    @action(
        detail=True,
        methods=["get"],
        url_path="stored-screenshots",
        pagination_class=ScreenshotCursorPagination,
    )
    def stored_screenshots(self, request, pk=None):
        """
        Fayl tizimida saqlangan skrinshotlar.

        `screenshots/` dan alohida: u obyekt storage'idagi (`ScreenshotMeta`)
        yozuvlarni beradi. Ikkala ro'yxat bir vaqtda bo'sh bo'lmasligi
        odatiy — o'rnatishda faqat bitta yo'l yoqilgan bo'ladi.
        """
        session = self.get_object()
        queryset = selectors.session_stored_screenshots(session.pk)
        page = self.paginate_queryset(queryset)
        serializer = ProctoringScreenshotSerializer(
            page, many=True, context={"request": request}
        )
        return self.get_paginated_response(serializer.data)

    @extend_schema(request=SessionWarnSerializer, responses={200: None})
    @action(detail=True, methods=["post"])
    def warn(self, request, pk=None):
        """Talabgor ekranida ogohlantirish ko'rsatadi (WebSocket orqali)."""
        session = self.get_object()
        serializer = SessionWarnSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message = serializer.validated_data["message"]

        send_client_command(
            session_id=session.pk,
            command="warning",
            payload={"message": message, "severity": serializer.validated_data["severity"]},
        )
        ProctoringEvent.objects.create(
            session=session,
            type=ProctoringEvent.Type.PROCTOR_WARNING,
            severity=ProctoringEvent.Severity.MEDIUM,
            occurred_at=timezone.now(),
            payload={"message": message, "proctor": request.user.username},
        )
        record_audit(
            actor=request.user, action="session_warn", object_type="ExamSession",
            object_id=session.pk, meta={"message": message}, request=request,
        )
        return Response({"detail": "Ogohlantirish yuborildi"})

    @extend_schema(request=SessionTerminateSerializer, responses=SessionDetailSerializer)
    @action(detail=True, methods=["post"])
    def terminate(self, request, pk=None):
        """
        Sessiyani chetlashtiradi.

        Token Redis'dan darhol o'chadi — talabgorning keyingi so'rovi
        401 oladi va client imtihonni yopadi.
        """
        session = self.get_object()
        serializer = SessionTerminateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        reason = serializer.validated_data["reason"]

        session = session_service.terminate_session(
            session, actor=request.user, reason=reason, release_seat=True
        )
        send_client_command(
            session_id=session.pk, command="terminate", payload={"reason": reason}
        )
        released = (session.meta or {}).get("seat_release")
        record_audit(
            actor=request.user, action="session_terminate", object_type="ExamSession",
            object_id=session.pk,
            meta={
                "reason": reason,
                # Bron ham shu amal bilan bo'shadi — alohida yozuv emas:
                # bu BITTA qaror, jurnalda ham bitta bo'lishi kerak.
                "seat_released": bool(released),
                "booking_id": (released or {}).get("booking_id"),
            },
            request=request,
        )
        return Response(SessionDetailSerializer(session, context={"request": request}).data)


class TechnicalProblemViewSet(PermissionRequiredMixin, AuditLogMixin, viewsets.ModelViewSet):
    serializer_class = TechnicalProblemSerializer
    permission_classes = [IsAuthenticated, HasRolePermission]
    required_permission = "technical.resolve"
    required_read_permission = "technical.view"
    audit_object_type = "TechnicalProblem"
    filterset_fields = [
        "is_resolved", "kind", "session", "session__zone", "session__zone__region",
    ]
    # Operator muammoni talabgor familiyasi bo'yicha qidiradi — u qo'ng'iroq
    # qilib "falonchi Toshmatovda muammo" deydi, sessiya ID'sini emas.
    search_fields = [
        "description", "session__last_name", "session__first_name", "session__pinfl",
    ]
    ordering_fields = ["started_at", "created_at"]

    def get_queryset(self):
        return selectors.technical_problems(
            unresolved_only=self.request.query_params.get("unresolved") == "true",
            region_id=scope_region_id(self.request.user),
        )

    @extend_schema(request=TechnicalProblemResolveSerializer, responses=TechnicalProblemSerializer)
    @action(detail=True, methods=["post"])
    def resolve(self, request, pk=None):
        problem = self.get_object()
        serializer = TechnicalProblemResolveSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data

        problem.is_resolved = True
        problem.resolved_by = request.user
        problem.resolution_note = data.get("note", "")
        problem.finished_at = timezone.now()
        problem.overtime = timezone.timedelta(minutes=data["overtime_minutes"])
        problem.save(
            update_fields=[
                "is_resolved", "resolved_by", "resolution_note",
                "finished_at", "overtime", "updated_at",
            ]
        )

        session = problem.session
        # SHARTLI o'tish (`WHERE status = 'technical_problem'`): `session`
        # muammo bilan birga yuklangan va shu orada chetlashtirilgan bo'lishi
        # mumkin — `save()` `terminated` ni `in_progress` ga qaytarardi.
        resumed = data["resume_session"] and ExamSession.objects.filter(
            pk=session.pk, status=ExamSession.Status.TECHNICAL_PROBLEM
        ).update(status=ExamSession.Status.IN_PROGRESS, updated_at=timezone.now())
        if resumed:
            session.status = ExamSession.Status.IN_PROGRESS
            send_client_command(
                session_id=session.pk,
                command="resume",
                payload={"overtime_minutes": data["overtime_minutes"]},
            )

        record_audit(
            actor=request.user, action="tp_resolve", object_type="TechnicalProblem",
            object_id=problem.pk, meta=data, request=request,
        )
        return Response(TechnicalProblemSerializer(problem, context={"request": request}).data)


class AuditLogViewSet(PermissionRequiredMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = AuditLogSerializer
    permission_classes = [IsAuthenticated, HasRolePermission]
    required_permission = "audit.view"
    required_read_permission = "audit.view"
    pagination_class = AuditCursorPagination
    filterset_fields = ["actor", "action", "object_type"]
    search_fields = ["actor_username", "object_id", "ip_address"]

    def get_queryset(self):
        queryset = selectors.audit_logs(
            actor_id=self.request.query_params.get("actor"),
            action=self.request.query_params.get("action"),
            object_type=self.request.query_params.get("object_type"),
        )
        # Viloyat foydalanuvchisi faqat O'Z VILOYATI XODIMLARINING
        # harakatlarini ko'radi. Ilgari jurnal umuman cheklanmagan edi va
        # `audit.view` berilgan viloyat xodimi boshqa viloyatlarning
        # chetlashtirishlari, dalil ko'rishlari va login IP'larini o'qirdi.
        # Tizim yozuvlari (aktorsiz) — respublika darajasidagi ma'lumot.
        user = self.request.user
        if user.is_region_scoped:
            queryset = queryset.filter(actor__region_id=user.region_id)
        # Sana oralig'i — apellyatsiya tekshiruvida "o'sha kuni nima
        # bo'lgan" savoli aynan shu shaklda beriladi.
        date_from = self.request.query_params.get("date_from")
        date_to = self.request.query_params.get("date_to")
        if date_from:
            queryset = queryset.filter(created_at__date__gte=date_from)
        if date_to:
            queryset = queryset.filter(created_at__date__lte=date_to)
        return queryset


# --------------------------------------------------------------------------
# Dashboard
# --------------------------------------------------------------------------
class _DashboardView(APIView):
    """
    Dashboard endpointlari uchun umumiy ruxsat.

    Ilgari ular faqat `IsAuthenticated` edi: menyuda «Boshqaruv paneli»
    `dashboard.view` bilan yashirilgan bo'lsa ham, API har qanday
    xodimga (masalan Operator'ga) viloyat bo'yicha sonlarni berardi.
    """

    permission_classes = [IsAuthenticated, HasPanelAccess, HasRegionAssignment, HasRolePermission]
    required_permission = "dashboard.view"

    @staticmethod
    def cached(name: str, request, build):
        """
        Agregat natijani QISQA muddat umumiy keshda saqlaydi.

        Dashboard har ochiq panelda 15 s da so'raladi va agregatlar butun
        kunlik sessiya/hodisa jadvalini o'qiydi (perf bazasida 5000 faol
        sessiya, 1 mln bugungi hodisa: summary ~440 ms, zones ~580 ms).
        50 proktor x 2 so'rov / 15 s = ~7 so'rov/s — ya'ni DB'da doimiy
        ~7 yadro faqat bir xil sonlarni qayta hisoblashga ketardi. Kalit
        ko'rish doirasi (viloyat) va sana bo'yicha — hamma bir xil
        doiradagi proktor BITTA hisobni bo'lishadi. Muddat
        (`DASHBOARD_CACHE_SECONDS`, 10 s) so'rov oralig'idan qisqa;
        jonli holat baribir WebSocket orqali keladi. Kesh ishlamasa
        (`IGNORE_EXCEPTIONS`) har so'rov oddiygidek hisoblanadi.
        """
        from django.conf import settings
        from django.core.cache import cache

        ttl = int(settings.PROCTORING.get("DASHBOARD_CACHE_SECONDS", 10) or 0)
        if ttl <= 0:
            return build()
        key = "dash:{}:{}:{}".format(
            name,
            scope_region_id(request.user) or "all",
            request.query_params.get("date") or timezone.localdate().isoformat(),
        )
        data = cache.get(key)
        if data is None:
            data = build()
            cache.set(key, data, ttl)
        return data


class DashboardSummaryView(_DashboardView):
    def get(self, request):
        region_id = scope_region_id(request.user)
        exam_date = request.query_params.get("date")

        from apps.integrations.exam_platform import platform_health

        data = self.cached(
            "summary",
            request,
            lambda: {
                "summary": selectors.dashboard_summary(region_id=region_id, exam_date=exam_date),
                "events": selectors.event_type_breakdown(
                    exam_date=exam_date, region_id=region_id
                ),
            },
        )
        # Tashqi platforma holati keshlanmaydi: u Redis'dagi circuit
        # breaker'dan arzon o'qiladi va uzilish darhol ko'rinishi kerak.
        return Response({**data, "external_platform": platform_health()})


class DashboardZonesView(_DashboardView):
    def get(self, request):
        region_id = scope_region_id(request.user)
        return Response(
            self.cached(
                "zones",
                request,
                lambda: {
                    "zones": selectors.zone_breakdown(
                        region_id=region_id, exam_date=request.query_params.get("date")
                    ),
                },
            )
        )


class DashboardDevicesView(_DashboardView):
    def get(self, request):
        from apps.devices.selectors import zone_device_summary

        region_id = scope_region_id(request.user)
        return Response({"zones": zone_device_summary(region_id=region_id)})


# --------------------------------------------------------------------------
# Skrinshot fayli
# --------------------------------------------------------------------------
class FaceLogFileView(APIView):
    """
    FaceID kadrini beradi (kirishdagi yoki test davomidagi).

    RUXSAT DALILNIKI BILAN BIR XIL (`evidence.view`) va bu ataylab:
    bu ham talabgorning yuzi, ya'ni bir xil og'irlikdagi shaxsiy
    ma'lumot. Sessiyalar ro'yxatini ko'rish statistik ish, yuz
    rasmini ochish esa boshqa huquq.

    SESSIYASIZ QATOR HAM BERILADI — aynan u eng kerakli holat
    ("kira olmadi, kadrda kim turgan edi?"). Hudud filtri o'shanda
    qatordagi `zone` bo'yicha ishlaydi (`face_log_for_user`).

    Har bir ochish AUDIT izida qoladi.
    """

    permission_classes = [IsAuthenticated, HasPanelAccess, HasRegionAssignment, HasRolePermission]
    required_permission = "evidence.view"

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, pk: int):
        # `kind=reference` - hujjat rasmi (faqat kirish tekshiruvida),
        # aks holda kameradagi kadr. Ikkisi bitta qatorda yashaydi,
        # chunki ular bir tekshiruvning ikki tomoni.
        kind = "reference" if request.query_params.get("kind") == "reference" else "live"
        log_row = selectors.face_log_for_user(pk, request.user)
        stored = (
            (log_row.reference_image_path if kind == "reference" else log_row.image_path)
            if log_row is not None
            else ""
        )
        if log_row is None or not stored:
            # "Ruxsat yo'q", "mavjud emas" va "rasm saqlanmagan"
            # ATAYLAB ajratilmaydi: 403/404 farqi boshqa hududda
            # qaysi id'lar borligini sanab chiqish imkonini berardi.
            raise ScreenshotNotFound()

        record_audit(
            actor=request.user,
            action="evidence_view",
            object_type="FaceVerificationLog",
            object_id=log_row.pk,
            meta={
                "session": str(log_row.session.public_id) if log_row.session_id else "",
                "stage": log_row.stage,
                "score": log_row.score,
                "passed": log_row.passed,
                "kind": kind,
            },
            request=request,
        )
        try:
            return face_images_service.response(log_row, kind=kind)
        except FileNotFoundError as exc:
            logger.warning(
                "FaceID qatori bor, fayl yo'q: id=%s path=%s", log_row.pk, stored
            )
            raise ScreenshotNotFound() from exc


class EvidenceFileView(APIView):
    """
    Dalil faylini beradi (kadr yoki video klip).

    Mas'uliyat bo'linishi `ScreenshotFileView` dagi bilan bir xil:
    Django ruxsatni tekshiradi, baytlarni nginx uzatadi. Video uchun
    bu yanada muhimroq - 12 MB lik klipni gunicorn worker'i orqali
    berish uni butun yuklash davomida band qilib turardi.

    RUXSAT ALOHIDA (`evidence.view`). Sessiyalar ro'yxatini ko'rish
    statistik ish, talabgorning videosini ochish esa shaxsiy
    ma'lumotga kirish - ular bir xil huquq bo'la olmaydi.

    Har bir ochish AUDIT izida qoladi: bu shaxsiy ma'lumot va unga
    kirish faktining o'zi tekshirilishi kerak bo'lgan harakat.
    """

    permission_classes = [IsAuthenticated, HasPanelAccess, HasRegionAssignment, HasRolePermission]
    required_permission = "evidence.view"

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, pk: int):
        artifact = selectors.evidence_for_user(pk, request.user)
        if artifact is None:
            # "Ruxsat yo'q" va "mavjud emas" ATAYLAB ajratilmaydi:
            # 403/404 farqi boshqa hududda qaysi id'lar borligini
            # sanab chiqish imkonini berardi.
            raise ScreenshotNotFound()

        record_audit(
            actor=request.user,
            action="evidence_view",
            object_type="EvidenceArtifact",
            object_id=artifact.pk,
            meta={
                "session": str(artifact.session.public_id),
                "kind": artifact.kind,
                "event_type": artifact.event_type,
            },
            request=request,
        )
        return evidence_service.response(artifact)


class ScreenshotFileView(APIView):
    """
    Fayl tizimidagi skrinshotni beradi.

    Mas'uliyat bo'linishi:

        Django  ->  KIMGA ruxsat bor (autentifikatsiya, rol, hudud)
        nginx   ->  BAYTLARNI uzatish (`X-Accel-Redirect`)

    Django faylni o'zi o'qib bermaydi. Sabab: gunicorn worker'i sinxron
    va u fayl uzatilguncha to'liq band bo'lib turadi. Proktor galereyani
    varaqlaganda bu sekundiga o'nlab so'rov demak — bir necha proktor
    butun API'ni to'xtatib qo'ya oladi. `X-Accel-Redirect` da worker
    javob sarlavhasini berib darhol bo'shaydi.

    Storage root `internal` location ortida yotadi, ya'ni unga to'g'ridan
    to'g'ri URL bilan kirib bo'lmaydi — faqat shu view ruxsat bergandan
    keyin.

    `<img src>` bu endpointga `Authorization` sarlavhasini yubora
    olmaydi, shuning uchun frontend rasmni `fetch`/axios bilan blob
    sifatida oladi (`api/endpoints.ts`). Ya'ni token URL'ga chiqmaydi:
    URL brauzer tarixida, `Referer` da va nginx access log'ida qoladi.
    """

    permission_classes = [IsAuthenticated, HasPanelAccess, HasRegionAssignment, HasRolePermission]
    required_permission = "sessions.view"

    @extend_schema(responses={200: OpenApiTypes.BINARY})
    def get(self, request, pk: int):
        screenshot = selectors.stored_screenshot_for_user(pk, request.user)
        if screenshot is None:
            # "Ruxsat yo'q" va "mavjud emas" ATAYLAB ajratilmaydi: aks
            # holda 403/404 farqi boshqa hududda qaysi id'lar borligini
            # sanab chiqish imkonini beradi.
            raise ScreenshotNotFound()
        return screenshot_service.screenshot_response(screenshot)
