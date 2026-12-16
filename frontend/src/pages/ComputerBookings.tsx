import { useCallback, useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  Alert, Autocomplete, Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle,
  IconButton, InputAdornment, LinearProgress, Paper, Stack, TextField, ToggleButton, ToggleButtonGroup,
  Tooltip, Typography,
} from '@mui/material'
import { alpha } from '@mui/material/styles'
import SeatIcon from '@mui/icons-material/EventSeatOutlined'
import AssignIcon from '@mui/icons-material/PersonAddAltOutlined'
import ReleaseIcon from '@mui/icons-material/PersonRemoveOutlined'
import MoveIcon from '@mui/icons-material/SwapHorizOutlined'
import GenerateIcon from '@mui/icons-material/GridViewOutlined'
import AttachIcon from '@mui/icons-material/AddToQueueOutlined'
import WarningIcon from '@mui/icons-material/WarningAmberOutlined'
import MapIcon from '@mui/icons-material/GridOnRounded'
import ListIcon from '@mui/icons-material/ViewListRounded'
import SearchIcon from '@mui/icons-material/SearchRounded'
import CloseIcon from '@mui/icons-material/CloseRounded'
import PickIcon from '@mui/icons-material/ChecklistRounded'
import EndedIcon from '@mui/icons-material/DoneAllRounded'

import PageHeader from '../components/PageHeader'
import ResourcePage from '../components/data/ResourcePage'
import ConfirmDialog from '../components/ConfirmDialog'
import { StatusChip } from '../components/StatusChip'
import { useOptions } from '../components/data/useResource'
import { regionZoneFilters, useRegionOptions, useScheduleOptions, useZoneOptions } from './crud/shared'
import { computerBookings as bookingsApi } from '../api/endpoints'
import { useUi } from '../context/UiContext'
import { useAuth } from '../context/AuthContext'
import { fromNow } from '../utils/labels'
import {
  ENDED_HINT, IN_EXAM_HINT, Legend, SeatGrid, SeatPanel, ZoneRail,
  seatEnded, seatInExam, seatReleasable, seatState,
} from '../components/bookings/SeatMap'
import SessionComputersDialog from '../components/bookings/SessionComputersDialog'
import { EmptyState } from '../components/feedback/States'
import type { ReactNode } from 'react'
import type { Theme } from '@mui/material/styles'
import type { Seat } from '../components/bookings/SeatMap'
import type { AppColumn, BulkAction, Option } from '../components/data/types'
import { STATUS_LABEL } from '../theme'
import type { PaletteColorKey } from '../theme'
import type { ApiRecord, Id } from '../types/api'

type BookingView = 'map' | 'list'
type BookingScope = 'all' | 'booked' | 'ended' | 'free' | 'broken'

/** Talabgor dialogi rejimi: aniq bo'sh joyga yoki ko'chirish. */
type AssignState = { seat: Seat; move?: never } | { move: Seat; seat?: never }

/** `bookings/assign/` tanasi (`schedule` sahifa qo'shadi). */
interface AssignPayload {
  pinfl: string
  computer: Id
}

const PINFL_RE = /^\d{14}$/

/** Jadvalda faqat bo'shatsa bo'ladigan qator tanlanadi (modul doimiysi — barqaror prop). */
const isReleasableRow = ({ row }: { row: ApiRecord }) => seatReleasable(row)

/**
 * `bulk-release/` natijasi — bitta matn (jadval ham, xarita ham).
 * Imtihondagi talabgorlar server tomonidan o'tkazib yuboriladi va bu
 * jimgina yutilmaydi: administrator nechtasi qolganini ko'rishi kerak.
 */
const bulkReleaseMessage = ({ released = 0, finished = 0, skipped = [] }: ApiRecord): string =>
  [
    `${released} ta joy bo‘shatildi`,
    finished ? `${finished} tasi yakun sifatida qayd etildi` : '',
    skipped.length ? `${skipped.length} tasida talabgor imtihonda — tegilmadi` : '',
  ].filter(Boolean).join(' · ')

const BULK_RELEASE_NOTE =
  'Imtihonni yakunlagan talabgorlar yakun sifatida qayd etiladi; qaytsa, joyi hali bo‘sh bo‘lsa ' +
  'shu joyga qayta kiradi (erkin joylashuvda — istalgan bo‘sh stolga). Hali kelmaganlarning ' +
  'biriktiruvi olib tashlanadi. ' +
  'Imtihondagi talabgorlarning joyiga tegilmaydi.'

/**
 * Kompyuter bronlari.
 *
 * Bitta sahifa — bitta TEST SESSIYASI (imtihon jadvalidagi seans). Joylar
 * sessiya doirasidagi kompyuterlardan YIG'ILADI («Joylarni yaratish»):
 * bino jadvalida — o'sha bino, umumiy jadvalda — barcha viloyatlarning
 * barcha binolari (viloyat administratori uchun — o'z viloyati).
 *
 * Qator ikki MUSTAQIL holatga ega va ular ataylab ikki ustunda:
 *   «Ishchi»  — kompyuter shu sessiyada ishlaydimi (buzilgan bo'lsa o'chiriladi);
 *   «Talabgor» — joy kimga biriktirilgan.
 * «Buzilgan, lekin band» holati eng muhimi: o'sha talabgor imtihon kuni
 * `seat_out_of_service` bilan qaytariladi, shuning uchun ular alohida
 * ogohlantirishda sanaladi va bir bosishda ko'rsatiladi.
 */
