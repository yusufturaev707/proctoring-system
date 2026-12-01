from django.contrib import admin

from apps.controls.models import (
    AllowedPublicIp,
    CocoObject,
    CocoObjectGroup,
    EventRiskWeight,
    HotKeyboardKey,
    ModelVersion,
    ProctoringPolicy,
    RdpObject,
    Setting,
)


@admin.register(Setting)
class SettingAdmin(admin.ModelAdmin):
    list_display = (
        "name", "is_active", "faceid_interval", "is_screenshot_local", "is_screenshot_upload",
    )
    list_filter = ("is_active",)
    filter_horizontal = ("detect_classes", "rdp_objects", "hotkeys")
    # Panel sahifasi (`Settings.tsx`) bilan BIR XIL guruhlash: bitta
    # maydonni ikki joyda ikki xil bo'limda qidirish administratorni
    # adashtirardi. Mashinaga xos qiymatlar (server manzili, kamera
    # indeksi, GPU) bu yerda YO'Q - ular client `.env` ida
    # (`CLAUDE.md`: "Client sozlamalari: .env va panel").
    fieldsets = (
        (None, {"fields": ("name", "is_active")}),
        (
            "FaceID",
            {
                "fields": (
                    "is_faceid_student", "is_faceid_exam", "is_faceid_liveness",
                    "faceid_min_score_student", "faceid_min_score_exam",
                    "faceid_interval", "faceid_max_fail", "warning_timeout",
                    "faceid_audit_rate",
                )
            },
        ),
        (
            "FaceID: kirish tekshiruvi oqimi",
            {
                "fields": (
                    "faceid_guide_seconds", "faceid_match_streak",
                    "faceid_fail_streak", "faceid_fail_min_seconds",
                )
            },
        ),
        (
            "FaceID: test davomida",
            {"fields": ("faceid_far_warn_s", "faceid_far_unverified_s", "is_exam_camera_preview")},
        ),
        (
            "FaceID: yuz detektori",
            {"fields": ("faceid_det_size", "faceid_det_thresh", "faceid_min_face_width")},
        ),
        (
            "Skrinshot",
            {
                "fields": (
                    "is_screenshot_local", "is_screenshot_upload",
                    "is_screenshot_browser_storage",
                    "screenshot_quality", "screenshot_max_width",
                    "is_screenshot_camera_overlay", "screenshot_pip_percent",
                )
            },
        ),
        (
            "Ekran yozuvi",
            {
                "fields": (
                    "is_screen_record", "screen_record_fps", "screen_record_width",
                    "screen_record_pip_percent",
                )
            },
        ),
        ("Qurilma tekshiruvi", {"fields": ("is_detect_monitor", "is_detect_camera", "is_detect_peripherals")}),
        (
            "Test platformasi ruxsatlari",
            {
                "fields": (
                    "is_platform_camera", "is_platform_microphone",
                    "platform_microphone_source",
                )
            },
        ),
        (
            "Obyekt aniqlash (YOLO)",
            {
                "fields": (
                    "is_enable_detect", "detect_model", "detect_confidence",
                    "detect_frame_skip", "detect_classes",
                )
            },
        ),
        (
            "Himoya",
            {
                "fields": (
                    "is_enable_rdp_detect", "rdp_objects", "is_threat_block_exam",
                    "hotkeys",
                )
            },
        ),
        ("Texnik muammolar", {"fields": ("is_enable_check_tp", "technical_problem_limit")}),
        ("Kompyuter broni", {"fields": ("is_booking",)}),
        (
            "Tarmoq",
            {"fields": ("heartbeat_interval", "event_batch_interval", "offline_buffer_size")},
        ),
        # Fieldset'siz admin buni ko'rsatardi va o'chirilgan profilni
        # tiklashning yagona yo'li shu - yashirib qo'ymaymiz.
        ("Tizim", {"fields": ("deleted_at",), "classes": ("collapse",)}),
    )


@admin.register(AllowedPublicIp)
class AllowedPublicIpAdmin(admin.ModelAdmin):
    # Tekshiruv `AllowedPublicIp.clean` da (panel bilan bitta qoida).
    list_display = ("ip_address", "network", "zone", "name", "is_active")
    list_filter = ("is_active", "zone")
    search_fields = ("ip_address", "network", "name")

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        # Panel kabi: o'zgarish darhol kuchga kirsin (aks holda 5 daqiqa kesh).
        from apps.controls.services import invalidate_ip_cache

        invalidate_ip_cache()

    def delete_model(self, request, obj):
        super().delete_model(request, obj)
        from apps.controls.services import invalidate_ip_cache

        invalidate_ip_cache()


@admin.register(ProctoringPolicy)
class ProctoringPolicyAdmin(admin.ModelAdmin):
    list_display = ("setting", "is_enabled", "camera_count", "primary_required", "gpu_profile_override")
    list_filter = ("is_enabled", "camera_count", "gpu_profile_override")
    search_fields = ("setting__name",)
    list_select_related = ("setting",)
    fieldsets = (
        (None, {"fields": ("setting", "is_enabled")}),
        (
            "Kamera",
            {
                "fields": (
                    "camera_count", "primary_camera_kind", "secondary_camera_kind",
                    "primary_required", "secondary_required", "allow_virtual_camera",
                    "min_fps", "min_width", "min_height",
                    "camera_lost_grace_s", "camera_lost_action",
                )
            },
        ),
        (
            "AI modullari",
            {
                "fields": (
                    "enable_identity", "enable_objects", "enable_pose",
                    "enable_gaze", "enable_tracking",
                    "identity_fps", "object_fps", "pose_fps", "gaze_fps",
                    "gpu_profile_override",
                )
            },
        ),
        (
            "Temporal chegaralar",
            {
                "fields": (
                    "no_face_warn_s", "no_face_suspicious_s",
                    "gaze_away_warn_s", "gaze_away_suspicious_s",
                    "enable_left_frame", "left_frame_s",
                    "object_min_frames", "object_min_conf", "object_min_duration_ms",
                    "fusion_window_ms",
                )
            },
        ),
        (
            "Xavf balli",
            {
                "fields": (
                    "risk_decay_per_min", "risk_event_cooldown_s",
                    "threshold_low", "threshold_medium", "threshold_high",
                )
            },
        ),
        (
            "Dalil",
            {
                "fields": (
                    "evidence_enabled", "evidence_clip_seconds", "evidence_min_severity",
                    "evidence_clip_retention_days", "evidence_frame_retention_days",
                )
            },
        ),
    )


@admin.register(EventRiskWeight)
class EventRiskWeightAdmin(admin.ModelAdmin):
    list_display = ("event_type", "weight", "cooldown_s", "is_active")
    list_filter = ("is_active",)
    search_fields = ("event_type",)
