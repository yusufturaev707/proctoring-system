import { Fragment, memo, useCallback, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import {
  Autocomplete, Box, Button, Checkbox, Chip, CircularProgress, Collapse, IconButton, MenuItem,
  Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Tooltip, Typography,
  useMediaQuery, useTheme,
} from '@mui/material'
import CheckIcon from '@mui/icons-material/CheckRounded'
import ClearIcon from '@mui/icons-material/ClearOutlined'
import CodeIcon from '@mui/icons-material/DataObjectOutlined'
import RefreshIcon from '@mui/icons-material/RefreshOutlined'
import FilterOffIcon from '@mui/icons-material/FilterAltOffOutlined'

import { sessions as sessionsApi } from '../../api/endpoints'
import { SeverityChip } from '../StatusChip'
import { TablePager } from '../data/DataTable'
import { EmptyState } from '../feedback/States'
import { cursorFrom, useCursorPages } from '../../hooks/useCursorPages'
import { CATEGORY_META, CATEGORY_ORDER, categoryOf, eventDetail, eventLabel } from '../../utils/events'
import type { EventCategory } from '../../utils/events'
import { SEVERITY_COLOR, SEVERITY_LABEL } from '../../theme'
import type { StatusTone } from '../../theme'
import { formatDateTime, formatTime } from '../../utils/labels'
import type { ApiRecord, Id } from '../../types/api'

/** `sessions/{id}/event-types/` qatori. */
interface TypeStat {
  type: string
  label: string
  count: number
  max_severity: number
}

/** URL parametrlari — filtr havolada saqlanadi (yangilash, «Orqaga», ulashish). */
const TYPE_PARAM = 'etype'
const SEVERITY_PARAM = 'esev'

const SEVERITY_FILTERS: { value: number; label: string }[] = [
  { value: 1, label: 'Past va undan yuqori' },
  { value: 2, label: 'O‘rta va undan yuqori' },
  { value: 3, label: 'Yuqori va kritik' },
  { value: 4, label: 'Faqat kritik' },
]

const MONO = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace'

/** Turkum rangi -> palitra yo'li (`default` — neytral kulrang). */
const toneColor = (tone: StatusTone) => (tone === 'default' ? 'text.disabled' : `${tone}.main`)

/**
 * Sessiya hodisalari — TUR, TURKUM va DARAJA bo'yicha filtr bilan.
 *
 * NIMA UCHUN: 3 soatlik sessiyada yuzlab `window_blur` / `looking_away`
 * yozuvi bor va ular orasidagi bitta `rdp_detected` yoki `face_mismatch`
 * ni varaqlab topish mumkin emas edi. Filtr SERVERDA (`?type=a,b`,
 * `min_severity`) — kursorli sahifalash bilan birga ishlaydi, brauzerga
 * butun ro'yxat yuklanmaydi.
 *
 * Variantlar — faqat SHU sessiyada bor turlar, soni bilan
 * (`event-types/`): 41 turning hammasi ro'yxatda bo'lsa, ko'pi bo'sh
 * natija berardi. Turkum chiplari (Qurilma, Shaxs, Xulq, Tizim) —
 * `utils/events.ts` dagi tasnif; chip shu turkumning BARCHA turlarini
 * tanlaydi/olib tashlaydi, bir nechta turkum birga tanlanishi mumkin.
 *
 * Filtr URL'da (`etype`, `esev`): proktor havolani hamkasbiga yuborsa,
 * u ayni shu ko'rinishni ochadi; sahifa yangilanganda filtr yo'qolmaydi.
 */
export default function SessionEvents({ sessionId, live }: { sessionId: Id; live: boolean }) {
  const theme = useTheme()
  const compact = useMediaQuery(theme.breakpoints.down('sm'))
  const [params, setParams] = useSearchParams()

  const types = useMemo(
    () => (params.get(TYPE_PARAM) || '').split(',').map((item) => item.trim()).filter(Boolean),
    [params],
  )
  const typesKey = types.join(',')
  const rawSeverity = params.get(SEVERITY_PARAM) || ''
  const minSeverity = /^[0-4]$/.test(rawSeverity) ? Number(rawSeverity) : null
  const filtered = types.length > 0 || minSeverity !== null

  const update = useCallback((next: { types?: string[]; minSeverity?: number | null }) => {
    setParams((prev) => {
      const result = new URLSearchParams(prev)
      if (next.types !== undefined) {
        if (next.types.length) result.set(TYPE_PARAM, next.types.join(','))
        else result.delete(TYPE_PARAM)
      }
      if (next.minSeverity !== undefined) {
        if (next.minSeverity === null) result.delete(SEVERITY_PARAM)
        else result.set(SEVERITY_PARAM, String(next.minSeverity))
      }
      return result
    }, { replace: true })
  }, [setParams])

  const statsQuery = useQuery({
    queryKey: ['session-event-types', sessionId],
    queryFn: () => sessionsApi.eventTypes(sessionId),
    // Faol sessiyada yangi turlar paydo bo'ladi — sonlar ham yangilansin.
    refetchInterval: live ? 15000 : false,
  })

  const stats = useMemo((): TypeStat[] => {
    const rows: ApiRecord[] = statsQuery.data?.results || []
    return rows
      .map((row) => ({
        type: String(row.type),
        // Yorliq panelniki (`EVENT_LABEL`) — jadval va lenta bilan bir xil.
        label: eventLabel(row.type) !== row.type ? eventLabel(row.type) : String(row.label || row.type),
        count: Number(row.count) || 0,
        max_severity: Number(row.max_severity) || 0,
      }))
      .sort((a, b) =>
        CATEGORY_META[categoryOf(a.type)].order - CATEGORY_META[categoryOf(b.type)].order
        || b.count - a.count,
      )
  }, [statsQuery.data])

  const total = Number(statsQuery.data?.total) || 0

  const categories = useMemo(() => CATEGORY_ORDER.map((category) => {
    const members = stats.filter((stat) => categoryOf(stat.type) === category)
    return {
      category,
      types: members.map((stat) => stat.type),
      count: members.reduce((sum, stat) => sum + stat.count, 0),
      selected: members.length > 0 && members.every((stat) => types.includes(stat.type)),
    }
  }).filter((item) => item.count > 0), [stats, types])

  const toggleCategory = (category: EventCategory) => {
    const item = categories.find((entry) => entry.category === category)
    if (!item) return
    update({
      types: item.selected
        ? types.filter((type) => !item.types.includes(type))
        : [...types, ...item.types.filter((type) => !types.includes(type))],
    })
  }

  // URL'dagi, lekin bu sessiyada yo'q tur (boshqa sessiyadan nusxalangan
  // havola) ham tanlovda ko'rinsin — aks holda filtr "ko'rinmas" bo'lardi.
  const options = useMemo((): TypeStat[] => {
    const missing = types
      .filter((type) => !stats.some((stat) => stat.type === type))
      .map((type) => ({ type, label: eventLabel(type), count: 0, max_severity: 0 }))
    return [...stats, ...missing]
  }, [stats, types])
  const selectedOptions = useMemo(
    () => options.filter((option) => types.includes(option.type)),
    [options, types],
  )

  const events = useCursorPages({
    key: ['session-events', sessionId, typesKey, minSeverity],
    fetchPage: async ({ cursor, pageSize }) => {
      const data = await sessionsApi.events(sessionId, {
        page_size: pageSize,
        ...(cursor ? { cursor } : {}),
        // Vergul bilan: axios massivni `type[]=` qiladi, DRF uni o'qimaydi.
        ...(typesKey ? { type: typesKey } : {}),
        ...(minSeverity !== null ? { min_severity: minSeverity } : {}),
      })
      return { results: data?.results || [], nextCursor: cursorFrom(data?.next) }
    },
  })

  const matching = types.length
    ? stats.filter((stat) => types.includes(stat.type)).reduce((sum, stat) => sum + stat.count, 0)
    : total

  const refresh = () => {
    statsQuery.refetch()
    events.refetch()
  }

  return (
    <Box>
      {/* --- Filtr paneli --- */}
      <Box sx={{ px: { xs: 1.5, sm: 2.5 }, pt: 2, pb: 1.5, borderBottom: 1, borderColor: 'divider' }}>
        {/* M3 filter chips: telefonda bitta qatorda suriladi (ko'p qatorli
            chiplar jadvalni ekrandan pastga surardi). */}
        <Stack
          direction="row"
          role="group"
          aria-label="Hodisa turkumi"
          gap={1}
          sx={{
            flexWrap: { xs: 'nowrap', sm: 'wrap' },
            overflowX: { xs: 'auto', sm: 'visible' },
            mx: { xs: -1.5, sm: 0 },
            px: { xs: 1.5, sm: 0 },
            pb: 0.5,
            scrollbarWidth: 'none',
            '&::-webkit-scrollbar': { display: 'none' },
            '& .MuiChip-root': { flexShrink: 0 },
          }}
        >
          <FilterChip
            label="Hammasi"
            count={total}
            selected={!types.length}
            onClick={() => update({ types: [] })}
          />
          {categories.map((item) => (
            <FilterChip
              key={item.category}
              label={CATEGORY_META[item.category].label}
              count={item.count}
              tone={CATEGORY_META[item.category].color}
              selected={item.selected}
              onClick={() => toggleCategory(item.category)}
            />
          ))}
        </Stack>

        <Stack
          direction={{ xs: 'column', sm: 'row' }}
          alignItems={{ xs: 'stretch', sm: 'center' }}
          gap={1.5}
          sx={{ mt: 1.5 }}
        >
          <Autocomplete
            multiple
            disableCloseOnSelect
            options={options}
            value={selectedOptions}
            onChange={(_, value) => update({ types: value.map((option) => option.type) })}
            groupBy={(option) => CATEGORY_META[categoryOf(option.type)].full}
            getOptionLabel={(option) => option.label}
            isOptionEqualToValue={(a, b) => a.type === b.type}
            limitTags={compact ? 1 : 3}
            getLimitTagsText={(more) => `+${more}`}
            loading={statsQuery.isLoading}
            loadingText="Yuklanmoqda…"
            noOptionsText={total ? 'Mos tur topilmadi' : 'Bu sessiyada hodisa yo‘q'}
            sx={{ flex: 1, minWidth: { sm: 280 } }}
            renderOption={(props, option, { selected }) => {
              const { key, ...optionProps } = props as typeof props & { key: string }
              return (
                <li key={key} {...optionProps}>
                  <Checkbox size="small" checked={selected} sx={{ p: 0.5, mr: 1 }} tabIndex={-1} />
                  <Box sx={{ flex: 1, minWidth: 0 }}>{option.label}</Box>
                  <Tooltip title={`Eng yuqori daraja: ${SEVERITY_LABEL[option.max_severity] ?? option.max_severity}`}>
                    <Box
                      component="span"
                      sx={{
                        width: 8, height: 8, borderRadius: '50%', mx: 1, flexShrink: 0,
                        bgcolor: toneColor(SEVERITY_COLOR[option.max_severity] || 'default'),
                      }}
                    />
                  </Tooltip>
                  <Typography variant="labelMedium" color="text.secondary" sx={{ minWidth: 28, textAlign: 'right', fontVariantNumeric: 'tabular-nums' }}>
                    {option.count}
                  </Typography>
                </li>
              )
            }}
            renderTags={(value, getTagProps) => value.map((option, index) => {
              const { key, ...tagProps } = getTagProps({ index })
              return <Chip key={key} size="small" label={option.label} {...tagProps} />
            })}
            renderInput={(inputParams) => (
              <TextField
                {...inputParams}
                label="Hodisa turi"
                placeholder={types.length ? '' : 'Barcha turlar'}
              />
            )}
          />

          <TextField
            select
            label="Daraja"
            value={minSeverity ?? ''}
            onChange={(event) => update({
              minSeverity: event.target.value === '' ? null : Number(event.target.value),
            })}
            sx={{ width: { xs: '100%', sm: 230 }, flexShrink: 0 }}
          >
            <MenuItem value="">Barcha darajalar</MenuItem>
            {SEVERITY_FILTERS.map((option) => (
              <MenuItem key={option.value} value={option.value}>{option.label}</MenuItem>
            ))}
          </TextField>

          <Stack direction="row" alignItems="center" gap={0.5} sx={{ flexShrink: 0, justifyContent: 'space-between' }}>
            {filtered ? (
              <Button startIcon={<ClearIcon />} color="inherit" onClick={() => update({ types: [], minSeverity: null })}>
                Tozalash
              </Button>
            ) : <Box />}
            <Tooltip title="Yangilash">
              <span>
                <IconButton onClick={refresh} disabled={events.isFetching} aria-label="Hodisalarni yangilash">
                  <RefreshIcon />
                </IconButton>
              </span>
            </Tooltip>
          </Stack>
        </Stack>

        {total > 0 && (
          <Typography variant="bodySmall" color="text.secondary" sx={{ mt: 1, display: 'block' }}>
            {types.length
              ? `Tanlangan turlarda ${matching} ta hodisa (jami ${total} ta)`
              : `Jami ${total} ta hodisa, ${stats.length} xil tur`}
            {minSeverity !== null && ' · daraja filtri ro‘yxatni yana qisqartiradi'}
          </Typography>
        )}
      </Box>

      {/* --- Ro'yxat --- */}
      <Box sx={{ position: 'relative', opacity: events.isFetching && !events.isLoading ? 0.6 : 1, transition: 'opacity 140ms' }}>
        {events.isLoading ? (
          <Box sx={{ display: 'grid', placeItems: 'center', py: 6 }}><CircularProgress size={26} /></Box>
        ) : events.rows.length === 0 ? (
          filtered ? (
            <EmptyState
              icon={FilterOffIcon}
              title="Filtrga mos hodisa yo‘q"
              description="Boshqa tur yoki pastroq darajani tanlang"
              actionLabel="Filtrni tozalash"
              onAction={() => update({ types: [], minSeverity: null })}
              dense
            />
          ) : (
            <EmptyState title="Hodisa qayd etilmagan" dense />
          )
        ) : compact ? (
          <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 1.5 }}>
            {events.rows.map((event, index) => (
              <EventCard key={event.id} event={event} number={events.offset + index + 1} />
            ))}
          </Stack>
        ) : (
          <Box sx={{ overflowX: 'auto' }}>
            <Table size="small" sx={{ minWidth: 720 }} aria-label="Sessiya hodisalari">
              <TableHead>
                <TableRow>
                  <TableCell align="right" width={56}>№</TableCell>
                  <TableCell width={104}>Vaqt</TableCell>
                  <TableCell>Hodisa</TableCell>
                  <TableCell width={112}>Daraja</TableCell>
                  <TableCell>Tafsilot</TableCell>
                  <TableCell width={52} />
                </TableRow>
              </TableHead>
              <TableBody>
                {events.rows.map((event, index) => (
                  <EventRow key={event.id} event={event} number={events.offset + index + 1} />
                ))}
              </TableBody>
            </Table>
          </Box>
        )}
      </Box>

      {(events.rows.length > 0 || events.pageIndex > 0) && (
        <TablePager cursorNav={events.cursorNav} rowsOnPage={events.rows.length} fetching={events.isFetching} />
      )}
    </Box>
  )
}