export default function ComputerBookings() {
  const queryClient = useQueryClient()
  const { notify, notifyError } = useUi()
  const { can } = useAuth()
  const canManage = can('bookings.manage')
  const [searchParams, setSearchParams] = useSearchParams()
  // XARITA — standart: bron savoli fazoviy ("qaysi stol bo'sh?").
  // Jadval ham qoladi: eksport, JSHSHIR bo'yicha qidiruv va tashqi
  // tizimdan kelgan bronlarni tekshirish unda qulayroq.
  const view = searchParams.get('view') === 'list' ? 'list' : 'map'
  const setView = (next: BookingView) =>
    setSearchParams((prev) => {
      const params = new URLSearchParams(prev)
      if (next === 'map') params.delete('view')
      else params.set('view', next)
      return params
    }, { replace: true })

  const { options: scheduleOptions, isLoading: schedulesLoading } = useScheduleOptions()
  const { options: zoneOptions } = useZoneOptions()
  const { options: regionOptions } = useRegionOptions()

  const [scheduleId, setScheduleId] = useState<number | null>(() => Number(searchParams.get('schedule')) || null)
  const [scope, setScope] = useState<BookingScope>('all')
  const [assigning, setAssigning] = useState<AssignState | null>(null)
  const [releasing, setReleasing] = useState<Seat | null>(null)
  const [attaching, setAttaching] = useState(false)

  // Sessiya tanlanmagan bo'lsa — ENG MOS seans: hozir ochiq, bo'lmasa
  // eng yaqin kelgusi, bo'lmasa eng oxirgisi. Operator sahifani odatda
  // imtihon kuni ochadi va ro'yxatdan qidirib o'tirmasligi kerak.
  useEffect(() => {
    if (scheduleId || !scheduleOptions.length) return
    const now = Date.now()
    const open = scheduleOptions.find((option) => option.isOpen)
    const upcoming = [...scheduleOptions]
      .filter((option) => new Date(option.endsAt).getTime() > now)
      .sort((a, b) => new Date(a.startsAt).getTime() - new Date(b.startsAt).getTime())[0]
    setScheduleId(Number((open || upcoming || scheduleOptions[0]).value))
  }, [scheduleId, scheduleOptions])

  const schedule = scheduleOptions.find((option) => option.value === scheduleId) || null

  const { data: stats } = useQuery({
    queryKey: ['computer-bookings', 'stats', scheduleId],
    queryFn: () => bookingsApi.stats({ schedule: scheduleId }),
    enabled: Boolean(scheduleId),
    refetchInterval: 30000,
  })

  // Prefiks: ro'yxat, sonlar va bo'sh joylar ro'yxati birga yangilanadi.
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ['computer-bookings'] })

  const generateMutation = useMutation({
    mutationFn: () => bookingsApi.generate({ schedule: scheduleId }),
    retry: false,
    onSuccess: (result) => {
      notify(
        result.created
          ? `${result.created} ta yangi joy yaratildi (jami ${result.total} ta kompyuter)`
          : `Yangi kompyuter yo‘q — ${result.total} ta joy allaqachon bor`,
      )
      invalidate()
    },
    onError: notifyError,
  })

  const assignMutation = useMutation({
    mutationFn: (payload: AssignPayload) => bookingsApi.assign({ schedule: scheduleId, ...payload }),
    retry: false,
    onSuccess: (row) => {
      const where = `${row.computer_label} · ${row.zone_name}`
      notify(row.moved_from ? `Talabgor ko‘chirildi → ${where}` : `Biriktirildi → ${where}`)
      setAssigning(null)
      invalidate()
    },
    onError: notifyError,
  })

  // Xaritadagi "Ishchi holatda" kaliti — jadvaldagi optimistik
  // toggle bilan bir xil PATCH (`is_active` — yagona yoziladigan maydon).
  const activeMutation = useMutation({
    mutationFn: ({ id, isActive }: { id: Id; isActive: boolean }) => bookingsApi.update({ id, is_active: isActive }),
    retry: false,
    onSuccess: (row) => {
      notify(row.is_active ? 'Kompyuter ishchi holatga qaytarildi' : 'Kompyuter buzilgan deb belgilandi')
      invalidate()
    },
    onError: notifyError,
  })

  const releaseMutation = useMutation({
    mutationFn: (id: Id) => bookingsApi.release(id),
    retry: false,
    onSuccess: () => {
      notify('Joy bo‘shatildi')
      setReleasing(null)
      invalidate()
    },
    onError: notifyError,
  })

  const scopeParams = ({
    all: {},
    booked: { is_booked: true },
    // Server filtri (`session_ended`) — ommaviy "filtrga mos hammasi" ham shu qatorlarni oladi.
    ended: { is_booked: true, session_ended: true },
    free: { is_booked: false, is_active: true },
    broken: { is_active: false },
  } satisfies Record<BookingScope, ApiRecord>)[scope]

  const columns = useMemo(
    (): AppColumn[] => [
      {
        // "Raqam", "№" EMAS: jadvalning o'z tartib ustuni allaqachon "№".
        field: 'computer_number', headerName: 'Raqam', width: 90,
        description: 'Xonadagi tartib raqami — stolga yozilgan',
        renderCell: (params) => <SeatNumber value={params.value} broken={!params.row.is_active} />,
      },
      { field: 'inventory_code', headerName: 'Inventar kodi', width: 140, sortable: false },
      { field: 'zone_name', headerName: 'Bino', flex: 1, minWidth: 150, sortable: false },
      { field: 'region_name', headerName: 'Viloyat', width: 160, sortable: false },
      {
        field: 'pinfl', headerName: 'Talabgor (JSHSHIR)', width: 190, sortable: false,
        exportValue: (value) => value || '',
        renderCell: (params) => (
          <Cell>
            {params.value ? (
              <Typography variant="body2" sx={{ fontFamily: 'monospace', fontWeight: 600 }}>
                {params.value}
              </Typography>
            ) : (
              <Chip size="small" variant="outlined" label="Bo‘sh" />
            )}
          </Cell>
        ),
      },
      {
        // "Talabgor KELDIMI?" — FaceID'dan o'tgach sessiya paydo bo'ladi.
        field: 'session_status', headerName: 'Sessiya', width: 150, sortable: false,
        description: 'Talabgor FaceID’dan o‘tib sessiya ochganmi',
        renderCell: (params) => (
          <Cell>
            {params.value
              ? <StatusChip status={params.value} />
              : params.row.is_booked
                ? <Typography variant="body2" color="text.disabled">Hali kelmagan</Typography>
                : null}
          </Cell>
        ),
      },
      {
        field: 'booked_at', headerName: 'Biriktirilgan', width: 170,
        renderCell: (params) => (
          <Cell>
            {params.value ? (
              <Tooltip title={params.row.booked_by_name ? `Kim: ${params.row.booked_by_name}` : ''}>
                <Typography variant="body2">{fromNow(params.value)}</Typography>
              </Tooltip>
            ) : <Typography variant="body2" color="text.disabled">—</Typography>}
          </Cell>
        ),
      },
    ],
    [],
  )

  // Ommaviy bo'shatish — asosan imtihonni yakunlagan, lekin joyi band
  // qolgan talabgorlar uchun («Imtihoni tugagan» filtri + «hammasini tanlash»).
  const bulkActions = useMemo((): BulkAction[] => [{
    key: 'release',
    label: 'Bo‘shatish',
    icon: <ReleaseIcon />,
    color: 'error',
    confirmTitle: 'Joylarni bo‘shatish',
    confirmLabel: 'Bo‘shatish',
    description: (count) => `${count} ta joy bo‘shatiladi va keyingi talabgorlarga beriladi. ${BULK_RELEASE_NOTE}`,
    run: bookingsApi.bulkRelease,
    success: bulkReleaseMessage,
  }], [])

  const headerActions = (
    <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
      <ToggleButtonGroup
        size="small"
        exclusive
        value={view}
        onChange={(_, value) => value && setView(value)}
        aria-label="Ko‘rinish"
        // Ikki segment — surilmaydi, qator o'raladi (temadagi `minWidth: 0`
        // uzun guruhlar uchun; bu yerda u «Ro'yxat» ni kesib qo'yardi).
        sx={{ flexShrink: 0, minWidth: 'auto' }}
      >
        <ToggleButton value="map"><MapIcon fontSize="small" sx={{ mr: 0.75 }} />Xarita</ToggleButton>
        <ToggleButton value="list"><ListIcon fontSize="small" sx={{ mr: 0.75 }} />Ro‘yxat</ToggleButton>
      </ToggleButtonGroup>
      {canManage && (
        <>
          <Tooltip title="Sessiya doirasidagi har bir kompyuter uchun joy qo‘shadi. Takroriy bosish xavfsiz — mavjud bronlarga tegilmaydi.">
            <span>
              <Button
                variant="outlined"
                startIcon={<GenerateIcon />}
                disabled={!scheduleId || generateMutation.isPending}
                onClick={() => generateMutation.mutate()}
              >
                Joylarni yaratish
              </Button>
            </span>
          </Tooltip>
          {/* Kompyuterlarni sessiyaga QO'LDA kiritish (viloyat -> bino, ikki
              panel). Talabgorni joyga biriktirish — xaritadagi o'rindiqda
              yoki ro'yxat qatorida. */}
          <Tooltip title="Binodagi kompyuterlarni tanlab, shu test sessiyasiga kiritish yoki undan olish">
            <span>
              <Button
                variant="contained"
                startIcon={<AttachIcon />}
                disabled={!schedule}
                onClick={() => setAttaching(true)}
              >
                Biriktirish
              </Button>
            </span>
          </Tooltip>
        </>
      )}
    </Stack>
  )

  const dialogs = (
    <>
      {assigning && schedule && (
        <AssignDialog
          schedule={schedule}
          seat={assigning.seat}
          move={assigning.move}
          loading={assignMutation.isPending}
          onSave={(payload) => assignMutation.mutate(payload)}
          onClose={() => setAssigning(null)}
        />
      )}

      <ConfirmDialog
        open={Boolean(releasing)}
        title="Joyni bo‘shatish"
        description={
          seatEnded(releasing)
            ? `${ENDED_HINT}. Joy keyingi talabgorga beriladi, bo‘shatish yakun sifatida qayd etiladi. Talabgor qaytsa, joy hali bo‘sh bo‘lsa shu joyga qayta kiradi (erkin joylashuvda — istalgan bo‘sh stolga).`
            : 'Talabgor bu kompyuterdan olib tashlanadi. U boshqa joyga biriktirilmaguncha JSHSHIR tekshiruvida «hech qaysi kompyuterga biriktirilmagan» deb qaytariladi.'
        }
        details={
          releasing ? (
            <Stack spacing={0.5}>
              <Detail label="Kompyuter" value={`${releasing.computer_label} · ${releasing.zone_name}`} />
              <Detail label="JSHSHIR" value={releasing.pinfl} mono />
              {releasing.session_status && (
                <Detail label="Sessiya" value={<StatusChip status={releasing.session_status} />} />
              )}
            </Stack>
          ) : null
        }
        confirmLabel="Bo‘shatish"
        color="error"
        loading={releaseMutation.isPending}
        onConfirm={() => releasing && releaseMutation.mutate(releasing.id)}
        onClose={() => setReleasing(null)}
      />

      {attaching && schedule && (
        <SessionComputersDialog
          schedule={schedule}
          regionOptions={regionOptions}
          zoneOptions={zoneOptions}
          initialZone={Number(searchParams.get('zone')) || null}
          onClose={() => setAttaching(false)}
        />
      )}
    </>
  )

  // Seans tanlanmaguncha jadval SO'RALMAYDI: `schedule` filtrisiz ro'yxat
  // barcha sessiyalarning joylarini aralashtirib yuborardi va sonlar
  // (band/bo'sh) hech qaysi seansga tegishli bo'lmasdi.
  if (!scheduleId) {
    return (
      <>
        <PageHeader title="Kompyuter bronlari" subtitle="Test sessiyasi bo‘yicha ish o‘rinlari" />
        {schedulesLoading ? (
          <LinearProgress sx={{ borderRadius: 2 }} />
        ) : (
          <Paper variant="outlined" sx={{ p: 5, borderRadius: '16px', textAlign: 'center' }}>
            <SeatIcon color="disabled" sx={{ fontSize: 48 }} />
            <Typography variant="h6" sx={{ mt: 1 }}>Imtihon jadvalida seans yo‘q</Typography>
            <Typography variant="body2" color="text.secondary">
              Bron test sessiyasiga bog‘lanadi — avval «Jadval» sahifasida seans yarating.
            </Typography>
          </Paper>
        )}
      </>
    )
  }

  // ERKIN JOYLASHUV (`Setting.is_booking` o'chiq): bo'sh bron jadvali
  // bu rejimda NORMAL holat va administrator uni "hech kim biriktirilmagan,
  // imtihon kuni hech kim kira olmaydi" deb o'qimasligi kerak. Joylar
  // yig'ilishi esa SHART — client faqat sessiyaga kiritilgan stolni qabul qiladi.
  const freeSeatingAlert = schedule && schedule.bookingRequired === false && (
    <Alert severity="info" icon={<SeatIcon />}>
      <strong>Erkin joylashuv.</strong> Bu imtihonda oldindan biriktirish shart emas: talabgor
      shu sessiyaga kiritilgan istalgan bo‘sh ishchi kompyuterda topshiradi va test boshlanganda
      o‘sha kompyuterga avtomatik biriktiriladi. Sessiyaga kiritilmagan kompyuterda imtihon
      ochilmaydi{stats && stats.total === 0
        ? ' — kompyuterlarni «Biriktirish» bilan tanlang yoki «Joylarni yaratish» bilan hammasini qo‘shing'
        : ''}.
      Oldindan biriktirilgan talabgor baribir o‘z joyiga boradi.
    </Alert>
  )

  const brokenAlert = (stats?.broken_booked ?? 0) > 0 && (
    <Alert
      severity="error"
      icon={<WarningIcon />}
      action={
        view === 'list' ? (
          <Button color="inherit" size="small" onClick={() => setScope('broken')}>
            Ko‘rsatish
          </Button>
        ) : null
      }
    >
      <strong>{stats?.broken_booked} ta talabgor</strong> buzilgan kompyuterga biriktirilgan —
      ularni boshqa joyga ko‘chiring, aks holda imtihon kuni client ularni qabul qilmaydi.
      {view === 'map' && ' Xaritada ular qizil «!» belgisi bilan ko‘rsatilgan.'}
    </Alert>
  )

  // Imtihon tugagan, joy band — keyingi talabgor bu stolga o'tira olmaydi.
  // Ro'yxatda «Imtihoni tugagan» filtri + «hammasini tanlash» — ommaviy
  // bo'shatishning eng qisqa yo'li; xaritada esa zal bo'yicha tanlanadi.
  const endedCount = stats?.ended_booked ?? 0
  const endedAlert = endedCount > 0 && (
    <Alert
      severity="warning"
      icon={<EndedIcon />}
      action={
        canManage && !(view === 'list' && scope === 'ended') ? (
          <Button
            color="inherit"
            size="small"
            onClick={() => {
              setScope('ended')
              if (view !== 'list') setView('list')
            }}
          >
            Ko‘rish va bo‘shatish
          </Button>
        ) : null
      }
    >
      <strong>{endedCount} ta talabgor</strong> imtihonni yakunlagan, lekin joyi band qolgan (dasturdan
      chiqildi yoki aloqa uzildi) — bu stollarga keyingi talabgorni biriktirib bo‘lmaydi.
      {canManage && (view === 'list' && scope === 'ended'
        ? ' Hammasini tanlab, «Bo‘shatish» ni bosing.'
        : ' Ularni tanlab, bir martada bo‘shatish mumkin.')}
    </Alert>
  )

  if (view === 'map') {
    return (
      <>
        <PageHeader
          title="Kompyuter bronlari"
          subtitle="Talabgor faqat o‘ziga biriktirilgan kompyuterda test topshiradi — JSHSHIR kiritilganda client tekshiradi"
          actions={headerActions}
        />
        <Stack spacing={2}>
          <ScheduleBar
            options={scheduleOptions}
            loading={schedulesLoading}
            value={schedule}
            onChange={(option) => setScheduleId(Number(option?.value) || null)}
          />
          {schedule && <StatsStrip stats={stats} />}
          {freeSeatingAlert}
          {brokenAlert}
          {endedAlert}
          <BookingMap
            scheduleId={scheduleId}
            canManage={canManage}
            busy={assignMutation.isPending || activeMutation.isPending}
            onAssign={(seat, pinfl) => assignMutation.mutate({ pinfl, computer: seat.computer })}
            onMove={(from, to) => assignMutation.mutate({ pinfl: from.pinfl, computer: to.computer })}
            onRelease={(seat) => setReleasing(seat)}
            onToggleActive={(seat, isActive) => activeMutation.mutate({ id: seat.id, isActive })}
            onGenerate={canManage ? () => generateMutation.mutate() : null}
          />
        </Stack>
        {dialogs}
      </>
    )
  }

  return (
    <>
      <ResourcePage
        title="Kompyuter bronlari"
        subtitle="Talabgor faqat o‘ziga biriktirilgan kompyuterda test topshiradi — JSHSHIR kiritilganda client tekshiradi"
        queryKey="computer-bookings"
        api={bookingsApi}
        permission="bookings.manage"
        canCreate={false}
        canEdit={false}
        deleteDescription="Joy shu test sessiyasidan olib tashlanadi. Band joyni o‘chirib bo‘lmaydi — avval bo‘shating."
        getRowLabel={(row) => row?.computer_label || `#${row?.id}`}
        searchPlaceholder="JSHSHIR, raqam yoki inventar kodi…"
        exportName="kompyuter-bronlari"
        columns={columns}
        fields={[]}
        refetchInterval={30000}
        staticParams={{ schedule: scheduleId, ...scopeParams }}
        toggleField="is_active"
        toggleLabel="Ishchi"
        bulkActions={bulkActions}
        isRowSelectable={isReleasableRow}
        filters={[
          ...regionZoneFilters({
            region: 'computer__zone__region', zone: 'computer__zone', regionOptions, zoneOptions,
          }),
        ]}
        emptyDescription={
          stats && stats.total === 0
            ? 'Bu test sessiyasida hali joy yo‘q — «Biriktirish» yoki «Joylarni yaratish» ni bosing'
            : 'Bu shartlarga mos joy topilmadi'
        }
        banner={
          <Stack spacing={2}>
            <ScheduleBar
              options={scheduleOptions}
              loading={schedulesLoading}
              value={schedule}
              onChange={(option) => setScheduleId(Number(option?.value) || null)}
            />
            {schedule && (
              <StatsStrip
                stats={stats}
                // Holat filtri SONLAR yonida: "Buzilgan · 3" ni ko'rib, o'sha
                // yerning o'zida ro'yxatni toraytirish tabiiy harakat.
                scope={
                  <ToggleButtonGroup
                    size="small"
                    exclusive
                    value={scope}
                    onChange={(_, value) => value && setScope(value)}
                    // Telefonda segmentlar kenglikni TENG bo'lishadi: aks holda
                    // guruh 390 px ga sig'masdan "Buzilgan" kesilib qolardi.
                    sx={{
                      width: { xs: '100%', md: 'auto' },
                      '& .MuiToggleButton-root': { flex: { xs: 1, md: 'initial' }, px: { xs: 1, md: 1.75 } },
                    }}
                  >
                    <ToggleButton value="all">Barchasi</ToggleButton>
                    <ToggleButton value="booked">Band</ToggleButton>
                    <ToggleButton value="ended">
                      {/* Telefonda besh segment 390 px ga sig'ishi uchun qisqa nom. */}
                      <Tooltip title={ENDED_HINT}>
                        <span>
                          <Box component="span" sx={{ display: { xs: 'none', sm: 'inline' } }}>Imtihoni tugagan</Box>
                          <Box component="span" sx={{ display: { xs: 'inline', sm: 'none' } }}>Tugagan</Box>
                        </span>
                      </Tooltip>
                    </ToggleButton>
                    <ToggleButton value="free">Bo‘sh</ToggleButton>
                    <ToggleButton value="broken">Buzilgan</ToggleButton>
                  </ToggleButtonGroup>
                }
              />
            )}
            {freeSeatingAlert}
            {brokenAlert}
            {endedAlert}
          </Stack>
        }
        actionsWidth={150}
        rowActions={(row) => (
          <Stack direction="row" spacing={0.5} alignItems="center">
            {!row.is_booked && row.is_active && (
              <Button size="small" startIcon={<AssignIcon />} onClick={() => setAssigning({ seat: row })}>
                Biriktirish
              </Button>
            )}
            {row.is_booked && (
              <>
                {/* `span` — o'chirilgan tugma tooltip ko'rsatmaydi, sabab esa
                    aynan shu holatda kerak. */}
                <Tooltip title={seatInExam(row) ? IN_EXAM_HINT : 'Boshqa kompyuterga ko‘chirish'}>
                  <span>
                    <IconButton
                      size="small"
                      color={row.is_active ? 'default' : 'error'}
                      aria-label="Boshqa kompyuterga ko‘chirish"
                      disabled={seatInExam(row)}
                      onClick={() => setAssigning({ move: row })}
                    >
                      <MoveIcon fontSize="small" />
                    </IconButton>
                  </span>
                </Tooltip>
                <Tooltip
                  title={seatInExam(row) ? IN_EXAM_HINT : seatEnded(row) ? `Joyni bo‘shatish — ${ENDED_HINT.toLowerCase()}` : 'Joyni bo‘shatish'}
                >
                  <span>
                    <IconButton
                      size="small"
                      aria-label="Joyni bo‘shatish"
                      color={seatEnded(row) ? 'warning' : 'default'}
                      disabled={seatInExam(row)}
                      onClick={() => setReleasing(row)}
                    >
                      <ReleaseIcon fontSize="small" />
                    </IconButton>
                  </span>
                </Tooltip>
              </>
            )}
          </Stack>
        )}
        headerActions={headerActions}
      />

      {dialogs}
    </>
  )
}

