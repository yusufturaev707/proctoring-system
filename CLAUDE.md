# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Til

Kod izohlari, docstring'lar va UI matnlari **o'zbek tilida**. Izoh "nima
qilinyapti"ni emas, **"nima uchun aynan shunday"**ni tushuntiradi — deyarli
har bir arxitektura qarori mavjud fayllarda izohda asoslangan. Bu faylda
qoida va qisqa sabab turadi; to'liq tarix — kod izohlarida va git'da.

**Client UI matnlari — AMALDAGI lotin alifbosida, alifbodagi belgilar bilan**
(foydalanuvchi qarori; loyiha alifbosi ö/ğ/ş/ç dan QAYTARILGAN — qaytarmang):
oʻ/gʻ belgisi — `ʻ` (U+02BB), tutuq — `ʼ` (U+02BC: `maʼlumot`), sh/ch — ikki
harf (JSHSHIR). Ekran matnida ASCII `'` va ö/ğ/ş/ç YO'Q. Faqat EKRANGA
chiqadigan satrlar; izoh, docstring va log — ASCII apostrof bilan (`o'`).
O'zgarmaydi: tugma nomlari (`alt+shift`), kodlar, QSS, inglizcha so'zlar
(`don't`), `embedding'i` va dastur nomlari. Ekran matni serverga ham ketsa
(tahdid `label`/`evidence`) — shu shaklda ketadi, panel uni o'qiydi.
Qamrov va istisnolar — `client/tools/uz_alphabet.py` (`check` / `apply`);
`tests/test_ui_alphabet.py` ASCII apostrofli yoki ö/ğ/ş/ç li yangi ekran
matnini ushlaydi. Qamrovdagi faylda ekranga chiqmaydigan satr — qatoriga
`# uz-alphabet: skip`. `version.COMPANY_NAME` ASCII (`.exe` va o'rnatuvchi
metama'lumoti, `.iss` faqat ASCII), ekranda — `COMPANY_DISPLAY_NAME`.

**Server va platforma matni CLIENT'DA ekran shakliga keltiriladi**
(`client/core/uz_alphabet.py:to_display`, qoidalar o'sha yerda — `tools/` ham
shundan oladi), serverda EMAS: o'sha xabarlar panelga ham boradi (panel matni
ASCII apostrof bilan), platforma esa tashqi tizim. Kiritishdagi barcha
apostrof shakllari (`'`, `` ` ``, `‘`, `’`) bitta natijaga keladi; so'z
oxiridagi `ng'` — qo'shtirnoq, `gʻ` emas. Qabul nuqtalari: `api_client` (`error.message`), `AppState`
(`machine.message`, `platform.message`), `policy._from_server_check` va
`measure.verdict` (kamera tekshiruvi `title`/`detail`), `realtime` (proktor
ogohlantirishi va chetlashtirish sababi — panelda qo'lda yoziladi, talabgor
o'qiydi). Yangi qabul nuqtasi (server matni ekranga) — `to_display` dan
o'tkazing. Inglizcha matn (DRF standarti, `LANGUAGE_CODE = "en-us"`),
kod bo'laklari (MAC, IP, URL, `INV-SCH01`, `%s`) va `EXCLUDE_WORDS` o'zgarmaydi.
Client server MATNI bilan solishtirmaydi (qaror `code` bo'yicha) — shu
qoidani saqlang; client'ning o'z ekran matni bilan ham solishtirmang
(`label.text() == "..."` — belgi farqi jimgina buzadi). O'GIRILMAYDI:
ma'lumot (F.I.Sh., bino, imtihon nomi) va oferta matni (administrator yozgan
huquqiy matn).

## Buyruqlar

Backend buyruqlari `backend/` dan (`manage.py` `src/` ni `sys.path` ga o'zi
qo'shadi). Virtual muhit: `backend/.venv`.

```bash
# Backend (Windows)
cd backend && .venv/Scripts/activate
python manage.py migrate
python manage.py setup_partitions --apply --days 30   # proctoring_event partitsiyalari
python manage.py seed_base_data --demo                # rol/ruxsat matritsasi + demo data
python manage.py runserver 8002                       # HTTP API

# WebSocket — ALOHIDA process, `src/` dan
cd backend/src && uvicorn config.asgi:application --port 8003

# Celery — `backend/` dan
celery -A config worker -Q ingest -c 4
celery -A config worker -Q maintenance,default -c 2
celery -A config beat                                 # AYNAN BITTA instansiya

# Frontend
cd frontend && npm install && npm run dev             # :5173, /api va /ws proxy qilinadi
npm run typecheck                                     # tsc --noEmit (strict)
npm run build                                         # avval tsc, keyin vite — tur xatosida build YIQILADI
npm run dev:scan                                      # React Scan (faqat dev): ortiqcha renderlar
```

* **Windows'da Celery `threads` pool bilan** (`config/celery.py` o'zi
  qo'yadi, `-P` ustun). `prefork` Windows'da vazifalarni JIMGINA
  bajarmaydi (`inspect stats` da `"total": {}`). Belgilari: sessiya
  "aloqa yo'q" bo'ladi, xavf balli faqat yakunda chiqadi, Redis
  `proctoring:events` da `lag` o'sadi.
* `DJANGO_SETTINGS_MODULE` standarti `config.settings.local`. **`.env`
  kirish nuqtalarida sozlama tanlanishidan OLDIN yuklanadi**
  (`config/env.py` → `manage.py`, `wsgi.py`, `asgi.py`, `celery.py`);
  muhit o'zgaruvchisi (systemd `Environment=`, `--settings`) har doim ustun.
* **Production deploy — `backend/deploy/`**: `deploy.sh` (takroriy,
  atomik frontend, `check --deploy --fail-level WARNING`),
  `env.production.example`, `systemd/` (5 servis + `proctoring.target`),
  `nginx.conf.example` + `proxy_common.conf`; tartib — `deploy/README.md`.
  Statik fayllar `STORAGES` orqali (`STATICFILES_STORAGE` Django 5.1 da
  yo'q). Frontend API/WS'ni sahifaning o'z manzilidan oladi
  (`.env.production` bo'sh qiymatlari `.env.local` dan ustun).
* Muhitlar: `local` (throttling o'chiq, `REQUIRE_DEVICE_ID=false`,
  BrowsableAPI), `production` (majburiy sirlarni ishga tushishda
  tekshiradi), `test` (locmem cache, in-memory channel layer, eager
  Celery, throttling o'chiq).

### Test

```bash
cd backend
python manage.py test --settings=config.settings.test          # hammasi
python manage.py test apps.proctoring --settings=config.settings.test
cd backend && python scripts/smoke_test.py                     # end-to-end
cd client && venv/Scripts/python -m unittest discover -s tests # client sof mantig'i
```

* Label berilmasa `apps` paketi qidiriladi (`config/test_runner.py`) —
  standart runner hech narsa topmay "o'tdi" derdi.
* **PostgreSQL kerak.** Redis ixtiyoriy: unga tayanadigan testlar
  `skip` bo'ladi (`apps/common/tests/utils.py:RedisStateMixin`). Test
  Redis'i **15-baza** (dev — 2-baza).
* Testlar: `apps/<app>/tests/test_*.py`; yasovchilar —
  `apps/proctoring/tests/factories.py`.
* **`smoke_test.py` barcha `ExamSession` yozuvlarini va `sess:*` Redis
  kalitlarini o'chiradi** — faqat dev bazasida. Unda absolyut yo'l
  (`C:\Projects\...`) hardcode.
* `.env` test sozlamalariga ham o'tadi. Muhitga xos bayroqlarni
  (`REQUIRE_COMPUTER_BOOKING`, `ALLOW_PRIVATE_SOURCE_IP`,
  `REQUIRE_DEVICE_ID`) `settings/test.py` O'ZI mahkamlaydi — yangi
  shunday bayroqni ham u yerda mahkamlang; `.env` da muhitga xos
  kalitni bo'sh qoldiring.
* `npm run lint` bor, lekin `frontend/` da ESLint konfiguratsiyasi YO'Q.

## Arxitektura

### To'rt process, uch ma'lumot qatlami

HTTP API (WSGI), WebSocket (ASGI/Channels), Celery `ingest`, Celery `beat`
alohida ishlaydi — yuklama profillari mos kelmaydi.

**Ikki bosqichli yozish**: client so'rovi Redis Stream'ga `XADD` qilinadi
va darhol javob oladi; Celery har 5 s da buferni `bulk_create` bilan bitta
tranzaksiyada yozadi. Yangi yuqori chastotali endpoint DB'ga to'g'ridan-
to'g'ri yozmaydi — shu yo'ldan (`proctoring/services/ingest.py` +
`services/stream.py`).

* **Hot** — Redis: sessiya holati, heartbeat, hisoblagichlar
  (`proctoring/services/state.py`, write-behind 10 s da bir marta)
* **Warm** — skrinshot, dalil va yuz rasmlari
* **Cold** — PostgreSQL: sessiya, hodisa, audit (huquqiy dalil)

Kritik hodisalar (chetlashtirish, FaceID xatosi, `CRITICAL` jiddiylik)
write-behind EMAS — darhol DB'ga.

**Redis o'chsa imtihon to'xtamaydi** (`tests/test_redis_outage.py`):
sessiya tokeni DB'dan (`SessionTokenAuthentication`, `RedisError` →
`_from_database`), heartbeat `last_heartbeat_at` ga to'g'ridan-to'g'ri,
hodisalar DB'ga, yakun Redis'ni tozalamasdan. Zaxirasiz yo'l — 503 +
tasodifiy `Retry-After` (`BackendUnavailable`, DB `OperationalError` ham),
500 emas. Yangi client yo'li Redis'ga tayansa, shu qoidaga moslang.

**`close_stale_sessions` DB vaqtiga ishonmaydi**: `last_heartbeat_at` ni
faqat ingest ishchisi yozadi, u to'xtasa barcha sessiyalar "eskiradi".
Yopishdan oldin Redis `hb` tekshiriladi (tirigi yopilmaydi, DB vaqti
tuzatiladi); Redis ishlamasa shu yurishda hech kim yopilmaydi.

**Imtihondagi sessiya aloqa uzilgani uchun YOPILMAYDI** (`in_progress`):
faqat test vaqti (`meta.platform.duration_minutes` → `Exam.duration_minutes`
→ `SESSION_TOKEN_TTL`) + `STALE_SESSION_AFTER` o'tgach
(`tasks._offline_window_passed`, SQL'da — Python'da tashlansa kutayotganlar
500 talik partiyani egallab, o'lganlarini to'sardi). `ready`/`face_check` —
avvalgidek 15 daqiqa. Boshqa mashinadan qayta kirish uchun eski sessiyani
proktor yakunlaydi (shu mashinada — `_replace_previous_on_device`).

**Client'da uzilish ekranga XABAR CHIQARMAYDI** (`ExamWebViewPage.
_on_network_changed`; test sayti boshqa server va ishlab turgan bo'lishi
mumkin): faqat amallar tugmasida qizil pulsli nishon, hisoblagich
(`format_clock`) — menyuning «Aloqa» bandida va tooltip'da (yopiq tugma
kengaymaydi). Snackbar/dialog QAYTARMANG. Sessiya
serverda yopilsa — `describe_session_lost` (xom kod emas, uzilish
davomiyligi bilan).

`services/stream.py` uch yo'qotish stsenariysini qamraydi: `XAUTOCLAIM`
bilan osilgan PEL yozuvlari, batch yiqilsa qator-ma-qator yozish, yozib
bo'lmaganini `:dead` oqimiga ko'chirish. **Soddalashtirmang** — "dalil
yo'qoldi" holati bo'lmasligi kerak.

### Skrinshot storage — IKKI yo'l

Ikkalasi parallel yashaydi, o'rnatish profiliga qarab bittasi yoqiladi
(production'da kamida bittasi — `production.py` tekshiradi):

| | S3/MinIO | Fayl tizimi |
|---|---|---|
| Model | `ScreenshotMeta` (`object_key`) | `ProctoringScreenshot` (`file_path`) |
| Yuklash | `client/screenshots/presign/` + `commit/` | `client/screenshots/upload/` |
| Binary backenddan | **o'tmaydi** (presigned PUT) | **o'tadi** (multipart) |
| Ko'rsatish | presigned GET URL | `screenshots/{id}/file/` → `X-Accel-Redirect` |
| Retention | `purge_expired_artifacts` (`purge_after`) | `purge_expired_screenshots` (`captured_at`) |
| Ko'lami | 10 000 client | ~bitta bino (~500 client) |
| Yoqish | `S3_ENABLED=true` | `SCREENSHOT_FILESYSTEM_ENABLED=true` |

**Fayl tizimi qoidalari** (dalil va FaceID rasmlariga ham tegishli):

* **DB'da faqat nisbiy yo'l** (root `SCREENSHOT_STORAGE["ROOT"]`) — root
  ko'chsa buzilmaydi va server strukturasi oshkor bo'lmaydi.
* **Fayl turi baytlardan** (Pillow), `Content-Type`/kengaytmadan emas —
  aks holda saqlangan XSS.
* **Yozish: avval fayl, keyin qator** (qator yozilmasa fayl o'chiriladi).
  **O'chirish: avval fayl, keyin qator** (`screenshot_delete`).
* **Storage'ga faqat interfeys orqali** (`common/screenshot_storage.py`:
  `save`/`delete`/`exists`/`serve`/`read`/`prune_empty_dirs`). Service/view
  ichida `open()`/`os.unlink()` yozmang. `read` (baytlar) — faqat fon
  vazifasi boshqa tizimga uzatishi uchun, brauzerga — `serve`.
* **`serve` HTTP javob qaytaradi** (`X-Accel-Redirect`, baytlar Python'dan
  o'tmaydi). Dev'da `SCREENSHOT_SERVE_DIRECTLY=true` (production'da taqiq).
  nginx `internal` location'siz himoya yo'q — `deploy/nginx.conf.example`.

Panel IKKALA ro'yxatni so'raydi (`SessionDetail.tsx`: `screenshots/` +
`stored-screenshots/`, `captured_at` bo'yicha birlashtiriladi). Fayl
tizimidagi rasm blob sifatida olinadi (`screenshotFile`) — `<img>`
`Authorization` qo'shmaydi.

Client (`client/services/screen_capture.py`) qaysi yo'l yoqilganini
oldindan bilmaydi: sessiya boshida `presign/` 503 qaytarsa fayl tizimi
yo'liga o'tadi. Bu shartnomani buzmang.

**Skrinshot taymersiz — test platformasi buyurganda** (`controls.0013`
`screenshot_interval`/`dedup_threshold` ni olib tashladi). Talabgor javob
belgilaganda platforma `POST http://localhost:8050/api/capture_screen`
yuboradi. Buyruq kadri DEDUP QILINMAYDI.

**Saqlash joyi — ikki MUSTAQIL bayroq, panelda uch variant** («Skrinshot
va yozuv» → «Saqlash joyi»):

| Variant | `is_screenshot_local` | `is_screenshot_upload` |
|---|---|---|
| Faqat mashinada | `True` | `False` |
| Mashinada + serverga (standart) | `True` | `True` |
| Faqat serverda | `False` | `True` |

* Ikkalasi `False` — bazada `setting_screenshot_has_destination` +
  `SettingSerializer.validate` (400, qisman PATCH saqlangan qiymat bilan);
  client baribir shunday olsa arxivni yoqadi (`CaptureConfig.from_server`).
* Bitta tanlov maydoniga AYLANTIRMANG: eski client `capture.upload` ni
  o'qiydi, yangi bayroqning standarti mavjud profillarni ma'lumot
  ko'chirishsiz saqlaydi. Client'ga `capture.local` (eski client uni
  bilmaydi va mashinada saqlayveradi).
* **Uchinchi, mustaqil nusxa — platforma sahifasining localStorage'i**
  (`Setting.is_screenshot_browser_storage`, standart O'CHIQ; client
  `capture.browser_storage`, `services/platform_storage.py`). Faqat savolli
  kadr, KICHRAYTIRILGAN (1366/60, kodlash bosqichida `Frame.browser_jpeg` →
  `ScreenshotService.browser_frame` → `ExamWebViewPage._on_browser_frame`).
  Shartnoma: kalit `proctoring_screenshots`, `{"pinfl": <son>, "data":
  [{"q_id", "q_n", "img_screen": "data:image/jpeg;base64,…"}]}`, savolga
  bitta (yangisi oxirida), hodisa `proctoring:screenshot` (`detail` = `q_id`;
  `storage` hodisasi o'sha hujjatga kelmaydi). Sig'im ~5.24 M belgi
  (o'lchangan) va PLATFORMA BILAN UMUMIY — qiymat `BUDGET_CHARS` (3.5 M) dan
  oshmaydi, eng eski savol olib tashlanadi. Xavfsizlik: domen tekshiruvi
  SKRIPT ICHIDA (`location.hostname` ∈ `allowed_domains`; CDN/xato
  sahifasiga yozilmaydi, bo'sh ro'yxat — yozilmaydi), `ApplicationWorld`
  (sahifa `JSON`/`Storage` ni almashtirib buzolmaydi), qiymatlar faqat
  `json.dumps`, profil off-the-record va sessiyaga yangi, `stop()`
  `about:blank` dan OLDIN o'chiradi, boshqa JSHSHIR qiymati almashtiriladi,
  kechikkan qayta urinish keyingi sessiyaga yozmaydi (`_storage_generation`).
  Dalil EMAS (sahifa o'zgartira oladi). (test) QtWebEngine `QApplication([])`
  da 127 bilan chiqadi — Chromium testi alohida jarayonda
  (`tests/test_platform_storage.py:EngineSubprocessTests`).
* «Faqat serverda» da yuborilmagan kadrning yagona nusxasi — RAM navbati:
  yakun undan OLDIN `ScreenshotService.wait_idle` bilan bo'shatiladi
  (`_finish_with_recording`, oddiy yakunda ≤ 8 s, chiqishda ≤ 2 s; backoff
  paytida kutilmaydi); yo'qolgan kadr — ERROR log (`_log_dropped`).

`screen_capture.py` da uch mustaqil bosqich: olish (UI thread, kamera kadri
bilan bir lahzada) → kodlash + mahalliy arxiv (fon) → yuklash (fon, bitta
uchuvchi so'rov, xatoda 15 s dan keyin qayta). Kadr hech qachon tashlanmaydi
(«faqat serverda» rejimida — navbat to'lmaguncha).
Arxiv konteksti BUYRUQ paytida olinadi (`local_archive.context()`).

**Savol kadri — savolga bitta, qayta belgilansa almashadi.** Tana
`{"q_id": "1", "q_n": "3"}`. Eskisi yangisini hech qachon bosmaydi:

| Qatlam | Qanday |
|---|---|
| mashina | `q003_id1_14-05-33.jpg`; yangi fayl (`.tmp` → `os.replace`), keyin eskilari (`local_archive.save_question_shot`) |
| client navbatlari | shu savolning yuborilmagan kadri tashlanadi |
| server, fayl tizimi | `unique_screenshot_session_question`; qator o'rnida yangilanadi: yangi fayl → qator → eski fayl `on_commit`; eskiroq `captured_at` rad |
| server, S3 | `tasks._drop_replaced_question_shots` (avval obyekt, keyin qator) |

* Kechiktirish (coalescing) YO'Q va qaytarmang — kechikkan kadrda keyingi
  savol turgan bo'lardi. Spam chegarasi lokal xizmatda (20/s, 429).
* `q_id` `[A-Za-z0-9_.-]{1,64}` IKKI TOMONDA bir xil
  (`local_service.QUESTION_ID_RE`, `ScreenshotUploadSerializer`) — fayl
  nomiga boradi. `q_id` siz `q_n` — 400.
* `check_frozen_frames` bitta savoldagi bir xil kadrni anomaliya
  hisoblamaydi; turli savollarda — shubhali.

**Lokal xizmat** (`client/services/local_service.py`, `MainWindow` da,
`http.server` fon thread'ida):

| So'rov | Javob |
|---|---|
| `GET /api/device_info` | `{"machine_uuid", "ip", "mac", "number"}` — SHARTNOMA, kalitlarni o'zgartirmang |
| `POST /api/capture_screen` | 202 darhol; 400 yaroqsiz tana; 409 `no_active_exam`; 429 >20/s |
| `POST /api/finished_session` | 202 darhol (takrorida `already: true`); 400 `invalid_pinfl`; 403 `origin_required`; 409 `no_active_exam` / `candidate_mismatch` |

* **`finished_session` — sessiyani yakunlashning client'dagi YAGONA yo'li**
  (`ExamWebViewPage._on_platform_finished` → `finish(completed=True)`):
  dalil, hodisalar, yozuv, `session/finish/`, joy bo'shaydi, JSHSHIR
  sahifasi. Tasdiq so'ralmaydi; ochiq sahifa dialogi (`_run_dialog`) va
  proktor ogohlantirishi yopiladi. Signal sessiyaga BIR MARTA
  (`request_finish` qulf ostida; «Sahifani yopish» yoki chiqish
  boshlangan bo'lsa ham — `begin_finish`). Tana ixtiyoriy
  `{"imie": "<jshshir>"}` (yoki `pinfl`) — joriy talabgor bilan
  solishtiriladi. `Origin` MAJBURIY (`*` dev'dan tashqari) — qaytarib
  bo'lmaydigan amal. Oxirgi kadr kerak bo'lsa platforma `capture_screen`
  javobini KUTIB, keyin yakunni yuboradi.
* **Ikki holat alohida**: `set_exam_target` (platforma ochilgandan
  `stop()` gacha — Origin domenlari, yakun) va `set_capture_target`
  (dalil oynasi tugasa o'chadi — imtihon esa davom etadi, yakun
  baribir qabul qilinadi).

* `machine_uuid` — SMBIOS 1-tur, hech qachon bo'sh emas, doim
  `normalize_machine_uuid` dan o'tgan. Manbalar zanjiri
  (`system_info.machine_uuid`): `smbios` → `registry` → `cim` → `wmic` →
  `derived` (UUIDv5, WARNING bilan); `wmic csproduct` bilan bir xil satr.
  `MachineGuid` asosiy manba EMAS (obraz bilan ko'chadi). `ip`/`mac` —
  handshake yuborgan juftlik (`AppState.machine`), `mac` kichik harf;
  `number` — satr, login'gacha `null`.
* Faqat loopback (`127.0.0.1` va `::1`), `Host` loopback bo'lishi shart
  (DNS rebinding). `Origin` — `webview_policy.allowed_domains` +
  `.env` `LOCAL_SERVICE_ALLOWED_ORIGINS` (`*` faqat dev). CORS va Private
  Network Access preflight'iga javob beriladi.
* WebView'da loopback'dan FAQAT shu port ochiq
  (`LocalMachineGuard(local_port=)`; domenlar uchun filtr yo'q).
* Port band bo'lsa dastur to'xtamaydi — ERROR log, skrinshot yo'q.

**Skrinshot standarti 1920 px / 80 sifat** (`Setting.screenshot_max_width`
/ `screenshot_quality`) — 960/65 da test matni o'qilmasdi. Client
`QImageWriter` bilan optimallashtirilgan progressiv JPEG yozadi. Paneldagi
trafik bahosi `Settings.tsx:shotKb` shu o'lchovga moslangan.

### FaceID: solishtirish CLIENTDA, qaror SERVERDA

Ikkala embedding clientda uchrashadi (`client/services/face_engine.py:compare`),
serverga BALL keladi — 512 float emas (10 000 talaba × 6 tekshiruv/daq).

| Bosqich | Etalon | Nima tekshiriladi |
|---|---|---|
| Kirish (FaceID sahifasi) | pasport rasmi (`image_base64`) | shu odam hujjatdagi odammi |
| Test davomida | kirishda TASDIQLANGAN kadr (`AppState.face_reference`) | odam almashtirilmadimi |
| Server | `ExamSession.reference_embedding` | — (solishtirmaydi) |

**Ball shkalasi ikki tomonda bir xil**: `max(0, cos) × 100`, butun son —
`client/services/face_engine.py:similarity_score` va
`apps/common/utils/vectors.py:similarity_score`. Bir odam: odatda 40–70,
boshqa odam: 0–15. Shkala o'zgarsa chegaralar va yozilgan ballar
MIGRATSIYA bilan ko'chirilishi SHART (`controls.0008_score_scale`,
`proctoring.0016_score_scale` — namuna).

**Chegara imtihon sozlamasidan**: `Setting.faceid_min_score_student`
(kirish), `faceid_min_score_exam` (test). Client `client/exam/config/?exam=`
dan (`AppState.config.face`), server `get_client_config(session.exam)`
dan. `FACE_MATCH_THRESHOLD` (42) — faqat sozlama kelmaganda.

| Holat | Endpoint | Sessiya | Nima ketadi |
|---|---|---|---|
| Kirish: mos | `client/face/verify/` | YARATILADI | embedding + ball + kadr |
| Kirish: mos emas | `client/face/attempt/` | YO'Q | ball + kadr |
| Test: mos | — | — | hech nima (heartbeat'da son) |
| Test: mos emas | `client/face/periodic/` | mavjud | ball + kadr + `passed_since_last` |

* **Ikki kalit — `Setting.is_faceid_student` / `is_faceid_exam`** (client'ga
  `face.enabled_student` / `face.enabled_in_exam`, `runtime_settings`).
  Kirish o'chiq: FaceID sahifasi kamerani OCHMAYDI (`_start_without_face`),
  `face/verify/` vektorsiz — server `FaceVerificationLog` yozmaydi,
  `meta.face_entry = "disabled"`; etalon yo'q, ya'ni davriy FaceID ham yo'q.
  "embedding yoki score shart" qoidasi SERVISDA (profilga bog'liq),
  serializer'da emas. Test davomida o'chiq: davriy taymer ishga tushmaydi,
  AI'siz yo'lda kamera aniqlashi o'chadi (yuz epizodlari yo'q), AI yo'lida
  server `modules.identity` ni o'chiradi; eski client yuborgan
  `face/periodic/` hisobga olinmaydi (`disabled`).
  **AI'siz yo'lda kamera FAQAT kerak bo'lganda ochiq**
  (`exam_webview_page.camera_consumers` → `_sync_camera_need`): test
  davomida FaceID, skrinshot tasmasi (`ScreenshotService.uses_camera`),
  ekran yozuvi (`ScreenRecorder.is_active`, PiP), talabgorning kamera
  oynasi (`face.preview_in_exam`; dalil oynasidan mustaqil). Hech biri yo'q — FaceID
  sahifasidan kelgan kamera `_begin` da yopiladi, kelmagan bo'lsa ochilmaydi
  (`_open_exam_camera`); dalil oynasi tugasa (`_stop_capture`) qayta
  tekshiriladi (u yerda faqat YOPADI); platformaga qarzdan keyin ham faqat
  kerak bo'lsa ochiladi. Ilgari kamera hamma kalit o'chiq bo'lsa ham test
  davomida yonib turardi. Shaxs moduli o'chiq, nigoh yoqilgan — yuz modeli
  faqat nigoh uchun chaqiriladi, analizatorga shaxs berilmaydi
  (`pipeline._analyse_face`); `identity_ready` modul yoqilganini ham talab qiladi.
* **Ekranda o'xshashlik FOIZI YO'Q** (foydalanuvchi qarori; `score_label`
  doim yashirin, ovalda ball chizilmaydi, xabarlarda son yo'q): ekran oldida
  talabgor turadi va foizni ko'rib chegarani "tanlab" o'tish (burchak,
  yorug'lik) osonlashardi. Ball log'da va `FaceVerificationLog.score` da;
  `_verified_score` — `face/verify/` ga ketgani. Foizni QAYTARMANG.
* **Hujjat tasdig'ida faqat «Davom etish»** (sarlavha, matn, "Rad etish"
  yo'q — 1366x768 da rasmni siqardi). `_on_reject` kodi va endpoint joyida.
  Tugma KATTA (64 px, 22 px qalin, bosh harf bilan — yoshi katta operator
  uchun; `primary_button_style(64, font_size=22)`).
* **Yuz tasdiqlanganda — «Shaxs tasdiqlandi» MODAL OYNASI**
  (`ui/dialogs/verified_dialog.py:IdentityVerifiedDialog`, MD3: belgi
  chiziladi, ism, o'zi yopiladi `AUTO_CLOSE_MS`; bosish/Enter yopadi), yon
  ustundagi "Yuz tasdiqlandi" xabar bloki OLIB TASHLANGAN (foydalanuvchi
  qarori — QAYTARMANG). `show()`, `exec()` emas: `exam/access/` darhol
  ketadi, javobdan keyingi qadam (imtihonga o'tish yoki tasdiq kartasi)
  oyna `MIN_VISIBLE_MS` ko'ringach (`FaceIDPage._after_verified`;
  `cleanup` / `_reset_matching_state` avlodni oshirib bekor qiladi). Yuz
  tekshiruvi o'chiq profilda oyna YO'Q ("tasdiqlandi" yolg'on bo'lardi).
* **"Yuz yo'q" / "bir nechta yuz" — epizod, kadr EMAS**
  (`services/face_presence.py:FaceEpisodes`, AI o'chiq yo'l). Qoida AI
  qatlamidagi bilan bir xil (`config.proctoring.temporal`): `no_face_warn_s`
  → jiddiylik 2, `no_face_suspicious_s` → 3, bir nechta yuz 1 s → 3,
  uzoq yuz (`far`) `Setting.faceid_far_warn_s` (10) → `face_too_far` 1,
  `faceid_far_unverified_s` (120) → 2 (shaxs solishtirilmayapti; bu ikkisi
  `Setting` da, siyosatda EMAS — AI o'chiq yo'lda siyosat ko'pincha yo'q);
  epizod yuz 2.5 s qaytgandagina tugaydi (`RELEASE_S`; AI qatlamida
  `_NO_FACE_RELEASE_MS` — bir xil: boshini egib yozganda detektor yuzni
  bir zum topib, yana yo'qotadi va 1 s da har "qaytish" yangi hodisa
  edi). Ilgari har kadr (≈10/s) hodisa edi. Hodisa bergan epizod yopilganda — o'sha tur,
  jiddiylik 0, `closed: true` + `duration_ms` (AI `_closed_event` bilan
  bir xil); server `closed` ni ballga QO'SHMAYDI (`ingest._is_closing`).
  Davriy FaceID yuzsiz/ko'p yuzli/uzoq kadrda `face/periodic/` YUBORMAYDI
  ("solishtirib bo'lmadi", `_run_face_check`) — aks holda har oraliqda
  jurnal qatori + JPEG + `face_fails` va oxiri `high_suspicion_identity`.
* **`faceid_max_fail` — chetlashtirish EMAS, xabar**: server
  `high_suspicion_identity` KRITIK hodisasini AYNAN chegaraga yetilganda
  bir marta yuboradi, sessiyani to'xtatmaydi. Qaror proktorda
  (`sessions/{id}/terminate/`).
* **Enrollment rejimi o'chiq** (`faceid_page._ENROLLMENT_ENABLED = False`):
  rasmsiz javob — nosozlik, talabgorni jimgina kiritish mumkin emas. Kod
  va server tomoni (`verify_initial_face` ballsiz so'rov) saqlangan.
* Muvaffaqiyatsiz kirish `challenge` ni **sarflamaydi**
  (`state.peek_pending`); client uni bir marta yuboradi, operator
  "Qaytadan urinish" ni bosadi.

**Tekshiruvdan oldin — oval va sanoq** (`Setting.faceid_guide_seconds`, 5 s;
zaxira `FACE_GUIDE_SECONDS`, `CameraView.start_guide`). Sanoq paytida yuz
aniqlanmaydi va solishtirilmaydi; keyin oval xira uzuq chiziq bo'lib qoladi.

* Sanoq BIRINCHI KADRDAN boshlanadi (Windows'da kamera 2–4 s ochiladi).
* Aniqlash ISHCHIDA o'chadi (`CameraWorker(detect=False)`,
  `set_detection_enabled`); sahifa ham sanoqdagi natijani rad etadi (`_on_face`).
* Har urinishda qaytadan. `0` — sanoq yo'q, oval baribir qoladi.
* **`take_camera` aniqlashni YOQIB uzatadi** — davriy FaceID unga tayanadi.
* **Aniqlash kamera o'qish siklidan ALOHIDA thread'da**
  (`camera_worker._DetectionLane`, bitta o'rinli quti — model band bo'lsa
  kutayotgan kadr eng yangisi bilan almashadi). Modelni `_read_loop` ichida
  sinxron chaqirishni QAYTARMANG: oldindan ko'rish har 3-kadrda model vaqtiga
  qotardi (o'lchangan, GPU: 30 → 24 kadr/s, 93 ms gacha uzilish; CPU'da
  100–300 ms). O'chirish/yoqishdan oldingi kadr natijasi tashlanadi
  (`_detect_gen`).
* Oval o'lchami (`_GUIDE_HEIGHT` 80%, nisbat 0.76, markaz 49%) ichidagi
  yuz `MIN_FACE_WIDTH_PX` dan katta bo'lishini kafolatlaydi; liveness
  filtri ovalga emas, KADRGA qaraydi (`SKIP_OUTSIDE`). 80% da sanoq raqami
  oval PASTKI chizig'ida (badge), ko'rsatma pill'i oval ustida — tashqariga
  ko'chirmang, kadrdan chiqadi. Effektlar (`camera_view.py`) kadr bilan
  chiziladi, alohida taymer yo'q: oval tashqarisi xiralashadi, rang silliq
  almashadi (`_COLOR_FADE_MS`), yuz kutilayotganda uzuq chiziq aylanadi,
  bosh burishda yon yoylar pulsi + tashqariga yuguruvchi chevronlar.

**Yuz atrofida ramka YO'Q — holatni oval rangi aytadi** (yashil mos, qizil
mos emas/bir nechta odam, sariq yaqinroq keling, xira — yuz yo'q yoki
natija eskirgan `_DETECTION_TTL_MS`); foiz oval tepasida.
`CameraView.set_detection` yuz koordinatalarini qabul qilmaydi.

**Kadrda kim talabgor** — `camera_worker.select_candidate_face`:
`width < face_params.min_face_width()` tushadi → eng kattasi asosiy → ikkinchisi
> 0.7 × asosiy bo'lsa `multiple` (`candidate.select_faces`). Uchinchi qadam MAJBURIY: usiz kameraga
egilgan suflyor "talabgor" bo'lib solishtirilardi. Qoida
`identity/face_identity.py` (eng katta yuz) bilan bir xil bo'lishi shart.
Chetlatilgan yuzlar belgilanmaydi. Serverga `faces_detected` har doim `1`
(`verify_initial_face` boshqasini qabul qilmaydi).

**Test davomida talabgor — ETALONGA MOS yuz**, o'lchamidan qat'i nazar.
Qoida BITTA funksiyada — `proctoring/identity/candidate.py:select_faces`
(holat `none`/`far`/`multiple`/`ok`, `primary`, `candidate`, `strangers`,
`ignored`); FaceID ishchisi (`select_candidate_face(reference=)`) va AI
(`FaceIdentity.analyse`) FAQAT shuni chaqiradi — ikkinchi nusxa yozmang.
Etalon — `AppState.face_reference` (`CameraWorker.set_reference`
`_attach_camera` da; AI yo'lida `set_reference`). Tanlov bali
`min(25, min_score_exam)` (`selection_score`) — qaror EMAS, "mos/mos emas"
avvalgidek imtihon chegarasi bilan. **Begona shaxs** — talabgor yuzining
`DOMINANCE_RATIO` (0.7) ulushidan katta boshqa yuz (talabgordan kattasi
doim); kichigi va minimal kenglikdan tori — fon, sanalmaydi. Ikkala yo'lda:
begona shaxs bor — `multiple` (davriy FaceID solishtirmaydi, AI'da
`multiple_faces`); yolg'iz uzoqdagi yuz (`far`) — solishtirilmaydi (AI'da
`similarity = None`, `face_mismatch` yo'q). Pipeline davriy FaceID'ga
`(comparable_embedding, people)` beradi — `_on_face_result` bilan bir xil
ma'no; kadrdagi BARCHA yuzlarni sanamang (orqa qatordagi odam tekshiruvni
butun imtihon davomida to'xtatardi). **Dalil belgisi** (`_identity_marks`):
"Talabgor · N%" FAQAT etalonga mos yuzda, mos bo'lmasa asosiy yuz
"Tasdiqlanmagan · N%", begonalar "Begona shaxs · N%"; fon belgilanmaydi.
Mos yuz yo'q — eski o'lcham qoidasi O'ZGARISHSIZ
(almashtirilgan talabgor "mos kelmadi" beradi). Eng katta yuzning
`MIN_RELATIVE_WIDTH` (0.4) ulushidan kichik yuz tanlanmaydi — orqada
turgan haqiqiy talabgor joyidagi boshqa odamni yashirmasligi uchun.
Kirish sahifasida etalon BERILMAYDI.

**Fondagi yuz talabgor o'rnini OLMAYDI** (`candidate.SeatFaceScale`,
`select_faces(seat_width=)`; ikkala yo'l — `FaceIdentity._seat`,
`CameraWorker._seat`). Talabgorning odatdagi yuz kengligi — etalonga MOS
kadrlar medianasi (~20 s oyna, har talabgorda yangi). Mos yuz bo'lmaganda
undan `SEAT_FACE_RATIO` (0.5) marta tor yuz — FON: holat `none` (talabgor
yuzi ko'rinmaydi), `far` ham emas. Ilgari boshini egib yozayotgan talabgor
o'rnida orqadagi odamning kichik yuzi asosiy bo'lib, "Kadr chetida" (har
ochilishda dalil + klip), "Uzoqda", nigoh hodisalarini berardi — bitta
talabgorda minglab dalil. O'rindiqqa o'tirgan BOSHQA odam talabgordek katta
— avvalgidek solishtiriladi; etalonga mos yuz bu qoidadan ozod.
Joylashuv xulosalari ("kadr chetida", "uzoq/yaqin") FAQAT talabgor yuzida
(`IdentityResult.is_candidate_face`: etalonga mos yoki etalonsiz rejimdagi
yaqin yuz).

* Urinish yopilishi uchun IKKALA shart: `faceid_fail_streak` ketma-ket
  mos kelmagan kadr VA `faceid_fail_min_seconds`. Yuz ko'rinmay qolsa
  seriya UZILADI ("solishtirib bo'lmadi", "mos kelmadi" emas).
* Operator xabari ikki xil: chegaradan biroz past — sifat masalasi,
  ancha past (`_FAR_MISS_GAP`) — "bu umuman shu odammi?".

**`FaceVerificationLog.session` NULL bo'lishi mumkin** (kira olmagan
urinish) — qator `pinfl`, `exam`, `zone` ni o'zida saqlaydi.

**Ikki hisoblagich, ikki egasi** — aralashtirmang:
* `face_checks` — **client** yozadi (heartbeat, `hset`); server faqat
  xatolarni ko'radi.
* `face_fails` — **server** oshiradi (`incr`, atomik); "ketma-ket" qoidasi
  `passed_since_last` orqali.

**Jonli kadr dalil** (`services/face_images.py`, storage'ning `faceid/`
shoxi). Tozalash FAYLNI oladi, QATORNI qoldiradi
(`purge_expired_face_images`). Panelda `face-logs/{id}/file/`
(`evidence.view`). Kadr kelmasa/buzilgan bo'lsa tekshiruv baribir davom
etadi, qator rasmsiz yoziladi.

**Server ballni qayta hisoblay olmaydi** (serverda ML runtime yo'q) — ball
ishonchsiz qiymat; yagona haqiqiy kafolat — operatorning hujjat tasdig'i.

### Kirishdagi LIVENESS (anti-spoofing) — 1:1 dan OLDIN

Kamera oldida TIRIK odam (qog'oz/telefon/monitordagi rasm emas) VA aynan u
pasportdagi odam. face-id-desktop'dan KO'CHIRILGAN (u yerda kamerada
o'lchangan / haqiqiy xatolardan keyin kiritilgan qoidalar) —
"soddalashtirish" uchun olib tashlamang. Promt: `client/docs/proctoring_liveness_prompt.md`.

| Qatlam | Fayl |
|---|---|
| MiniFASNet ansambli, crop, gate, bosh burish (Qt'siz) | `proctoring/identity/face_liveness.py` |
| holat mashinasi: IoU, ikkinchi yuz, uzilish, shaxsni bog'lash, 1:1, urinishlar | `proctoring/identity/entry_check.py` |
| embedding'siz detektsiya + pose, `embed_face`, `check_pipeline`, `log_frame_cost` | `services/face_engine.py` |
| kadr 640 enga, `EntryCheck.step` aniqlash thread'ida | `camera_worker._process_entry` |
| UI matnlari, o'qlar, ESCALATED, server | `faceid_page._maybe_begin_entry` ... |

* Nom `face_liveness` — `proctoring/camera/liveness.py` BOSHQA narsa (o'lik
  DirectShow oqimi). Aralashtirmang.
* **Tartib buzilmaydi**: detect -> faqat asosiy yuz uchun passiv -> bosh
  burish (MAJBURIY, `.env` dan o'chmaydi) -> LIVE -> 1:1. LIVE'gacha embedding
  solishtirilmaydi, serverga yuz ketmaydi. 1:1 — passiv urinishning
  `best_real` embedding'i (burishdan OLDIN olingan) bilan, BITTA qaror
  (`match_streak`/`fail_streak` liveness yo'lida ishlatilmaydi); chegara
  `face.min_score_initial / 100`. Serverga ketadigan kadr — 1:1 dan keyingi
  YANGI "real" kadr (`live_face_capture`, <= 2 s, o'sha odam).
* **Preprocessing upstream (Silent-Face) bilan AYNAN** — clamp emas, oyna
  siljiydi, +1; BGR 0..255, mean/std yo'q. UniFace crop'iga o'tkazmang.
* **Kadr 640 enga keltiriladi** (`entry_check.to_liveness_frame`): px
  chegaralar 640x480 da kalibrlangan, kamera esa 1280x720. Profil
  `min_face_width` (kamera o'lchamida) shu masshtabga o'giriladi, kattasi
  ishlaydi (`scaled_min_face_px`). Kamera o'lchamini o'zgartirmang — kamera
  davriy FaceID/yozuvga uzatiladi.
* **LIVE qotib qolmaydi** (oxirgi 8 yaroqli kadr >= 0.75 real, aks holda
  `revoked`); filtrga tushgan kadr oynaga kirmaydi; bosh burish bosqichida
  passiv model CHAQIRILMAYDI; `pose` (>30°) kadr burish uchun hisoblanadi,
  `small`/`outside` — yo'q. Burish: |Δyaw| >= 15° + burun >= 0.08 o'sha tomonga
  + kamida 1 oraliq kadr (sakrash = rasm almashtirish), istalgan tomonga.
* **Urinishlar cheklangan** (`MAX_LIVENESS_ATTEMPTS` 3, `MAX_MATCH_ATTEMPTS` 2
  -> ESCALATED, "nazoratchiga murojaat qiling"); `liveness_out_of_range`
  (uzoq, chegarada) hisobga KIRMAYDI. Hisoblagich odam almashganda
  NOLLANMAYDI (kadrdan chiqib-kirish cheklovni aylanib o'tmasin).
  Operatorning «Qaytadan urinish» i — yangi `EntryCheck`; har ESCALATED
  `face/attempt/` da iz qoldiradi.
* **Fail-closed**: model/pose/SHA/sun'iy kadr bosqichi xatosi
  (`FaceEngine.liveness_error`) — test boshlanmaydi, `liveness_unavailable`
  (`face/attempt/`). Asosiy bosqichlar (detektor, ArcFace) sun'iy kadrda
  yiqilsa dvigatel YUKLANMAGAN hisoblanadi. Pasport rasmiga liveness HECH
  QACHON qo'llanmaydi; unda yuz yo'q — `passport_no_face`, qayta urinish yo'q.
* **`landmark_3d_68` `app.models` dan AJRATILADI** (`_attach_pose_model`):
  `app.get()` avvalgidek detektor + ArcFace (AI qatlami va davriy FaceID
  narxi o'zgarmaydi), pose faqat `detect_faces` da. `LIVENESS_ENABLED=false`
  bo'lsa ham yuklanadi (panel majburlashi mumkin).
* MiniFASNet faqat CPU, intra=1, spinning o'chiq (`session_options`),
  sessiya AYNAN SHA tekshirilgan baytlardan. O'lchangan (dev, CPU):
  tekshiruv kadri ~57 ms (det 41, pose 12, liveness 5), ArcFace 36 ms —
  CPU nashri yetadi; maqsadli eng sekin mashinada `log_frame_cost` qatoriga qarang.
* Virtual kamera — nom bo'yicha (`discovery.looks_virtual` + `.env`
  `VIRTUAL_CAMERA_DENYLIST`), `VIRTUAL_CAMERA_ACTION` block/flag; kamera nomi
  payload'da. Xavfsizlik chegarasi EMAS.
* Ekranda ball, sabab kodi, similarity YO'Q; log'da PINFL/ism/rasm YO'Q.
* **Server**: `face/verify/` va `face/attempt/` `liveness` maydoni
  (`proctoring/services/liveness.py` — oq ro'yxat bilan tozalanadi) ->
  `FaceVerificationLog.liveness` + `ExamSession.meta.liveness`; panel
  «Liveness» ustuni. `Setting.is_faceid_liveness` (standart O'CHIQ — eski
  clientlar to'silmasin; client'ga `face.liveness_required`) yoqilsa server
  `status != live` yoki bosh burilmagan so'rovni rad etadi va client `.env`
  dan qat'i nazar liveness'ni ishlatadi. BU DALIL EMAS: client o'zgartirilishi
  mumkin, serverda ML runtime yo'q (MiniFASNet'ni qayta ishlatib bo'lmaydi).
* **Build**: `1k3d68.onnx` va `models/anti_spoof/*.onnx` MAJBURIY, noma'lum
  `.onnx` — build to'xtaydi; `meanshape_68.pkl` bundle ILDIZIDAGI `objects/` ga
  (insightface frozen'da `_MEIPASS/objects` dan o'qiydi). `installer/build_checks.py`:
  Windows 10 1809 da yo'q tizim DLL'ini (`dxcore.dll`) statik import qiladigan
  binary bo'lsa build to'xtaydi (ro'yxat `dist/gpu` kuzatuvidan). Tutun
  tekshiruvida «liveness» bosqichi. `opengl32sw.dll` va ffmpeg QOLADI
  (QtWebEngine, `cv2.VideoWriter`).
* **Kalibrovka** — `client/tools/liveness_calibrate.py` (`capture`, `analyze`,
  `match` — 1:1 chegara, `turns` — bosh burish log'dan). Qiymatlar
  face-id-desktop'da BITTA kamerada o'lchangan: 3-5 xil kamera, turli yorug'lik,
  20+ tirik odamda sinamaguncha ishlab chiqarishda kalit yoqilmasin.
  Kadrlarda yuz bor — repoga qo'shmang.
* Cheklovlar: oldindan yozilgan bosh burayotgan video (ayniqsa virtual kamera
  orqali) va real-time deepfake nazariy o'tishi mumkin.

### AI proktorlik (kamera qatlami)

Kompyuter ko'ruvi **client tomonda** (markaziy GPU klasteri qimmat).
`Setting.faceid_audit_rate` maydoni bor, lekin **ishlatilmaydi**.

**Kamera rollari almashtirilmaydi**, ikkitadan ortiq rol yo'q:

| Rol | Nimaga qaraydi | Nimani hal qiladi |
|---|---|---|
| `primary` | talabgorning yuziga | shaxs, nigoh, bosh holati |
| `secondary` | stol / qo'l / xonaga | obyektlar, ikkinchi odam |

Rollarni aralashtirish tahlilni jimgina buzadi — har hodisada `camera_role`.

**Rolni operator tanlaydi, server emas.** `CameraAssignment` modeli olib
tashlangan (`devices.0006_drop_camera_assignment`) — 500 mashinani qo'lda
biriktirish amalda qilinmasdi. Serverda inventarizatsiya (`Camera` —
bino, manzil, kredensial) va **qaysi kamera qaysi kompyuterniki**
(`Computer.cameras`, panelda; ROLSIZ). Manba: IP kamera (RTSP, kredensial
`client/camera/stream/` dan) yoki lokal veb-kamera (OS indeksi; `Camera`
qatori YARATILMAYDI).

**Taxmin qoidasi** (`proctoring/camera/roles.py:_fallback`): avval lokal
veb-kameralar (yuzga qaraydi), keyin IP kameralar (xonani ko'radi); faqat
IP bo'lsa u yuz rolini oladi. **Virtual qurilma (OBS, ManyCam) haqiqiy
kamera bor bo'lsa ROL OLMAYDI** (zaxira) — faqat oxiriga surish yetmasdi:
veb-kamera + OBS bo'lsa virtual «obyekt aniqlash» ni olib, server uni
taqiqlab imtihonni to'sardi. Faqat virtual qolsa yuz rolini oladi; taqiq
siyosatda (`allow_virtual_camera`), server majburlaydi.

**Vazifani operator TANLAMAYDI** (foydalanuvchi qarori: kamera sahifasida
faqat «Tekshirish»): taqsimot shu qoidadan, ro'yxatda har kamera yonida
yoziladi. Ilgari kadr ustida segment tanlovi bor edi (`RoleSegmentedControl`,
`roles.assign`/`apply_choices`) — olib tashlangan; ikki veb-kamerali
mashinada indeks tartibi hal qiladi.

**Hamma qurilma ro'yxatda qoladi, ikkitadan ortig'i ZAXIRA** (`role == ""`):

| | Rolli | Zaxira | Zaxiradagi virtual |
|---|---|---|---|
| Tekshiruv sahifasida | ha | ha | ha («Ishlatilmaydi») |
| "Ishlaydimi" tekshiruvi (ochiladi) | ha | ha | YO'Q |
| Ishlamasa «Davom etish» o'chiq | ha | ha | — |
| Server tekshiruvi (`camera/check/`) | ha | yo'q | yo'q |
| Imtihon kuzatuvi (`as_slots`) | ha | yo'q | yo'q |

`layout.preview_slots()` (tekshiruv oqimlari, slot = rol yoki
`spare:<kalit>`) va `layout.as_slots()` (kuzatuv) ATAYLAB alohida.
Zaxiradagi IP kamera kredensiali `role="preview"` bilan
so'raladi. **IP kamera faqat shu kompyuterga biriktirilgan bo'lsa**
ishlatiladi (`camera/config/` ro'yxati va `camera/stream/` kredensiali —
bitta qoida, `devices.services._computer_cameras`: biriktirilgan + faol +
kompyuter binosida). Biriktirilmagan mashinada IP kamera YO'Q (faqat lokal
veb-kamera) — "binodagilarning hammasi" zaxirasini qaytarmang: boshqa
xonaning kamerasi tanlanardi.

**`Setting` va `ProctoringPolicy` bir-birini takrorlamaydi**: obyekt
aniqlashning "yoqilganmi/ishonch/klasslar" — `Setting`; siyosat faqat
qo'shimcha (kadrlar, davomiylik, oyna, ball pasayishi). Client'ga BITTA
qiymat: `modules.objects` = ikkalasining VA'si
(`controls.services._serialize_proctoring`).

**YOLO = `Setting.is_enable_detect` VA `ProctoringPolicy.is_enabled` VA
`enable_objects`.** Siyosat profil bilan avtomatik yaratilmaydi (siyosatsiz
profil `_default_proctoring()` — `enabled=False`). Panel buni profil
sahifasida ko'rsatadi: `SettingSerializer.ai_proctoring` +
`Settings.tsx:AiProctoringNotice` («AI kuzatuvni yoqish»,
`controls.proctoring_manage`).

**YOLO modeli fayli alohida**: `client/models/yolo/yolov8{n,s,m}.onnx`
(`client/models/README.md`), eksport `dynamic=True` (640/512/416/320).
Fayl yo'q bo'lsa modul jimgina o'chadi va `proctoring_degraded` chiqadi.
YOLOv8 — AGPL-3.0.

**"Odam" (COCO 0) oddiy obyekt emas** (`behavior_analyzer._observe_objects`):
talabgorning o'zi `object_detected` bo'lmaydi. Boshqa odam faqat yuzasi
talabgornikining ≥ chorak qismi bo'lsa (`_SECOND_PERSON_AREA_RATIO`)
`second_person` beradi. Qaror kodga (`Track.code`) tayanadi, nomga emas.

**O'rindiq kalibrlashi** (`behavior/seat_anchor.py`) — obyekt kamerasi
bitta ish joyi tepasida turadi, ramka o'lchami esa masofani bildiradi.
Sessiya boshidagi 15 s (`CALIBRATION_SECONDS`) da uzluksiz (≥80%) va
qimirlamaydigan (markaz tarqoqligi ≤ 0.04) odam — talabgor; ramka markazi
"o'rindiq" bo'lib muzlatiladi. Keyin talabgor — o'sha iz, uzilsa
o'rindiqqa eng yaqin odam (radius 0.22).

* Noaniq kalibrlash (ikki barqaror odam, farq < 1.5x) RAD etiladi, oyna
  qayta boshlanadi; shu vaqt zaxirasi — markazga yaqinlik × yuza.
* Dastlabki 15 s da `second_person` chiqmaydi (chegarali sukut).
* Talabgor o'rindiqda bo'lmasa `second_person` chiqmaydi (`no_face` aytadi).
* Tayanch — ramka markazi (pose emas); kalibrlash va keyingi kadrlar bir
  xil nuqta turini ishlatadi.
* `hand_below_desk` ham o'rindiq bo'yicha tanlangan pozani oladi.
* Rol bo'yicha va har sessiyada qaytadan (`reset`).
* **Zal kamerasi uchun bu qoida yaroqsiz**; "zal" bayrog'i ataylab
  qo'shilmagan — kerak bo'lsa ish joyi zonalarini chizish.

**`ExamSession.proctoring_state` `status` dan MUSTAQIL** ("kuzatuv qanday"
vs "imtihon qanday"). `degraded` imtihonni to'xtatmaydi; qaror
`ProctoringPolicy.camera_lost_action` da.

### Tashqi test platformasi — backend KO'PRIK

**Client platformaga hech qachon o'zi murojaat qilmaydi.** JSHSHIR
kiritilganda backend so'raydi (`integrations/exam_site.py`):
`GET {Exam.site_url}?imie=<jshshir>` + `Exam.site_header_encrypted` dagi
sarlavha. Sabab: kredensial serverda qoladi, javob sxemasi BITTA joyda
talqin qilinadi.

```json
{"status": 1, "message": "Success",
 "data": {"id": …, "abitur_id": …, "imie": …, "is_finished": 1,
          "image_base64": "data:image/jpeg;base64,…",
          "lname": "…", "fname": "…", "mname": "…",
          "duration_time": 180,
          "test_link": "https://test.uz/login?token=…",
          "message": "Testga ruxsat!", "status": true}}
```

| Javob | Kod | Operator nima qiladi |
|---|---|---|
| `status != 1` | `candidate_not_found` | JSHSHIR ni tekshiradi |
| `data.status` false | `candidate_not_eligible` | platforma matnini o'qiydi |
| `test_link` bo'sh | `candidate_not_eligible` | administratorga murojaat |

* **`is_finished` TO'SIQ EMAS** (namunada `1` bilan ham "Testga ruxsat!");
  u `ExamSession.meta` da dalil sifatida saqlanadi. `external_status`
  ga yozmang — `_CLOSED_PLATFORM_STATUSES` imtihonni to'sardi.
* **`test_link` JSHSHIR tekshiruvida client'ga BERILMAYDI**: sessiyaga
  shifrlab yoziladi (`external_test_link_enc`), faqat `exam/access/` da,
  shaxs tasdiqlangach qaytadi.
* **WebView'da DOMEN FILTRI YO'Q** (foydalanuvchi qarori, 01.12.2026;
  `exam_webview_page.LocalMachineGuard`): istalgan domenga istalgan so'rov
  (sahifa, rasm, skript, XHR, freym) o'tadi. Allowlist va `Exam.resource_domains`
  OLIB TASHLANGAN — ntest.uzbmb.uz savol SVG'sini `files.uzbmb.uz` dan
  `<object data=…svg>` bilan oladi (Chromium'da `SubFrame`, Qt 6.11 da
  o'lchangan) va allowlist uni bo'sh qoldirib, har talabgorga
  `navigation_blocked` yozardi. Domen filtrini QAYTARMANG. YAGONA to'siq —
  shu kompyuter (loopback, `_is_local_machine`): faqat lokal xizmat porti va
  loopback'dagi platforma (dev) ochiq; bloklash faqat log'da, hodisa yo'q.
  Platformadan tashqari sahifa ochilsa — faqat log (`host`). Yangi client
  `navigation_blocked` yubormaydi (tur eski client'lar uchun qoladi).
* **`webview_policy.allowed_domains` — `test_link` domenidan** (`site_url`
  dan emas) va endi YUKLASH emas, IMTIYOZ ro'yxati: lokal xizmatga `Origin`
  (`finished_session`), kamera/mikrofon ruxsati, localStorage skripti. Begona
  sahifa ochilishi mumkin — bu uch tekshiruvni bo'shatmang.
* **Platformaning qurilma so'rovlari** — ikki MUSTAQIL kalit, standart RAD:
  `Setting.is_platform_camera` / `is_platform_microphone` (config `webview.*` →
  `webview_policy.allow_camera` / `allow_microphone`; panel «Himoya» → «Test
  platformasi ruxsatlari»). Faqat `allowed_domains` dagi manbaga; kamera+mikrofon
  birga so'ralsa ikkalasi ham yoqilgan bo'lishi shart; ekran, joylashuv va boshqalar
  — doim rad (`_on_permission_requested`). Mikrofonga qarz KERAK EMAS (client uni
  ochmaydi, audio umumiy; o'lchangan — kamera ishlab turganda ham signal bor).
* **Platforma mikrofoni — NAUSHNIK** (`Setting.platform_microphone_source`:
  «Naushnik afzal» standart / «Faqat naushnik»; `webview_policy.microphone_source`).
  Qurilma ko'rsatilmasa Chromium Windows standartini oladi — ko'pincha veb-kamera
  (o'lchangan: standart = C270). Client tanlaydi (`services/microphone_select.py`,
  fon thread'ida): kamera konteyneridagi mikrofon chiqadi, garnitura = o'z
  konteynerida karnay bor (2) + Windows `Headset` turi (1); oddiy/ichki mikrofon
  naushnik EMAS. Windows turi YETMAYDI (USB garnitura ham `Microphone` (4) keldi).
  Skript audio so'rovida `request_a`/`request_av` beradi, javobda NOM keladi
  (Chromium ID'si saytga shifrlangan), skript `enumerateDevices` dan nom
  (+ Chromium qo'shadigan ` (vid:pid)`) bo'yicha `deviceId: {exact}` va shovqin
  bostirishni yoqadi. Tanlov ketayotganda bo'sh javob YUBORMANG (javob har
  freymga boradi). «Faqat naushnik»: yo'q bo'lsa `NotFoundError`, kamera+mikrofon
  so'rovida kamera tanlovdan keyin beriladi; aniqlab bo'lmasa (`None`) TO'SILMAYDI.
  «Davom etish» da naushnik yo'q — ogohlantirish (`policy._check_microphone`).
* **Platformaning o'z FaceID'si — kamera QARZGA** (`client/services/platform_camera.py`).
  Windows'da lokal
  kamerani bitta jarayon ochadi (o'lchangan: ikkinchisi `Device in use`), shuning
  uchun ruxsatning o'zi YETMAYDI: sahifaga qo'shilgan skript `getUserMedia` dan
  OLDIN `request` belgisini beradi (konsol; mikrofon bilan — `request_av`, mikrofon
  o'chiq bo'lsa kamera bo'shatilmaydi), client lokal kamerasini yopadi
  (AI'siz — `CameraWorker`, AI — `release_local_cameras`; IP kameraga tegilmaydi)
  va HAR FREYMGA javob qaytaradi; treklar to'xtasa (`released`, sahifa almashishi,
  renderer qulashi) 1.5 s dan keyin qaytarib oladi. Ruxsat so'roviga tayanmang —
  Chromium hujjat ichida uni bir marta so'raydi. Bayonnomada `proctoring_degraded`
  (`reason: platform_camera`) → `camera_reconnected` (`platform_camera_released`) —
  faqat kamera HAQIQATAN bo'shatilgan bo'lsa (`_lent_released`; keraksiz bo'lib
  yopiq turgan yoki IP kamerada hodisa yo'q).
* **Natija platformaga — server POST qiladi** (`integrations/platform_push.py`,
  Celery `integrations.push_*`, `default` navbati): `Exam.face_result_url` —
  kirishdagi FaceID (o'tgan `face/verify/` VA o'tmagan `face/attempt/`: jonli
  kadr, `imie`, `score`, `passed`), `Exam.screenshot_url` — skrinshot (fayl
  tizimi `upload/` va S3 `commit/`, `q_id`/`q_n` bilan). Har biri ALOHIDA,
  BO'SH — yuborilmaydi (vazifa ham qo'yilmaydi); sarlavha — `site_header`.
  Client platformaga YUBORMAYDI. Navbatga faqat ID (rasm brokerni to'ldirardi),
  vazifa baytlarni storage'dan o'qiydi; almashgan savol kadri (hash) / yo'q fayl
  — yuborilmaydi. Tana JSON, `image_base64` — `data:` URI, `id` — platforma
  takrorni taniydi (retry/`acks_late`). 4xx — ERROR log, qayta urinilmaydi;
  tarmoq/408/429/5xx — 4 marta (30 s × 2ⁿ). Breaker `exam_site_push:<host>` —
  JSHSHIR tekshiruvinikidan ALOHIDA. Ulash xatosi FaceID/yuklashni to'smaydi.
* `image_base64` FaceID etaloniga aylanadi (`data:` prefiksi olinadi).
* **F.I.Sh. va `duration_time` ixtiyoriy**: yo'q bo'lsa oqim to'liq
  ishlaydi (ism o'rniga niqoblangan JSHSHIR — `Candidate.display_name`;
  vaqt maydoni chizilmaydi). Buzilgan `duration_time` — 0, istisno emas.
  Ism `_NAME_ALIASES` dan (familiya, ism, otasining ismi; zaxira `fio`,
  `surname`...). Vaqt DAQIQADA saqlanadi (`duration_minutes`),
  formatlash CLIENTDA (`Candidate.duration_label`), sessiyaga muzlatiladi
  (`ExamSession.meta.platform.duration_minutes`). Ikkalasi talabgor
  kartasida VA FaceID sahifasida ko'rinadi.

`integrations/exam_platform.py` da faqat `report_result` va
`platform_health` qoldi. **Yakunni ntest'ga yuborish standart O'CHIQ**
(`BASE_REPORT_RESULT`; ntest'da `/api/v1/exam/session-result` yo'q —
production'da har sessiya 405 olib, `exam_platform` breaker'ini ochardi va
Dashboard "platforma ishlamayapti" derdi). O'chiq kalitda vazifa navbatga
ham qo'yilmaydi. Yoqilsa — `post_json` qoidasi: bitta urinish, 4xx yakuniy
va breaker'ga sanalmaydi, urinishlar tugasa WARNING (traceback emas).
`BASE_URL` bo'sh bo'lsa ham standart production ntest — "manzil yo'q = o'chiq"
ishlamaydi. `BASE_API_MOCK=true` bilan TINCHITMANG: JSHSHIR qidiruvi ham
soxta javobga o'tadi.

### Oferta — yuz tekshiruvidan OLDIN rozilik (clientda, SAQLANMAYDI)

Talabgor topilgach (JSHSHIR javobi), FaceID'dan OLDIN imtihonga biriktirilgan
oferta ko'rsatiladi: FaceID biometrik ma'lumotni (kadr, hujjat rasmi)
serverga yuboradi. «Roziman» siz davom etib bo'lmaydi — va shu bilan tamom.

| Qatlam | Qayerda |
|---|---|
| matn | `controls.Offer`, panel «Oferta» (TipTap, `components/offers/`) |
| tahrirlar | `controls.OfferRevision` — O'ZGARMAS; matn/sarlavha o'zgarsa yangisi (`controls/offers.py:save_offer`) |
| test | `Exam.offer` (FK, `PROTECT`) — ko'rsatiladi: biriktirilgan VA `Offer.is_active` VA o'chirilmagan (`offers.current_revision(exam)`) |
| client | JSHSHIR javobidagi `offer` → `candidate_page._on_next` → `ui/dialogs/offer_dialog.py` |

* **Rozilik bazaga YOZILMAYDI va serverga YUBORILMAYDI** (foydalanuvchi
  qarori; `OfferConsent`, `client/offer/accept/`, `offer_not_accepted` olib
  tashlangan). Server FaceID'ni ofertaga bog'lamaydi. Bazada faqat paneldagi
  tahrirlar qoladi (`OfferRevision` + audit). Rozilik yozuvini, uni qayta
  ishlatishni yoki server tomonidagi to'siqni QAYTARMANG.
* **Har JSHSHIR qidiruvida qaytadan** so'raladi: `Offer.accepted` — shu qidiruv
  natijasining lokal bayrog'i (FaceID'dan qaytsa dialog qayta ochilmaydi),
  keyingi qidiruv yangi `Candidate` beradi. Doim eng oxirgi tahrir ko'rsatiladi.
* **Oferta TESTGA tegishli** — har testning o'z shartlari. Bog'lanish imtihon
  tomonida: testda bittadan ortiq oferta bo'lmasligini baza kafolatlaydi, bitta
  matn bir nechta testga xizmat qiladi. Panelda IKKI kirish, bitta maydon:
  oferta formasidagi «Testlar» (`exams` — ro'yxat TO'LIQ almashtiriladi, boshqa
  ofertadagi test KO'CHADI; `offers.assign_exams`, auditda `added`/`removed`/
  `moved`) va imtihon formasidagi «Oferta». "Bitta amaldagi oferta" yoki
  profil kaliti (`is_offer_required`) QAYTARMANG — test ofertasini global
  matn bosib ketardi. Biriktirilgan ofertani o'chirish — 409 `offer_in_use`
  (jim ajratish oferta qadamini sezdirmay olib tashlardi).
* **Ruxsat — `offers.view` / `offers.manage`** (guruh `exams`), `controls.*`
  va `exams.manage` dan ALOHIDA (huquqiy matn). Paydo bo'lganda bir marta
  `exams.view`/`exams.manage` li rollarga beriladi
  (`seed_base_data.DERIVED_PERMISSIONS`). Panel ruxsatsiz ro'yxatni so'ramaydi
  (`useOptions(..., enabled)`): imtihon formasida oferta, oferta formasida testlar.
* **Ofertani faqat `save_offer` yozadi** (serializer ham) — aks holda tahrirlar
  tarixi jimgina uzilardi. Django admin'da ATAYLAB ro'yxatdan o'tmagan.
* **HTML serverda oq ro'yxat bilan tozalanadi** (`common/html_sanitizer.py`,
  yangi bog'liqliksiz): havola, rasm, jadval YO'Q (kiosk). Tekislash `style`
  VA `align` bilan (Qt atributni o'qiydi). Muharrir imkoniyatlari ro'yxat bilan
  BIR XIL bo'lishi shart.
* **(panel) `RichTextEditor`: `setEditable(..., false)`** — `emitUpdate`
  standarti `update` chiqaradi va bo'sh muharrir `onChange('')` bilan
  tahrirlash formasidagi matnni bosib ketardi (maydon bo'sh ochilardi).
* Client dialogi: matn oxirigacha ko'rilmaguncha belgi o'chiq, belgisiz
  «Roziman» o'chiq; rad etilsa talabgor JSHSHIR sahifasida qoladi. Aylantirgich
  handleri `_alive` bilan himoyalangan (o'chirilayotgan `QTextBrowser`
  `rangeChanged` chiqaradi — access violation).

### Kompyuter raqami va inventar kodi — IKKI BOSHQA SAVOL

| | `Computer.number` | `inventory_code` |
|---|---|---|
| Nimani belgilaydi | XONADAGI O'RIN (stolda) | MASHINANING O'ZI |
| Mashina almashtirilsa | qoladi | o'zgaradi |
| Kim ishlatadi | operator, talabgor | buxgalteriya, administrator |
| Unikal | **bino ichida** | tizim bo'ylab |

Kompyuter jadvalidagi unikallik (hammasi shartli — tirik yozuvlar orasida):

| Cheklov | Maydonlar | Ko'lam |
|---|---|---|
| `unique_computer_zone_number` | `zone`, `number` | bino ichida, `number IS NOT NULL` |
| `unique_computer_zone_ip` | `zone`, `ip_address` | bino ichida |
| `unique_computer_inventory_code` | `inventory_code` | tizim bo'ylab |
| `unique_computer_uuid_mac` | `machine_uuid`, `mac_address` | tizim bo'ylab, ikkalasi bo'sh emas |
| `unique_computer_mac` | `mac_address` | tizim bo'ylab, bo'sh emas |

`machine_uuid` O'ZI unikal EMAS (bir partiyadagi platalarda bir xil) —
`unique_computer_machine_uuid` olib tashlangan (migratsiya serverda yaratiladi).

* Raqam ro'yxatlarda birinchi, saralash `["zone", "number", "inventory_code"]`.
* **Raqam ixtiyoriy**, `0` qabul qilinmaydi.
* `unique_computer_zone_number` shartli (`deleted_at IS NULL AND number IS
  NOT NULL`) — hisobdan chiqarilgan mashina raqamni band qilmaydi.
* **Ekrandagi nom bitta joyda** — `Computer.label` ("№12 · INV-001"):
  server serializer'da beradi, frontend `utils/labels.ts:computerLabel`
  (ro'yxatda raqam alohida ustun), client handshake'dagi tayyor qiymat.
  `verify_machine` xabarlari ham shu nomni ishlatadi.
* **Client uni sarlavhada yirik nishonda ko'rsatadi**
  (`ui/widgets/brand.py:SeatBadge`, `header._brand_block`, `set_seat`):
  faqat raqam (raqamsizda inventar kodi), to'liq nom tooltip'da,
  biriktirilmagan bo'lsa yashirin. Kataklarda `pc` YO'Q
  (`WorkstationHeader` — `fields=("region", "zone", "mac", "ip")`).
  Imtihon sahifasida sarlavha yo'q. Logotipdan keyin — TASHKILOT NOMI
  (`version.COMPANY_DISPLAY_NAME`) va ostida bosqich; test nomi va xodim F.I.Sh.
  sarlavhada YO'Q (ekran oldida talabgor).
* **Logotip — fayl** (`client/resources/images/logo.png`; PyInstaller'da
  `--add-data "resources;resources"`). Topilmasa vidjet yashirinadi.
  Login/tarmoq sahifalarida oq rangda, `BrandBackdrop.make_logo`.
  O'rnatilgan dastur IKONKASI — boshqa manba, `logo_bba.svg` (muhr),
  build'da `installer/make_icon.py`: Figma SVG'si (`pattern` ichida PNG)
  QtSvg'da bo'sh chiziladi — o'zi o'qiydi; ≤ 48 px — faqat ichki «BBA»
  belgisi (`_SMALL_MARK`), ≤ 48 px o'tkirlanadi.
* **Yangi katak IKKI joyga**: `ContextChips.FIELDS` va `set_values` imzosi
  (`*` bilan qat'iy — faqat `FIELDS` ga qo'shish login'dan keyin
  `TypeError` beradi). Ko'rsatilmaydigan katak qiymati jimgina tashlanadi.

**Excel import** (`devices/computer_import.py`, `computers/import/` +
`import-template/`, panel `ComputerImportDialog`). Ustunlar: `dtm_id`,
`zone_number` (tashqi raqamlar), `machine_uuid` va `mac_address` (ikkalasi
MAJBURIY — bo'sh MAC qatori xato), `number`, `inventory_code` (bo'sh —
`AUTO-<UUID hex>-<MAC hex>`). HAMMASI YOKI HECH NARSA (panel avval
`dry_run`). "Allaqachon ro'yxatda" — JUFTLIK bo'yicha (`services.
match_identity`, handshake bilan bitta qoida): ro'yxatdagi juftlik
o'tkazib yuboriladi, UUID bir xil + MAC boshqa qator — YANGI kompyuter.
Shu UUID'li MAC'siz eski yozuv bor bo'lsa — xato (avval unga MAC kiritiladi).
Yagona tahrir: UUID'siz eski yozuv MAC + o'sha bino bo'yicha topilsa unga
faqat `machine_uuid` yoziladi (`to_bind`/`bound`). Viloyat admini faqat o'z
viloyatiga. `Computer.ip_address` ixtiyoriy (`devices.0010`, NULL
`unique_computer_zone_ip` ga tushmaydi). **Zararli faylga qarshi —
openpyxl'dan OLDIN** (`_check_archive`, `_scan_sheet`): ochilgan hajm
≤ 20 MB (5 MB lik zip ichida GB'lab XML bo'ladi), varaqni `expat` bilan
oldindan o'qish (DTD yo'q, qator raqami ≤ 10 001, qatorda ≤ 256, jami
≤ 100 000 katak), `iter_rows` doim `max_row`/`max_col` bilan (aks holda
fayl aytgan `<dimension>` gacha to'ldiriladi). Buzilgan fayl — 400, 500 emas.
Panelning CSV eksporti formula boshini (`= + - @`) `'` bilan zararsizlantiradi
(`utils/exportCsv.ts`).

### Kompyuter broni (`exams.ComputerBooking`)

**"Test sessiyasi" — `ExamSchedule`** (imtihon + vaqt + bino/`NULL` =
barcha binolar), `ExamSession` emas. Bitta qator = sessiyadagi bitta kompyuter:

| Maydon | Ma'nosi |
|---|---|
| `schedule`, `computer` | joy (juftlik unikal) |
| `is_active` | shu sessiyada ISHCHI (`Computer.is_active` dan BOSHQA) |
| `is_booked` + `pinfl` | biriktirilgan talabgor; bazada bog'langan (`CheckConstraint`) |

Bir JSHSHIR bir sessiyada bitta joyda — `unique_booking_schedule_pinfl`.

**Mantiq bitta joyda — `apps/exams/bookings.py`** (panel, tashqi API, Django
admin, client tekshiruvi):

* `generate_seats` (`generate/`) — har ishchi kompyuterga bo'sh qator,
  takroriy chaqiruv xavfsiz (`ignore_conflicts`).
* **Qo'lda tuzish — `zone-computers/`** (GET `?schedule=&zone=`, POST
  `{schedule, zone, add, remove}`; panel sarlavhasidagi «Biriktirish» →
  `components/bookings/SessionComputersDialog.tsx`: viloyat → bino, ikki
  panel, ko'p tanlash + drag). Sessiyadan olib bo'lmaydigan joy
  (`bookings._seat_lock`): band, `finished_count > 0` (tarix +
  `bookings_enforced`), ochiq sessiya shu kompyuterda (erkin rejimda joy
  start'gacha band emas). Har kompyuter alohida — rad etilgani `skipped`.
  Avtomatik `assign/` joylarni FAQAT doirada birorta joy bo'lmasa yig'adi
  (`_next_free_seat`) — aks holda qo'lda qoldirilgan zaxira qaytib kirardi.
* **Biriktirish PATCH emas — `assign/`** (`schedule`, `pinfl`, ixtiyoriy
  `computer`/`zone`): `computer` yo'q — eng kichik raqamli bo'sh joy
  (`select_for_update(skip_locked)`); talabgorning joyi bo'lsa o'sha
  (idempotent); boshqa `computer` — KO'CHIRISH (auditda `move`). `PATCH`
  faqat `is_active`.
* `bulk-assign/` — har qator alohida tranzaksiya va natija, audit bitta.
* `release/`, `stats/` (`total`/`booked`/`free`/`broken`/`broken_booked`/
  `finished`). Band joyni o'chirib bo'lmaydi.

**Imtihondagi talabgorning joyi qo'lda bo'shatilmaydi/ko'chirilmaydi**
(409 `seat_in_use`; "imtihonda" = shu `schedule` + JSHSHIR bo'yicha
`TERMINAL_STATUSES` dan tashqari sessiya, `ready` ham —
`bookings.active_session`). Qoida servisda; panel tugmalarni o'chiradi
(`SeatMap.seatInExam`). Joy faqat sessiya orqali bo'shaydi:

| Yakun | Joy |
|---|---|
| platformaning `finished_session` (client, `completed`) | bo'shaydi |
| chetlashtirish (PANEL) | bo'shaydi |
| «Sahifani yopish» (sessiya OCHIQ qoladi), dasturdan chiqish (Ctrl+Q), `expired`, "shaxs rad etildi" | band |

Bo'shatish yakun bilan BITTA tranzaksiyada (`session._release_seat` →
`bookings.release_after_session`; `finish_session(completed=True)`,
`terminate_session(release_seat=True)` — faqat panelning
`sessions/{id}/terminate/`). `meta.seat_release` + audit; client javobida
`seat_released` + `seat`. `completed` standarti `false` (eski client).

**`finished_count` / `last_finished_at` `bookings_enforced` ga KIRADI** —
aks holda oxirgi talabgor yakunlagach tekshiruv jimgina o'chardi.

**«Band» qatorida qolgan sessiyalar (imtihon tugagan, joy band) — panelda
qo'lda bo'shatiladi, YAKUN sifatida** (`bookings._release_locked`;
`release/`, `bulk-release/`, Django admin — bitta qoida): talabgorning shu
bronidan KEYIN yakunlangan sessiyasi bo'lsa (`_ended_on_booking`:
`finished_at >= booked_at`) — `finished_count`/`last_finished_at` +
sessiyada `meta.seat_release` (`by: panel|admin`, `actor`; bor bo'lsa
tegilmaydi); kelmagan talabgor — oddiy `_clear`. Izsiz bo'shatishni
QAYTARMANG: yakunlaganlarning joyi shu yo'l bilan bo'shasa
`bookings_enforced` jimgina o'chardi va bron rejimida qaytgan talabgorning
joyi (`meta.seat_release.booking_id`) yo'qolardi.

**Yakunlab chiqqan talabgor QAYTA KIRADI** (foydalanuvchi qarori, 16.12.2026;
ilgari faqat administrator qayta biriktirsa, erkin rejimda
`candidate_already_finished` — olib tashlangan, QAYTARMANG). «Yakunlash»
ham, chetlashtirish ham — har kirish yangi sessiya (`attempt_no`):

| Rejim | Qayerga | Joy band emas bo'lsa |
|---|---|---|
| bron | FAQAT o'z (yakunda bo'shagan, oxirgi) joyiga — `bookings._returning_seat` → `released_seat` | boshqa stolda — `wrong_computer` + o'z joyi; joy boshqaga berilgan — `seat_not_booked` (administrator yangi joy beradi); buzilgan — `seat_out_of_service` |
| erkin | istalgan bo'sh stol (`_free_seat`, oddiy bronsiz talabgordek) | — |

Ikkalasida joy JSHSHIR tekshiruvida BAND QILINMAYDI (`auto_assign`), start'da
qaytadi (`claim_for_session`). Sessiyasi bo'lmagan bronsiz talabgor
avvalgidek `seat_not_booked`. Test — `exams/tests/test_reentry.py`.
Platformaning o'zi qayta kirishni rad etishi mumkin (`data.status` false) —
bu bizning qoidamiz emas.

* **`bulk-release/`** (`{"schedule", "ids"}` yoki `{"schedule", "all":
  true}` + ro'yxat query'si, `BulkSelectionMixin`): `schedule` MAJBURIY,
  tanlov unga qisqartiriladi; BITTA tranzaksiya, qatorlar ID tartibida
  qulflanadi, sessiyalar bitta so'rovda (`_sessions_by_pinfl`);
  imtihondagi talabgor — `skipped` (`in_exam`), xato emas;
  ≤ `BULK_RELEASE_LIMIT` (2000); audit bitta (`ExamSchedule`,
  `bulk_release`). Javob `released`/`finished`/`skipped`.
* Filtr `?session_ended=true` (band + oxirgi sessiya yakunlangan,
  `get_queryset` da — "filtrga mos hammasi" ham shuni oladi) va
  `stats.ended_booked`. Panel: ogohlantirish, ro'yxatda «Imtihoni tugagan»
  + ommaviy amal (`isRowSelectable` = `SeatMap.seatReleasable`), xaritada
  «Tanlash» rejimi (`SeatGrid pickMode/picked/canPick`, yopishqoq
  `PickBar`, tasdiqda tarkib — tugaganlar/kelmaganlar). «Sahifani yopish»
  dagi ochiq sessiya bu yerga tushmaydi — avval chetlashtiriladi.

Ruxsatlar: `bookings.view` / `bookings.manage`
(`exams.0007_booking_permissions`). Tashqi tizim JWT bilan kiradi.

**JSHSHIR tekshiruvida** (`lookup_candidate` → `resolve_candidate_seat`,
platformaga so'rovdan OLDIN). Bron sessiya darajasida yoqiladi (birorta
biriktirish bo'lsa); `REQUIRE_COMPUTER_BOOKING=true` majburiy qiladi.

| Kod | Holat |
|---|---|
| `seat_not_booked` (403) | joy yo'q |
| `seat_out_of_service` (409) | joyi buzilgan |
| `wrong_computer` (409) | boshqa stolda; `details.seat`, `details.current` |
| `device_binding_mismatch` (409) | stol to'g'ri (juftlik mos), qurilma boshqa kompyuterga biriktirilgan |

"Shu mashina" — client yuborgan (`machine_uuid`, `mac_address`) juftligi
(`bookings._physical_computer` → `find_computer_by_identity`); eski clientda
MAC, ikkalasi yo'q bo'lsa qurilma biriktiruvi. UUID yuborilgan, lekin juftlik
tanilmagan (UUID mos, MAC boshqa) — "shu stol" EMAS, qurilma biriktiruvi
ham uni shu stol qilmaydi (`wrong_computer`, `details.current = null`).
Faqat bino ichida.

**Ikki rejim — imtihon profilida `Setting.is_booking`** (standart `True`,
client'ga `booking.required`; server o'qiydi — `lookup_candidate`):

| | `True` (bron) | `False` (erkin joylashuv) |
|---|---|---|
| Bronsiz talabgor | `seat_not_booked` (bron yuritilsa) | sessiyaga KIRITILGAN (joyi yig'ilgan), ishchi, bo'sh stolda o'tadi |
| Joy qachon band | oldindan (panel/API) | `proctoring/start/` da, kuzatuv bilan bitta tranzaksiyada (`bookings.claim_for_session`) |
| Oldindan biriktirilgan | o'z joyiga | o'z joyiga (bron qoidalari) |
| Bo'shatish | jadvaldagidek | bir xil |

* Erkin rejim kodlari (409): `computer_not_in_schedule` (bazada yo'q yoki
  joyi yig'ilmagan — "bazada bor" yetmaydi), `computer_out_of_service`,
  `computer_busy`. `details.current` — shu stol. Yakunlab chiqqan talabgor
  ham shu qoidalar bilan qayta kiradi (yuqoridagi jadval).
* **Shu mashinada TASHLAB KETILGAN joyni yangi talabgor egallaydi**
  (foydalanuvchi qarori, 16.12.2026; ilgari `computer_busy` va faqat panel
  bo'shatardi). `bookings.takeover_plan` — joy egasining:
  OCHIQ sessiyasi — faqat AYNAN shu qurilma + shu kompyuterda VA (kuzatuv
  client tomonidan to'xtatilgan — `proctoring_state = completed`, ya'ni
  «Sahifani yopish»/hisobdan chiqish — YOKI Redis heartbeat
  `HEARTBEAT_TIMEOUT` dan eski); YAKUNLANGAN sessiyasi (Ctrl+Q bilan chiqish,
  `expired`) — `_ended_on_booking` bo'yicha (paneldagi «Bo'shatish» qoidasi).
  Tirik imtihon (kuzatuv ishlayapti, heartbeat yangi) HECH QACHON olinmaydi;
  Redis o'qilmasa — tirik; oldindan biriktirilgan, hali kelmagan egasining
  joyi — yo'q. JSHSHIR tekshiruvi joyga TEGMAYDI (`seat.takeover: true`
  belgisi); egallash start'da (`claim_for_session`, qulf ostida, shart
  QAYTA tekshiriladi, belgisiz — avvalgidek band): egasining ochiq sessiyasi
  `session.close_abandoned` (`expired`, `meta.taken_over_by`; Redis va panel
  xabari `on_commit` — start yiqilsa egasining sessiyasi va tokeni joyida),
  joy yakun sifatida (`seat_release.by = takeover`, `session`), yangi
  sessiyada `seat_assigned.took_over` + audit. Faqat erkin rejim: bron
  rejimidagi qaytish (`_returning_seat`) belgini bermaydi. Test —
  `exams/tests/test_takeover.py`. «Sahifani yopish» PAROLSIZ qoladi
  (foydalanuvchi qarori, 16.12.2026: ma'lum bo'lgan holda) — kompyuter
  oldidagi har kim ochiq imtihon sahifasini yopib, joyni keyingi talabgorga
  bo'shatishi mumkin; himoya — yangi talabgor FaceID'dan o'zi bo'lib o'tadi,
  iz auditda va ikkala sessiya `meta` sida.
* JSHSHIR tekshiruvi joyni BAND QILMAYDI — `seat.auto_assign: true`
  (`meta.seat` ga muzlaydi, start AYNAN shunga qaraydi). FaceID/kamera
  darvozasida qolgan talabgor stolni egallab qolmasligi uchun.
* Start'da joy olinmasa (oraliqda band/buzilgan) — tranzaksiya qaytadi,
  sessiya tirik (`session_blocked`); iz `meta.seat_assigned` + audit
  `by: session_start`. `REQUIRE_COMPUTER_BOOKING` faqat bron rejimiga.
* **Jadvalsiz imtihon** (`REQUIRE_EXAM_SCHEDULE=false`, seans yo'q) bronni
  chetlab o'tmaydi: erkin rejimda yoki `REQUIRE_COMPUTER_BOOKING=true` da —
  409 `exam_schedule_missing` (platformadan OLDIN); faqat ikkalasi yumshoq
  bo'lsa tekshiruvsiz o'tadi. Ilgari jadval yo'qligi bronni jimgina o'chirardi.

**Challenge qurilmaga bog'langan** (`session._require_pending_device`):
`face/verify/`/`face/attempt/` boshqa qurilmadan kelsa `SessionNotFound`,
challenge sarflanmaydi (avval `peek`, keyin `consume`). Muvaffaqiyatda
`seat` `ExamSession.meta.seat` ga muzlatiladi.

**Xato tafsiloti tuzilgan** — `DomainError(extra=...)` → `error.details`.
Client: `ApiWorker.failed_details` → `ui/widgets/seat_notice.py:SeatNotice`.

**Panel** — `/computer-bookings` (`pages/ComputerBookings.tsx`); standart
ko'rinish — joylar xaritasi (`components/bookings/SeatMap.tsx`,
`?view=list` — jadval). Chapda viloyatlar (`groupRegions`, brauzerda
yig'iladi) → binolar (`?region=&zone=`), bino avtomatik tanlanmaydi.
Ustunlar soni kartaning haqiqiy kengligidan (`ResizeObserver`).
**500 o'rindiq tez** (`SeatGrid`): o'rindiq — oddiy `<button>` +
data-atributlar, stil bitta blokda (`seatStyles`), `memo`, bitta tooltip
(`HoverTip`), `content-visibility: auto`. **O'rindiqqa MUI
`Tooltip`/`ButtonBase`/`sx` QAYTARMANG.** Ma'lumot:
`computer-bookings/zones/` (GROUP BY) va `seats/?zone=` (sahifalanmaydi,
2000 chegara), ikkalasi `?schedule=` talab qiladi. Viloyat administratori
umumiy (`zone=NULL`) jadvallarni ko'radi (faqat o'qish).

### FaceID integratsiyasi (`/api/v1/integrations/faceid/`)

Tashqi FaceID tizimi (FastAPI) Face ID'dan o'tgan nomzodni shu yerda bron qiladi.

| Endpoint | Nima |
|---|---|
| `GET schedules/` | tugamagan (`ends_at >= now`) faol sessiyalar |
| `GET schedules/{id}/computers/` | ishchi kompyuterlar (buzilgan/raqamsiz yo'q), band bo'lsa `pinfl` |
| `POST book/` | `bookings.assign` — panel bilan bir xil, idempotent |

* Kirish — `X-API-Key` (`integrations/authentication.py`), JWT qabul
  qilinmaydi. `FACEID_API_KEY` (production'da ≥ 32 belgi), bo'sh kalit
  hammasini rad etadi. So'rov `FACEID_API_USER` nomidan; rol RESPUBLIKA
  darajasida bo'lishi shart (`RepublicLevelIntegration`).
* Bino — `region_dtm_id` + `zone_number`, kompyuter — `Computer.number`
  (ichki ID'lar mos kelmaydi).
* `seat_in_use`/`seat_unavailable` (409) — qaror, qayta urilmaydi.

### BBA Console integratsiyasi (`apps/bba`, panel `/bba` «Agent PC», `/bba/jobs` «Agent joblar»)

BBA Console — BOSHQA tizim (har kompyuterda agent; API `bba_agent_api.md`).
Biz uning mijozimiz: hudud → xona → kompyuter, holat, inventory/hardware ID,
job va Wake-on-LAN. Sozlama `.env` `BBA_*` (`settings.BBA_CONSOLE`, endpoint
yo'llari ham `BBA_PATH_*`); production'da faqat `https` + CA (`BBA_CA_FILE`,
`manage.py bba_console fetch-ca|check|sync|unblock`).

| Nima | Qachon | Qayerda |
|---|---|---|
| holat (`/devices`, 500 ga 1 so'rov) | `BBA_STATUS_POLL_SECONDS` (15 s, beat `bba.poll`) | `BbaDevice.status`, o'zgargani → `ws/bba/` |
| hudud/xona | 5 daqiqa (poll ichida) | `BbaRegion`/`BbaRoom` |
| inventory | 6 soatdan eski + yangi kompyuter (`bba.sync_inventories`, 120 s byudjet) | `BbaDevice.inventory` + ID'lar |

* **Console'da push YO'Q** — "real vaqt" = so'rov oralig'i; panel faqat
  O'ZGARGAN qatorlarni oladi va keshda o'rnida yangilaydi (`useBbaLive`).
  Holatlar: `online` = yoniq, `offline_graceful` = o'chirilgan,
  `offline_unexpected` = aloqa uzilgan (tok/kabel/qotish).
* **Limit 300 so'rov/daqiqa**: ro'yxat va tafsilot MAHALLIY nusxadan; Console'ga
  faqat amallar, «Yangilash» va tafsilotdagi tarixlar. Qatorlar o'chirilmaydi
  (`is_visible=False`, `missing_since`).
* **Login himoyasi** (`client.py`): token umumiy keshda (24 soat); rad etilgan
  login 5 daqiqa ESLAB qolinadi — Console 5 xatodan keyin hisobni bloklaydi.
  POST (job) qayta urinilMAYDI (javobi yo'qolgan job yaratilgan bo'lishi mumkin).
* **Bizning kompyuter bilan bog'lash — (UUID, MAC) juftligi**
  (`services.link_computers` → `devices.services.match_identity`): jismoniy
  MAC'lardan biri mos. Faqat UUID yoki faqat MAC bo'yicha bog'lanmaydi.
  «Ro'yxatga qo'shish» — `ComputerSerializer` orqali (bitta qoida), UUID/MAC
  inventory'dan (`identity.extract`, placeholder'lar tashlanadi; standart MAC —
  shlyuzli faol adapter, client yuboradigani). IP — shu adapterning inventory'dagi
  IPv4 manzili (`identity.ip_for_mac`, APIPA tashlanadi; `BbaDevice.primary_ip` —
  faqat ko'rsatish, identifikator EMAS); binoda band bo'lsa bitta qo'shishda xato,
  ommaviyda IP'siz qo'shiladi.
* **Dastur ikonkasi Console'da YO'Q** (`InstalledSoftware` — `name`/`version`/
  `scope`): ikonka va turi NOMDAN (`components/bba/icons.tsx:APP_RULES`), masofaviy
  boshqaruv/ekran yozish/o'yin — `risk` (ro'yxat boshida, qizil).
* **Job katalogi bitta joyda** — `bba/jobs.py` (panel `bba/job-types/` dan
  oladi); xavfli tur `confirm` siz rad. Kim yuborgani — `BbaJob` (+ audit
  `bba_job`); holat Console'dan poll ichida (`refresh_jobs`).
* Ruxsatlar: `bba.view`, `bba.manage` (qo'shish, hudud bog'lash, sinxron; import
  uchun `devices.manage` ham), `bba.jobs` (job/WoL — avtomatik berilmaydi).
  Viloyat xodimi faqat `BbaRegion.region` orqali bog'langan hududni ko'radi
  (avtomatik nom bo'yicha bog'lanmaydi); WebSocket guruhini server tanlaydi.
* **Panel standarti — viloyat → xona ko'rinishi** (`components/bba/BbaRoomsView.tsx`,
  jadval `?view=list`, viloyat `?region=`): sonlar `devices/tree/` (bitta GROUP BY),
  plitkalar `devices/by-room/?bba_region=<id|none>` (sahifasiz, 3000 chegara, javob
  `results` da — `useBbaLive` uni o'rnida yangilaydi). Plitka oddiy `<button>` +
  `data-status`, tooltip — `title` (`SeatGrid` qoidasi).
* `.env` `BBA_ENABLED=false` (testda `settings/test.py` mahkamlaydi) — vazifalar
  darhol qaytadi, panel "sozlanmagan" deydi.

### Mashina tekshiruvi (Machine UUID + MAC) — ikkinchi darvoza

`X-Device-ID` mashinani EMAS, client nusxasini belgilaydi (obraz bilan
ko'chadi). **Kompyuter identifikatori — (`machine_uuid`, `mac_address`)
JUFTLIGI.** Faqat UUID yetmaydi: arzon platalarda SMBIOS UUID bir partiyada
bir xil — UUID bir xil, MAC boshqa ikki mashina IKKI BOSHQA kompyuter. Faqat
MAC ham yetmaydi (tarmoq kartasi bilan almashadi).

**Qidiruv qoidasi BITTA joyda** — `devices/services.py:find_computer_by_identity`
(sof qismi `match_identity`); handshake (`verify_machine`), ro'yxatdan
o'tish (`resolve_computer`), JSHSHIR tekshiruvidagi stol
(`bookings._physical_computer`), Excel import va panel serializer'i FAQAT
shuni chaqiradi. Tartib: (a) (UUID, MAC) aniq mos yozuv; (b) topilmasa va
shu UUID bilan faqat BITTA yozuv bor, unda MAC yo'q — o'sha eski yozuv
(o'tish davri); (c) aks holda — topilmadi. UUID bo'yicha "eng yaqini"
TANLANMAYDI. Faqat UUID yoki faqat MAC bo'yicha taxminiy moslik QO'SHMANG.

| Qatlam | Qoida |
|---|---|
| model | `unique_computer_uuid_mac` (juftlik), `unique_computer_mac` (MAC tizim bo'ylab); `machine_uuid` NULL mumkin va o'zi unikal EMAS |
| shakl | `normalize_machine_uuid` va `normalize_mac` (katta harf, ikki nuqta) — client bilan AYNAN bir xil; panel, import, Django admin (`ComputerAdminForm`) kanonik shaklda yozadi; eski yozuvlardagi `2c-f0-...` shakli qidiruvda ham tanilanadi (`match_identity`) |
| panel | UUID yangi kompyuterda MAJBURIY (bor UUID'ni o'chirib bo'lmaydi); MAC yangi VA tahrirlanayotgan yozuvda MAJBURIY |
| client | UUID va MAC handshake, `candidate/lookup/`, `devices/register/` da; sarlavhada UUID ko'rsatilmaydi |
| sessiya | `ExamSession.machine_uuid` — kompyuter yozuvidan |
| qurilma | `DeviceToken.reported_machine_uuid` / `reported_mac` — client o'lchagani (`record_handshake`, ishonchsiz, faqat diagnostika) |

* Client WinAPI orqali o'lchaydi (`system_info.machine_identity`,
  `winapi_net.py`); server baholaydi (`devices/services.py:verify_machine`),
  ko'lam — qurilmaning BINOSI.
* **Client `Computer.mac_address` / `machine_uuid` ga HECH QACHON yozmaydi.**
  Yagona istisno — UUID'ni bir marta bog'lash (`bind_machine_uuid`): yozuvda
  UUID yo'q, MAC aynan mos va shu (UUID, MAC) juftligi boshqa yozuvda yo'q
  (`machine_uuid IS NULL` sharti `UPDATE` ichida), audit
  `meta.machine_uuid_bound`. Shu UUID boshqa yozuvda (boshqa MAC bilan)
  bo'lishi bog'lashni to'smaydi.
* **`Computer.ip_address` — identifikator EMAS, tavsif: uni handshake YURITADI**
  (`devices.services.sync_computer_ip`, test `devices/tests/test_computer_ip_sync.py`).
  Kompyuterlar IP'siz yuklanadi, manzil DHCP'dan — mashina aytgan joriy LAN
  IP (MAC bilan bitta adapter) yoziladi, FAQAT `verify_machine` `ok` VA
  juftlik bilan (`legacy_no_mac` emas) — klonlangan/ko'chirilgan client
  boshqa mashina manzilini yozmasin. Yaroqsiz manzil (loopback, APIPA,
  link-local) yozilmaydi (`usable_lan_ip`). Bino ichida to'qnashuv
  (`unique_computer_zone_ip`): eski egasi oflayn — undan olinadi (DHCP
  qayta bergan); onlayn (`PRESENCE_TTL` ichida shu IP'ni aytgan) — hech kim
  o'zgartirilmaydi, WARNING log. Qo'lda kiritilgan IP ham mashinanikiga
  almashadi. Har o'zgarish auditda (`meta.ip_address` old/new, eski egasida
  `moved_to_computer`). IP ruxsat qarorida ishlatilmaydi (`is_ip_allowed` —
  server ko'rgan manzil); `resolve_computer` da — faqat UUID ham MAC ham
  yo'q eski client uchun oxirgi zaxira. Login handshake client keshidagi
  IP'ni yuboradi — dastur ishlab turganda manzil o'zgarsa, «Yangilash» yoki
  qayta ishga tushirish yangilaydi.
* UUID yubormaydigan eski client — `_verify_by_mac` (`basis="mac"`, o'zgarmagan).

| `status` | Ma'nosi | Kim tuzatadi |
|---|---|---|
| `ok` | juftlik qurilma biriktirilgan kompyuterniki (yoki `bound`; MAC'siz eski yozuv — `legacy_no_mac: true` + WARNING) | — |
| `mismatch` | juftlik binodagi BOSHQA kompyuterniki (xabarda ikkala nom) | administrator qurilmani qayta biriktiradi |
| `not_found` | UUID mos, MAC boshqa va bunday juftlik binoda yo'q (xabarda yozuvdagi va mashina aytgan MAC) | administrator MAC'ni yangilaydi yoki ortiqcha adapter o'chiriladi |
| `not_found` | client MAC yubormadi ("MAC aniqlanmadi") — maydonni bo'sh yuborish tekshiruvni chetlab o'tmaydi | adapter/dastur |
| `not_found` | UUID binoda yo'q | administrator yozuvni to'g'rilaydi |
| `inactive` | hisobdan chiqarilgan (UUID mos bo'lsa MAC farqidan ham USTUN) | — |
| `unknown` | identifikator yo'q | dasturni yangilash |

`ok` dan boshqasi `allowed=False`. Yumshatish — `REQUIRE_MACHINE_MATCH=false`
(eski nomi `REQUIRE_MAC_MATCH` ham o'qiladi). **Bu kredensial emas,
inventarizatsiya intizomi.** Rad etilgan tekshiruv audit yozmaydi.

**Server ham majburlaydi** (faqat client UI emas): `true` da
`candidate/lookup/` `session.require_machine_match` bilan qayta tekshiradi
— bron xatolaridan KEYIN, platformadan OLDIN — va 409
`machine_not_verified` (`details.status`, matn handshake'niki) qaytaradi.
`face/verify/` alohida tekshirilmaydi: challenge shu qurilmaga bog'langan.
Testlarda lookup juftlik bilan chaqiriladi (`factories.machine_of`);
`settings/test.py` bayroqni `True` ga mahkamlaydi.

**MAC'siz eski yozuvlar (o'tish davri)** — o'chirilmaydi va to'xtatilmaydi:
(b) qoida bo'yicha faqat UUID bilan tanilanadi (`legacy_no_mac`). Shu UUID'li
ikkinchi yozuv (MAC bilan) qo'shilishi bilan moslik TO'XTAYDI — endi UUID
mashinani ajratmaydi va administrator eski yozuvga MAC kiritishi kerak.

* **Tekshiruv**: `python manage.py audit_machine_identity [--zone ID]` (faqat
  o'qiydi): MAC'siz kompyuterlar, bir xil UUID'li guruhlar, oxirgi
  `reported_mac` yozuvdagidan farq qiladiganlar (ular hozir `not_found`).
  Panel `/device-tokens` yon varag'ida ikkala MAC yonma-yon, farq —
  ogohlantirish rangida.
* **Amaliy shartlar**: imtihon mashinasida bitta faol tarmoq adapteri
  (Wi-Fi o'chiq — aks holda marshrut unga o'tganda MAC "o'zgaradi" va
  mashina `not_found` oladi); tarmoq kartasi almashtirilsa MAC'ni panelda
  administrator yangilaydi.

**Apparat izi `muid:<UUID>|mac:<MAC>`** (`system_info.hardware_fingerprint`,
server `services.fingerprint_for`; MAC kanonik; `muid:` prefiksi — ikki
tomonli SHARTNOMA). Iz so'rovdagi `mac_address` bilan BITTA adapterdan.
O'tishlar (`is_fingerprint_upgrade`, etalon JIMGINA yangilanadi):
`MAC|host|OS|arch` → yangi — eski izdagi MAC client MAC'i bilan mos;
`muid:<UUID>` → `muid:<UUID>|mac:<MAC>` — UUID mos VA izdagi MAC KOMPYUTER
YOZUVIDAGI MAC bilan mos (yozuvda MAC yo'q — anomaliya). Aks holda
`fingerprint_changed`. **Administrator juftlikni o'zgartirsa** (panel yoki
Django admin; masalan monoblok Wi-Fi'ga o'tdi) etalon
`services.rebaseline_fingerprints` bilan yangi juftlikka ko'chadi — O'CHIRILMAYDI,
`fingerprint_for` qiymatiga almashtiriladi, faqat etaloni ESKI juftlikka teng
qurilmalar (shubhalisi anomaliyasini saqlaydi); qaysilari — auditda
`fingerprint_rebaselined`. **`devices/register/` da "o'sha mashinami" (eski
`device_id` ni qaytarish) — JUFTLIK bo'yicha** (`views._is_same_machine`):
so'rovdagi (UUID, MAC) == kompyuter yozuvidagi; iz faqat juftlikni
solishtirib bo'lmaydigan eski holatlarda. Aks holda bir xil UUID'li ikkinchi
mashina birinchisining `device_id` sini olardi.

**`mismatch` tuzatishi — panelda qayta biriktirish** (`/device-tokens` →
«Boshqa kompyuterga biriktirish»). `PATCH device-tokens/{id}/` FAQAT
`computer` ni o'zgartiradi (auditda `rebind`; hisobdan chiqarilgan
mashina va boshqa viloyat rad). Holat faqat `approve/` (kutayotganni
tasdiqlaydi / bloklanganni blokdan chiqaradi) va `revoke/` (sabab
majburiy). Sahifada tab sonlari — `stats/`.

**To'rtta manzil, to'rtta ma'no**:

| Qiymat | Kim aniqladi | Nimani bildiradi |
|---|---|---|
| `DeviceToken.reported_lan_ip` | client | qaysi MASHINA |
| `Computer.ip_address` | client, faqat juftlik mos bo'lsa (`sync_computer_ip`) | kompyuterning JORIY LAN manzili (panel) |
| `DeviceToken.last_ip` | server | so'rov qaysi manzildan kelgan |
| `DeviceToken.public_ip` | server, operator login'ida | binoning TASHQI manzili |

`ExamSession.ip_address` ga birinchisi (yo'q bo'lsa manba manzili), qolganlari
`meta.network` da (`source_ip`, `public_ip` — panelda «Tashqi IP»). Bu
qiymatlar faqat bayonnoma uchun — ruxsat qarori emas.

**Tashqi IP'ni FAQAT server aniqlaydi** (`devices.services.check_client_login`):
operator (`client.operate`) client'ga login qilganda so'rov kelgan manzil
`AllowedPublicIp` dagi AYNAN IP yozuviga mos kelsa — o'sha manzil, aks holda
bo'sh (tarmoq yozuviga mos kelgani kompyuterning o'z manzili). Client
ipify kabi tashqi xizmatga so'rov YUBORMAYDI va qaytarmang: yopiq tarmoqda
ishlamaydi, client aytgan qiymatni esa tekshirib bo'lmaydi. Ruxsat, binoni
aniqlash (`resolve_zone_by_ip`) va chiqish paroli viloyati — FAQAT server
ko'rgan manzil (`client_ip`).

### Toza mashina: IKKI TOZALOVCHI

| | `app_closer.py` | `threat_scanner.py` |
|---|---|---|
| Mezon | ko'rinadigan OYNA | dastur KIMLIGI |
| Nishon | har qanday dastur | katalogdagi dastur |
| Oynasizni ko'radimi | yo'q | ha |
| Xizmatga tegadimi | yo'q | to'xtatadi |
| Yopish | `WM_CLOSE`, keyin majburan | darhol majburan |

Tartib: avval `app_closer`, keyin `threat_scanner`.

**`app_closer`** (`CLOSE_OTHER_APPS`, standart = `KIOSK_MODE`): yopiladigan
narsa DASTURLAR — ko'rinadigan, sarlavhali, yuqori darajali oynasi bor,
joriy foydalanuvchi nomidan. Himoya: o'z jarayonlar daraxti (QtWebEngine),
himoyalangan nomlar, boshqa hisoblar.

**`threat_scanner` — nom bo'yicha qidirmaydi.** Belgilar ishonchlilik
tartibida (`process_identity.py`): Authenticode imzo egasi → PE
`OriginalFilename` → `ProductName`/`FileDescription` → Windows xizmat nomi →
tinglanayotgan port → fayl nomi (zaxira).

* Imzo KECHIKTIRILADI (faqat arzon belgilar javob bermasa va
  `%SystemRoot%` dan tashqarida); natija `(yo'l, mtime, hajm)` bo'yicha keshlanadi.
* **Imzo o'qiladi, tekshirilmaydi** — savol "kim imzolagan deb da'vo
  qilinyapti", zanjir tekshiruvi tarmoqqa bog'liq.
* **Keng vendor imzosi katalogga kirmaydi** ("Google LLC" Chrome'ni tutardi);
  Chrome Remote Desktop `OriginalFilename`/`ProductName` bilan.
* **NVIDIA overlay** (ekranni yozadi; Alt+Z/F9/F10/F1 — standart qulf
  ro'yxatida, production shablonida ham): qoida FAQAT `nvsphelper64.exe`
  (yopilgach tugmalar ishlamaydi, o'zi qaytmaydi). `NVIDIA Overlay.exe`
  ni qo'shmang — `nvcontainer` 1 s da qaytaradi, har imtihonda aybsiz
  hodisa bo'lardi; NVIDIA imzosi bo'yicha ham emas (drayver, CUDA).
* **Versiya resursi satri birinchi NUL da kesiladi**
  (`process_identity._resource_text`): ba'zi binarlarda uzunlik baytda.
* **Avval xizmat, keyin jarayon** (aks holda SCM qayta ko'taradi);
  `sweep()` tozalashdan keyin qayta skanerlaydi.
* Qidiruv tartibi: `BUILTIN_RULES` → `Setting.rdp_objects` →
  `FALLBACK_RULES` (keng kalit so'zlar `generic_remote` OXIRIDA — boshqa
  qoidalarni soyalamasligi uchun).
* **`blocking` `category` dan kelib chiqmaydi**: aniq vendor qoidasi
  to'sadi; kalit so'z va paneldagi yozuv to'smaydi (`is_blocking` standart
  `False`) — lekin baribir yopiladi va yoziladi.
* **Kernel darajasida o'ldirish yo'q va bo'lmaydi.** Userland'da o'ldirib
  bo'lmaydigan narsa imtihonni TO'SADI (`check_readiness` → `PolicyIssue`).
* **Admin huquqisiz tozalash yarim qoladi** → `survivors` → to'siq
  (`Setting.is_threat_block_exam=False` ogohlantirishga tushiradi; zaxira
  `THREAT_BLOCK_EXAM`).

Uchta muhit savoli (`process_identity.py`):

* `in_remote_session()` — `SM_REMOTESESSION`: o'z seansimiz masofaviy →
  to'g'ridan-to'g'ri to'siq.
* `foreign_rdp_sessions()` — `WTSEnumerateSessions` +
  `WTSClientProtocolType == 2`. `rdp_foreign_session` faqat IMTIHON DAVOMIDA
  yakunlanadi (`neutralize(end_rdp_sessions=True)`, `WTSLogoffSession`,
  disconnect emas); ishga tushishda va "Davom etish" da faqat qayd + to'siq.
  O'z seansimiz va 0-seans hech qachon yakunlanmaydi. Terminal serverli
  muassasa: `THREAT_SCAN_ALLOW` ga `rdp_foreign_session`.
* `host_virtualization()` — BIOS registrining 7 maydoni; qisqa belgilar
  (`xen`, `kvm`, `qemu`) faqat butun so'z (`detect_vm_marker`). VDI:
  `THREAT_ALLOW_VIRTUAL_HOST=true`.

| Qachon | Nima | Natija |
|---|---|---|
| Ishga tushish (`main`, Qt'dan oldin) | `sweep()` | modulda saqlanadi, imtihon boshida oqimga (`_report_startup_threats`) |
| "Davom etish" | `sweep()` fon thread'ida | `check_readiness` → modal |
| Imtihon davomida (15 s) | `scan()` + yo'q qilish | hodisa oqimi |

Jiddiylik: yo'q qilingan — `HIGH`, qolgan — `CRITICAL` (darhol yoziladi);
`neutralized` bayrog'i proktor uchun hal qiluvchi.

`.env`: `THREAT_SCAN_ENABLED` (standart = `KIOSK_MODE`), `THREAT_SCAN_ALLOW`,
`THREAT_ALLOW_VIRTUAL_HOST`.

### Bitta ekran: ortiqcha monitorlar o'chiriladi

`DeviceWatcher` ikkinchi monitorni `multi_monitor` hodisasi bilan aniqlaydi,
`services/display_control.py` esa uni ish stolidan UZADI.

* **Qt'dan OLDIN** (`main._disable_extra_monitors`) va `app_closer` dan oldin.
* Asosiy monitor va ko'zgu drayverlariga tegilmaydi.
* **Uzishda `dmFields` = `DM_POSITION|DM_PELSWIDTH|DM_PELSHEIGHT`**;
  `DM_BITSPERPEL`/`DM_DISPLAYFREQUENCY` qo'shilsa drayver
  `DISP_CHANGE_BADMODE` (-2) qaytaradi. Qaytarishda beshalasi.
* `CDS_UPDATEREGISTRY` bilan — asl `DEVMODE` saqlanadi va chiqishda
  QAYTARILADI (`finally`). Admin huquqi kerak emas.
* `SetDisplayConfig(SDC_TOPOLOGY_INTERNAL)` faqat noutbukda ishlaydi.
* **Duplicate (klon) rejimi — alohida yo'l**: ikkala monitor BITTA manbada,
  ya'ni `EnumDisplayDevices` ham, Qt `screens()` ham bitta ekran ko'radi.
  Monitorlar `QueryDisplayConfig` faol yo'llari bo'yicha sanaladi
  (`display_control.active_targets`), ortiqchasi `SetDisplayConfig`
  (`SDC_USE_SUPPLIED_DISPLAY_CONFIG | SDC_SAVE_TO_DATABASE`) bilan o'chadi
  (`disable_clones`; qoladi — noutbuk ichki paneli, bo'lmasa birinchisi),
  asl konfiguratsiya `restore` da qaytadi. `DeviceWatcher` sonni
  `max(Qt, fizik)` dan oladi (`display_changed` + 3 s so'rov) va duplicate'ni
  imtihon DAVOMIDA ham o'chiradi (manba o'zgarmaydi — oyna joyida);
  extend esa faqat ishga tushishda uziladi.

`.env`: `DISABLE_EXTRA_MONITORS` (standart = `KIOSK_MODE`),
`RESTORE_MONITORS_ON_EXIT`.

### Qo'shimcha qurilmalar (fleshka, telefon, naushnik...)

Imtihon boshidan yakunigacha (`DeviceWatcher` hayoti) nima ulandi/uzildi —
`peripheral_connected` / `peripheral_removed`, faqat QAYD (to'smaydi), log
va panel (`integrity` turkumi). Client `services/peripherals.py`, fon
thread'i `device_watch._PeripheralScanner` (`WM_DEVICECHANGE` →
`system_events.devices_changed` + 4 s so'rov).

| Manba | Nimani ko'radi |
|---|---|
| SetupAPI, `ContainerId` bo'yicha guruh | USB/SD shinadagi fizik qurilma (fleshka 4-5 tugun = BITTA qurilma) |
| `GetLogicalDrives` | disk harfi (ichki kartaridardagi SD karta, tarmoq diski), kalitda tom seriyasi |
| Core Audio (faol) | jakli naushnik, Bluetooth naushnik |

* "Kompyuter" konteyneri (`ROOT_CONTAINER`) — ichki, tashlanadi; faqat
  BT dagi konteyner tashlanadi (juftlangan BT ulanmagan paytda ham "bor"
  — ulanishni audio manba ko'radi).
* Tur ustuvorligi `KIND_SEVERITY` tartibida; **kamera audiodan oldin**
  (veb-kamerada mikrofon bor). Jiddiylik: disk/telefon 3, tarmoq/kamera/
  audio/BT 2, sichqoncha/boshqa 1; uzilish 0–1.
* Boshida ulanganlar ham (`at_start`), lekin sichqoncha/klaviatura,
  kamera, BT adapter emas; ichki qattiq disklar emas. Boshida O'QILMAGAN
  manba keyin o'qilganda ham `at_start` (`_present_events`) — jim
  boshlang'ich QAYTARMANG: dastur ochilishidan oldin ulangan fleshka
  butun imtihon davomida ko'rinmay qolardi. Boshdagi disk harfi faqat
  OLINADIGAN (2) bo'lsa va yagona `storage` qurilma bo'lsa unga
  biriktiriladi (tarmoq diski, CD — alohida; MTP telefon harf olmaydi).
* **«Davom etish» da operatorga OGOHLANTIRISH** (to'siq emas):
  ulangan fleshka/tashqi disk/telefon (`peripherals.attached_storage` —
  `PeripheralTracker.start` bilan BITTA qoida, `STORAGE_KINDS`;
  `policy._check_peripherals`). Tahdid skaneri bilan bitta fon
  chaqiruvida, bir-biridan mustaqil (`exam_select_page._scan_machine`);
  audio o'qilmaydi (`snapshot(sources=)`). `device.detect_peripherals`
  o'chiq bo'lsa tekshirilmaydi.
* Yangi narsa 2-ko'rinishda tasdiqlanadi; disk/telefon disk harfini
  kutadi (bitta hodisa, `drives` bilan); o'qilmagan manba "uzildi" EMAS.
* Server ballni faqat jiddiylik ≥ 2 da qo'shadi
  (`ingest._PERIPHERAL_RISK_MIN_SEVERITY`).
* Panelda `Setting.is_detect_peripherals`; client faqat server
  `device.detect_peripherals` ni yuborsa yoqadi (yuqoridagi batch qoidasi).
* Aniqlanmaydi: telefonga ulangan mikronaushnik, cho'ntakdagi telefon,
  faqat zaryad kabeli.

### "Client ishlab turibdi" (presence)

`client/presence/` — client har 45 s da yengil signal yuboradi; oraliqni
server aytadi (`config.network.presence_interval` =
`devices.services.PRESENCE_PING_INTERVAL`; zaxira `PRESENCE_PING_MS`).
**Sessiya talab qilinmaydi**; imtihon davomida alohida signal yo'q —
heartbeat presence'ni yangilaydi.

| Qatlam | Nima uchun | Muddat |
|---|---|---|
| Redis `dev:online:{device_id}` | hozir ishlayaptimi, kim kirgan, imtihondami | `PRESENCE_TTL` (100 s, ≥ 2× oraliq) |
| `Computer.status` + `last_seen_at` | panelda SQL saralash/filtr | doimiy |

DB yozuvi daqiqada bir marta (`PRESENCE_DB_INTERVAL`, cheklovchi Redis'da);
`DeviceToken.last_used_at` har signalda. Redis yo'q bo'lsa DB orqali.

Panel: `/device-tokens` («Client» ustuni, «Kirgan xodim», «Oxirgi faollik»,
`?online=true`), `/computers` («Holat», «Oxirgi signal»), Dashboard. Ikkala
ro'yxat 30 s da o'zi yangilanadi (`ResourcePage refetchInterval`).

### Kamera tekshiruvi va kuzatuv darvozasi

**Tekshiruv FAQAT "kamera ishlaydimi"** (foydalanuvchi qarori). Ishlaydi =
oqim ochildi va TIRIK kadr keldi (`CameraState.ONLINE`; o'lik/qora oqim
hisoblanmaydi). FPS, rezolyutsiya, kechikish, yuz, yorug'lik, burchak
O'LCHANMAYDI va baholanmaydi — QAYTARMANG (ilgari 14 tekshiruv bor edi,
operator kun boshida sifat ogohlantirishlari bilan ikkilanardi; shaxs
baribir FaceID'da). Sahifada jonli kadr va vazifa tanlovi YO'Q, yagona amal
— pastdagi «Tekshirish».

**Client — `ui/widgets/camera_panel.py`** (sof qism `proctoring/camera/measure.py`):
sahifa ochilganda (`refresh`) AVTOMATIK, «Tekshirish» — xuddi shu + qurilmalarni
qayta aniqlash. Ro'yxat (`camera/config/` + `discover_async`) → hamma kamera
BIR VAQTDA ochiladi → birinchi tirik kadr «Ishladi», `LOCAL_TIMEOUT_S` (12) /
`IP_TIMEOUT_S` (15) ichida kelmasa «Ishlamadi» + oqimning o'z sababi → oqimlar
DARHOL yopiladi (FaceID o'sha kamerani ochadi) → rolli kameralar serverga
(sifat maydonlarisiz). Kechikkan javob avlod raqami bilan tashlanadi (`_gen`).
**«Davom etish» o'chiq** (`exam_select_page._camera_block`): tekshiruv ketmoqda,
istalgan kamera (zaxira ham) ishlamadi, kamera yo'q, server rad etdi yoki
javob bermadi; tekshirilmagan/eskirgan — faqat `check_required` da. Kamera
sababi o'ng kartada TAKRORLANMAYDI (1366x768 ga sig'maydi) — «Tayyorgarlik»
qatori va chapdagi xabar.

**Server qaror qiladi** (`services/camera_check.py`, client'ning `ok`/`passed`
i qabul qilinmaydi), kodlar `{rol}_{tekshiruv}`:

| Holat | Natija |
|---|---|
| kamera yo'q (`{rol}_available`) | siyosat talab qilsa (`primary_required`/`secondary_required`) to'siq, aks holda tekshirilmaydi |
| bor, ishlamadi (`{rol}_works`: ochilmadi yoki `frames == 0`) | DOIM to'siq (majburiy bo'lmasa ham) |
| virtual (`{rol}_virtual`, `allow_virtual` siz) | DOIM to'siq — xavfsizlik, sifat emas |

Natija Redis'da (`cam:check:{device_id}`, `CAMERA_CHECK.SNAPSHOT_TTL`) va
`proctoring/start/` da `ExamSession.camera_check` ga ko'chiriladi. Eski client
kameralarni alohida tekshirib `measured=False` yuboradi — server oldingi
o'lchovni birlashtiradi (`_merge_measurements`: `SNAPSHOT_TTL` va qurilma
almashgani), tekshirilmagani `{rol}_checked`.

**`client/proctoring/start/` — yagona darvoza**: `exam/access/` dan keyin,
WebView'dan OLDIN. Rad javoblari: `camera_check_required` (takrorlash) va
`camera_check_failed` (uskunani tuzatish). `REQUIRE_CAMERA_CHECK=false`
birinchisini o'chiradi. Rad etilganda sessiya TIRIK qoladi
(`session_blocked`, `session_lost` dan alohida), client FaceID sahifasiga qaytadi.

**Qaytilganda yuz qayta solishtirilmaydi** (`faceid_page._enter_resume`,
challenge sarflangan). Uch amal: «Imtihonni boshlash» (`exam/access/` +
start qayta), «Kamerani tekshirish» (`_go_to_exam(hold_session=True)`;
boshqa imtihon tanlansa sessiya yopiladi), «Boshqa talabgor» (sessiya
`completed` siz yopiladi, bron saqlanadi).

Majburiylik clientga oldindan aytiladi —
`proctoring.camera.check_required` (`policy.check_readiness` to'siq qiladi).

**Muddat OXIRGI tekshiruvdan** (4 soat, `CAMERA_CHECK_TTL`) va bir nechta
talabgorga xizmat qiladi. `camera/check/` javobida `expires_in` (soniya,
saqlanmagan bo'lsa `0`; suratchaga yozilmaydi) → `AppState.camera_check_until`
(monoton soat, `reset_flow` tozalamaydi). JSHSHIR sahifasi muddat tugagan
yoki `_CHECK_MARGIN_S` (10 daq) qolgan bo'lsa qidiruvni YUBORMAYDI va kutish
paytida (30 s) ogohlantiradi — aks holda "Yakunlash" dan keyingi talabgor
yuzdan o'tib bo'lgach rad etilardi. `expires_in` yo'q (eski server) — to'silmaydi.

**"Sahifa ochilmoqda" ekrani** (`ui/widgets/launch_screen.py`, MD3, to'liq
QPainter; ekran matnida "test" so'zi YO'Q — foydalanuvchi qarori) —
`ExamWebViewPage.start()` dan platformaning BIRINCHI `LoadSucceeded`
igacha; qadamlar: imtihon → oyna → sahifa
(`loadProgress` foizi). Xato ekrani chiqqanda (`described` bor, to'silgan lokal manzil,
host, renderer qulashi), rad javobi, `stop`/`finish` da yopiladi;
`ERR_ABORTED` (yo'naltirish) uni yopmaydi; 45 s xavfsizlik chegarasi.
Statik qatlam `QPixmap` da keshlanadi, har kadrda faqat qadamlar va
progress (`update(rect)`) — Chromium bilan bitta thread. Chromium konteksti
operator JSHSHIR yozayotganda oldindan ko'tariladi
(`ExamWebViewPage.prewarm_browser`, `_on_exam_selected`; birinchi profil
0.4–1.5 s, keyingilari ~1 ms).

**Brauzer menyusi O'CHIQ** (`web_view` — `NoContextMenu`): Qt standart
menyusida «Back» bor (talabgor platformaning oldingi sahifalariga qaytardi).
Qotgan sahifani yangilashning yagona yo'li — amallar menyusidagi
«Sahifani yangilash» (`_on_reload_clicked`, tasdiq `ReloadDialog`): xato
ekranidagi bilan bitta yo'l (`_reload_page`, GET — forma qayta
yuborilmaydi). Serverga hodisa ketmaydi (`client_anomaly` ballga qo'shilardi).

**Imtihon sahifasida doimiy panel YO'Q — bitta SHAFFOF tugma**
(`ui/widgets/exam_menu.py:ExamActionMenu`, MD3 FAB menu, pastki o'ng):
yopiq holatda fon ~28%, ostidagi test matni o'qiladi; vidjet faqat tugma
o'lchamida (atrofni bosishni to'smaydi). Bosilganda to'rt band: aloqa,
sahifani yangilash, texnik muammo, **«Sahifani yopish»** (eng uzoqda).
«Sahifani yopish» (`_on_close_clicked`) — TASDIQSIZ va sessiyani
YAKUNLAMAYDI (foydalanuvchi qarori; ilgari «Imtihonni yakunlash» +
`FinishDialog` edi): dalil `finish` dagi tartibda ketadi, oxirida faqat
`proctoring/stop/` (`_finish_with_recording(finish_session=False)`),
mashinada hammasi to'xtaydi (`stop()`), `page_closed` → `MainWindow.
_on_page_closed`: `reset_flow` + JSHSHIR sahifasi, `_close_held_session`
CHAQIRILMAYDI. Sessiya `in_progress`, joy band: shu talabgor shu
kompyuterda qayta kirsa eski sessiya yopiladi (`_replace_previous_on_device`),
boshqa kompyuterda — proktor yakunlaguncha; erkin rejimda shu kompyuterga
kelgan BOSHQA talabgor start'da joyni egallaydi va eski sessiya yopiladi
(`bookings.takeover_plan`). Tashqariga bosish
(YUTILMAYDI), Esc, 8 s harakatsizlik yopadi. Hammasi bitta `paintEvent`
da — bola vidjet/uslub jadvali shaffof fonni buzardi. Doimiy panelni
qaytarmang: u test sahifasining pastki qismini yopib turardi.

**«Texnik muammo» — imtihon profilidan** (`Setting.is_enable_check_tp` —
yoqilgan, `technical_problem_limit` — bitta sessiyada nechta xabar, 0 —
cheklanmagan; client'ga `technical_problem.{enabled,limit}`). O'chiq profilda
band yashirin (`ExamActionMenu.set_item_visible`; aloqa va yakunlash
yashirilmaydi). Chegarani SERVER sanaydi (`TechnicalProblemReportView`,
sessiya qatori `select_for_update`): javobda `remaining` (`None` —
cheklanmagan), 403 `technical_problem_disabled`, 409
`technical_problem_limit`; client `remaining == 0` yoki shu kodlarda bandni
yashiradi — o'z hisobini yuritmaydi (qayta ishga tushsa yo'qotardi).

**Kompyuter raqami — pastki CHAP burchakda suzadi**
(`ui/widgets/brand.py:FloatingSeatTag`, `ExamWebViewPage._show_seat`):
nazoratchi zalda mashinani raqam bilan qidiradi, imtihon sahifasida esa
sarlavha yo'q. Yashil yarim shaffof kapsula + oq chiziq (oq va to'q test
sahifasida ham ko'rinadi), `WA_TransparentForMouseEvents` — ostidagi test
bosiladi. Raqam "№" SIZ va yirik (36 px, «KOMPYUTER» yorlig'i ustida;
foydalanuvchi qarori), kenglik ≥ `_MIN_WIDTH`. Raqam yo'q — inventar kodi,
biriktirilmagan — yashirin (`SeatBadge` qoidasi; sarlavhadagi `SeatBadge`
da "№" qoladi). Snackbar raqam VA uning ustidagi kamera oynasidan yuqoriga
ko'tariladi (`ExamWebViewPage._update_message_inset`,
`CameraPreview.home_extent` / `placement_changed`). Raqam va kamera
shriftida oila ANIQ (`setFamilies`) — `QPainter.setFont` oilani vidjet
shriftidan olardi va o'lchov bilan chizish farq qilardi.

**Talabgorning o'z kamerasi — kompyuter raqami USTIDA suzuvchi oyna**
(`ui/widgets/camera_preview.py:CameraPreview`, `Setting.is_exam_camera_preview`
standart YOQIQ → `face.preview_in_exam`): talabgor yuzi kadrda ko'rinib
turganini o'zi ko'radi. Ko'zgu (chap-o'ng almashgan), kamera nisbatida,
kesilmagan. **Uy joyi — raqam kapsulasi** (`dock=ExamWebViewPage._seat_dock`,
foydalanuvchi qarori): ochiq oyna kapsula ustida, chap cheti bir tekisda
(`DOCK_GAP`); «—» bilan yig'ilgan dumaloq tugma (`COLLAPSED_SIZE`) kapsula
ustida MARKAZDA va SURILMAYDI; bosilsa oyna yana raqam ustida ochiladi
(surilgan joy yig'ishda unutiladi). Raqamsiz mashinada (kapsula yashirin) —
ochiq oyna ham, yig'ilgan tugma ham PASTKI CHAP burchakda (`margin` chetdan;
foydalanuvchi qarori): kamera doim chapda, pastki o'ng — faqat amallar
tugmasi; snackbar baribir kameradan yuqorida (`home_extent`). **ALOHIDA OYNA, skrinshot va ekran
yozuviga TUSHMAYDI**: asosiy oynaga tegishli `Qt.Tool` oyna +
`SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)` (`exclude_from_capture`,
har yangi HWND'ga `showEvent` da) — skrinshotda (`grabWindow`) ham, GDI
yozuvda ham uning o'rnida ostidagi test sahifasi (o'lchangan, Win11).
Kamera skrinshotda faqat ostidagi tasmada qoladi. Windows 10 2004
(build 19041) dan; eskisida oyna rasmga tushadi — `WDA_MONITOR` QO'YMANG
(rasmda qora to'rtburchak). FOKUS OLMAYDI (`WindowDoesNotAcceptFocus`,
`WA_ShowWithoutActivating`) — klaviatura test sahifasida qoladi, soxta
`window_blur` yo'q. Alohida oyna sahifa vidjetlari USTIDA turadi, shuning
uchun ular ko'ringanda yashirinadi (`ExamWebViewPage._preview_obscured`,
taymerda: "Sahifa ochilmoqda", kutish qoplamasi, ochilgan menyu —
`ExamActionMenu.is_open`, modal dialog); yangi qoplama/menyu qo'shsangiz —
shu ro'yxatga. Koordinatalar ekranda, chegara va joy SAHIFAGA nisbatan
(`_area`). Ochiq oyna suriladi (joyi sahifaning o'ng/pastki chetidan masofa
sifatida saqlanadi), yig'ilgani — yo'q. Oynada FAQAT
tasvir — ball, ramka, "yuz topildi" belgisi QO'SHMANG (FaceID foizi
yashirilganining sababi). Kadr kamerani OCHMAYDI: manba
`ExamWebViewPage._preview_frame` (supervisor yoki FaceID ishchisi,
`_screenshot_cameras` bilan bir qoida), eskirgani — "tasvir yo'q". Kamera
platformaga qarzda — oyna yashirin (`set_suspended`). Hammasi bitta
`paintEvent` da, `QGraphicsEffect` yo'q, taymer ~12 kadr/s.

### IP kamera holati va paneldagi jonli ko'rish

**Holat haqiqiy RTSP `DESCRIBE` bilan** (`devices/camera_probe.py`,
`devices.probe_cameras` — 60 s, `maintenance`), client yo'li va
kredensiali bilan (Basic/Digest, `socket`). TCP port yetmaydi.

| `status` | Ma'nosi |
|---|---|
| `online` | 200, oqim bor |
| `error` | javob bor, rad ("Login yoki parol noto'g'ri", "RTSP yo'li topilmadi") |
| `offline` | javob yo'q |

`last_seen_at` — oxirgi ONLINE, `last_checked_at` — oxirgi tekshiruv.
`update()` bilan yoziladi (`save()` emas). Parallel (`check_cameras`).
Server bino tarmog'idan tashqarida bo'lsa `CAMERA_PROBE_ENABLED=false`.

**Jonli ko'rish — MJPEG oqimi** (`devices/camera_live.py`,
`cameras/{id}/live/`, `multipart/x-mixed-replace`, ~10 kadr/s, 1280 px).
Panel `fetch` bilan o'qiydi (`components/cameras/mjpegStream.ts` —
`Authorization` saqlanadi) va faqat eng yangi kadrni `createImageBitmap` +
canvas bilan chizadi. O'quvchi qoidalari (kechikish o'smasligi uchun, o'lchangan):

* `CAP_PROP_N_THREADS=4`;
* har kadrda faqat `grab()`, `retrieve()` faqat yuboriladiganida;
* miqyoslash va JPEG alohida thread'da (bir o'rinli pochta qutisi);
* yuborish kamera ritmida (har N-kadr, tezlik `grab()` oraliqlaridan);
* kechikish qo'riqchisi: oxirgi 20 `grab()` medianasi < 12 ms holati 1.5 s
  cho'zilsa oqim qayta ochiladi. `POS_MSEC` ga tayanmang.

Javob `CAMERA_LIVE_STREAM_SECONDS` (60) dan keyin tugaydi, panel darhol qayta
ulanadi. Bir vaqtdagi oqimlar `CAMERA_LIVE_MAX_STREAMS` (2), to'lsa 503
`camera_viewer_busy`. `X-Accel-Buffering: no`. Panel 5 daqiqadan keyin
to'xtaydi. `snapshot/` API qoladi. Ruxsat `devices.manage` (GET ham), audit
`camera_live_view` (10 daqiqada bitta yozuv).

OpenCV (`opencv-python-headless`) serverda faqat shu yerda, dangasa import.
**`requirements.txt` UTF-8** — PowerShell 5.1 da `pip freeze >
requirements.txt` yozmang (UTF-16 qiladi).

### RTSP kredensiali — cheklangan berish

`HandshakeView` kameralarni **kredensialsiz** qaytaradi. Kredensial —
`client/camera/stream/`, `camera_id` bo'yicha (`role` faqat audit uchun):

* faqat shu kompyuterga biriktirilgan, faol, o'sha binodagi kamera
  (`devices.services.camera_for_computer`, ro'yxat bilan bir qoida);
* har berish `AuditLog` da (`camera_credential_issue`,
  `CAMERA_STREAM_GRANT_TTL` 15 daq takrorni to'sadi);
* client faqat xotirada saqlaydi (`RtspSource` manzilni funksiya sifatida oladi).

Kredensialning o'zi muddatsiz — **ekspluatatsiya qoidasi**: kameralarda
faqat o'qish huquqli alohida hisob, davriy almashtiriladi.

**"Talabgor kadrdan chiqdi" (`student_left_frame`, jiddiylik 2)** —
`behavior_analyzer._observe_identity`: talabgor yuzi (yuqoridagi
`is_candidate_face`) kadrning chap/o'ng chetida (`face_identity.side_offset`
≥ 0.7 yoki chetdan kesilgan) `ProctoringPolicy.left_frame_s` (3) soniya.
FAQAT GORIZONTAL — ilgari vertikal ham olinardi va pastga qaragan talabgor
"kadr chetida" bo'lardi; o'rnidan turishni `no_face` aytadi. Panelda
o'chiriladi (`enable_left_frame` → client `proctoring.checks.left_frame`);
o'chirilgan turni server ESKI client yuborsa ham qabul qilmaydi
(`ingest.disabled_event_types`: `push_events_batch` va dalil yuklash —
200 `skipped`, saqlanmaydi). Yangi o'chiriladigan tekshiruv —
`_CHECK_EVENT_TYPES` ga.

**Dalil — bir turga daqiqada bitta** (`recorder.EVIDENCE_TYPE_COOLDOWN_S`,
kalit tur + obyekt klassi): hodisa har safar yoziladi, takror KADR/KLIP
yasalmaydi. Usiz takror hodisalar `_MAX_PENDING` navbatidan haqiqiy dalilni
(telefon) siqib chiqarardi. Statistikada `suppressed_evidence`.

### Temporal, fusion va xavf balli

**Bitta kadr hech qachon qaror emas** (`behavior/temporal_engine.py`):
ketma-ket kadr ≥ `min_frames` VA davomiylik ≥ `min_duration_ms` VA o'rtacha
ishonch ≥ `min_confidence`. Tasdiqlangan shart ochiq qoladi (`track_id`
bilan bitta hodisa), yopilish `release_ms` kechikish bilan. Ikki darajali
holatlar (`no_face`, `gaze_away`) — ogohlantirish, keyin shubha; epizod
tugagach bayroq tozalanadi.

**Fusion tarkibiy hodisalarni o'chirmaydi** (`behavior/event_fusion.py`),
"yuqori shubha" ustiga qo'shiladi, `fused_from` zanjirni saqlaydi.

**Xavf balli** (`proctoring/services/risk.py`):

* **Pasayish LAZY** (daqiqasiga N ball, o'qilganda/qo'shilganda
  hisoblanadi; fon vazifasi yo'q). `risk_breakdown` tarkibi PASAYMAYDI.
* Pasayish `now` parametrida, cooldown Redis TTL'da (atomik bo'lishi shart).
* **Cooldown turga xos** (`risk.cooldown_for`): `EventRiskWeight.cooldown_s`
  (>0) → siyosatdagi `risk_event_cooldown_s`. `0` — "siyosatdagi qiymat",
  "cooldown yo'q" emas. Og'irlik va cooldown bitta kesh yozuvida
  (`controls:risk_weights:v2`). Jadval bo'sh — `ingest.RISK_WEIGHTS` zaxira.
* **`EventRiskWeight` da jiddiylik yo'q** (`controls.0011`) — jiddiylikni
  client beradi.

### AI modullari (`client/proctoring/`)

Modullar **xulosa chiqarmaydi** ("telefon, 0.94"); hodisa temporal qatlamda
tug'iladi.

| Modul | Nima beradi | Model |
|---|---|---|
| `identity/` | yuzlar, embedding, 106 nuqta | `buffalo_l` (bundle'da) |
| `detection/` | obyekt ramkalari | `yolo/*.onnx` (yo'q) |
| `pose/` | 17 kalit nuqta | `pose/*.onnx` (yo'q) |
| `gaze/` | yaw/pitch/roll, ko'z ochiqligi | modelsiz (solvePnP) |
| `tracking/` | `track_id` | modelsiz (numpy ByteTrack) |

* **Yangi bog'liqlik qo'shilmaydi** — `numpy`, `cv2`, `onnxruntime`.
  MediaPipe, `scipy`/`lap`/`torch` rad etilgan.
* `InferenceEngine` bitta implementatsiya; provayderlar — parametr, qaror
  `hardware/performance_profile.py` da.
* Model yo'q — modul jimgina o'chadi (`ModelNotFound`).

**Bosh holati ishoralari empirik** (`gaze/head_pose.py`, faqat
`_apply_convention` da o'zgartiring): `yaw > 0` — kadrning o'ng tomoniga,
`pitch < 0` — pastga, frontal ~0 (standart 3D modelda +Y yuqoriga,
solvePnP frontalda `pitch ≈ ±180` berardi).

**Nigoh mutlaq burchakka tayanmaydi**: sessiya boshida ~3 s kalibrlash
nol deb olinadi; tarqoqlik > 12° bo'lsa kalibrlash BEKOR qilinadi.

### Dalil (evidence) — skrinshotdan ALOHIDA

| | Skrinshot | Dalil | FaceID kadri |
|---|---|---|---|
| Model | `ProctoringScreenshot` | `EvidenceArtifact` | `FaceVerificationLog` |
| Yuklash | `client/screenshots/upload/` | `client/evidence/upload/` | `face/verify/`, `attempt/`, `periodic/` |
| Tur | rasm | `frame` yoki `clip` | rasm |
| Sabab | platforma buyrug'i | tasdiqlangan hodisa | yuz tekshiruvi |
| Berish | `screenshots/{id}/file/` | `evidence/{id}/file/` (`evidence.view`) | `face-logs/{id}/file/` (`evidence.view`) |
| Tozalash | `purge_expired_screenshots` | `purge_expired_evidence` | `purge_expired_face_images` (faqat FAYL) |

* **Kamera klipi faqat AI kuzatuv yoqilganda** (hodisa ≥
  `evidence_min_severity`). `ProctoringPolicy.is_enabled=False` bo'lsa
  `evidence.enabled=False` — klip yo'qligi nosozlik emas.
* **Klip serverga yuklanmaydi** — mashinada qoladi, serverga manzili
  (`LocalRecording`). `EvidenceArtifact.Kind.CLIP` obyekt storage uchun qoldirilgan.
* **Kirish tekshiruvida ikki rasm**: jonli kadr (`image_path`) va hujjat
  rasmi (`reference_image_path`), panelda yonma-yon
  (`face-logs/{id}/file/?kind=reference`). Test davomida hujjat rasmi
  yuborilmaydi. Ikkala fayl birga tozalanadi.
* Storage qayta ishlatiladi (`common/screenshot_storage.py`, `evidence/`
  shoxi) — barcha fayl tizimi qoidalari amal qiladi.
* **Video tekshiruvi rasmdan zaif** (serverda ffmpeg yo'q): sehrli baytlar
  (MP4 `ftyp`, WebM `1A 45 DF A3`), hajm chegarasi, nginx `internal`.
* Kadr va klip alohida muddat (`evidence_clip_retention_days` /
  `evidence_frame_retention_days`); muddat YUKLASH paytida qatorga yoziladi.
* Client dalilni vaqtincha DISKKA yozadi va yuborilgach darhol o'chiradi
  (`proctoring/evidence/recorder.py`) — "diskka yozmaymiz" qoidasidan ongli istisno.
* Halqa bufer hodisadan OLDINGI lahzalarni saqlaydi (640 px,
  `capture_fps`, ~20 MB).

#### Dalil kadridagi belgilar (`boxes`)

**Kadr toza, belgi ustida**: JPEG'ga hech narsa chizilmaydi,
`EvidenceArtifact.boxes` ni panel chizadi
(`components/session/EvidenceCard.tsx`). **Koordinata 0..1**:

    {"label": "Telefon", "kind": "object", "box": [x1, y1, x2, y2], "conf": 0.93}

| `kind` | Rang | Qayerdan |
|---|---|---|
| `object` | qizil | `object_detected` |
| `person` | sariq | `second_person`, `multiple_faces`, `hand_below_desk` |
| `face` | ko'k | `face_mismatch`, `gaze_away`, `student_left_frame`... |
| `student` | yashil | talabgorning o'zi (kontekst) |

Belgilar `behavior_analyzer._mark` da, payload'da `marks` bo'lib
`recorder._boxes_of` ga yetadi, SERVER HODISASIGA KETMAYDI
(`BehaviorEvent.as_payload`). Server tozalaydi (`client_serializers._clean_mark`);
eski piksel formati tushib qoladi va chizilmaydi. Sarlavha — `evidenceTitle`.
SVG `viewBox` kadr o'lchamida, `preserveAspectRatio="xMidYMid meet"`
(`<img objectFit: contain>` bilan bir xil).

### Ekran yozuvi va mashinada qoladigan dalil

| | Skrinshot | Kamera klipi | Ekran yozuvi |
|---|---|---|---|
| Qayerda | mashina va/yoki server (`is_screenshot_local`, `is_screenshot_upload`) | faqat mashina | faqat mashina |
| Serverga | fayl | manzil | manzil |
| Hajm | ~150 KB / javob | ~1-3 MB / hodisa | ~0.55-0.7 GB / 3 soat |
| Model | `ProctoringScreenshot` | `LocalRecording` | `LocalRecording` |

**`client/recordings/` fayl qabul qilmaydi** — manzil, hajm, davomiylik;
takroriy so'rov yangilaydi. **Yo'l ABSOLYUT** (fayl boshqa mashinada, ildiz
har mashinada boshqacha) — "faqat nisbiy yo'l" dan ongli istisno.

#### Mahalliy arxiv (`client/services/local_archive.py`)

Serverga yuborishdan mustaqil ikkinchi nusxa (navbat RAM'da; komissiya
mashinadan dalil so'raydi). Yozish xatosi oqimni to'xtatmaydi.

```
<ildiz>/<test turi>/<test>/<sana>/<sessiya>_<jshshir>_<mac>/
    shot_00001.jpg  evidence_00001.jpg  clip_00001.mp4  screen.mp4
```

* Disk — eng bo'shi, FAQAT qat'iy disk (`GetDriveTypeW`; fleshka/tarmoq
  chetlab o'tiladi). `LOCAL_ARCHIVE_ROOT` avtomatik tanlovni o'chiradi.
* Muddat 30 kun (`LOCAL_ARCHIVE_RETENTION_DAYS`), tozalash ISHGA TUSHISHDA,
  sana papkasi nomi bo'yicha.
* Dev'da `LOCAL_ARCHIVE_ENABLED=false`.

#### Skrinshotdagi kamera tasmasi (`client/services/camera_overlay.py`)

Kameralar ekran USTIGA emas, OSTIGA qo'shilgan tasmaga chiziladi (ekran
yopilmaydi). `primary` — pastki O'NG (har doim), `secondary` — pastki CHAP
(AI kuzatuv ochgan bo'lsa); o'rtada olish vaqti.

* Eskirgan kadr qo'yilmaydi (`CAMERA_FRAME_MAX_AGE_S`, 3 s) — "Kamera
  kadri yo'q" yozuvi.
* Rol almashtirilmaydi (`ProctoringSupervisor.camera_slots`).
* Kamera kadri UI thread'ida, ekran bilan bir lahzada.
* Tasma chizilmasa skrinshot tasmasiz ketadi.
  `Setting.is_screenshot_camera_overlay=False` o'chiradi.

#### Ekran yozuvi (`client/services/screen_recorder.py`)

* **5 FPS, 1600 px, butun ish bitta fon thread'ida** (`_CaptureThread`):
  ekran GDI `BitBlt` bilan (`ScreenGrabber`, ctypes) — Qt `grabWindow` UI
  thread'ni tutardi. Navbat yo'q (RAM).
* **Kodek `mp4v`** (o'lchab tanlangan): MSMF H.264 bitreytni qabul qilmaydi
  (~6 GB/3 soat), `openh264` DLL tarqatishni talab qiladi.
* Sichqoncha kursori chiziladi (`DrawIconEx`); faqat asosiy monitor.
* **Vaqt jadvali qat'iy**: kechikkan kadrda oldingisi takrorlanadi
  (`dropped`), bir martada ≤ 10 s (`_MAX_CATCHUP_SECONDS`).
* **PiP o'ng YUQORI, kichik** (`Setting.screen_record_pip_percent`, 12%).
  Kamera kadri yozuvga qo'shiladi, ekranga emas. Manba: supervisor (AI
  yoqilgan) yoki FaceID ishchisi.
* Kamera provayderi fon thread'idan chaqiriladi
  (`exam_webview_page._recording_frame`) — unga UI vidjetlariga murojaat
  qo'shmang.
* Qora kadr (qulflangan seans) ogohlantirish log'i beradi, yozuv to'xtamaydi.

#### Dalil yig'ish oynasi

Yozuv, skrinshot va klip **testga ajratilgan vaqt** davomida
(`Candidate.duration_minutes`); tugagach `_stop_capture()` (takroriy
chaqiruvga chidamli) — kuzatuvning o'zi (heartbeat, hodisalar, davriy
FaceID) davom etadi. Vaqt kelmasa cheklov yo'q; qo'shimcha vaqt oynani uzaytiradi.

**Hodisalar va yozuv manzili `session/finish/` dan OLDIN, bitta fon
chaqiruvida** (`exam_webview_page.finish` → `_finish_with_recording`:
hodisalar → yozuv → yakun) — token yakunda bekor bo'ladi, `monitor.stop()`
esa yakundan keyin. Navbat UI thread'ida olinadi
(`_collect_final_events`): avval manbalar yopiladi (supervisor —
`stop_pipeline` sinxron, yuz epizodlari), keyin
`SessionMonitor.drain_for_finish` (taymerlar to'xtaydi). Xatolar yakunni
to'smaydi. Chiqishda umumiy byudjet `_EXIT_BUDGET_S` (9 s,
`MainWindow._await` 10 s): yordamchi qadamlar yakunga to'liq timeout
qoldiradi, vaqt qolmasa o'tkazib yuboriladi.

**Chetlashtirilgan sessiya — tokensiz yo'l** (`recordings.session_without_token`):
client har qaydda `session_id` (public_id) ham yuboradi; server qabul qiladi:
xodim JWT + `client.operate`, sessiya AYNAN shu qurilmada, yakunlangan
bo'lsa `RECORDING_LATE_REGISTER_SECONDS` (30 daq) ichida. Token va
`session_id` ikkalasi kelsa MOS bo'lishi shart. Barcha rad — bitta
`session_not_found`. Bu endpointda `LenientSessionTokenAuthentication` —
**boshqa endpointlarga KO'CHIRMANG**. `session_id` UI thread'ida oldindan
olinadi (`_recording_fields`, `ProctoringSupervisor.start(session_id=)`).

**Dasturdan chiqish ochiq imtihonni yakunlaydi**
(`ExamWebViewPage.finish_on_exit`, `MainWindow._shutdown`): "ochiq" —
`_open_platform` dan yakungacha (`_exam_open`); yo'l
`_finish_with_recording` bilan bir xil, har so'rov 4 s timeout
(`_EXIT_REQUEST_TIMEOUT_S`), jami 10 s. `ExitDialog(warning=...)` oqibatni
aytadi. `aboutToQuit` ham ulangan (best-effort). Qamrab olinmaydi: jarayon
o'ldirilishi (serverda `close_stale_sessions`) va JWT muddati tugashi.

### Apparat qachon va qayerga xabar qilinadi

Alohida endpoint YO'Q — handshake'da yuboriladi. Aniqlash (`nvidia-smi` +
onnxruntime, ~0.2–2 s) ishga tushishda fon thread'ida
(`hardware_probe.prefetch()`), bir marta; handshake kutmaydi, bo'sh
qiymatga server tegmaydi.

| Nima | Qayerda |
|---|---|
| `gpu_name`, `performance_profile` | `DeviceToken` ustunlari (filtrlanadi) |
| CPU, RAM, VRAM, provayderlar, `gpu_warning` | `Computer.info_pc` (JSON) |

Handshake profili `override` siz ("mashina nima ko'taradi"); "kuzatuv qaysi
profilda ishladi" — `ExamSession.ai_profile`.

**Profillar ro'yxati uch joyda mos bo'lishi shart**:
`client/proctoring/hardware/performance_profile.py:PROFILES`,
`controls.ProctoringPolicy.GpuProfile`,
`HandshakeSerializer.performance_profile` (+ frontend `AI_PROFILE_LABEL`).

### GPU: model QAYERDA yuklanadi

**"GPU bor" va "GPU ishlatiladi" — ikki boshqa fakt**: CUDA DLL'lari
topilmasa ONNX Runtime JIMGINA CPU'ga tushadi.
`proctoring/hardware/cuda_runtime.py`:

* kutubxonalarni (`nvidia-*`, `torch/lib` pip paketlari) TOPADI va to'liq
  yo'l bilan OLDINDAN yuklaydi (`os.add_dll_directory` yetarli emas);
* yetishmayotganini aytadi — ro'yxat provayder DLL'ining PE import
  jadvalidan o'qiladi (qadalmagan).

Provayderlar ro'yxati BITTA joydan — `cuda_runtime.providers()`
(`FaceEngine.providers()`, `OnnxEngine.load()`,
`gpu_detector._detect_runtime`); `select_profile` shunga tayanadi.

CPU'ga tushish jimgina o'tmaydi: ERROR log, ekranda "Model tayyor — CPU
(GPU ishlatilmadi)", `Computer.info_pc.gpu_warning`. `FACE_REQUIRE_GPU=true`
uni ochiq xatoga aylantiradi (standart `false`).

**`onnxruntime-gpu` versiyasi CUDA nashriga qadalgan**: `1.21–1.23` → CUDA 12 +
cuDNN 9, `1.24+` → CUDA 13 (`client/requirements.txt` izohi). Yechim —
faqat mos nashr. **1.22.0 ga QAYTMANG**: u `dxcore.dll` ni oddiy import
qiladi, Windows 10 1809 da u yo'q va model umuman yuklanmaydi. Hozir 1.23.2.

**`pip install -r requirements.txt` GPU'ni jimgina o'chiradi**: `insightface`
metadata'sida `onnxruntime` (CPU) bor, pip uni `onnxruntime-gpu` ning o'rnini
bosuvchi deb tanimaydi va eng yangi CPU paketini umumiy `onnxruntime/` papkasiga
yozadi (eski `providers_cuda.dll` qoladi — DLL tekshiruvi aldanadi). Keyin:
`pip uninstall -y onnxruntime` + `pip install --force-reinstall --no-deps
onnxruntime-gpu==1.23.2`. `build.ps1` ikkalasi birga bo'lsa to'xtaydi.

**ONNX sessiya sozlamasi BITTA joyda — `proctoring/inference/engine.py:
session_options`** (`OnnxEngine` ham, FaceID ham): spinning O'CHIQ
(`session.intra_op/inter_op.allow_spinning = 0`). Standartda ORT thread'lari
yadroni bo'sh aylantiradi — CPU nashrida FaceID protsessorni 100% band qilardi
(o'lchangan: 83% → 5%, aniqlash hatto tezroq; GPU'ga ta'sir yo'q).
`FaceAnalysis(**kwargs)` `sess_options` ni TASHLAYDI — sozlama yuklash paytida
`model_zoo.PickableInferenceSession` ga beriladi
(`face_engine._insightface_session_options`, `tests/test_onnx_session_options.py`).
Yangi ONNX sessiyasini shu funksiyasiz yaratmang.

### Kuzatuv sikli (`client/proctoring/pipeline.py`)

Barcha modullar bitta thread'da, kadrlar buferlanmaydi (har iteratsiyada eng
oxirgi kadr). Modul chastotasi = min(`policy.fps`,
`PerformanceProfile.limit_fps`), `0` har doim o'tadi. Ikki kamera: `primary`
— shaxs va nigoh, `secondary` — obyekt va poza; dalil buferi har rol uchun alohida.

**`services/proctoring_supervisor.py` — yagona ko'prik**: pipeline tarmoqni
ham, sessiyani ham bilmaydi (`proctoring/__init__.py` shartnomasi).

**AI kuzatuv kamerani egallaydi**: FaceID `CameraWorker` bo'shatiladi, davriy
tekshiruv `pipeline.latest_identity` dan.

### Modal dialoglar (`client/ui/dialogs/`)

Qobiq bitta — `base.py:CardDialog` (ramkasiz, shaffof fon, 28 px karta, soya).

* **Proktor ogohlantirishi `exec()` bilan ochilmaydi** — faqat `show()`
  (`warning_dialog.py`, `ApplicationModal`): `exec()` heartbeat va taymerlarni
  to'xtatardi.
* **Soya uchun joy** (`SHADOW_MARGIN`) — aks holda soya qattiq chiziq bo'ladi.
* **O'raladigan matn — `refit()`** (`heightForWidth`), mazmun o'zgarganda ham
  chaqiring — aks holda yorliq ustma-ust chiziladi.
* **Windows ramkasi — `strip_native_frame`** (`DWMWA_BORDER_COLOR =
  COLOR_NONE`, `DWMWA_WINDOW_CORNER_PREFERENCE = DONOTROUND`), har
  `showEvent` da.
* Dialoglar 520–560 px.
* Til almashtirgich yo'q (dialogda ham, oynada ham); tilni almashtirishning
  yagona yo'li — `alt+shift`, u hech qachon bloklanmaydi (`_NEVER_BLOCKED`).
* **`QInputDialog`/`QMessageBox` ishlatilmaydi.** Yakunlash tasdig'i
  (`finish_dialog.py:FinishDialog`) endi CHAQIRILMAYDI — menyuda
  «Sahifani yopish» tasdiqsiz; dialogni qaytarmang.
* **Imtihon sahifasida xabar suzadi** (`indicators.Snackbar`, pastki chap);
  layoutdagi blok sahifani surardi — u faqat boshqa sahifalarda.
* **Forma xabari — `ui/widgets/notice.py:Notice`** (MD3 tonal blok: chizilgan
  ikonka, sarlavha "nima bo'ldi", matn "nima qilish kerak", chapga tekis;
  `show_message(text, kind, title=)`). Login, imtihon tanlash, JSHSHIR, FaceID
  va dialoglarda BITTA komponent; bron rad javobi ham shu (`SeatNotice(Notice)`).
  `MessageBar` (markazlashgan bitta yorliq) olib tashlangan — qaytarmang.
  Balandlik `_fit` da: o'lchashdan oldin `ensurePolished` (aks holda
  uslubdagi shrift hisobga olinmay oxirgi qator kesiladi) va ICHKI
  layout'lar ham tozalanadi (`_invalidate_tree`). JSHSHIR sahifasida —
  `compact=True` (20 px ikonka, kichik chet/shrift, server matni tooltip'da).
* **Talabgor ko'radigan matnda kuzatuv tafsiloti YO'Q**: skrinshot, ekran
  yozuvi, FaceID foizi, xavf balli, "kuzatuv ishga tushdi", texnik nomlar
  (QtWebEngineProcess, DNS). Amallar tugmasining tooltip'i — faqat
  aloqa (`_update_status_tooltip`; qolgani `_status` da, ekranga chiqmaydi).
  "Proktor" o'rniga "nazoratchi". Texnik sabab — log'ga. Tutilmagan
  ichki xato va operator login muddati ham imtihon sahifasida ekranga
  CHIQMAYDI (`MainWindow._on_unhandled_error`, `_on_auth_expired`).
* **Imtihon boshi — har qadam alohida himoyada** (`ExamWebViewPage._begin`
  → `_guarded`): AI kuzatuv, skrinshot, yozuv, kanal yoki kuzatuvchi
  yiqilsa ham heartbeat va qolganlari ishga tushadi; AI yiqilsa —
  `proctoring_degraded` (`module: supervisor`). Yakun ketayotganda
  kelgan `session_lost` / `terminate` / ogohlantirish e'tiborsiz
  (`_session_closed`), `stop()` ochiq sahifa dialogini yopadi.

### Klaviatura tili — faqat Alt+Shift

Ekrandagi til tugmasi (pastki chap) olib tashlangan: tilni Windows'ning
o'zi `alt+shift` bilan almashtiradi. Shuning uchun `alt+shift` (va
`shift+alt`) HECH QACHON bloklanmaydi — `ctrl+q` kabi, uch joyda
(`lockdown._NEVER_BLOCKED`, server `controls/hotkeys.py:NEVER_BLOCKED` —
panelda saqlab bo'lmaydi, panel `utils/hotkeys.ts`). Tugmani qaytarmang:
qaytarilsa ham `alt+shift` ochiq qolishi shart.

### Client kamera qatlami (`client/proctoring/camera/`)

`services/` — imtihon oqimi (proktorliksiz ham ishlaydi), `proctoring/` —
qo'shimcha qatlam; AI qismi faqat `services/monitoring.py` buferiga yozadi.

* `CameraSource` (sinxron `open`/`read`/`close`, vendorga xos) va
  `CameraStream` (thread, FPS, qayta ulanish — vendordan mustaqil). Qayta
  ulanishni vendor sinfiga ko'chirmang.
* `rtsp.py` — `hikvision.py` emas: yo'l/port/transport `Camera` maydonlarida.
* **Qurilmani ochish bitta yo'l** — `camera/factory.py:build_source`
  (`CameraManager` va `services/camera_worker.py`).
* **Sahifa ROLNI so'raydi, indeksni emas**
  (`camera_worker.source_for_role(layout, "primary")`); manba
  `AppState.cameras` dan. `CAMERA_INDEX` — faqat zaxira;
  `FRAME_WIDTH`/`FRAME_HEIGHT` barcha sahifalarda bir xil.
* **Bitta qurilma — bitta ega**: FaceID ishchisi kuzatuv oqimidan OLDIN
  bo'shatiladi (`ProctoringSupervisor.start(before_open=...)`); qarorni
  supervisor qiladi (AI o'chiq bo'lsa kamera FaceID ishchisida qoladi).
* FPS o'lchanadi, e'lon qilinmaydi.
* **Nom va indeks bitta manbadan** — DirectShow sanagichi (`camera/dshow.py`,
  COM/ctypes). PnP ro'yxati faqat zaxira (sonlar mos kelmasa nom berilmaydi).
  `DevicePath` — barqaror kalit (`ResolvedCamera.key`,
  `factory._resolve_index`). Virtual kamera aniqlash nomga tayanadi —
  xavfsizlik chegarasi emas.
* **Qayta ulanish HAR OCHILISHDA indeksni yo'l bo'yicha qayta topadi**
  (`WebcamSource._current_index`): kamera uzilsa qolganlari siljiydi va
  eski indeks BOSHQA kamerani ochardi. Yo'l USB PORTGA bog'liq (seriyasiz
  kamera) — topilmasa YAGONA bir xil nom bo'yicha; aks holda ochilmaydi.
* **Uzilish `read()` dan emas, qurilma ro'yxatidan aniqlanadi**
  (`is_present`, har 2 s, `manager`/`camera_worker` `_PRESENCE_CHECK_S`):
  noutbukda USB sug'urilgach DirectShow `read()` kadr qaytaraverdi — bo'sh
  kadrlar qoidasi uzilishni ko'rmadi, kabel qayta ulanganda ham kamera
  ochilmadi. Faqat `False` uzilish; `None` (ro'yxat o'qilmadi —
  `dshow.enumerate_devices_strict`) — tegilmaydi.
* **O'lik oqim** (`proctoring/camera/liveness.py`): qayta ulangan USB
  kamera "ochildi", lekin DirectShow har `read()` da ~1 s kutib QORA
  bufer berdi. Belgi — kadr nol/oldingisi bilan aynan bir xil VA o'qish
  sekin (≥ 0.5 s), 5 s uzluksiz → qayta ochiladi (kechikish o'sadi).
  Faqat birinchisi emas: yopilgan ob'ektiv ham qora, lekin tez — u tirik.
  ONLINE / `camera_restored` faqat TIRIK kadrda; FAILED bitta uzilishga
  bir marta (`CameraStream._mark_lost`). Muvaffaqiyatsiz ochilishdan
  keyingi urinish 3 s kutadi (`webcam._SETTLE_AFTER_RETURN_S`).
  Ochilishdan 3 s keyin log'da oqim xulosasi (yorqinlik, o'qish ms).
  **Qayta ochish yetmaydi** (holat jarayon qayta ishga tushganda ham
  saqlangan) — `WebcamSource.recover_dead_stream` zinapoyasi, manba
  YOPILGACH: `native` (DirectShow, MJPG/o'lcham majburlanmaydi) →
  `msmf` (faqat yagona fizik kamerada, indeks 0) → `pnputil
  /restart-device` (2 daqiqada bir marta). Ishlagan rejim saqlanadi.
  MSMF uchun `main.py` `OPENCV_VIDEOIO_MSMF_ENABLE_HW_TRANSFORMS=0`
  (usiz ochilish 19 s — qo'riqchi chegarasi 20 s).
* **FaceID kamerasi talabgor topilganda oldindan ochiladi**
  (`FaceIDPage.prewarm_camera`, `CandidatePage.candidate_found`): MJPG
  1280x720 DirectShow'da ~2.8 s ochiladi (o'lcham + format = grafni ikki
  marta qayta qurish; boshqa tartib MJPG yoki 720p ni yo'qotadi). Sahifa
  ko'rinmaguncha kadr/xato ekranga chiqmaydi; 90 s ishlatilmasa yopiladi.
  Birinchi kadrgacha vaqtinchalik xato ko'rsatilmaydi
  (`CameraWorker._STARTUP_GRACE_S`, urinish 0.5 s), qurilma ro'yxatda
  YO'Q bo'lsa — darhol. Ro'yxatdagi qurilma ochilmasa 3 s tayyorlanish
  qo'llanmaydi (faqat qaytgan qurilmaga).
* **Abadiy osilgan `read()`** (DirectShow, USB sug'urilganda):
  `GuardedSource` `_REPLACE_AFTER_S` (10 s) dan keyin osilgan I/O
  thread'ni tashlab ketadi va manbani `fresh_copy()` bilan yangi thread'da
  ochadi; eski manba o'z thread'ida yopiladi (har I/O o'z navbati bilan).
  Usiz kabel qayta ulansa ham har `open()` rad etilardi.
* **Uzilishda eski natija ishlatilmaydi**: pipeline `_FRAME_MAX_AGE_S`
  dan eski kadrni tahlil qilmaydi (oqim muzlagan kadrni ushlab qoladi),
  `latest_identity` / `_current_face` eskirganda `(None, None)` —
  davriy FaceID uni "mos" ham, "mos emas" ham sanamaydi.

### Imtihon profili client'ga QACHON yetadi

| Qachon | Endpoint | Qaysi profil |
|---|---|---|
| Login ekrani | — | `.env` `BLOCKED_HOTKEYS` (server ro'yxati hali yo'q) |
| Login | `client/handshake/` | global standart (`get_client_config()`) |
| "Davom etish" | `client/exam/config/?exam=` | **imtihonning o'z profili** |
| JSHSHIR sahifasidagi «Yangilash» | handshake + `client/exam/config/?exam=` | **imtihonning o'z profili** (olinmasa — oldingisi, global EMAS) |

Uchinchi qadamsiz client global, server imtihon profilini ishlatardi.
`MainWindow._apply_exam_profile` (`_on_exam_selected` va
`CandidatePage.config_reloaded`) `lockdown.apply` va detektor sozlamasini
qayta qo'llaydi.

**JSHSHIR sahifasida «Yangilash»** (`CandidatePage.reload_all`,
`_reload_context`; foydalanuvchi qarori): qidiruv kartasi sarlavhasida
(`icons.TonalRefreshButton`), sahifa sarlavhasida EMAS; talabgor topilganda
sarlavha bilan yig'iladi. Handshake (`refresh_machine=True`) + tanlangan
imtihon profili bitta fon chaqiruvida, qoplama ostida (config fon
thread'ida almashadi — shu oraliqda qidiruv yo'q); tanlangan test yangi
ro'yxatdagi nusxaga almashadi, ko'rsatilgan natija kartasi yopiladi (bron
eskirgan bo'lishi mumkin), kiritilgan raqam qoladi. Xabar — eng jiddiy
muammo (mashina → test yo'q/yopiq → profil → kamera muddati), aks holda
«Maʼlumotlar yangilandi». `refresh()` kechikkan javobni tashlaydi
(`_reload_seq`).

`proctoring/policy.py:check_readiness` — sof funksiya: **to'siq** (siyosat
ochiq talab qilgan narsa yo'q: `primary_required`, `secondary_required`,
virtual kamera; "davom etish" taklif qilinmaydi) va **ogohlantirish**
(qaror operatorniki). Sozlama olinmasa — ogohlantirish, to'siq emas.

### Client sozlamalari: `.env` va panel — ikki qatlam

`client/.env` da faqat: (1) serverdan OLDIN kerak, (2) MASHINAGA xos,
(3) lokal bo'lishi shart bo'lgan xavfsizlik chegarasi. Qolgani — `Setting`
profili (`_serialize` → handshake / `exam/config/`), **server qiymati ustun**,
`.env` faqat zaxira.

**Bitta o'qish nuqtasi** — `client/services/runtime_settings.py`
(`get(config, "face.guide_seconds")`, `SPECS`: zaxira, birlik, chegara).
Zaxira o'zgaruvchini (`config.FACE_GUIDE_SECONDS`) to'g'ridan-to'g'ri
O'QIMANG. **Yangi kalit = `Setting` maydoni + `_serialize` VA
`_default_config` (ikkalasi, testda solishtiriladi) + `SPECS` qatori.**

| Sozlama | Qayerda |
|---|---|
| `API_*`, `WS_BASE_URL`, `INVENTORY_CODE` | `.env` |
| `FACE_MODEL_NAME` | `.env` (model serverdan oldin yuklanadi) |
| yuz detektori: o'lcham, ishonch, minimal yuz kengligi | `Setting.faceid_det_size` / `faceid_det_thresh` / `faceid_min_face_width` (zaxira `FACE_DET_SIZE`, `FACE_DET_THRESH`, `MIN_FACE_WIDTH_PX`) |
| «Texnik muammo» yoqilgan, xabarlar soni | `Setting.is_enable_check_tp` / `technical_problem_limit` |
| `FACE_REQUIRE_GPU`, `CUDA_DLL_DIR`, `CAMERA_INDEX`, `FRAME_*`, `DETECT_EVERY_NTH_FRAME`, `CAMERA_FRAME_MAX_AGE_S`, `SCREENSHOT_RETRY_QUEUE` | `.env` (apparat) |
| `FULLSCREEN`, `KIOSK_MODE`, `*_MONITORS*`, `CLOSE_OTHER_APPS*`, `THREAT_*`, `LOCAL_ARCHIVE_*`, `LOCAL_SERVICE_*` | `.env` (Qt/serverdan oldin, mashina) |
| `SCREENSHOT_ENABLED` | `.env` (dev VETO) |
| `BLOCKED_HOTKEYS` | `.env` (standart) + `Setting.hotkeys` |
| skrinshot yuklash, FaceID oqimi, davriy FaceID, ekran yozuvi, kamera tasmasi, talabgorning kamera oynasi, tahdid to'sig'i, heartbeat/batch/oflayn bufer | `Setting` |
| presence oralig'i | server doimiysi `PRESENCE_PING_INTERVAL` |

`ProctoringPolicy` ga hech narsa ko'chmadi (u "kamera nimani ko'radi").

**Yuz detektori modeli QAYTA YUKLANMAYDI**: model login'dan oldin `.env`
zaxirasi bilan yuklanadi; login (global profil) va «Davom etish» (imtihon
profili) da `face_engine.apply_detection_settings` joriy qiymatni
`proctoring/identity/face_params.py` ga yozadi va `FaceEngine.apply_detection`
SCRFD atributlarini (`det_thresh`, `input_size(s)`) o'zgartiradi.
`FaceAnalysis.prepare` ni qayta CHAQIRMANG — CPU'da `set_providers` fon
inferensiyasi bilan to'qnashadi. O'lcham 32 ga karrali
(`validate_det_size`). Minimal kenglikni FaceID ishchisi ham, AI qatlami ham
CHAQIRUV paytida `face_params.min_face_width()` dan oladi — `config`
dagi `MIN_FACE_WIDTH_PX` ni to'g'ridan-to'g'ri import qilmang.
Imtihon qiymatlari "Davom etish" dan keyin o'qiladi (`FaceIDPage.start()`,
`_finish_check`, `ScreenRecorder.start(config=)`, `ScreenshotService.start`,
`SessionMonitor.start(config)`); presence — login'da.

Chegara ikki joyda: server validatorlari (heartbeat ≤ `HEARTBEAT_TIMEOUT`/2 —
`validate_heartbeat_interval`) va client `SPECS.minimum/maximum`.

**Tezkor tugmalar — almashtirish, bo'sh = standart.** Dastur ochilishi bilan
(`MainWindow.show_start`, login ekranida ham) `.env` `BLOCKED_HOTKEYS`;
keyingi har bosqich to'liq ro'yxat beradi (`lockdown.resolve_hotkeys`):
server ro'yxati bo'lsa almashtiradi, bo'sh bo'lsa standart qoladi. `ctrl+q`
va `alt+shift` hech qachon bloklanmaydi (`_NEVER_BLOCKED`).

`client/.env.example`: avval lokal qiymatlar, oxirida «Admin paneldan
boshqariladi (bu yerda faqat ZAXIRA)».

### Client o'rnatuvchisi (`client/installer/`)

PyInstaller `onedir` + Inno Setup, ikki nashr: `-Gpu` va `-Cpu`
(`client/installer/README.md`):

```powershell
cd client
copy installer\env.production.template installer\client.env   # bir marta
powershell -ExecutionPolicy Bypass -File installer\build.ps1 -Gpu   # yoki -Cpu
ProctoringClientSetup-1.0.0-gpu.exe /VERYSILENT [/INVENTORY_CODE=INV-001]
```

* **Server manzili o'rnatishda so'ralmaydi** — build paytida
  `installer/client.env` dan (git'da yo'q, `-EnvFile`) ichiga joylanadi;
  `build.ps1` uni oldindan tekshiradi. O'rnatishda faqat ixtiyoriy inventar
  kodi (`^[A-Za-z0-9_-]{3,50}$`).
* `onefile` emas (har ishga tushishda `%TEMP%` ga ochardi), Nuitka emas.
* **Versiya bitta joyda — `client/version.py`**.
* **Kod imzosi BITTA skriptda — `client/tools/sign.ps1`** (build.ps1 ham,
  ISCC `SignTool=` ham uni chaqiradi; iz bo'lmasa TO'XTAYDI). Self-signed
  sertifikat `tools/create_codesign_cert.ps1` (kalit NonExportable,
  `.pfx` repo ichiga yozilmaydi), tarqatish/yangilash `client/docs/CODESIGN.md`.
  Reliz — `build.ps1 -RequireSign`. Build mashinasi `.cer` ga ishonishi
  shart (`-TrustOnly`), aks holda `verify /pa` yiqiladi. Mijozlarda
  ishonchni O'RNATUVCHI qo'shadi: build sertifikatning ochiq qismini
  (`/DCodeSignCert`, faqat self-signed) joylaydi, `.iss` `TrustCodeSignCert`
  uni `certutil -addstore` bilan kompyuterning Root + TrustedPublisher
  omboriga qo'yadi (xato to'smaydi, uninstall olib tashlamaydi);
  `-NoCertTrust` o'chiradi (GPO). `.iss` da bo'shliqdan keyin `[` bilan
  boshlangan qator ISCC'da bo'lim sarlavhasi bo'lib qoladi.
* **`.env` o'rnatilgan dasturda `%ProgramData%\ProctoringClient\.env`**
  (`core/bundle_paths.env_file_candidates`: `PROCTORING_ENV_FILE` →
  ProgramData → `.exe` yoni). Qaysi fayl o'qilgani log'da (`main._log_env_file`).
* **O'rnatilgan dasturda jarayon muhiti ISHONCHSIZ** (`core/env_guard.py`) —
  talabgor `setx` bilan foydalanuvchi o'zgaruvchisini adminsiz yozadi:
  * `config` FAQAT `.env` faylidan + kod standartidan (`config._getenv`,
    `env_guard.config_source`); `os.getenv` ni `config.py` da ishlatmang.
    `override=True` yetmasdi — faylda yo'q kalit (`KIOSK_MODE`) muhitdan
    o'qilardi;
  * `main.py` boshida (Qt/log/`config` dan OLDIN) `sanitize_process_env`:
    `QTWEBENGINE*`, `QT_QPA_*`, `CUDA_PATH*`, `SSL_CERT_FILE/DIR`,
    `REQUESTS_CA_BUNDLE`, `CURL_CA_BUNDLE`, `INSIGHTFACE_ROOT` o'chiriladi
    (`.env` dagisi keyin `load_dotenv` bilan qaytadi); `SystemRoot`,
    `windir`, `ProgramData`, `ALLUSERSPROFILE` Windows API'dagi qiymatga
    qaytariladi (foydalanuvchi o'zgaruvchisi tizimnikini soyalaydi);
  * `PROCTORING_ENV_FILE` faqat MASHINA darajasida (HKLM), REG_EXPAND_SZ da
    faqat `%ProgramData%` ochiladi;
  * **Tizim utilitasi faqat TO'LIQ yo'l bilan** (`core/system_tools.py`:
    `system32()`, `powershell()`, `wmic()`, `nvidia_smi()`): nom bilan
    chaqiruv tizim katalogida yo'q fayl uchun (`nvidia-smi` NVIDIA'siz,
    `wmic` yangi Windows 11 da) foydalanuvchi `PATH` ida qidiriladi va
    begona `.exe` administrator huquqida ishga tushardi
    (`tests/test_system_tools.py` nom bilan chaqiruvni ushlaydi);
  * dev rejimda hammasi o'chiq — muhit odatdagidek ustun.
* Shablon `.env.example` EMAS — `installer/env.production.template`. Mavjud
  `.env` ustiga yozilmaydi (`/FORCEENV` — `.bak` bilan). `%APPDATA%\
  ProctoringClient` uninstall'da o'chirilmaydi.
* **cuDNN `9.10.2.21` ga qadalgan** (`requirements-build-gpu.txt`) + ikkinchi
  himoya `cuda_runtime._preload_cudnn_siblings`. Tutun tekshiruvi
  (`ProctoringClientCheck.exe`, `smoke_check.py`) provayderni inferensiyadan
  keyin o'qiydi.
* **VC++ runtime to'liq to'plami `_internal` ILDIZIDA**
  (`proctoring_client.spec:_complete_vc_runtime`, importdan to'ldiriladi):
  `msvcp140_1.dll` faqat `PyQt6/Qt6/bin` da qolgan va runtime'siz
  mashinada ORT importi yiqilgan. Build mashinasidagi tutun tekshiruvi
  buni KO'RMAYDI (System32 da runtime bor).
* **Avtostart YO'Q** (foydalanuvchi qarori): kompyuter yoqilganda dastur o'zi
  ochilmaydi. Task Scheduler vazifasi (`installer/autostart.ps1`) TRIGGERSIZ
  qoladi va har o'rnatishda yaratiladi — faqat yuqori huquq uchun
  (`schtasks /Run`, `core/elevation.py`). Vazifani O'CHIRMANG (client admin
  huquqisiz qolib tozalash yarim qoladi) va «at logon» triggerni qaytarmang.
* **Administrator huquqi — vazifa orqali, manifest emas** (`uac_admin=False`
  qoladi — UAC oynasi kioskni to'xtatardi). Oddiy huquqda ochilgan nusxa
  (yorliq, `.exe`) mutex'dan keyin o'zini `schtasks /Run` bilan qayta
  ochadi va chiqadi (`core/elevation.py`): faqat frozen, argumentsiz,
  token `Limited` va vazifa AYNAN shu `.exe` ni ochsa. Yangi nusxa 15 s
  ichida mutex'ni egallamasa — oddiy huquqda davom etadi. Oddiy (standard
  user) hisobda yuqori huquq yo'q. Vazifa nomi `.iss` `TaskName` =
  `elevation.TASK_NAME`. Vazifaga `(A;;GRGX;;;AU)` ruxsati SHART
  (`autostart.ps1`) — usiz oddiy huquqli jarayon vazifani o'qiydi, lekin
  `/Run` "Access is denied" (kod 1) oladi.
* **Bitta nusxa** — `core/single_instance.py` (mutex `Local\ProctoringClient.SingleInstance`,
  `main()` ning birinchi qadami; `--keyboard-hook`/`--watchdog` olmaydi).
  Ikkinchi nusxa JIMGINA yopilmaydi (`notify_running`): birinchisining
  oynasi bor — oldinga chiqaradi, splash ko'rinib turibdi — hech narsa,
  aks holda "kuting" xabari (4 s, o'zi yopiladi, bir vaqtda bitta).
  Asosiy oyna sarlavhasi = `APP_NAME` (ikkinchi nusxa shu bo'yicha
  qidiradi), splash'niki boshqa.
* **Splash — nativ, mutex'dan keyin darhol** (`core/early_splash.py`,
  ~0.15 s): ctypes, o'z thread'i va xabar sikli (asosiy thread band
  bo'lsa ham chiziladi, progress yuguradi), Qt'siz, fokus olmaydi; asosiy
  oyna birinchi chizilgach yopiladi (`QTimer.singleShot(0, ...)`).
  Vazifa orqali qayta ochishda eski nusxa splash'ni yangisi mutex'ni
  olgandan keyin yopadi — uzilish yo'q. Klass nomi
  `single_instance.SPLASH_CLASS_NAME`. Qt splash
  (`ui/widgets/startup_splash.py`) — faqat nativ ishlamasa. `ApiClient`
  tozalash bilan parallel fon thread'ida yaratiladi
  (`main._prewarm_api_client`, TLS to'plami ~0.3 s).
* Yangilash imtihondan TASHQARIDA (o'rnatuvchi `taskkill /F` qiladi).
* Build mashinasida `ProctoringClient.exe` ni `.env` SIZ ochmang — standart
  to'liq kiosk.

### Backend app'lari (`backend/src/apps/`)

| App | Mas'uliyat |
|---|---|
| `common` | Renderer, exception handler, pagination, permissions, throttling, Redis, crypto, DB router, `storage.py` (S3) + `screenshot_storage.py` |
| `users` | Xodimlar (`AUTH_USER_MODEL`), `Role`/`Permission` (code-based) |
| `regions` | Viloyat, Zone (bino) |
| `devices` | Computer, Camera (RTSP parollari shifrlangan), DeviceToken |
| `controls` | IP ro'yxati, COCO/RDP obyektlari, hotkey, model versiyalari, `Setting`, `ProctoringPolicy`, `EventRiskWeight` |
| `exams` | Exam, ExamSchedule, ComputerBooking |
| `proctoring` | ExamSession, ProctoringEvent (partitsiyalangan), FaceVerificationLog, ScreenshotMeta + ProctoringScreenshot, EvidenceArtifact, LocalRecording, TechnicalProblem, AuditLog + consumers/tasks/services |
| `integrations` | Tashqi platforma (`exam_site.py`), FaceID integratsiyasi |
| `bba` | BBA Console: kompyuterlar nusxasi, holat poll'i, inventory, job, `ws/bba/` |

Har app: `models.py` / `selectors.py` (o'qish) / `services.py` (yozish,
biznes-mantiq) / `api/v1/{serializers,views,urls}.py`. View'lar yupqa.

`proctoring/api/v1/` da ikki yuza: `views.py`+`urls.py` (panel, JWT) va
`client_views.py`+`client_urls.py` (`/api/v1/client/...`, boshqa auth va throttling).

### Autentifikatsiya

* Panel — SimpleJWT (`Bearer`), refresh rotatsiya + blacklist.
* Desktop client — uch qatlam (`proctoring/authentication.py`): xodim JWT
  ("kim"), `X-Device-ID` ("qaysi kompyuter", **kredensial emas**), opaque
  sessiya tokeni (Redis'da — chetlashtirish darhol kuchga kiradi).
* **WebSocket**: `MonitorConsumer` (brauzer) tokenni query'dan;
  `ClientConsumer` avval `X-Proctoring-Session` header'dan, keyin query
  (eski client).
* Ruxsatlar — `HasRolePermission` (`required_permission = "sessions.view"`)
  + `RegionScopedPermission` (obyekt darajasida IDOR himoyasi; asosiy filtr
  `get_queryset()` da). Amalga xos ruxsat — `action_permissions`
  (`{"warn": "sessions.warn"}`), POST amallar bitta `required_permission`
  ga tushmasin.
* **Panel yuzasi — `panel.access`** (`User.has_panel_access`): client va
  panel BIR XIL JWT, shuning uchun panelning HAR endpointi `HasPanelAccess`
  (`PermissionRequiredMixin` o'zi qo'shadi; mixin'siz panel view'iga qo'lda,
  `MonitorConsumer` da ham). Panel login'i `surface: "panel"` yuboradi →
  403 `panel_access_denied`; client `surface` yubormaydi. Operator — faqat
  `client.*`. `*` — to'liq huquq (kelajakdagi ruxsatlar ham, `codes_grant`).
  Rol muharriri: o'zida yo'q ruxsatni qo'shib bo'lmaydi, o'z rolidan
  `panel.access`/`users.manage` ni olib bo'lmaydi (`RoleSerializer.validate`).
* **`seed_base_data` (har deploy) rol ruxsatlarini BOSMAYDI**: matritsa faqat
  yangi rolga va YANGI paydo bo'lgan ruxsatga; to'liq qaytarish —
  `--reset-roles`. `panel.access` birinchi paydo bo'lganda panel ruxsatli
  rollarga beriladi, `client.operate` lilarga — yo'q.
* **Viloyat chegarasi — uch qatlam** (`apps/users/tests/test_region_access.py`):
  * **KIM**: `Role.is_global` yoki superuser — respublika; qolganlari —
    `User.region`. Viloyat roli + viloyat yo'q (`User.lacks_region`) —
    panelda HECH NARSA (`HasRegionAssignment` 403 `region_not_assigned`),
    client'da ham (quyidagi qoida). Panel `RegionMissingState`;
    `UserWriteSerializer` bunday hisobni rad etadi.
  * **CLIENT — operator viloyati = mashina viloyati**
    (`REQUIRE_OPERATOR_REGION_MATCH`, standart `true`; test
    `apps/devices/tests/test_operator_region.py`). Qoida BITTA —
    `devices.services.operator_region_problem`: respublika roli/superuser —
    hamma joyda; viloyatsiz viloyat roli — hech qayerda; aks holda
    `user.region == machine_region` (qurilma → kompyuter → bino → viloyat,
    qurilma yo'q bo'lsa server ko'rgan IP binosi; aniqlanmasa — o'tkaziladi,
    imtihonni boshqa darvozalar to'sadi). Rad — 403 `region_mismatch`
    (`details.user_region`/`machine_region`) / `region_not_assigned`.
    UCH kirish nuqtasi: login (`check_client_login`, IP'dan keyin), HAR
    sessiyasiz client so'rovi (`client_views.OperatorRegionPermission` —
    JWT mashinaga bog'lanmagan, `X-Device-ID` kredensial emas: faqat login'da
    tekshirish JSHSHIR qidiruvi/FaceID'ni ochiq qoldirardi), Ctrl+Q dagi o'z
    paroli (boshqa viloyatda kalit emas — `exit_region_mismatch`, mashina
    viloyatining chiqish paroli ishlaydi). OCHIQ IMTIHON (sessiya tokeni)
    tekshirilmaydi — ketayotgan imtihon uzilmaydi. `User.zone` ATAYLAB
    cheklov emas (hisob viloyatga bitta; ma'lumot uchun to'ldirilgan maydonni
    to'siqqa aylantirish imtihon kuni qulflardi). `false` — rad etmaydi,
    `client_access.log` ga "VILOYAT MOS EMAS ... O'TKAZILDI" (login, Ctrl+Q):
    joriy qilishda kim boshqa viloyatda ishlayotganini shu ko'rsatadi.
    **Himoya IP bog'lanishi kuchida**: mashinani faqat server ko'rgan IP
    tasdiqlaydi — `AllowedPublicIp` da binoga bog'lanmagan yozuv yoki ikki
    viloyatni qamraydigan tarmoq bu zanjirni bo'shatadi.
  * **O'QISH**: har `get_queryset()`; so'rovdagi viloyat —
    `common.permissions.scope_region_id`. Audit — `actor__region`.
  * **YOZISH**: serializer'da `common.region_scope.ensure_in_region`. Umumiy
    ma'lumot (rol, viloyatlar, sozlamalar, AI siyosati, imtihonlar) —
    `republic_write_only = True` (`RepublicLevelWrite`, 403
    `republic_level_only`); panelda `ResourcePage shared` /
    `AuthContext.canShared`. Viloyat admini respublika rolini bera olmaydi.
  * **PANEL**: React Query keshi login VA logout'da tozalanadi
    (`AuthContext`, `queryClient.clear()`) — aks holda respublika adminidan
    keyin kirgan viloyat xodimi keshdagi barcha binolarni ko'rardi.
    `useZoneOptions` viloyat xodimiga faqat o'z binolarini beradi (ikkinchi
    qatlam); jonli kuzatuv viloyat qulfi — `is_region_scoped`
    (`is_superuser` emas). Sahifalar bo'yicha test —
    `test_region_access.PanelPagesScopeTests`. Viloyat roli panelga faqat
    `panel.access` bilan kiradi — ruxsat bazada bo'lmasa (`seed_base_data`
    ishlatilmagan) panelga faqat superuser kiradi va u hamma viloyatni ko'radi.
* **Preflight YO'Q** (`client/preflight/`, `client/access-attempt/` olib
  tashlangan): client dastur login formasidan boshlanadi. IP to'sig'i —
  client LOGIN'ida (`auth/login/`, `surface` = `client`; panel o'tmaydi),
  parol to'g'ri bo'lgandan keyin: `check_client_login`, qoida
  `ClientBaseView.check_source_ip` bilan BITTA (`is_ip_allowed`, qurilma
  binosiga bog'langan). Rad — 403 `ip_not_allowed`, `details.observed_ip`
  (operator shuni administratorga aytadi) va `allowlist_empty`.
* **`ALLOW_PRIVATE_SOURCE_IP`**: istalgan xususiy (LAN/loopback) manzilni
  binoga bog'lamay o'tkazadi. `local.py` da `true`, production'da `false`.
  **Production'da uning o'rniga TARMOQ yozuvi** (`AllowedPublicIp.network`,
  CIDR, binoga bog'langan): server bino ichida yoki yopiq kanal NAT'siz
  (har bino o'z subnet'i). Bino router ortidan bitta manzil bilan kelsa —
  IP yozuvi (xususiy manzil ham bo'lishi mumkin).
  Yozuv — IP YOKI tarmoq (`allowed_ip_one_kind`); aniq IP tarmoqdan ustun;
  tarmoqlar kesishmaydi, /8 dan keng emas — qoida bitta joyda
  (`controls.services.clean_allowlist_entry`, panel + Django admin).
  Binoni aniqlash (`resolve_zone_by_ip`) ham shu yozuvlar bo'yicha.
* **`REQUIRE_ALLOWED_IP`** (standart `true`): `AllowedPublicIp` bo'sh bo'lsa
  hech kim kirmaydi; `false` da bo'sh ro'yxat = tekshiruv o'chiq.
* **Kiosk rejimi** (`KIOSK_MODE`, standart = `FULLSCREEN`): ramkasiz + doim
  ustda, `services/lockdown.py` orqali tezkor tugma bloklash, parolsiz
  yopilmaslik.
* **Klaviatura qulfi — alohida jarayon, xom hook, modifikatorga tegmaydi.**
  `keyboard` kutubxonasi OLIB TASHLANDI — QAYTARMANG. Qatlamlar:
  `services/keyboard_hook.py` (xom `WH_KEYBOARD_LL`), `lockdown.KeyPolicy`
  (sof, testlanadi), `services/keyboard_hook_process.py` (client o'z exe'sini
  `--keyboard-hook` bilan ko'taradi; `main.py` bayroqni Qt/log/`.env` dan
  OLDIN tekshiradi; stdin/stdout JSON). Testlar —
  `tests/test_lockdown_hook.py`.
  * Alohida jarayon — client ichida GIL tufayli hook tugmalarni ~100–400 ms
    kechiktirardi va Windows hook'ni jimgina o'chirardi.
  * Client o'lsa qulf stdin EOF bilan chiqadi; qulf o'lsa client qayta
    ko'taradi (`hook_lost` → `hook_restored`); ishga tushmasa `_LocalEngine`.
  * Faqat ASOSIY tugma yutiladi; modifikator holati `GetAsyncKeyState` dan;
    yutilgan tugma o'z UP'igacha yutiladi.
  * VK bo'yicha (skan-kod emas); injekt qilingan hodisa ham tekshiriladi.
  * Tiriklik — canary (`KeyboardHook.probe`, 5 s); bo'sh mashinada
    tekshirilmaydi (`IDLE_SKIP_S`) — aks holda ekran saqlagich/auto-lock o'chardi.
  * Yopishgan modifikator (`KeyPolicy.tick`): Alt/Ctrl/Win 20 s, Shift 60 s.
  * Nosozlik — `proctoring_degraded` (`module: keyboard`, `reason: stuck_key
    | hook_restored | hook_lost`), yangi hodisa turi yo'q.
* **Kiosk oynasida System Menu yo'q**: `lockdown.kiosk_window_flags`
  (`WindowSystemMenuHint`, Min/Max/Close olinadi — qolsa Qt ramkani
  qaytaradi) + `install_system_menu_guard` (native filtr: Alt+Space
  `WM_SYSKEYDOWN`, `WM_SYSCHAR ' '`, `SC_KEYMENU`, `SC_MOUSEMENU`).
* **Chiqish**: kioskda yagona yo'l — **Ctrl+Q** + parol, login sahifasida
  ham ("Chiqish" tugmasi ataylab yo'q). IP rad etilgan mashinada — viloyat
  chiqish paroli (viloyat noma'lum bo'lsa istalgan viloyatniki).
  **Ctrl+Q oynasidagi «orqaga qaytish» ham PAROL bilan** (bitta maydon,
  `exit/verify/` `purpose: back`, auditda `client_back`): Ctrl+Q ni
  talabgor ham bosa oladi. **Enter — CHIQISH** (`ExitDialog._on_enter`;
  orqaga — faqat o'z tugmasi): Enter "orqaga" bo'lganda parol + Enter
  dasturni yopmay imtihon tanlashga o'tkazardi. Ochiq imtihonda
  (`warning`) Enter hech narsa qilmaydi — faqat «Chiqish» tugmasi.
* **Chiqish paroli** — `client/exit/verify/`: xodimning o'z paroli (JWT
  bo'lsa, faqat O'Z viloyati mashinasida — `operator_region_error`) yoki
  `controls.ClientExitPassword` (MASHINA viloyatiniki —
  `devices.services.machine_region`, hash;
  API qaytarmaydi). Endpoint autentifikatsiyasiz (`ExitVerify*Throttle`).
  Parol sozlanmagan — `exit_password_not_configured`, client tasdiqlash
  dialogiga o'tadi. **Chegara FAQAT XATO urinishni sanaydi**
  (`common/throttling.py:FailedAttemptThrottle`): urinish kirishda yoziladi,
  to'g'ri parolda view `_forgive` bilan qaytaradi (mashina kaliti `dev:` —
  to'liq tozalanadi, hisob/bino kaliti — faqat o'z yozuvi). Mashinada ikki
  oyna: `THROTTLE_EXIT_VERIFY_DEVICE_BURST` (5/min) + `_DEVICE` (20/hour);
  hisob — `THROTTLE_EXIT_VERIFY`. Har so'rovni sanashni QAYTARMANG: Ctrl+Q
  dagi «orqaga qaytish» lar + bir-ikki xato mashinani ~40 daqiqaga
  yopilmas qilardi (kioskda boshqa chiqish yo'li yo'q). "Avval tekshir,
  xatoda yoz" ham emas — parol hash'i sekin, parallel urinishlar o'tib
  ketardi. Blok paytida to'g'ri parol ham 429. 429 da `details.scope =
  "exit"` → client matni `THROTTLE_SCOPES["exit"]` (`ExitDialog` sarlavha
  bilan); so'rov `gate=False`.
* **Throttle — ikki qavat, chunki operator hisobi REGIONGA bitta** (bino
  ~500 mashina, bitta NAT IP). Login, JSHSHIR qidiruvi, chiqish paroli:
  `*DeviceThrottle` (bazadagi `X-Device-ID` — mashinaga qat'iy,
  `common/throttling.py:device_user_ident`) + hisob/bino bo'yicha keng
  (`StaffLoginThrottle`, `PinflLookupOperatorThrottle`, `ExitVerifyThrottle`).
  Faqat `user:{pk}` yoki IP kaliti butun binoni bitta byudjetga tiqadi.
  Kenglarini oshirish (`THROTTLE_*`) — mashina chegarasini emas. DRF keshidagi
  throttle'larda ro'yxat har so'rovda to'liq qayta yoziladi — o'n minglab
  limit qo'ymang (JSHSHIR qidiruvi atomik, quyida).
  JSHSHIR qidiruvining 429 javobida `details.scope` (`pinfl`/`device`/
  `operator`) va haqiqiy `details.wait` (`ScopeDetailsThrottleMixin`) —
  operator "boshqa talabgorni qidirish mumkinmi" ni biladi. **Har 429 da
  `details.wait`** (`api_exception_handler`): client `Retry-After` ni 300 s
  bilan qisadi va darvozasi ham 300 s, lekin matn server muddatini aytadi
  (`throttled_message`, `ApiClient._set_gate`) — aks holda soatlik
  `devices/register/` chegarasida har urinishda "300 soniyadan keyin" chiqardi.
  `THROTTLE_DEVICE_REGISTER` 600/hour: yangi qurilma bino NAT IP'si bo'yicha. Client bu yo'lga
  `Retry-After` darvozasini QO'YMAYDI (`ApiClient.request(gate=False)`):
  darvoza yo'l bo'yicha, chegara esa JSHSHIR bo'yicha — bitta JSHSHIR
  butun qidiruvni 5 daqiqaga yopardi.
* **JSHSHIR qidiruvi chegaralari ATOMIK** (`throttling.AtomicScopedThrottle`
  — `PinflLookup*Throttle` uchalasi): oyna holat Redis'ida (`get_redis`,
  kalit `rl:` + kesh kaliti), sorted set + BITTA Lua amali (`_WINDOWS_LUA`:
  tozalash, sanash, yozish). DRF'ning kesh ro'yxati parallel so'rovda
  yozuvlarni yo'qotardi (bino bitta hisobda — chegara taxminiy edi) va har
  so'rovda butun ro'yxatni qayta yozardi. Ma'no o'sha: N/oyna, rad etilgani
  sanalmaydi, `wait` — aniq. **"HAMMASI YOKI HECH BIRI"** — view'ning barcha
  atomik chegaralari bitta amalda (`AtomicScopedThrottle.check_all`,
  `ScopeDetailsThrottleMixin`): so'rov FAQAT uchalasi o'tkazsa uchalasiga
  yoziladi. DRF har chegarani alohida yozardi va o'z 120 tasiga yetgan
  BITTA kompyuterning rad etilgan so'rovlari butun binoning (bitta operator
  hisobi) byudjetini yeb, 500 kompyuterni bir soatga to'xtatardi (o'lchangan:
  4000 so'rov — 2-kompyuter rad). Endi bitta kompyuter hisobdan ≤ 120/soat
  oladi. Atomik chegara rad etsa oddiylari tekshirilmaydi; yangi
  view'da atomik va oddiy chegarani ARALASHTIRMANG (oddiysi rad etsa
  atomiklar allaqachon yozilgan). **Redis o'chsa chegara OCHILMAYDI** — zaxira
  jarayon xotirasida (`_LocalWindows`, har gunicorn worker'da alohida, ya'ni
  chegara × worker'lar), Redis xatosidan keyin `_REDIS_RETRY_S` (10 s)
  unga urinilmaydi; ilgari kesh `IGNORE_EXCEPTIONS` bilan bo'sh tarix berib,
  chegara jimgina ochilardi. Imtihon to'xtamaydi. **JSHSHIR kaliti —
  `crypto.opaque_key`** (kalitli HMAC, `TOKEN_HASH_KEY`), oddiy SHA-256
  emas (Redis nusxasidan raqamni sanab tiklash mumkin edi); raqam avval
  normallashtiriladi. Testda tozalash — `tests.utils.clear_throttle_windows`
  (`cache.clear()` ularga tegmaydi). Qolgan throttle'lar (login, chiqish
  paroli — `FailedAttemptThrottle.forgive` kesh tarixiga tayanadi) hali DRF
  keshida. **Qo'lda ochish — `python manage.py pinfl_unblock`** (standart
  faqat ko'rsatadi: kompyuter, xodim, qachon ochiladi; `--apply`,
  `--computer ID|INVENTAR`, `--pinfl`, `--scope device|operator|pinfl`):
  faqat TO'LGAN oyna o'chiriladi, log'da JSHSHIR yo'q. Kalitni
  `rl:throttle_pinfl_lookup_*` naqshi bilan qo'lda o'chirmang — prefikslar
  bir-birining ichida, qurilma va operator kalitlari ham tushadi
  (`pinfl_unblock._scope_of` — eng uzun prefiks). JSHSHIR kaliti —
  `throttling.pinfl_ident` (throttle ham, buyruq ham). Redis o'chgan paytdagi
  blok worker xotirasida — `systemctl restart proctoring-api`.
* Har client login'i (ruxsat HA/YO'Q, manba IP, qurilma) →
  `backend/logs/client_access.log` (`client_access` logger), `AuditLog` ga emas.
  `KIRISH` qatorining formati (`settings.LOGGING` `access`) —
  `manage.py login_peaks` shuni o'qiydi, o'zgartirsangiz buyruqni ham.
* **Login/Ctrl+Q narxi — parol xeshi** (Django 6: pbkdf2_sha256, 1 200 000
  takror, o'lchangan ~0.75 s/tekshiruv; yangi kod — viloyat qoidasi, IP
  sinxroni — qo'shimcha vaqt bermaydi, o'lchangan). Sig'im ~ yadrolar /
  xesh vaqti login/s; client 30 s kutadi. Haqiqiy cho'qqi —
  `python manage.py login_peaks` (faqat o'qiydi: jurnal + aylanmalari +
  `.gz`, Ctrl+Q — audit `client_exit`/`client_back`, xeshni shu serverda
  o'lchaydi, kunlar bo'yicha yuk va 10 s to'lqin navbati). Takrorlanishni
  kamaytirish — xavfsizlik qarori, buyruq natijasisiz qilmang.

> `README.md` dagi qurilma HMAC imzosi (`X-Device-Signature`) **olib
> tashlangan** (sababi `authentication.py` docstring'ida). Client oqimida
> `identity/confirm/` `exam/access/` dan OLDIN keladi.

### JSHSHIR: panelda TO'LIQ, clientda NIQOBLANGAN

Panel javoblari (`SessionListSerializer`, `SessionCandidateSerializer`) to'liq
raqam beradi va qidiruvga kiradi; `masked_pinfl` eski panel uchun.
Clientda niqob qoladi (ekran oldida begonalar bor).

### Javob konverti

Barcha javoblar `ApiJSONRenderer` orqali `{success, data, error}`; xatolar
`apps.common.exceptions.api_exception_handler` dan `code`/`message`/`details`.
Frontend axios interceptor'i konvertni ochadi (`response.data.data` yozilmaydi).
Yangi domen xatosi — `DomainError` merosxo'ri; `code` React'da tarjima kaliti.

### Frontend (`frontend/src/`)

**TypeScript, `strict`** (`tsconfig.json`). Yangi kod faqat `.ts`/`.tsx`;
`npm run build` avval `tsc --noEmit` ni bajaradi, ya'ni tur xatosi
deploy'ni (`deploy.sh`) yangi `dist` almashtirilishidan OLDIN to'xtatadi.

* **API yozuvi — `ApiRecord`** (`types/api.ts`, `Record<string, any>`):
  maydonlar backend serializer'ida, frontendda ikkinchi nusxa yozilmaydi.
  Aniq tur faqat markaziy shakllarga: `CurrentUser`, `Page`, `ApiError`
  (axios xatosi + `userMessage`/`fieldErrors`; React Query'ning standart
  xato turi sifatida `types/libs.d.ts` da ro'yxatdan o'tgan).
* **CRUD shartnomasi** — `components/data/types.ts`: `FieldDef`
  (forma maydoni), `FilterDef`, `AppColumn` (`GridColDef` + `exportValue`),
  `BulkAction`, `CellParams`, `RowDetail`. Ustun/maydon ro'yxati alohida
  o'zgaruvchida bo'lsa — `useMemo((): AppColumn[] => [...])`, aks holda
  literal turlar (`type: 'select'`) kengayib, xato beradi.
* **Tema kengaytmasi** — `theme/mui.d.ts` (`palette.m3`, `surface`,
  `theme.chart/density/motion/sidebar`); token turlari `theme/tokens.ts`
  (kengaytma yangi nom e'lon qila olmaydi).
* `useState(null)` → `useState<Tur | null>(null)`; `catch (err)` →
  `const error = err as ApiError`. `any` faqat izohi bilan (`eslint-disable`).
* URL'lar faqat `api/endpoints.ts` da.
* **CRUD sahifalari bitta dvigateldan**: `components/data/ResourcePage.tsx` +
  `useResource.ts` + `ResourceForm.tsx` + `DataTable.tsx`; yangi sahifa =
  `columns` va `fields` (`pages/crud/*.tsx`). Dvigateldan chetga chiqmang.
* **Jadval props BARQAROR** (`DataGrid` o'zi `React.memo`): `ResourcePage`
  `resource` ni ustun/callback'larga fasad orqali beradi (`stableResource`,
  `useResource` har renderda yangi obyekt), `DataTable` `getRowId`,
  `onRowClick`, `sx`, `slots` ni barqaror qiladi; signaturada `= {}` / `= []`
  / inline funksiya standart qiymat YOZMANG (modul doimiysi). Buzilsa
  qidiruvga har harf butun jadvalni (yuzlab katak + tooltip) qayta chizadi.
  Sahifa `isFetching` ni o'qisa har fon so'rovida qayta chiziladi — holatni
  kichik komponentda kuzating (`Dashboard:DashboardRefreshButton`). Tekshiruv —
  `npm run dev:scan` (`src/devtools/reactScan.ts`, `__renderStats.top()`).
* Marshrutlar `App.tsx` da, lazy chunk'lar `layout/navigation.ts:ROUTE_LOADERS`
  (menyu prefetch bilan bir xil loader). `Guard` — faqat UI qulayligi.
* **Hodisa turkumlari faqat frontendda** (`utils/events.ts`: `integrity` /
  `identity` / `behaviour` / `system`). Yangi hodisa turi —
  `utils/labels.ts:EVENT_LABEL` VA `utils/events.ts:EVENT_CATEGORY`
  (`ProctoringEvent.Type` bilan to'liq mos, hozir 41 tur).
  **Yangi turni client'da serverdan OLDIN yubormang**: `EventItemSerializer`
  (`ChoiceField`) bitta noma'lum tur uchun BUTUN batch'ni 400 bilan rad
  etadi va client uni tashlaydi — ichidagi boshqa hodisalar bilan. Yangi
  tur client'da server sozlamadagi kalit bilan yoqiladi (namuna:
  `device.detect_peripherals`, client standarti `False`).
* **WebSocket `detail` — oq ro'yxat** (`ingest._BROADCAST_DETAIL_KEYS` va
  `utils/events.ts:eventDetail` — ikkala tomonda qo'shing).
* Sessiya tafsiloti: `components/session/ScreenshotGallery.tsx` (blob
  URL'lar bitta joyda — `useShotUrls`; ko'rish oynasi doim qorong'i;
  kartalar `contain`), `LocalRecordings.tsx` (asosiy ma'lumot — mashinadagi
  to'liq yo'l).
* **Sessiya hodisalari filtri** (`components/session/SessionEvents.tsx`):
  turkum chiplari (`utils/events.ts`, bir nechtasi birga), tur — faqat SHU
  sessiyada bor turlar, soni bilan (`sessions/{id}/event-types/`, bitta
  `GROUP BY`), daraja (`min_severity`). Filtr URL'da (`etype`, `esev`) —
  havola ulashiladi, yangilashda yo'qolmaydi. Server `type` ni `a,b` va
  takroriy shaklda oladi (`views._event_types_param`): axios massivni
  `type[]` qilib yuboradi, DRF `getlist("type")` uni o'qimaydi — panel
  VERGUL bilan yuboradi. Noma'lum tur tashlanadi, yaroqsiz `min_severity` —
  filtrsiz (500 emas). Tafsilot — `eventDetail` matni, to'liq JSON alohida ochiladi.
* **Tema — to'liq Material 3** (`theme/index.ts`; tokenlar `theme/tokens.ts`,
  turlar `theme/mui.d.ts`). `theme/palettes.ts` (5 sxema × 3 rejim × 2
  zichlik) dan M3 rollari HISOBLANADI (`palette.m3`: primary/secondary/
  tertiary + `*Container`, `error/warning/success/infoContainer`, `surface*`,
  `onSurface(Variant)`, `inverseSurface`, `outline(Variant)`, `scrim`).
  Shakl — `theme.shapes` (xs 4 maydon/menyu/tooltip, sm 8 chip, md 12 karta,
  lg 16 FAB/panel, xl 28 dialog, full tugma); holat qatlami — `theme.stateLayer`
  (hover 8% kontent rangidan). Tipografiya — M3 shkalasi `Typography`
  variantlari (`titleMedium`, `labelLarge`...); eski `h5`/`body2`/`caption`
  shu shkalaga bog'langan. `<Button variant="tonal">` — ikkilamchi muhim amal.
  Rangli `filled` chip va `Alert` — TONAL konteyner (to'yingan fon emas).
  Yangi komponentda rang/radiusni qo'lda yozmang — rol va token.
* **Breakpoint'lar — M3 oyna sinflari** (`BREAKPOINTS`): xs < 600 compact,
  sm 600, md 840, lg 1200, xl 1600 — MUI standarti (900/1536) EMAS.
* **Navigatsiya** (`layout/AppLayout.tsx`; profil, viloyat, tungi rejim,
  chiqish — panel pastida): `< sm` — M3 small top app bar (JORIY sahifa nomi,
  skrollda konteyner rangi) + modal panel; `sm..lg` — rail (80 px, 56×32 faol
  indikator), menyu tugmasi to'liq ro'yxatni MODAL panelda ochadi (26 band
  ikonka bilan tanilmaydi, sensorda tooltip yo'q); `>= lg` — to'liq panel
  (280) yoki rail (`UiContext.sidebarCollapsed`). Kontent eni ≤ 1920.
  «Asosiy kontentga o'tish» havolasi (klaviatura). Ctrl+K — `layout/CommandPalette.tsx`.
* **Har menyu bandida `description`** (`layout/navigation.ts`); bo'lim nomi
  `findNavEntry` dan.
* **(tuzoq) `sx` dagi son `borderRadius` 12 ga ko'paytiriladi** — aniq qiymat
  uchun satr yoki token (`borderRadius: (t) => t.shapes.md + 'px'`), kapsula — `999`.
* Shrift — `@fontsource-variable/inter`, paket ichida (CDN emas).
* **Tafsilot kartasi** (qator bosilganda): `ResourcePage onRowClick` +
  `components/data/DetailDialog.tsx` (qobiq, `StatTiles`, `InfoNote`) va
  `DetailFields` (`Section`/`Field`). Muammo (nima uchun ishlamaydi)
  karta TEPASIDA `problems` bilan. Ro'yxat qiymatlari — JSON matn emas,
  `components/controls/ChipListInput.tsx`. Tahrirlash formasi — MD3
  bo'limlar (`formIcon`/`formTitle`/`formSections`, har maydonda `section`).
  Imtihon kartalari `components/exams/`; seans bosqichi
  (`examText.schedulePhase`) — «ochiq» FAQAT serverning `is_open` i
  (brauzer soati emas).
* **Ommaviy amal — `ResourcePage bulkActions`** (+ `isRowSelectable`).
  Backend `common.mixins.BulkSelectionMixin`: `{"ids": [...]}` yoki
  `{"all": true}` + ro'yxat query parametrlari (`useResource.scopeParams`),
  `get_queryset()`/`filter_queryset()` dan o'tadi. Hozir:
  `computers/bulk-delete/` (imtihondagi mashina o'tkaziladi),
  `device-tokens/bulk-approve/` (faqat kutayotganlar). Audit bitta yozuv.
* **`/device-tokens` jadvali qisqa** — tafsilot va amallar yon varaqda
  (`components/devices/DeviceDetailSheet.tsx`). 1440 px da gorizontal
  skroll chiqmasin.
* **Viloyat → bino filtri** — `pages/crud/shared.tsx:regionZoneFilters`.
  Faqat «Bino» filtrini qo'ymang.
* **Sahifalash**: `DataTable` (server, «Sahifada» `localStorage` da);
  DataGrid'siz ro'yxatlar `DataTable.TablePager`; sessiya tab'lari
  `hooks/useCursorPages` (kursor, 50; kursorlar KALITGA bog'langan — filtr
  o'zgargan renderning o'zida birinchi sahifa, eski kursor bilan so'rov
  ketmaydi). **`list({ page_size: N })` bilan "hammasini" olmang** —
  `useOptions` / `listAll`.
* **Jadval o'lchami** (`DataTable`): `>= md` — balandlik ekranga
  (`height='viewport'`: `clamp(420px, 100dvh − 300px, …)`) — sahifada
  qat'iy balandlik (620/640) YOZMANG, faqat yonma-yon panel bilan
  tekislashda (jonli kuzatuv 660). `sm..md` — `autoHeight`. Qator balandligi
  zichlikdan (`theme.density.rowHeight` 48/40). Faol filtrlar panel yopiq
  bo'lsa ham chip bo'lib ko'rinadi (`ResourcePage`).
* **Telefon (< sm) — jadval KARTALAR** (`DataTable` `MobileCardList`,
  `mobileCards` standart `true`): ustun ta'riflari qayta ishlatiladi —
  sarlavha birinchi ustun, `__actions` o'ngda, qolgani "nom — qiymat";
  tanlash va qator bosish ishlaydi. Renderer faqat `params.value/row/id`
  o'qisin (kartada DataGrid `api` yo'q). Filtr maydonlari
  `components/data/responsive.ts:filterFieldSx(min, max, { half })`, jadval
  qidiruvi — `searchBarSx` (M3 search bar); oddiy `<Table>` — `minWidth` +
  `overflowX: 'auto'`; `ResourceForm` to'liq ekran (tema qoidasi
  `:not(.MuiDialog-paperFullScreen)`); `ToggleButtonGroup` surilsin,
  o'rovchi flex'ga `minWidth: 0`; uzun formada saqlash — extended FAB.

## Tuzoqlar

* **Yuz balli shkalasi** (`max(0, cos)*100`) ikki tomonda bir xil;
  o'zgarsa chegaralar va ballar migratsiya bilan ko'chiriladi.
* **`face_checks` ni serverda oshirmang** — client `hset` bilan yozadi.
* **Sessiya holatini ESKI nusxadan `save()` qilmang** — `session` so'rov
  boshida olingan, shu orada proktor chetlashtirgan bo'lishi mumkin
  (`terminated` qaytib ochilsa token DB yo'lida yana qabul qilinadi).
  Yakunlash — `session._lock_open` (`select_for_update` + qayta o'qish),
  bitta o'tish — shartli `filter(status=...).update(...)`.
* **Xavf ballini Redis'dan xom o'qimang** — `risk.current_for_session`
  (pasayish bilan); oshirish faqat `risk.apply` (`bump_risk` olib
  tashlangan: `risk_at` siz yozish ballni yutardi). `_add` — `WATCH`/`MULTI`.
* **Talabgor qulfi tranzaksiya bilan qaytmaydi** — `verify_initial_face`
  `_atomic_releasing_candidate_lock` bilan: yiqilsa faqat YANGI olingan
  qulf (`LOCK_ACQUIRED`) qaytariladi, `LOCK_RENEWED` — oldingi ochiq
  sessiyaniki. `opaque_key` — kalitli HMAC (`TOKEN_HASH_KEY`), uni
  o'zgartirish faol qulflarni yetim qoldiradi (TTL bilan so'nadi).
* **`multipart/form-data` da `embedding` JSON satr** va DRF uni bir
  elementli ro'yxatda beradi — `EmbeddingField` ikkala shaklni ochadi.
* **`FaceVerificationLog.session` NULL mumkin** — `select_related("session")`
  yoki `session__` filtri kira olmagan urinishlarni jimgina tashlaydi.
* **`filter_backends` ni ViewSet'da qayta e'lon qilmang** — `search_fields`
  / `ordering_fields` jimgina o'chadi. Qidiruv — `apps.common.filters.
  SearchFilter` (DRF'niki emas): MAC maydonida (`mac_address`, `*_mac`)
  `EC-D6-...` va `EC:D6:...` bir xil topiladi (`tests/test_mac_search.py`).
* **Kursor va offset sahifalash aralash**: sessiya/hodisa/audit `count`
  qaytarmaydi, `?page=2` jimgina e'tiborsiz. Frontend shaklni avtomatik aniqlaydi.
* **Kursor unikal ustunga**: audit — `AuditCursorPagination` (`-id`).
  Skrinshot va dalil ro'yxatlarida `EventCursorPagination` (`-occurred_at`)
  emas, `ScreenshotCursorPagination` (`captured_at`).
* **`204` javobiga tana qo'shilmaydi** (`ApiJSONRenderer` o'tkazib yuboradi).
* **`CHANNEL_LAYERS`: `socket_timeout` (30 s) > `brpop_timeout` (5 s)** —
  redis-py 8 standarti consumer'ni yiqitadi.
* **Channel layer ulanishi `retry` SIZ ishlatilmaydi**
  (`settings.base._channel_layer_host`) — bo'sh ulanish yo'lda o'ladi
  (dev'da WSL2 Redis bilan 45–60 s). Consumer'lar layer xatosida `1011`
  bilan yopiladi; panel (`useLiveMonitor`) "ulangan" deb faqat `subscribed`
  dan keyin ko'rsatadi.
* **Panel WebSocket'i token muddatida UZILMAYDI** (`MonitorConsumer`):
  panel yangi access token'ni ochiq ulanishga `{"action": "auth"}` bilan
  beradi (interceptor yangilagach, 5 s tekshiruv); kelmasa `exp` +
  `TOKEN_GRACE_S` (120 s) dan keyin 4401. Har `REVALIDATE_EVERY_S` (60 s)
  xodim bazadan qayta o'qiladi (o'chirilgan — 4401, ruxsat olingan — 4403).
  Panelda o'zimiz refresh QILMAYMIZ — interceptor bilan parallel refresh
  (rotatsiya + blacklist) xodimni chiqarib yuborardi.
* **Uzilishdan keyin lenta TO'LDIRILADI** — `sessions/live-events/?zones=&since=`
  (WebSocket `event` bilan bir xil shakl, `ingest.broadcast_detail`,
  `MONITOR_MIN_SEVERITY`, ko'pi bilan 30 daqiqa / 200 ta). Oyna SERVER
  soatida (`subscribed.server_time`), ikki bosqich (darhol + 8 s —
  o'rta jiddiylik Redis oqimidan ~5 s da yoziladi), takror kaliti
  `session_id|event_type|occurred_at`. Channel layer xabar saqlamaydi.
* **Proktor buyruqlari (ogohlantirish, davom ettirish) — WebSocket + heartbeat**
  (`proctoring/services/commands.py`): `send_client_command` buyruqni avval
  Redis navbatiga qo'yadi (sessiya ichida `id`, `INCR`), keyin WebSocket'ga
  o'sha `id` bilan; heartbeat javobi (`commands`) tasdiqlanmaganlarini
  qaytaradi, client bajarganlarini `ack_commands` bilan tasdiqlaydi va
  `id` bo'yicha BIR MARTA bajaradi (`client/services/realtime.py:CommandInbox`,
  `SessionMonitor.attach_commands`). "Oxirgi id" EMAS, aniq ro'yxat — oraliq
  buyruq yo'qolmasin. `terminate` navbatga tushmaydi (token bekor, heartbeat
  404), `warning` 10 daqiqada eskiradi. Ilgari kanal uzilgan lahzadagi
  ogohlantirish izsiz yo'qolardi, panel esa «yuborildi» derdi.
* **Davriy vazifada `expires` MAJBURIY** (`test_celery_config`). Navbatni
  tozalashda bir martalik vazifalarni (`report_session_result`) o'chirmang.
* **`celery beat` bittadan ortiq** — ingest buferida dublikat.
* **(client) WebSocket boshqa jarayon**: `WS_BASE_URL` berilmasa client uni
  API manzilidan chiqaradi va dev tartibini taniydi (`realtime.default_ws_url`);
  noto'g'ri port bilan proktor buyruqlari clientga yetmaydi.
* **Migratsiya fayllari git'da UMUMAN YO'Q** (faqat `__init__.py`;
  `backend/.gitignore`: `**/migrations/*`, `git add -f` QILMANG): lokal
  va production migratsiyalari bir-biriga mos kelmaydi — har muhit
  `makemigrations` ni o'zi bajaradi va o'z fayllariga ega. Repodagi fayl
  serverdagi bir xil nomli faylni bosib ketgan (`0001_initial`) va
  `migrate` `KeyError` bilan yiqilgan. Oqibatlari: migratsiyadagi
  `RunPython` (ma'lumot ko'chirish) serverga yetib bormaydi — uni
  alohida aytish kerak; yangi klonda avval `makemigrations`.
  `src/config/settings/local.py` ham `.gitignore` da.
* **Read replica**: "yozdim va darhol o'qidim" da `.using("default")`
  (`common/db_router.py`).
* **Konfiguratsiya modellari `SoftDeleteModel`** — `.delete()` `deleted_at`
  qo'yadi; ro'yxatlarda `.alive()`.
* **Redis `maxmemory-policy noeviction`** — `allkeys-lru` sessiya tokenlarini
  o'chiradi.
* **Python `203.0.113.0/24` (va boshqa RFC 5737) ni xususiy deb biladi** —
  testda ommaviy manzil uchun `8.8.8.8`.
* **(test) Client yuzasida `force_authenticate` ishlatmang** — yon ta'sirli
  `DeviceResolution`/`SessionTokenAuthentication` ishlamay qoladi. Haqiqiy JWT
  (`tests/test_client_api.py:bearer`).
* **(test) Oqimli javobda `response.close()` ni qo'lda chaqirmang** — test
  DB ulanishini yopadi; `list(response.streaming_content)`.
* **`ProctoringEvent.evidence_id` FK EMAS** (partitsiya + `bulk_create`);
  tartib: fayl → dalil qatori → hodisa.
* **`ProctoringPolicy` yo'qligi — standart qiymatlar** (`_default_proctoring`),
  bo'sh lug'at emas.
* **`FrameFeatures.timestamp` uchun `0.0` haqiqiy qiymat** — `x or default`
  yozmang (`EventFusion` cooldown'ida ham).
* **(client) ByteTrack `min_hits` ni 1 ga tushirmang.**
* **(client) `pyqtSignal` ni `event` deb nomlamang** — `QObject.event()` ni
  bosadi va jarayon jimgina qulaydi.
* **(client) Dalil `boxes` JSON satr sifatida** (`validate_boxes`, ≤ 20 ramka).
* **(client) To'xtatish tartibi: pipeline → monitor** (supervisor ichida:
  pipeline → kameralar) — ochiq hodisalar buferga tushishi kerak.
* **(client) `QThread` "ishlayapti" bayrog'ini `run()` ichida qo'ymang** —
  `start()` da, chaqiruvchi thread'da (`device_watch._ProcessScanner`).
* **(client) Ishlab turgan `CameraWorker` ni `None` qilmang — `retire_camera()`**.
  Egasiz QThread kamerani band qiladi va keyin `0xC0000409` bilan qulaydi
  (`_LIVE` registri faqat qulashni to'sadi).
* **(client) Qat'iy o'lchamli vidjet siqilgan ustunda ustma-ust tushadi**
  (`setFixedSize`/`setMinimumHeight` `QWidget.setGeometry` da majburlanadi
  va vidjet katagidan chiqadi). FaceID hujjat rasmi — `FittedPhotoView`:
  o'lchamni layout beradi (matn minimumi, rasm — qolgani), minimum faqat
  `minimumSizeHint`; joy tor bo'lsa `_apply_compact` chiplar → sarlavhani
  yashiradi. Qo'lda o'lchash siklini va qat'iy rasm o'lchamini QAYTARMANG
  (15", 150%, 1280x680 da rasm ismni yopardi). Yangi element qo'shganda
  `tests/test_faceid_photo_layout.py` (1280x600..1920x1080).
* **(client) Kamera nomini PnP ro'yxatidan olmang** — `camera/dshow.py`.
* **(client) Otasiz vidjetda `setVisible(True)`/`show()` chaqirmang**
  (`__init__` ichida ham) — Qt uni ALOHIDA OYNA qilib ochadi: ishga
  tushishda chap yuqorida kichik oyna miltillardi (`BrandLogo`). Faqat
  yashiring; ko'rinish otadan meros qoladi.
* **(client) `onnxruntime-gpu` nashri CUDA versiyasiga qadalgan** — nomos
  nashr jimgina CPU'da ishlaydi.
* **(client) `ctypes` da `argtypes` ham SHART** — usiz 64-bit deskriptor
  `OverflowError` beradi (yoki `ctypes.c_void_p(...)` ga o'rang).
* **(client) Windows tizim binarlarining PE resursi `.mui` dan** —
  `OriginalFilename` `mstsc.exe.mui` bo'ladi (`process_identity._strip_mui`).
* **(client) Imtihon sahifasida `Notice` emas, `Snackbar`.**
* **(client) MD3 komponentlari — `ui/widgets/md3.py`** (`FlowStepper`,
  `IconBadge`, `StatusIcon`/`StatusChip`, `SegmentProgress`, `RippleButton`,
  `elevate`/`reveal`/`shake`); kamera/test va JSHSHIR sahifalari shulardan,
  ikkalasi 1366x768 ga SIG'ADI (talabgor topilganda «TEKSHIRISH» va sarlavha
  yig'iladi; kamera kartasida ro'yxat scroll ichida, «Tekshirish» pastda). Bir
  martalik animatsiya vidjetning BOLASI EMAS (`md3._RUNNING`): bola bo'lsa
  `deleteLater` paytida `finished` yarim o'chirilgan vidjetga murojaat qilib
  jarayonni qulatardi. Jonli video bor kartaga (FaceID) `QGraphicsEffect`
  (soya) QO'YMANG — har kadrda butun daraxt qayta chiziladi.
  Sarlavhadagi bino/viloyat nomi «…» bilan QISQARADI (`header._ElidedValue`,
  to'liq nom tooltip'da): paneldagi uzun bino nomi sahifani 1366 px dan
  kengaytirib, o'ng chetni ekrandan chiqarardi. 1366 ni soxta qisqa nom
  bilan emas, haqiqiy bino nomi bilan tekshiring.
* **(client) Sessiya ichida `QThread.terminate()` YO'Q** — Python
  thread'i GIL yoki `logging` qulfini ushlab turganda uzilsa dastur
  imtihon yakunida abadiy qotadi. Vaqtida tugamagani fonda o'zi tugaydi
  (`WorkerHolder.wait_all(terminate=False)`, `DeviceWatcher._retire`,
  `ProctoringSupervisor.stop`); `terminate` — faqat `shutdown` da
  (dasturdan chiqish).
* **(client) `LockedWebPage.javaScriptConfirm` `beforeunload` ni QABUL
  qiladi** (`is_unload_prompt`; Qt 6.11 «sahifadan chiqasizmi?» ni shu
  metodga beradi). Rad etilsa platformaning bu himoyasi yakundagi
  `about:blank`, «Sahifani yangilash» va KEYINGI talabgorning havolasini
  to'sadi. Platformaning oddiy `confirm()` i — `False`.
* **(client) Oldingi sessiya sahifasi KEYINGI `_configure_profile` da
  o'chiriladi** (`_retire_page`: signallar uziladi, `deleteLater`; profil
  sahifaning, filtr profilning BOLASI). `setPage` otasi boshqa sahifani
  o'chirmaydi — ilgari har talabgor o'z QtWebEngineProcess'ini qoldirardi
  (o'lchangan: 6 sessiya — 6 jarayon, 394 MB; endi 1 jarayon, ~90 MB).
  Test — `tests/test_webview_page_lifetime.py` (alohida jarayonda).
* **(client) `BusyOverlay` klaviaturani ham yutadi** (fokus qoplamaga,
  Tab chiqmaydi, `stop` da fokus joyiga). JSHSHIR qidiruvi: so'rov paytida
  maydon `readOnly`, ikkinchisi ketmaydi, javob faqat oxirgi so'rovniki
  (`_lookup_seq`; `refresh` bekor qiladi), `state.pinfl` — SO'ROVDAGI raqam.
  Ilgari raqam javobdan oldin tuzatilsa karta A talabgorniki, `state.pinfl`
  boshqa bo'lardi (yakun `candidate_mismatch`, arxiv noto'g'ri JSHSHIR bilan).
* **(client) Imtihon boshlanmagan ochiq sessiya HAR chiqish yo'lida
  yopiladi** (`MainWindow._close_held_session`, `completed` siz — bron
  saqlanadi): «Boshqa talabgor», imtihon almashtirish, Ctrl+Q → «Talabgor
  ma'lumotlariga qaytish» (`_back_from_faceid`), «Hisobdan chiqish»
  (`_on_logout`). Chiqishda lokal tokenlar DARHOL tozalanadi — so'rov
  tokenlarning oldindan olingan nusxasi bilan (`finish_session(auth_token=,
  session_token=)`). Ochiq imtihon bu yerda yopilmaydi (`has_open_exam`).
  Login muddati tugaganda yopilmaydi (access yaroqsiz) — server 15 daqiqada.
* **(client) Rasmsiz talabgor FaceID'ga yuborilmaydi**
  (`CandidatePage._apply_reference`): kirish yuz tekshiruvi yoqilgan va
  `faceid_page.reference_required()` — karta ko'rinadi, «YUZNI TEKSHIRISH»
  o'chiq, xato xabari, kamera oldindan ochilmaydi.
* **(client) `proctoring/start/` javobi faqat o'z `start()` iga**
  (`_start_generation`, `_start_answer_current`; `stop()` oshiradi va
  `_pending_access` ni `_notify_proctoring_stop` dan KEYIN tozalaydi).
* **Tezkor tugma lug'ati UCH joyda**: client `services/lockdown.py`
  (manba), server `controls/hotkeys.py` (saqlashda tekshiradi, kanonik
  shakl; testda client bilan solishtiriladi), panel `utils/hotkeys.ts`.
  Client tanimagan kodni BLOKLAMAYDI — yangi tugma nomi uchalasiga.
  RDP qoidasi kamida bitta belgisiz saqlanmaydi (belgisiz qoida hech
  narsani tutmaydi). Dastur/tugma faqat profilga (`Setting.rdp_objects`
  / `hotkeys`) kirsa client'ga yetadi — API `profiles` maydoni.
* **(frontend) Vite turlarni TEKSHIRMAYDI** (faqat olib tashlaydi): dev
  server tur xatosi bor faylni ham ochadi. Tekshiruv — `npm run typecheck`
  yoki `npm run build`; import qilinmagan komponent ham shu yerda ushlanadi.
* **(frontend) DataGrid `valueGetter` ning birinchi argumenti `never`**
  (MUI X v7) — qiymatga tur bering: `valueGetter: (value: string | null) => …`.

## Muhit o'zgaruvchilari

`backend/.env` (namuna `.env.example`) va `frontend/.env.example`.
Production'da majburiy: `SECRET_KEY`, `TOKEN_HASH_KEY`,
`FIELD_ENCRYPTION_KEY`, `JWT_SIGNING_KEY`. `TOKEN_HASH_KEY` o'zgarsa barcha
sessiya tokenlari bekor bo'ladi; `FIELD_ENCRYPTION_KEY` o'zgarsa shifrlangan
maydonlar (`Camera.password_encrypted`, `Exam.site_header_encrypted`)
o'qilmaydi.

Dev: `BASE_API_MOCK=true`, `DISABLE_THROTTLING=true`,
`REQUIRE_DEVICE_ID=false`, `S3_ENABLED=false`.

**Client dev mashinasida `false` bo'lishi kerak** (standarti `KIOSK_MODE`
dan): `CLOSE_OTHER_APPS` (muharrir/terminalni yopadi),
`THREAT_SCAN_ENABLED` (VirtualBox, WSL2, Docker), `DISABLE_EXTRA_MONITORS`
(ikkinchi monitor); shuningdek `LOCAL_ARCHIVE_ENABLED=false`.