/**
 * M3 filter chip: tanlanganda belgi (✓) va `secondaryContainer`;
 * tanlanmaganda turkum rangidagi nuqta — rang yagona belgi EMAS
 * (yorliq bor), faqat ko'zga tez tushishi uchun.
 */
function FilterChip({
  label, count, selected, tone, onClick,
}: { label: string; count: number; selected: boolean; tone?: StatusTone; onClick: () => void }) {
  return (
    <Chip
      clickable
      onClick={onClick}
      aria-pressed={selected}
      variant={selected ? 'filled' : 'outlined'}
      color={selected ? 'secondary' : 'default'}
      icon={selected ? <CheckIcon /> : tone ? (
        <Box component="span" sx={{ width: 8, height: 8, borderRadius: '50%', bgcolor: toneColor(tone), ml: '12px !important', mr: '-4px !important' }} />
      ) : undefined}
      label={
        <Box component="span" sx={{ display: 'inline-flex', gap: 0.75, alignItems: 'baseline' }}>
          {label}
          <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums', opacity: 0.75 }}>{count}</Box>
        </Box>
      }
    />
  )
}

/**
 * Hodisa tafsiloti — avval o'qiladigan matn (`eventDetail`, jonli lenta
 * bilan bir xil tarjima), u bo'sh bo'lsa — payload'ning oddiy kalitlari.
 * To'liq JSON alohida ochiladi: tergovda kerak, lekin ro'yxatda shovqin.
 */