/**
 * Xarita ko'rinishi: binolar ("vagonlar") + tanlangan binoning zali.
 *
 * Tanlangan bino URL'da (`?zone=`): sahifa yangilanganda yoki havola
 * yuborilganda operator aynan o'sha zalga qaytadi.
 *
 * KO'CHIRISH — ikki bosqichli: panelda «Boshqa joyga ko'chirish», keyin
 * xaritada bo'sh o'rindiqni bosish. Bo'sh joylar tebranadi, qolganlari
 * xiralashadi; binoni almashtirib boshqa zalga ham ko'chirish mumkin.
 *
 * OMMAVIY BO'SHATISH — «Tanlash» rejimi: band o'rindiqlar bosib belgilanadi
 * (imtihondagi talabgor joyi va bo'sh joylar xira, tanlanmaydi), pastda
 * yopishqoq amallar paneli. Asosiy holat — imtihoni tugagan, lekin joyi band
 * qolgan talabgorlar: zal banneri ularni bir bosishda belgilab beradi.
 * Tanlov bino va seans almashganda tozalanadi — boshqa zalning ko'rinmaydigan
 * o'rindiqlariga amal qilinmasligi uchun.
 */
interface BookingMapProps {
  scheduleId: number
  canManage: boolean
  busy: boolean
  onAssign: (seat: Seat, pinfl: string) => void
  onMove: (from: Seat, to: Seat) => void
  onRelease: (seat: Seat) => void
  onToggleActive: (seat: Seat, isActive: boolean) => void
  onGenerate: (() => void) | null
}

function BookingMap({
  scheduleId, canManage, busy, onAssign, onMove, onRelease, onToggleActive, onGenerate,
}: BookingMapProps) {
  const { notify, notifyError } = useUi()
  const queryClient = useQueryClient()
  const [searchParams, setSearchParams] = useSearchParams()
  const [selectedId, setSelectedId] = useState<Id | null>(null)
  const [moveFrom, setMoveFrom] = useState<Seat | null>(null)
  const [highlightId, setHighlightId] = useState<Id | null>(null)
  const [query, setQuery] = useState('')
  const [searching, setSearching] = useState(false)
  // Ommaviy bo'shatish: tanlash rejimi va belgilangan o'rindiqlar.
  const [pickMode, setPickMode] = useState(false)
  const [picked, setPicked] = useState<ReadonlySet<Id>>(() => new Set())
  const [confirmPick, setConfirmPick] = useState(false)

  const zonesQuery = useQuery({
    queryKey: ['computer-bookings', 'zones', scheduleId],
    queryFn: () => bookingsApi.zones({ schedule: scheduleId }),
    refetchInterval: 30000,
  })
  const zones: ApiRecord[] = zonesQuery.data?.results || []

  // Tanlov URL'da: `?region=` (viloyat) va `?zone=` (bino). Bino
  // AVTOMATIK tanlanmaydi — ilgari birinchi bino o'zi ochilardi va
  // umumiy sessiyada operator avval kerak bo'lmagan zalni ko'rardi.
  // Istisno: tanlov yagona bo'lsa (bitta viloyat / viloyatda bitta bino).
  const urlZone = Number(searchParams.get('zone')) || null
  const urlRegion = Number(searchParams.get('region')) || null
  const regionIds = useMemo((): Id[] => [...new Set(zones.map((item) => item.region as Id))], [zones])
  const urlZoneRow = zones.find((item) => item.zone === urlZone) || null
  const regionId: Id | null = urlZoneRow?.region
    ?? (urlRegion != null && regionIds.includes(urlRegion) ? urlRegion : regionIds.length === 1 ? regionIds[0] : null)
  const regionZones = zones.filter((item) => item.region === regionId)
  const zone = urlZoneRow || (regionZones.length === 1 ? regionZones[0] : null)
  const zoneId: Id | null = zone?.zone ?? null

  const updateParams = useCallback(
    (values: Record<string, Id | null>) =>
      setSearchParams((prev) => {
        const params = new URLSearchParams(prev)
        for (const [key, value] of Object.entries(values)) {
          if (value == null) params.delete(key)
          else params.set(key, String(value))
        }
        return params
      }, { replace: true }),
    [setSearchParams],
  )
  const setRegion = useCallback((id: Id | null) => updateParams({ region: id, zone: null }), [updateParams])
  // Bino har doim o'z viloyati bilan — JSHSHIR qidiruvi boshqa viloyatdagi
  // joyga ham olib boradi.
  const setZone = useCallback(
    (id: Id) => updateParams({ zone: id, region: zones.find((item) => item.zone === id)?.region ?? null }),
    [updateParams, zones],
  )

  const seatsQuery = useQuery({
    queryKey: ['computer-bookings', 'seats', scheduleId, zoneId],
    queryFn: () => bookingsApi.seats({ schedule: scheduleId, zone: zoneId }),
    enabled: Boolean(zoneId),
    refetchInterval: 30000,
  })
  const seats: Seat[] = seatsQuery.data?.results || []
  const selected = seats.find((seat) => seat.id === selectedId) || null

  // Seans almashsa tanlov eskiradi: o'sha ID boshqa seansga tegishli.
  useEffect(() => {
    setSelectedId(null)
    setMoveFrom(null)
    setPickMode(false)
  }, [scheduleId])
  // Belgilar faqat ko'rinib turgan zalga tegishli.
  useEffect(() => {
    setPicked(new Set())
    setConfirmPick(false)
  }, [scheduleId, zoneId])

  // Belgilangan, HALI HAM bo'shatsa bo'ladigan o'rindiqlar: xarita 30 s da
  // yangilanadi va shu orada talabgor imtihonni boshlagan yoki joy boshqa
  // yo'l bilan bo'shagan bo'lishi mumkin — ular yuborilmaydi.
  const pickedSeats = useMemo(() => seats.filter((seat) => picked.has(seat.id) && seatReleasable(seat)), [seats, picked])
  const endedSeats = useMemo(() => seats.filter(seatEnded), [seats])
  const releasableSeats = useMemo(() => seats.filter(seatReleasable), [seats])

  const startPick = (preselect: Seat[] = []) => {
    setMoveFrom(null)
    setSelectedId(null)
    setHighlightId(null)
    setPicked(new Set(preselect.map((seat) => seat.id)))
    setPickMode(true)
  }
  const exitPick = useCallback(() => {
    setPickMode(false)
    setPicked(new Set())
    setConfirmPick(false)
  }, [])

  // Esc — tanlashdan chiqish (tasdiq oynasi ochiq bo'lsa u o'zi yopiladi).
  useEffect(() => {
    if (!pickMode || confirmPick) return undefined
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') exitPick()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [pickMode, confirmPick, exitPick])

  const releaseMany = useMutation({
    mutationFn: (ids: Id[]) => bookingsApi.bulkRelease({ ids, params: { schedule: scheduleId } }),
    retry: false,
    onSuccess: (result) => {
      notify(bulkReleaseMessage(result), result.skipped?.length ? 'warning' : 'success')
      exitPick()
      queryClient.invalidateQueries({ queryKey: ['computer-bookings'] })
    },
    onError: notifyError,
  })

  const counts = useMemo(() => {
    const result = { free: 0, booked: 0, broken: 0 }
    for (const seat of seats) {
      const state = seatState(seat)
      if (state === 'free') result.free += 1
      else if (state === 'booked') result.booked += 1
      else result.broken += 1
    }
    return result
  }, [seats])

  const handleSelect = (seat: Seat) => {
    if (pickMode) {
      if (!seatReleasable(seat)) {
        notify(seatInExam(seat) ? IN_EXAM_HINT : 'Bu joy bo‘sh — bo‘shatadigan narsa yo‘q', 'info')
        return
      }
      setPicked((prev) => {
        const next = new Set(prev)
        if (next.has(seat.id)) next.delete(seat.id)
        else next.add(seat.id)
        return next
      })
      setHighlightId(null)
      return
    }
    if (moveFrom) {
      if (seat.id === moveFrom.id) return
      if (seatState(seat) !== 'free') {
        notify('Faqat bo‘sh va ishchi joyni tanlang', 'warning')
        return
      }
      onMove(moveFrom, seat)
      setMoveFrom(null)
      setSelectedId(seat.id)
      setHighlightId(null)
      return
    }
    setSelectedId(seat.id)
    setHighlightId(null)
  }

  /**
   * Qidiruv: 14 raqam — JSHSHIR (butun sessiya bo'yicha, bino
   * avtomatik almashadi), aks holda — shu zaldagi kompyuter raqami.
   */
  const search = async () => {
    const value = query.trim()
    if (!value) return
    if (/^\d{14}$/.test(value)) {
      setSearching(true)
      try {
        const data = await bookingsApi.list({ schedule: scheduleId, pinfl: value, page_size: 1 })
        const row = data?.results?.[0]
        if (!row) {
          notify('Bu JSHSHIR shu sessiyada hech qaysi joyga biriktirilmagan', 'warning')
          return
        }
        setZone(row.zone)
        setSelectedId(row.id)
        setHighlightId(row.id)
      } catch (error) {
        notifyError(error)
      } finally {
        setSearching(false)
      }
      return
    }
    const seat = seats.find(
      (item) => String(item.computer_number) === value || item.inventory_code === value,
    )
    if (seat) {
      setSelectedId(seat.id)
      setHighlightId(seat.id)
    } else {
      notify(`«${value}» bu zalda topilmadi`, 'warning')
    }
  }

  if (!zonesQuery.isLoading && zones.length === 0) {
    return (
      <Card>
        <EmptyState
          title="Bu test sessiyasida hali joy yo‘q"
          description="Kompyuterlarni «Biriktirish» bilan binoma-bino tanlang yoki «Joylarni yaratish» bilan sessiya doirasidagi barchasini qo‘shing."
          actionLabel={onGenerate ? 'Joylarni yaratish' : undefined}
          onAction={onGenerate || undefined}
        />
      </Card>
    )
  }

  return (
    <Box
      sx={{
        display: 'grid',
        gap: 2,
        gridTemplateColumns: { xs: 'minmax(0, 1fr)', md: '300px minmax(0, 1fr)' },
        alignItems: 'start',
      }}
    >
      <ZoneRail
        zones={zones}
        loading={zonesQuery.isLoading}
        regionId={regionId}
        zoneId={zoneId}
        onRegion={setRegion}
        onZone={setZone}
      />

      {!zone && !zonesQuery.isLoading ? (
        <PickPrompt regionName={regionZones[0]?.region_name} zoneCount={regionZones.length} moving={Boolean(moveFrom)} />
      ) : (
      <Card sx={{ overflow: 'visible' }}>
        <Stack spacing={2} sx={{ p: { xs: 2, sm: 2.5 } }}>
          <Stack
            direction={{ xs: 'column', sm: 'row' }}
            spacing={1.5}
            alignItems={{ xs: 'stretch', sm: 'center' }}
          >
            <Box sx={{ minWidth: 0, flex: 1 }}>
              <Typography variant="h6" noWrap>{zone?.zone_name || '—'}</Typography>
              <Typography variant="body2" color="text.secondary" noWrap>
                {zone ? `${zone.region_name} · ${zone.total} ta joy` : ''}
              </Typography>
            </Box>
            <TextField
              size="small"
              value={query}
              onChange={(event) => setQuery(event.target.value.replace(/\s/g, ''))}
              onKeyDown={(event) => event.key === 'Enter' && search()}
              placeholder="JSHSHIR yoki kompyuter raqami"
              sx={{ width: { xs: '100%', sm: 280 } }}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start"><SearchIcon fontSize="small" /></InputAdornment>
                ),
                endAdornment: (
                  <InputAdornment position="end">
                    <Button size="small" onClick={search} disabled={!query.trim() || searching}>
                      Topish
                    </Button>
                  </InputAdornment>
                ),
              }}
            />
            {canManage && (
              <Tooltip title="Band joylarni belgilab, bir martada bo‘shatish">
                <span>
                  <Button
                    variant={pickMode ? 'contained' : 'tonal'}
                    startIcon={<PickIcon />}
                    disabled={!seats.length}
                    onClick={() => (pickMode ? exitPick() : startPick())}
                    aria-pressed={pickMode}
                    sx={{ flexShrink: 0 }}
                  >
                    Tanlash
                  </Button>
                </span>
              </Tooltip>
            )}
          </Stack>

          <Legend counts={counts} />

          {canManage && !pickMode && endedSeats.length > 0 && (
            <Alert
              severity="warning"
              icon={<EndedIcon />}
              action={
                <Button color="inherit" size="small" onClick={() => startPick(endedSeats)}>
                  Tanlab bo‘shatish
                </Button>
              }
            >
              Bu zalda <strong>{endedSeats.length} ta</strong> talabgor imtihonni yakunlagan, lekin joyi band qolgan.
            </Alert>
          )}

          {moveFrom && (
            <Alert
              severity="info"
              icon={<MoveIcon />}
              action={
                <IconButton size="small" color="inherit" aria-label="Ko‘chirishni bekor qilish" onClick={() => setMoveFrom(null)}>
                  <CloseIcon fontSize="small" />
                </IconButton>
              }
            >
              <strong>{moveFrom.pinfl}</strong> ({moveFrom.computer_label}) uchun yangi bo‘sh joyni
              bosing. Boshqa binoni ham tanlash mumkin.
            </Alert>
          )}

          {seatsQuery.data?.truncated && (
            <Alert severity="warning">
              Binoda juda ko‘p kompyuter — xaritada birinchi 2000 tasi. To‘liq ro‘yxat «Ro‘yxat» ko‘rinishida.
            </Alert>
          )}

          {seatsQuery.isLoading || zonesQuery.isLoading ? (
            <Box sx={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, 62px)', gap: 1.25, justifyContent: 'center' }}>
              {Array.from({ length: 20 }).map((_, index) => (
                <Box key={index} sx={{ width: 62, height: 64, borderRadius: '12px', bgcolor: 'action.hover' }} />
              ))}
            </Box>
          ) : seats.length === 0 ? (
            <EmptyState title="Bu binoda joy yo‘q" dense />
          ) : (
            <SeatGrid
              seats={seats}
              selectedId={moveFrom ? moveFrom.id : selectedId}
              onSelect={handleSelect}
              moveMode={Boolean(moveFrom)}
              highlightId={highlightId}
              pickMode={pickMode}
              picked={picked}
              canPick={seatReleasable}
            />
          )}
          {seatsQuery.isFetching && !seatsQuery.isLoading && (
            <LinearProgress sx={{ borderRadius: 999, height: 3 }} />
          )}
          {pickMode && (
            <PickBar
              count={pickedSeats.length}
              endedCount={endedSeats.length}
              releasableCount={releasableSeats.length}
              busy={releaseMany.isPending}
              onPickEnded={() => setPicked(new Set(endedSeats.map((seat) => seat.id)))}
              onPickAll={() => setPicked(new Set(releasableSeats.map((seat) => seat.id)))}
              onClear={() => setPicked(new Set())}
              onRelease={() => setConfirmPick(true)}
              onClose={exitPick}
            />
          )}
        </Stack>
      </Card>
      )}

      <BulkReleaseDialog
        open={confirmPick && pickedSeats.length > 0}
        seats={pickedSeats}
        loading={releaseMany.isPending}
        onConfirm={() => releaseMany.mutate(pickedSeats.map((seat) => seat.id))}
        onClose={() => setConfirmPick(false)}
      />

      <SeatPanel
        seat={moveFrom || pickMode ? null : selected}
        zoneName={zone?.zone_name}
        canManage={canManage}
        busy={busy}
        onClose={() => setSelectedId(null)}
        onAssign={onAssign}
        onRelease={onRelease}
        onStartMove={(seat) => {
          setMoveFrom(seat)
          setSelectedId(null)
        }}
        onToggleActive={onToggleActive}
      />
    </Box>
  )
}