function summaryOf(event: ApiRecord): string {
  const payload = (event.payload || {}) as ApiRecord
  const human = eventDetail(event.type, payload)
  if (human) return human
  return Object.entries(payload)
    .filter(([, value]) => value !== null && value !== '' && typeof value !== 'object')
    .slice(0, 4)
    .map(([key, value]) => `${key}: ${String(value)}`)
    .join(' · ')
}

const hasPayload = (event: ApiRecord) => Object.keys(event.payload || {}).length > 0

function CategoryDot({ type }: { type: string }) {
  const meta = CATEGORY_META[categoryOf(type)]
  return (
    <Tooltip title={meta.full}>
      <Box
        component="span"
        aria-label={meta.full}
        sx={{ width: 8, height: 8, borderRadius: '50%', flexShrink: 0, bgcolor: toneColor(meta.color) }}
      />
    </Tooltip>
  )
}

function PayloadBlock({ payload }: { payload: unknown }) {
  return (
    <Box
      component="pre"
      sx={{
        m: 0, p: 1.5, borderRadius: (t) => `${t.shapes.sm}px`, bgcolor: 'm3.surfaceContainer',
        color: 'text.primary', fontFamily: MONO, fontSize: 12, lineHeight: 1.55,
        overflowX: 'auto', whiteSpace: 'pre-wrap', wordBreak: 'break-word',
      }}
    >
      {JSON.stringify(payload, null, 2)}
    </Box>
  )
}