/**
 * Tanlash rejimining amallar paneli (MD3 contextual action bar).
 *
 * Zal kartasining PASTIDA yopishqoq (`sticky`): 500 o'rindiqli zalni
 * aylantirib belgilayotgan administrator amalni qidirib yuqoriga
 * qaytmasligi kerak. Tezkor tanlovlar — «Imtihoni tugaganlar» (asosiy
 * holat) va «Barcha band» (imtihondagilarsiz).
 */
interface PickBarProps {
  count: number
  endedCount: number
  releasableCount: number
  busy: boolean
  onPickEnded: () => void
  onPickAll: () => void
  onClear: () => void
  onRelease: () => void
  onClose: () => void
}

function PickBar({
  count, endedCount, releasableCount, busy, onPickEnded, onPickAll, onClear, onRelease, onClose,
}: PickBarProps) {
  return (
    <Paper
      elevation={0}
      role="toolbar"
      aria-label="Tanlangan joylar bilan amallar"
      sx={(theme: Theme) => ({
        position: 'sticky',
        bottom: { xs: 8, sm: 16 },
        zIndex: 2,
        p: 1,
        pl: 0.5,
        borderRadius: `${theme.shapes.lg}px`,
        bgcolor: 'm3.secondaryContainer',
        color: 'm3.onSecondaryContainer',
        boxShadow: theme.shadows[6],
      })}
    >
      <Stack direction="row" alignItems="center" spacing={1} flexWrap="wrap" useFlexGap>
        <IconButton aria-label="Tanlashdan chiqish (Esc)" onClick={onClose} sx={{ color: 'inherit' }}>
          <CloseIcon />
        </IconButton>
        <Box sx={{ minWidth: 0, flex: '1 1 180px' }}>
          <Typography variant="titleSmall" component="div" noWrap>
            {count ? `${count} ta joy tanlandi` : 'Joylarni tanlang'}
          </Typography>
          <Typography variant="bodySmall" component="div" sx={{ opacity: 0.8 }} noWrap>
            Band o‘rindiqni bosing · imtihondagi talabgor joyi tanlanmaydi
          </Typography>
        </Box>
        <Stack direction="row" spacing={0.5} flexWrap="wrap" useFlexGap>
          <Button size="small" color="inherit" startIcon={<EndedIcon />} disabled={!endedCount} onClick={onPickEnded}>
            Imtihoni tugaganlar ({endedCount})
          </Button>
          <Button size="small" color="inherit" disabled={!releasableCount} onClick={onPickAll}>
            Barcha band ({releasableCount})
          </Button>
          <Button size="small" color="inherit" disabled={!count} onClick={onClear}>
            Tozalash
          </Button>
        </Stack>
        <Button
          variant="contained"
          color="error"
          startIcon={<ReleaseIcon />}
          disabled={!count || busy}
          onClick={onRelease}
          sx={{ ml: { sm: 'auto' } }}
        >
          Bo‘shatish{count ? ` (${count})` : ''}
        </Button>
      </Stack>
    </Paper>
  )
}

/**
 * Ommaviy bo'shatish tasdig'i — NIMA bo'lishini tarkibi bilan aytadi:
 * imtihoni tugaganlar yakun sifatida qayd etiladi (qaytsa — bo'sh qolgan joyiga kiradi),
 * hali kelmaganlarning esa faqat biriktiruvi olinadi. Ro'yxat — qaysi
 * stollar ekani (raqam va JSHSHIR), tasodifiy belgi ko'zdan qochmasin.
 */
interface BulkReleaseDialogProps {
  open: boolean
  seats: Seat[]
  loading: boolean
  onConfirm: () => void
  onClose: () => void
}

const DIALOG_SEAT_LIMIT = 60

function BulkReleaseDialog({ open, seats, loading, onConfirm, onClose }: BulkReleaseDialogProps) {
  const ended = seats.filter(seatEnded).length
  const absent = seats.length - ended
  return (
    <ConfirmDialog
      open={open}
      title="Joylarni bo‘shatish"
      description={
        <Stack spacing={0.75}>
          <span><strong>{seats.length} ta joy</strong> bo‘shatiladi va keyingi talabgorlarga beriladi.</span>
          {ended > 0 && (
            <span>
              Imtihoni tugagan <strong>{ended} ta</strong> talabgor yakun sifatida qayd etiladi — ular shu
              sessiyaga qayta kira olmaydi (kerak bo‘lsa qayta biriktiring).
            </span>
          )}
          {absent > 0 && (
            <span>
              <strong>{absent} ta</strong> talabgor hali kelmagan — biriktiruvi olib tashlanadi.
            </span>
          )}
        </Stack>
      }
      details={
        <Box sx={{ maxHeight: 200, overflowY: 'auto' }}>
          <Stack direction="row" flexWrap="wrap" useFlexGap spacing={0.75}>
            {seats.slice(0, DIALOG_SEAT_LIMIT).map((seat) => (
              <Tooltip key={seat.id} title={seat.session_status ? `${seat.computer_label} · ${STATUS_LABEL[seat.session_status] || seat.session_status}` : seat.computer_label}>
                <Chip
                  size="small"
                  variant="outlined"
                  color={seatEnded(seat) ? 'warning' : 'default'}
                  label={
                    <span>
                      <strong>{seat.computer_number ?? seat.inventory_code}</strong>
                      <Box component="span" sx={{ fontFamily: 'monospace', ml: 0.75 }}>{seat.pinfl}</Box>
                    </span>
                  }
                />
              </Tooltip>
            ))}
            {seats.length > DIALOG_SEAT_LIMIT && (
              <Chip size="small" label={`yana ${seats.length - DIALOG_SEAT_LIMIT} ta`} />
            )}
          </Stack>
        </Box>
      }
      confirmLabel={`Bo‘shatish (${seats.length})`}
      color="error"
      loading={loading}
      onConfirm={onConfirm}
      onClose={onClose}
    />
  )
}