function PayloadToggle({ open, onClick }: { open: boolean; onClick: () => void }) {
  return (
    <Tooltip title={open ? 'JSON ni yopish' : 'To‘liq ma’lumot (JSON)'}>
      <IconButton
        size="small"
        onClick={onClick}
        aria-expanded={open}
        aria-label="To‘liq ma’lumot"
        // Manfiy chet — tugma qator balandligini oshirmasin (JSON'li va
        // JSON'siz qatorlar bir xil balandlikda).
        sx={{
          my: -0.75,
          ...(open ? { bgcolor: 'm3.secondaryContainer', color: 'm3.onSecondaryContainer' } : {}),
        }}
      >
        <CodeIcon fontSize="small" />
      </IconButton>
    </Tooltip>
  )
}

function TimeText({ value, children }: { value: string; children?: ReactNode }) {
  return (
    <Tooltip title={formatDateTime(value)}>
      <Box component="span" sx={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}>
        {children ?? formatTime(value)}
      </Box>
    </Tooltip>
  )
}

const EventRow = memo(function EventRow({ event, number }: { event: ApiRecord; number: number }) {
  const [open, setOpen] = useState(false)
  const summary = summaryOf(event)
  return (
    <Fragment>
      <TableRow hover sx={open ? { '& > td': { borderBottom: 0 } } : undefined}>
        <TableCell align="right">
          <Tooltip title={`ID: ${event.id}`} placement="right">
            <Typography variant="labelMedium" color="text.secondary">{number}</Typography>
          </Tooltip>
        </TableCell>
        <TableCell><TimeText value={event.occurred_at} /></TableCell>
        <TableCell>
          <Stack direction="row" alignItems="center" gap={1}>
            <CategoryDot type={event.type} />
            <Typography variant="bodyMedium" sx={{ fontWeight: 500 }}>
              {eventLabel(event.type) !== event.type ? eventLabel(event.type) : event.type_display || event.type}
            </Typography>
          </Stack>
        </TableCell>
        <TableCell><SeverityChip severity={event.severity} label={event.severity_display} /></TableCell>
        <TableCell sx={{ maxWidth: 520 }}>
          <Typography variant="bodySmall" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>
            {summary || '—'}
          </Typography>
        </TableCell>
        <TableCell align="right">
          {hasPayload(event) && <PayloadToggle open={open} onClick={() => setOpen((prev) => !prev)} />}
        </TableCell>
      </TableRow>
      {hasPayload(event) && (
        <TableRow>
          <TableCell colSpan={6} sx={{ py: 0, borderBottom: open ? undefined : 0 }}>
            <Collapse in={open} unmountOnExit>
              <Box sx={{ pb: 1.5 }}><PayloadBlock payload={event.payload} /></Box>
            </Collapse>
          </TableCell>
        </TableRow>
      )}
    </Fragment>
  )
})