/**
 * Bino tanlanmaguncha o'ng tomon — keyingi qadamni aytadigan bo'sh holat
 * (MD3: tonal belgi, sarlavha, bitta jumla). Zal o'rnida bo'sh karta
 * qoldirish "yuklanmadi" deb o'qilardi.
 */
function PickPrompt({
  regionName, zoneCount, moving,
}: { regionName?: string; zoneCount: number; moving: boolean }) {
  return (
    <Card sx={{ minHeight: { md: 360 }, display: 'grid', placeItems: 'center', p: { xs: 3, sm: 5 } }}>
      <Stack spacing={1.5} alignItems="center" sx={{ textAlign: 'center', maxWidth: 380 }}>
        <Box
          sx={{
            width: 72, height: 72, borderRadius: '24px', display: 'grid', placeItems: 'center',
            bgcolor: 'm3.primaryContainer', color: 'm3.onPrimaryContainer',
          }}
        >
          <SeatIcon sx={{ fontSize: 36 }} />
        </Box>
        <Typography variant="h6">
          {regionName ? 'Binoni tanlang' : 'Viloyatni tanlang'}
        </Typography>
        <Typography variant="body2" color="text.secondary">
          {regionName
            ? `«${regionName}» — ${zoneCount} ta bino. Bino tanlangach, uning zali va proktor stoli shu yerda ochiladi.`
            : 'Viloyat, keyin bino tanlang — shu binodagi o‘rindiqlar va proktor stoli shu yerda ochiladi.'}
        </Typography>
        {moving && (
          <Alert severity="info" icon={<MoveIcon />} sx={{ borderRadius: '12px', textAlign: 'left' }}>
            Ko‘chirish davom etmoqda — bino tanlab, bo‘sh o‘rindiqni bosing.
          </Alert>
        )}
      </Stack>
    </Card>
  )
}

/** Katak ichidagi mazmun — vertikal markazda (`DeviceTokens.CellText` bilan bir xil). */
function Cell({ children }: { children: ReactNode }) {
  return (
    <Box sx={{ height: '100%', display: 'flex', alignItems: 'center', minWidth: 0 }}>{children}</Box>
  )
}

/**
 * Stol raqami — jadvalning ENG YIRIK elementi.
 *
 * Operator talabgorni aynan shu raqam bilan yo'naltiradi ("12-kompyuterga
 * o'ting"); buzilgan joy raqami chizilgan va qizil — rang ko'rmaydigan
 * odam ham farqni ko'radi.
 */
function SeatNumber({ value, broken }: { value: ReactNode; broken: boolean }) {
  return (
    <Cell>
      <Box
        sx={(theme: Theme) => ({
          minWidth: 40,
          height: 30,
          px: 1,
          borderRadius: 2,
          display: 'inline-flex',
          alignItems: 'center',
          justifyContent: 'center',
          fontWeight: 800,
          fontSize: 15,
          letterSpacing: 0.2,
          color: broken ? theme.palette.error.main : theme.palette.primary.main,
          bgcolor: alpha(broken ? theme.palette.error.main : theme.palette.primary.main, 0.12),
          textDecoration: broken ? 'line-through' : 'none',
        })}
      >
        {value ?? '—'}
      </Box>
    </Cell>
  )
}

interface ScheduleBarProps {
  options: Option[]
  loading: boolean
  value: Option | null
  onChange: (option: Option | null) => void
}

function ScheduleBar({ options, loading, value, onChange }: ScheduleBarProps) {
  return (
    <Paper variant="outlined" sx={{ p: 2, borderRadius: '16px' }}>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} alignItems={{ md: 'center' }}>
        <Stack direction="row" spacing={1.5} alignItems="center" sx={{ minWidth: 0 }}>
          <Box
            sx={(theme: Theme) => ({
              width: 44, height: 44, borderRadius: 3, flexShrink: 0,
              display: 'grid', placeItems: 'center',
              color: theme.palette.primary.main,
              bgcolor: alpha(theme.palette.primary.main, 0.12),
            })}
          >
            <SeatIcon />
          </Box>
          <Box sx={{ minWidth: 0 }}>
            <Typography variant="overline" color="text.secondary" sx={{ lineHeight: 1.2 }}>
              Test sessiyasi
            </Typography>
            <Typography variant="subtitle1" fontWeight={700} noWrap>
              {value ? value.exam : 'Tanlanmagan'}
            </Typography>
          </Box>
        </Stack>
        <Autocomplete
          sx={{ flex: 1, minWidth: 280 }}
          size="small"
          loading={loading}
          options={options}
          // `disableClearable` — tanlov doim bor; seans topilmaguncha `null`.
          value={value as Option}
          onChange={(_, option) => option && onChange(option)}
          isOptionEqualToValue={(option, item) => option.value === item.value}
          getOptionLabel={(option) => option?.label || ''}
          disableClearable
          renderOption={(props, option) => (
            <li {...props} key={option.value}>
              <Stack direction="row" spacing={1} alignItems="center" sx={{ width: '100%' }}>
                <Typography variant="body2" sx={{ flex: 1 }}>{option.label}</Typography>
                {option.isOpen && <Chip size="small" color="success" label="Ochiq" />}
              </Stack>
            </li>
          )}
          renderInput={(params) => <TextField {...params} label="Seansni tanlang" />}
          noOptionsText="Imtihon jadvalida seans yo‘q"
        />
        {value && (
          <Chip
            color={value.isOpen ? 'success' : 'default'}
            variant={value.isOpen ? 'filled' : 'outlined'}
            label={value.isOpen ? 'Kirish ochiq' : 'Kirish yopiq'}
            sx={{ alignSelf: { xs: 'flex-start', md: 'center' } }}
          />
        )}
      </Stack>
    </Paper>
  )
}

/**
 * Sessiya sonlari — MD3 "stat" plitalari va bandlik chizig'i.
 *
 * Bandlik foizi sessiyaning asosiy savoliga javob beradi: "hamma
 * talabgorga joy yetadimi?". Buzilgan joylar ALOHIDA sanaladi va ular
 * bo'sh joylar sonidan chiqarilgan — bo'sh deb ko'rsatilgan joy
 * haqiqatan talabgor qabul qila oladi.
 *
 * BITTA IXCHAM QATOR (katta ekranda).
 * Ilgari to'rtta katta plita + alohida bandlik qatori ~150 px egallardi
 * va zal (proktor stoli) ekranning pastiga tushib, har safar aylantirish
 * kerak edi. Endi ko'rsatkich "yorliq — qiymat" juftligi, bandlik esa
 * shu qatorning oxirida: ~56 px. Telefonda 2x2 + bandlik pastda.
 *
 * `scope` — ro'yxat ko'rinishining holat filtri, kataklar OSTIDA. Qayta
 * dizaynda u tushib qolgan edi: «Ko'rsatish» (buzilgan joylar) filtrni
 * yoqardi-yu, «Barchasi» ga qaytadigan tugma ko'rinmasdi.
 */
interface StatsStripProps {
  stats: ApiRecord | undefined
  scope?: ReactNode
}