/** Telefon: hodisa — karta (sarlavha, vaqt va turkum, tafsilot). */
const EventCard = memo(function EventCard({ event, number }: { event: ApiRecord; number: number }) {
  const [open, setOpen] = useState(false)
  const summary = summaryOf(event)
  const meta = CATEGORY_META[categoryOf(event.type)]
  return (
    <Box
      component="li"
      sx={{
        p: 1.5, pl: 2, borderRadius: (t) => `${t.shapes.md}px`, border: 1, borderColor: 'divider',
        bgcolor: 'm3.surfaceContainerLowest',
      }}
    >
      <Stack direction="row" alignItems="flex-start" gap={1}>
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Typography variant="titleSmall" component="div" sx={{ overflowWrap: 'anywhere' }}>
            {eventLabel(event.type) !== event.type ? eventLabel(event.type) : event.type_display || event.type}
          </Typography>
          <Stack direction="row" alignItems="center" gap={0.75} sx={{ mt: 0.25, color: 'text.secondary' }}>
            <CategoryDot type={event.type} />
            <Typography variant="bodySmall" component="span">
              {meta.label} · <TimeText value={event.occurred_at} /> · № {number}
            </Typography>
          </Stack>
        </Box>
        <SeverityChip severity={event.severity} label={event.severity_display} />
      </Stack>
      {(summary || hasPayload(event)) && (
        <Stack direction="row" alignItems="center" gap={1} sx={{ mt: 1 }}>
          <Typography variant="bodySmall" color="text.secondary" sx={{ flex: 1, minWidth: 0, overflowWrap: 'anywhere' }}>
            {summary || '—'}
          </Typography>
          {hasPayload(event) && <PayloadToggle open={open} onClick={() => setOpen((prev) => !prev)} />}
        </Stack>
      )}
      {hasPayload(event) && (
        <Collapse in={open} unmountOnExit>
          <Box sx={{ mt: 1 }}><PayloadBlock payload={event.payload} /></Box>
        </Collapse>
      )}
    </Box>
  )
})