function StatsStrip({ stats, scope }: StatsStripProps) {
  const total = stats?.total ?? 0
  const booked = stats?.booked ?? 0
  const usable = total - (stats?.broken ?? 0)
  const percent = usable > 0 ? Math.round((booked / usable) * 100) : 0
  const tiles: { key: string; label: string; value?: number; color: PaletteColorKey }[] = [
    { key: 'total', label: 'Jami joy', value: stats?.total, color: 'primary' },
    { key: 'booked', label: 'Band', value: stats?.booked, color: 'info' },
    { key: 'free', label: 'Bo‘sh', value: stats?.free, color: 'success' },
    { key: 'broken', label: 'Buzilgan', value: stats?.broken, color: 'error' },
  ]
  return (
    <Paper variant="outlined" sx={{ p: 1, borderRadius: '16px' }}>
      <Box
        sx={{
          display: 'grid',
          gap: 1,
          alignItems: 'center',
          gridTemplateColumns: {
            xs: 'repeat(2, minmax(0, 1fr))',
            sm: 'repeat(4, minmax(0, 1fr))',
            lg: 'repeat(4, minmax(120px, 170px)) minmax(240px, 1fr)',
          },
        }}
      >
        {tiles.map((tile) => (
          <Stack
            key={tile.key}
            direction="row"
            alignItems="center"
            justifyContent="space-between"
            spacing={1}
            sx={(theme: Theme) => ({
              px: 1.5, py: 0.75, borderRadius: '12px', minWidth: 0,
              bgcolor: alpha(theme.palette[tile.color].main, 0.08),
            })}
          >
            <Typography variant="caption" color="text.secondary" fontWeight={600} noWrap>
              {tile.label}
            </Typography>
            <Typography
              sx={{ fontSize: 20, fontWeight: 800, lineHeight: 1.2, fontVariantNumeric: 'tabular-nums' }}
              color={`${tile.color}.main`}
            >
              {tile.value ?? '—'}
            </Typography>
          </Stack>
        ))}
        <Box sx={{ gridColumn: { xs: '1 / -1', lg: 'auto' }, px: 1.5, py: 0.5, minWidth: 0 }}>
          <Stack direction="row" alignItems="baseline" spacing={0.75} sx={{ mb: 0.75 }}>
            <Typography variant="caption" color="text.secondary" fontWeight={600}>Bandlik</Typography>
            <Typography variant="body2" fontWeight={800}>{percent}%</Typography>
            <Typography variant="caption" color="text.secondary" sx={{ flex: 1 }} noWrap>
              {booked} / {usable}
            </Typography>
            {/* Yakunlagan talabgorning joyi bo'shaydi va "Band" dan chiqadi —
                usiz bandlik kamayib borishi "talabgorlar kelmadi" bo'lib o'qilardi. */}
            {(stats?.finished ?? 0) > 0 && (
              <Typography variant="caption" color="text.secondary" noWrap>
                Yakunlaganlar: {stats?.finished}
              </Typography>
            )}
          </Stack>
          <LinearProgress
            variant="determinate"
            value={Math.min(100, percent)}
            sx={{ height: 6, borderRadius: 999 }}
          />
        </Box>
      </Box>
      {scope && <Box sx={{ mt: 1, px: { md: 0.5 } }}>{scope}</Box>}
    </Paper>
  )
}

/**
 * Talabgorni joyga biriktirish va ko'chirish — bitta dialog, ikki rejim:
 *
 *   `seat`  — jadvaldagi aniq bo'sh joyga (faqat JSHSHIR so'raladi);
 *   `move`  — talabgor tayin, yangi bo'sh joy tanlanadi.
 *
 * Umumiy rejim (JSHSHIR + «Avtomatik» / «Joyni tanlash») sahifa
 * sarlavhasidagi «Biriktirish» bilan birga olib tashlangan: u tugma endi
 * kompyuterlarni SESSIYAGA kiritadi (`SessionComputersDialog`), talabgor
 * esa aniq o'rindiqqa biriktiriladi. Avtomatik tanlash tashqi tizim
 * uchun API'da qoldi (`assign/` `computer` siz).
 *
 * Bo'sh joylar ro'yxati BRON endpointidan olinadi, kompyuterlar
 * ro'yxatidan emas: u faqat SHU sessiyadagi, ishchi va band bo'lmagan
 * joylarni ko'rsatadi va `devices.view` ruxsatini talab qilmaydi.
 */
interface AssignDialogProps {
  schedule: Option
  seat?: Seat
  move?: Seat
  loading: boolean
  onSave: (payload: AssignPayload) => void
  onClose: () => void
}

function AssignDialog({ schedule, seat, move, loading, onSave, onClose }: AssignDialogProps) {
  const [pinfl, setPinfl] = useState<string>(move?.pinfl || '')
  const [target, setTarget] = useState<Option | null>(null)

  const { options: freeSeats, isLoading } = useOptions(
    'computer-bookings',
    bookingsApi,
    (item): Option => ({
      value: item.computer,
      label: `${item.computer_label} — ${item.zone_name}`,
      zone: item.zone,
    }),
    { schedule: schedule.value, is_booked: false, is_active: true },
  )

  const pinflError = pinfl && !PINFL_RE.test(pinfl) ? 'JSHSHIR 14 ta raqamdan iborat' : ''
  const computer = seat ? seat.computer : target?.value
  const valid = PINFL_RE.test(pinfl) && computer != null

  const submit = () => {
    if (!valid || loading || computer == null) return
    onSave({ pinfl, computer })
  }

  return (
    <Dialog open onClose={loading ? undefined : onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{move ? 'Boshqa kompyuterga ko‘chirish' : 'Talabgorni biriktirish'}</DialogTitle>
      <DialogContent>
        <Stack spacing={2.25} sx={{ pt: 0.5 }}>
          <Typography variant="body2" color="text.secondary">{schedule.label}</Typography>

          {seat && (
            <Alert severity="info" icon={<SeatIcon />}>
              Joy: <strong>{seat.computer_label}</strong> · {seat.zone_name}
            </Alert>
          )}
          {move && (
            <Alert severity={move.is_active ? 'info' : 'warning'} icon={<MoveIcon />}>
              Hozirgi joy: <strong>{move.computer_label}</strong> · {move.zone_name}
              {!move.is_active && ' — buzilgan'}
            </Alert>
          )}

          <TextField
            label="JSHSHIR"
            value={pinfl}
            disabled={Boolean(move)}
            autoFocus={!move}
            onChange={(event) => setPinfl(event.target.value.replace(/\D/g, '').slice(0, 14))}
            error={Boolean(pinflError)}
            helperText={pinflError || `${pinfl.length} / 14`}
            inputProps={{ inputMode: 'numeric', style: { fontFamily: 'monospace', letterSpacing: 2 } }}
            onKeyDown={(event) => event.key === 'Enter' && submit()}
          />

          {move && (
            <Autocomplete
              options={freeSeats}
              loading={isLoading}
              value={target}
              onChange={(_, option) => setTarget(option)}
              isOptionEqualToValue={(option, item) => option.value === item.value}
              getOptionLabel={(option) => option?.label || ''}
              renderInput={(params) => <TextField {...params} label="Bo‘sh kompyuter" autoFocus />}
              noOptionsText="Bo‘sh ishchi joy yo‘q — avval kompyuterlarni sessiyaga kiriting («Biriktirish»)"
            />
          )}
        </Stack>
      </DialogContent>
      <DialogActions sx={{ px: 3, pb: 2 }}>
        <Button onClick={onClose} disabled={loading}>Bekor qilish</Button>
        <Button
          variant="contained"
          startIcon={move ? <MoveIcon /> : <AssignIcon />}
          disabled={!valid || loading}
          onClick={submit}
        >
          {move ? 'Ko‘chirish' : 'Biriktirish'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

function Detail({ label, value, mono }: { label: ReactNode; value: ReactNode; mono?: boolean }) {
  return (
    <Box>
      <Typography variant="caption" color="text.secondary">{label}</Typography>
      <Typography variant="body2" sx={{ fontFamily: mono ? 'monospace' : undefined }}>
        {value}
      </Typography>
    </Box>
  )
}
