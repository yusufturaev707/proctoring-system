import { memo, useCallback, useMemo, useRef, useState } from 'react'
import type { KeyboardEvent, MouseEvent, ReactNode } from 'react'
import {
  Box, Card, Checkbox, IconButton, LinearProgress, MenuItem, Pagination, Skeleton, Stack, TextField,
  Tooltip, Typography, useMediaQuery, useTheme,
} from '@mui/material'
import { DataGrid } from '@mui/x-data-grid'
import type {
  DataGridProps, GridColDef, GridPaginationModel, GridRowId, GridRowIdGetter,
  GridRowParams, GridRowSelectionModel, GridSortModel, MuiEvent,
} from '@mui/x-data-grid'
import type { Theme } from '@mui/material/styles'
import type { SystemStyleObject } from '@mui/system'
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft'
import ChevronRightIcon from '@mui/icons-material/ChevronRight'
import { EmptyState, ErrorState } from '../feedback/States'
import type { CursorNav } from '../../hooks/useCursorPages'
import type { ApiRecord } from '../../types/api'
import type { AppColumn } from './types'

/** Bo'sh jadvaldagi amal tugmasi. */
export interface EmptyAction {
  label: string
  onClick: () => void
}

type GridRowClick = (params: GridRowParams<ApiRecord>, event: MuiEvent<MouseEvent>) => void

// Shu komponent o'zi boshqaradigan props — qolgani (`checkboxSelection`,
// `getRowClassName`, `getRowHeight`...) DataGrid'ga o'tadi.
type OwnGridProps =
  | 'rows' | 'columns' | 'loading' | 'rowCount' | 'paginationModel' | 'onPaginationModelChange'
  | 'sortModel' | 'onSortModelChange' | 'onRowClick' | 'getRowId' | 'slots' | 'sx'

export interface DataTableProps extends Omit<Partial<DataGridProps<ApiRecord>>, OwnGridProps> {
  rows?: readonly ApiRecord[]
  columns: readonly (AppColumn | GridColDef<ApiRecord>)[]
  loading?: boolean
  fetching?: boolean
  error?: unknown
  onRetry?: () => void
  rowCount?: number
  paginationModel?: GridPaginationModel
  onPaginationModelChange?: (model: GridPaginationModel) => void
  sortModel?: GridSortModel
  onSortModelChange?: (model: GridSortModel) => void
  onRowClick?: GridRowClick
  getRowId?: GridRowIdGetter<ApiRecord>
  /**
   * Jadval balandligi. Standart `'viewport'` — ekran balandligiga
   * moslashadi (`clamp`): 768 px li noutbukda jadval va sahifa ikki
   * qavat skroll bermaydi, katta monitorda esa pastda bo'sh joy qolmaydi.
   * Son yoki CSS qiymat — qat'iy balandlik (masalan yonma-yon panel bilan
   * tekislash uchun).
   */
  height?: number | string
  /** `'viewport'` rejimida jadval tepasidagi joy (sarlavha, filtrlar), px. */
  viewportOffset?: number
  /**
   * Telefonda (< 600) qatorlar KARTA bo'lib chiziladi (standart — ha).
   * `false` — jadval gorizontal suriladi (ustunlar o'zi solishtirish uchun).
   */
  mobileCards?: boolean
  emptyTitle?: ReactNode
  emptyDescription?: ReactNode
  emptyAction?: EmptyAction
  toolbar?: ReactNode
  cursorNav?: CursorNav
  showRowNumber?: boolean
  gridSx?: SystemStyleObject<Theme>
}

const LOCALE = {
  noRowsLabel: 'Ma’lumot yo‘q',
  noResultsOverlayLabel: 'Natija topilmadi',
  footerRowSelected: (count: number) => `${count} ta tanlandi`,
  columnHeaderSortIconLabel: 'Saralash',
  checkboxSelectionHeaderName: 'Tanlash',
  checkboxSelectionSelectAllRows: 'Hammasini tanlash',
  checkboxSelectionUnselectAllRows: 'Tanlovni bekor qilish',
  checkboxSelectionSelectRow: 'Qatorni tanlash',
  checkboxSelectionUnselectRow: 'Tanlovni olib tashlash',
}

const PAGE_SIZES = [25, 50, 100]
const NO_ROWS: readonly ApiRecord[] = Object.freeze([])
const NO_SELECTION: GridRowSelectionModel = []
const defaultRowId = (row: ApiRecord) => row.id

/** Ustunlar ichida ma'lumot emas, xizmat ustunlari. */
const ROW_NUMBER = '__rownum'
const ACTIONS = '__actions'

/**
 * Tartib raqami ustuni.
 *
 * Nima uchun ID emas: adminlar bir-biriga «12-qatorga qara» deb aytadi,
 * «id 8471 ga qara» demaydi. Shuning uchun asosiy qiymat — ro'yxatdagi
 * o'rin. Yozuvning haqiqiy ID'si esa tooltipda: u havola yasash va
 * qo'llab-quvvatlash uchun kerak bo'ladi.
 *
 * `offset` — joriy sahifagacha bo'lgan qatorlar soni. Kursorli
 * sahifalashda umumiy son so'ralmaydi, raqam sahifalar bo'yicha davom etadi.
 */
function buildRowNumberColumn(offset: number, rowIds: GridRowId[]): GridColDef<ApiRecord> {
  return {
    field: ROW_NUMBER,
    headerName: '№',
    width: 62,
    sortable: false,
    filterable: false,
    disableColumnMenu: true,
    align: 'right',
    headerAlign: 'right',
    renderCell: (params) => {
      const index = rowIds.indexOf(params.id)
      return (
        <Tooltip title={`ID: ${params.id}`} placement="right">
          <Typography variant="labelMedium" color="text.secondary" sx={{ fontVariantNumeric: 'tabular-nums' }}>
            {index < 0 ? '—' : offset + index + 1}
          </Typography>
        </Tooltip>
      )
    },
  }
}

/**
 * Jadval — serverga tayangan sahifalash/saralash bilan.
 *
 * Muhim: sahifalash, saralash va filtrlash SERVERDA bajariladi. Sessiyalar
 * va hodisalar jadvalida millionlab qator bo'ladi; ularni brauzerga
 * yuklab keyin filtrlash imkonsiz.
 *
 * `keepPreviousData` bilan birga ishlaganda jadval yangi sahifani
 * kutayotganda BO'SHAMAYDI — eski qatorlar xiralashadi va tepada ingichka
 * progress chizig'i chiqadi. Bu "sakrash"ni yo'q qiladi.
 *
 * Telefonda (< 600) jadval o'rniga KARTALAR (`MobileCardList`): 8–10
 * ustunli jadval 360 px ekranda faqat gorizontal surilardi va qatorning
 * bir qismini ko'rib, qolganini eslab turish kerak edi.
 */
export default function DataTable({
  rows = NO_ROWS,
  columns,
  loading = false,
  fetching = false,
  error = null,
  onRetry,
  rowCount,
  paginationModel,
  onPaginationModelChange,
  sortModel,
  onSortModelChange,
  onRowClick,
  getRowId,
  height = 'viewport',
  viewportOffset = 300,
  mobileCards = true,
  emptyTitle = 'Ma’lumot topilmadi',
  emptyDescription,
  emptyAction,
  toolbar,
  /**
   * Kursorli sahifalash (sessiyalar, hodisalar, audit).
   * `{ hasNext, hasPrevious, onNext, onPrevious, pageSize, onPageSizeChange }`
   */
  cursorNav,
  /** `№` ustunini chizish (standart — ha). */
  showRowNumber = true,
  /**
   * Qo'shimcha grid uslublari (masalan `getRowClassName` bilan
   * belgilangan qatorlar uchun).
   *
   * ALOHIDA prop, `sx` EMAS: `sx` `...rest` orqali ichki uslublarni
   * BUTUNLAY almashtirardi.
   */
  gridSx,
  ...rest
}: DataTableProps) {
  const serverSide = typeof rowCount === 'number'
  // BARQAROR PROPS — `DataGrid` o'zi `React.memo`: props o'zgarmasa u
  // umuman render bo'lmaydi. Ilgari `getRowId`, `onRowClick`, `sx` va
  // `slots` har renderda yangi edi va qidiruvga har harf yozilganda
  // (toolbar shu komponentda) butun jadval qayta chizilardi.
  const resolveId = getRowId || defaultRowId

  // Ota inline funksiya bersa ham grid'ga bitta barqaror o'ram ketadi;
  // chaqiruv paytida eng so'nggi `onRowClick` ishlatiladi.
  const onRowClickRef = useRef(onRowClick)
  onRowClickRef.current = onRowClick
  const hasRowClick = Boolean(onRowClick)
  const handleRowClick = useCallback<GridRowClick>((params, event) => {
    // Belgilash katakchasini bosish qatorni OCHMASLIGI kerak.
    if ((event?.target as Element | null)?.closest?.('.MuiDataGrid-cellCheckbox')) return
    onRowClickRef.current?.(params, event)
  }, [])

  const theme = useTheme()
  // M3 "compact" oyna (< 600) — kartalar; "medium" (600–839) — jadval,
  // lekin sahifa bilan birga suriladi (`autoHeight`): planshetda jadval
  // ichida ikkinchi vertikal skroll barmoq bilan noqulay.
  const compact = useMediaQuery(theme.breakpoints.down('sm'))
  const medium = useMediaQuery(theme.breakpoints.down('md'))
  const cards = compact && mobileCards

  // Sahifalash boshqarilmagan bo'lsa (jonli kuzatuv kabi mijoz tomonda
  // ishlaydigan jadvallar) — uni shu yerda o'zimiz yuritamiz.
  const [ownPagination, setOwnPagination] = useState<GridPaginationModel>({ page: 0, pageSize: 25 })
  const effectivePagination = paginationModel ?? ownPagination
  const setPagination = paginationModel ? onPaginationModelChange : setOwnPagination

  // Raqam siljishi FAQAT server rejimida qo'shiladi: u yerda `rows` —
  // bitta sahifa. Mijoz rejimida `rows` to'liq ro'yxat va indeks global.
  const offset = cursorNav
    ? (cursorNav.pageIndex || 0) * (cursorNav.pageSize || 0)
    : serverSide
      ? (effectivePagination?.page || 0) * (effectivePagination?.pageSize || 0)
      : 0

  const gridColumns = useMemo((): readonly GridColDef<ApiRecord>[] => {
    if (!showRowNumber) return columns as readonly GridColDef<ApiRecord>[]
    const ids = rows.map(resolveId)
    return [buildRowNumberColumn(offset, ids), ...(columns as readonly GridColDef<ApiRecord>[])]
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [columns, showRowNumber, offset, rows])

  // `emptyAction` ko'pincha inline obyekt — `slots` uning MATNIGA
  // bog'lanadi, bosish esa ref orqali so'nggi funksiyani chaqiradi.
  const emptyActionRef = useRef(emptyAction)
  emptyActionRef.current = emptyAction
  const emptyActionLabel = emptyAction?.label
  const slots = useMemo(
    () => ({
      noRowsOverlay: () => (
        <EmptyState
          title={emptyTitle}
          description={emptyDescription}
          actionLabel={emptyActionLabel}
          onAction={emptyActionLabel ? () => emptyActionRef.current?.onClick?.() : undefined}
          dense
        />
      ),
      noResultsOverlay: () => (
        <EmptyState title="Natija topilmadi" description="Filtr shartlarini o‘zgartirib ko‘ring" dense />
      ),
    }),
    [emptyTitle, emptyDescription, emptyActionLabel],
  )

  // Kartalar uchun ham BARQAROR props (`MobileCardList` — `memo`): toolbar
  // shu komponentda, qidiruvga har harf yozilganda kartalar qayta chizilmasin.
  const clientPaged = cards && !serverSide && !cursorNav
  const pageStart = effectivePagination.page * effectivePagination.pageSize
  const pageRows = useMemo(
    () => (clientPaged ? rows.slice(pageStart, pageStart + effectivePagination.pageSize) : rows),
    [clientPaged, rows, pageStart, effectivePagination.pageSize],
  )
  const { checkboxSelection, rowSelectionModel, onRowSelectionModelChange, isRowSelectable } = rest
  const cardSelection = useMemo((): CardSelection | null => (checkboxSelection ? {
    model: (rowSelectionModel as GridRowSelectionModel | undefined) || NO_SELECTION,
    onChange: onRowSelectionModelChange,
    isSelectable: isRowSelectable,
  } : null), [checkboxSelection, rowSelectionModel, onRowSelectionModelChange, isRowSelectable])

  const dimmed = fetching && !loading
  // Asosiy uslub temada (`MuiDataGrid`); bu yerda faqat jadvalga xos qismi.
  const gridStyle = useMemo((): SystemStyleObject<Theme> => ({
    // `№` ustuni ma'lumot emas, yo'naltirgich — past kontrastda turadi.
    [`& .MuiDataGrid-cell[data-field="${ROW_NUMBER}"]`]: { bgcolor: 'm3.surfaceContainerLow' },
    '& .MuiDataGrid-row': { cursor: hasRowClick ? 'pointer' : 'default' },
    '& .MuiDataGrid-overlayWrapper': { height: 'auto !important', minHeight: 260 },
    ...(gridSx || {}),
  }), [hasRowClick, gridSx])

  if (error && !rows.length) {
    return (
      <Card>
        <ErrorState error={error} onRetry={onRetry} />
      </Card>
    )
  }

  // Sahifalash o'zimizniki: DataGrid'ning standart futeri offset rejimida
  // `TablePagination`, kursorli rejimda esa umuman yo'q edi. Bo'sh
  // jadvalda futer chizilmaydi — boshqariladigan narsa yo'q. Istisno:
  // birinchi sahifada emasmiz — orqaga qaytish yo'li qolishi kerak.
  const showFooter =
    Boolean(cursorNav) || rows.length > 0 || (effectivePagination?.page || 0) > 0


  const fixedHeight = height === 'viewport'
    ? `clamp(420px, calc(100dvh - ${viewportOffset}px), 2400px)`
    : height

  return (
    <Card sx={{ overflow: 'hidden' }}>
      {toolbar}

      {/* Fon yangilanishi: qatorlar joyida qoladi, faqat nozik indikator. */}
      <Box sx={{ height: 4 }}>
        {dimmed && <LinearProgress sx={{ height: 4, borderRadius: 0 }} />}
      </Box>

      {/* Yangi sahifa kelayotganda eski qatorlar xiralashadi. Shaffoflik
          QOBIQDA, grid'ning `sx` ida emas: aks holda har fon so'rovi
          butun jadvalni ikki marta qayta chizardi. */}
      <Box
        sx={{
          height: cards || medium ? 'auto' : fixedHeight,
          width: '100%',
          opacity: dimmed ? 0.55 : 1,
          transition: (t) => t.transitions.create('opacity', { duration: 140 }),
        }}
      >
        {cards ? (
          <MobileCardList
            rows={pageRows}
            columns={columns as readonly GridColDef<ApiRecord>[]}
            loading={loading}
            resolveId={resolveId}
            onRowClick={hasRowClick ? handleRowClick : undefined}
            offset={offset}
            showRowNumber={showRowNumber}
            selection={cardSelection}
            columnVisibility={rest.columnVisibilityModel}
            EmptyOverlay={slots.noRowsOverlay}
          />
        ) : (
          <DataGrid
            autoHeight={medium}
            rows={rows}
            columns={gridColumns}
            loading={loading}
            getRowId={resolveId}
            onRowClick={hasRowClick ? handleRowClick : undefined}
            rowCount={serverSide ? rowCount : undefined}
            paginationMode={serverSide ? 'server' : 'client'}
            sortingMode={serverSide ? 'server' : 'client'}
            paginationModel={effectivePagination}
            onPaginationModelChange={setPagination}
            sortModel={sortModel}
            onSortModelChange={onSortModelChange}
            pageSizeOptions={PAGE_SIZES}
            disableRowSelectionOnClick
            disableColumnMenu
            rowHeight={theme.density.rowHeight}
            columnHeaderHeight={theme.density.headerHeight}
            localeText={LOCALE}
            slots={slots}
            hideFooter
            sx={gridStyle}
            {...rest}
          />
        )}
      </Box>

      {showFooter && (
        <TableFooter
          cursorNav={cursorNav}
          // Mijoz tomonda umumiy son — yuklangan qatorlar soni.
          rowCount={serverSide ? rowCount : rows.length}
          rowsOnPage={
            serverSide || cursorNav
              ? rows.length
              : Math.min(
                  effectivePagination.pageSize,
                  Math.max(0, rows.length - effectivePagination.page * effectivePagination.pageSize),
                )
          }
          paginationModel={effectivePagination}
          onPaginationModelChange={setPagination}
          fetching={fetching}
        />
      )}
    </Card>
  )
}

// --------------------------------------------------------------------------
// Telefon: qatorlar — kartalar
// --------------------------------------------------------------------------
interface CardSelection {
  model: GridRowSelectionModel
  onChange?: DataGridProps<ApiRecord>['onRowSelectionModelChange']
  isSelectable?: DataGridProps<ApiRecord>['isRowSelectable']
}

interface MobileCardListProps {
  rows: readonly ApiRecord[]
  columns: readonly GridColDef<ApiRecord>[]
  loading: boolean
  resolveId: GridRowIdGetter<ApiRecord>
  onRowClick?: GridRowClick
  offset: number
  showRowNumber: boolean
  selection: CardSelection | null
  columnVisibility?: Record<string, boolean>
  EmptyOverlay: () => ReactNode
}

/**
 * Jadval ustunlarini KARTA ko'rinishida chizadi — ustun ta'riflari
 * (`renderCell`, `valueGetter`, `valueFormatter`) o'zgarishsiz qayta
 * ishlatiladi, sahifalar ikkinchi "mobil" ta'rif yozmaydi.
 *
 * Tuzilish (M3 list item / outlined card): sarlavha — birinchi ma'lumot
 * ustuni, o'ngda qator amallari (`__actions`), ostida qolgan ustunlar
 * "nom — qiymat" juftligi bo'lib. Renderer'lar faqat `value`, `row`,
 * `id` ni o'qiydi (DataGrid `api` siz ishlaydi) — yangi ustun yozganda
 * shu shartni saqlang.
 */
const MobileCardList = memo(function MobileCardList({
  rows, columns, loading, resolveId, onRowClick, offset, showRowNumber, selection, columnVisibility, EmptyOverlay,
}: MobileCardListProps) {
  // Ustunlar bo'linishi barqaror — `RowCard` (memo) har renderda yangi massiv olmasin.
  const { visible, actions, titleCol, detailCols } = useMemo(() => {
    const shown = columns.filter(
      (col) => col.field !== ROW_NUMBER && columnVisibility?.[col.field] !== false,
    )
    const actionsCol = shown.find((col) => col.field === ACTIONS || col.type === 'actions')
    const [title, ...details] = shown.filter((col) => col !== actionsCol)
    return { visible: shown, actions: actionsCol, titleCol: title, detailCols: details }
  }, [columns, columnVisibility])

  if (loading && !rows.length) {
    return (
      <Stack spacing={1} sx={{ p: 1.5 }}>
        {[0, 1, 2].map((key) => (
          <Box key={key} sx={{ p: 2, borderRadius: (t) => `${t.shapes.md}px`, border: 1, borderColor: 'divider' }}>
            <Skeleton width="55%" height={24} />
            <Skeleton width="80%" />
            <Skeleton width="65%" />
          </Box>
        ))}
      </Stack>
    )
  }
  if (!rows.length) return <EmptyOverlay />

  const selectable = selection
    ? rows.filter((row) => !selection.isSelectable || selection.isSelectable({ id: resolveId(row), row, columns: [] } as unknown as GridRowParams<ApiRecord>))
    : []
  const selectableIds = selectable.map(resolveId)
  const selectedOnPage = selection ? selectableIds.filter((id) => selection.model.includes(id)).length : 0
  const toggleAll = () => {
    if (!selection?.onChange) return
    const others = selection.model.filter((id) => !selectableIds.includes(id))
    const next = selectedOnPage === selectableIds.length ? others : [...others, ...selectableIds]
    selection.onChange(next, {} as never)
  }

  return (
    <Box>
      {selection && selectableIds.length > 0 && (
        <Stack direction="row" alignItems="center" sx={{ px: 1, py: 0.5, borderBottom: 1, borderColor: 'divider' }}>
          <Checkbox
            checked={selectedOnPage > 0 && selectedOnPage === selectableIds.length}
            indeterminate={selectedOnPage > 0 && selectedOnPage < selectableIds.length}
            onChange={toggleAll}
            inputProps={{ 'aria-label': 'Sahifadagi hammasini tanlash' }}
          />
          <Typography variant="labelLarge" color="text.secondary">
            {selectedOnPage ? `${selectedOnPage} ta tanlandi` : 'Sahifadagi hammasini tanlash'}
          </Typography>
        </Stack>
      )}
      <Stack component="ul" spacing={1} sx={{ listStyle: 'none', m: 0, p: 1.5 }}>
        {rows.map((row, index) => {
          const id = resolveId(row)
          const canSelect = Boolean(selection) && selectableIds.includes(id)
          return (
            <RowCard
              key={String(id)}
              id={id}
              row={row}
              number={showRowNumber ? offset + index + 1 : null}
              titleCol={titleCol}
              detailCols={detailCols}
              actionsCol={actions}
              onRowClick={onRowClick}
              selected={Boolean(selection?.model.includes(id))}
              onToggle={canSelect && selection?.onChange
                ? () => {
                    const model = selection.model
                    const next = model.includes(id) ? model.filter((item) => item !== id) : [...model, id]
                    selection.onChange?.(next, {} as never)
                  }
                : undefined}
              allColumns={visible}
            />
          )
        })}
      </Stack>
    </Box>
  )
})

/**
 * Ustun qiymatini DataGrid'siz chizadi: `valueGetter` → `renderCell`
 * yoki `valueFormatter` → matn. Renderer'ga beriladigan `params` —
 * paneldagi ustunlar ishlatadigan qism (`value`, `row`, `id`, `field`).
 */
function renderValue(col: GridColDef<ApiRecord>, row: ApiRecord, id: GridRowId): ReactNode {
  const raw = row[col.field]
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const anyCol = col as any
  const apiStub = { current: null }
  const value = anyCol.valueGetter ? anyCol.valueGetter(raw, row, col, apiStub) : raw
  if (col.renderCell) {
    const params = {
      id, row, field: col.field, value, formattedValue: value, colDef: col,
      hasFocus: false, tabIndex: -1, cellMode: 'view', isEditable: false,
      rowNode: { id, type: 'leaf', depth: 0, parent: null, groupingKey: null },
    }
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    return col.renderCell(params as any)
  }
  const formatted = anyCol.valueFormatter ? anyCol.valueFormatter(value, row, col, apiStub) : value
  if (col.type === 'boolean') return formatted ? 'Ha' : 'Yo‘q'
  if (formatted === null || formatted === undefined || formatted === '') return '—'
  if (formatted instanceof Date) return formatted.toLocaleString()
  if (Array.isArray(formatted)) return formatted.join(', ') || '—'
  if (typeof formatted === 'object') return JSON.stringify(formatted)
  return String(formatted)
}

interface RowCardProps {
  id: GridRowId
  row: ApiRecord
  number: number | null
  titleCol?: GridColDef<ApiRecord>
  detailCols: GridColDef<ApiRecord>[]
  actionsCol?: GridColDef<ApiRecord>
  allColumns: GridColDef<ApiRecord>[]
  onRowClick?: GridRowClick
  selected: boolean
  onToggle?: () => void
}

const RowCard = memo(function RowCard({
  id, row, number, titleCol, detailCols, actionsCol, allColumns, onRowClick, selected, onToggle,
}: RowCardProps) {
  const clickable = Boolean(onRowClick)
  const open = (event: MouseEvent | KeyboardEvent) => {
    // Karta ichidagi boshqaruv (switch, tugma, havola) qatorni OCHMAYDI.
    const target = event.target as Element | null
    if (target?.closest?.('button, a, input, label, [role="switch"], [role="checkbox"], .MuiSwitch-root')
      && target !== event.currentTarget) return
    onRowClick?.(
      { id, row, columns: allColumns } as unknown as GridRowParams<ApiRecord>,
      event as unknown as MuiEvent<MouseEvent>,
    )
  }

  return (
    <Box
      component="li"
      role={clickable ? 'button' : undefined}
      tabIndex={clickable ? 0 : undefined}
      aria-selected={onToggle ? selected : undefined}
      onClick={clickable ? open : undefined}
      onKeyDown={clickable ? (event: KeyboardEvent) => {
        if (event.key === 'Enter' && event.target === event.currentTarget) open(event)
      } : undefined}
      sx={{
        position: 'relative',
        borderRadius: (t) => `${t.shapes.md}px`,
        border: 1,
        borderColor: selected ? 'transparent' : 'divider',
        bgcolor: selected ? 'm3.secondaryContainer' : 'm3.surfaceContainerLowest',
        cursor: clickable ? 'pointer' : 'default',
        transition: (t) => t.transitions.create(['background-color', 'border-color'], { duration: t.motion.fast }),
        '&:hover': clickable ? { bgcolor: selected ? 'm3.secondaryContainer' : 'action.hover' } : undefined,
        '&:focus-visible': { outline: (t) => `2px solid ${t.palette.primary.main}`, outlineOffset: 2 },
      }}
    >
      <Stack direction="row" alignItems="flex-start" spacing={1} sx={{ pl: onToggle ? 0.5 : 2, pr: 1, pt: 1.25, pb: 0.5 }}>
        {onToggle && (
          <Checkbox
            checked={selected}
            onClick={(event) => event.stopPropagation()}
            onChange={onToggle}
            sx={{ mt: -0.75 }}
            inputProps={{ 'aria-label': 'Qatorni tanlash' }}
          />
        )}
        <Box sx={{ flex: 1, minWidth: 0, pt: 0.25 }}>
          {number !== null && (
            <Typography variant="labelSmall" color="text.secondary" component="div">
              № {number}
            </Typography>
          )}
          {titleCol && (
            <Box sx={{ typography: 'titleMedium', overflowWrap: 'anywhere', '& .MuiChip-root': { maxWidth: '100%' } }}>
              {renderValue(titleCol, row, id)}
            </Box>
          )}
        </Box>
        {actionsCol && (
          <Box
            onClick={(event) => event.stopPropagation()}
            sx={{ flexShrink: 0, display: 'flex', alignItems: 'center', mt: -0.5 }}
          >
            {renderValue(actionsCol, row, id)}
          </Box>
        )}
      </Stack>

      {detailCols.length > 0 && (
        <Box
          component="dl"
          sx={{
            m: 0, px: 2, pb: 1.5, pt: 0.5,
            display: 'grid',
            gridTemplateColumns: 'minmax(96px, 38%) 1fr',
            columnGap: 1.5,
            rowGap: 0.75,
            alignItems: 'center',
          }}
        >
          {detailCols.map((col) => (
            <DetailPair key={col.field} label={col.headerName || col.field}>
              {renderValue(col, row, id)}
            </DetailPair>
          ))}
        </Box>
      )}
    </Box>
  )
})

function DetailPair({ label, children }: { label: ReactNode; children: ReactNode }) {
  return (
    <>
      <Typography component="dt" variant="bodySmall" color="text.secondary" sx={{ overflowWrap: 'anywhere' }}>
        {label}
      </Typography>
      <Box
        component="dd"
        sx={{
          m: 0, minWidth: 0, typography: 'bodyMedium', overflowWrap: 'anywhere',
          display: 'flex', alignItems: 'center', flexWrap: 'wrap', gap: 0.5,
          // Jadval katagi uchun yozilgan renderer'lar (`height: 100%`) kartada cho'zilmasin.
          '& > *': { maxWidth: '100%' },
          '& > div[style*="height: 100%"], & > .MuiBox-root': { height: 'auto !important' },
        }}
      >
        {children}
      </Box>
    </>
  )
}

/**
 * Yagona futer — offset va kursor rejimlari uchun bir xil ko'rinish.
 *
 * Offset rejimida raqamli sahifalar chiziladi: admin 7-sahifaga bir
 * bosishda o'tadi. Kursor rejimida bu MUMKIN EMAS — o'sha sahifaga
 * olib boradigan kursor faqat ketma-ket o'tish orqali topiladi, shuning
 * uchun u yerda faqat oldinga/orqaga bor.
 *
 * `TablePager` nomi bilan eksport qilinadi: DataGrid'siz ro'yxatlar
 * (sessiya tab'lari, dashboard jadvali) ham AYNAN shu futerni ishlatadi.
 */
interface TableFooterProps {
  cursorNav?: CursorNav
  rowCount?: number
  rowsOnPage: number
  paginationModel?: GridPaginationModel
  onPaginationModelChange?: (model: GridPaginationModel) => void
  fetching?: boolean
}

function TableFooter({
  cursorNav, rowCount, rowsOnPage, paginationModel, onPaginationModelChange, fetching,
}: TableFooterProps) {
  const pageSize = cursorNav ? cursorNav.pageSize : paginationModel?.pageSize || 25
  const page = paginationModel?.page || 0

  const handlePageSize = (value: number) => {
    if (cursorNav) cursorNav.onPageSizeChange?.(value)
    else onPaginationModelChange?.({ page: 0, pageSize: value })
  }

  const pageCount = cursorNav ? 0 : Math.max(1, Math.ceil((rowCount || 0) / pageSize))
  const from = rowsOnPage === 0 ? 0 : page * pageSize + 1
  const to = page * pageSize + rowsOnPage
  const cursorFrom = (cursorNav?.pageIndex || 0) * pageSize + 1

  return (
    // Telefonda ham BITTA qatorda (o'raladi): ustunga yig'ilganda futer
    // ~150 px bo'lib, "Sahifada" maydoni butun kenglikka cho'zilardi.
    <Stack
      direction="row"
      flexWrap="wrap"
      useFlexGap
      columnGap={1.5}
      rowGap={1}
      alignItems="center"
      sx={{ px: { xs: 1.5, sm: 2 }, py: 1, minHeight: 56, borderTop: 1, borderColor: 'divider', bgcolor: 'm3.surfaceContainerLow' }}
    >
      <TextField
        select
        size="small"
        label="Sahifada"
        value={pageSize}
        onChange={(event) => handlePageSize(Number(event.target.value))}
        sx={{ width: 104, flexShrink: 0 }}
      >
        {PAGE_SIZES.map((size) => (
          <MenuItem key={size} value={size}>{size}</MenuItem>
        ))}
      </TextField>

      <Typography variant="bodyMedium" color="text.secondary" sx={{ whiteSpace: 'nowrap', fontVariantNumeric: 'tabular-nums' }}>
        {cursorNav
          ? // Umumiy son ataylab so'ralmaydi (milliardlab qatorda
            // `COUNT(*)` qimmat), shuning uchun "N dan" o'rniga oraliq.
            rowsOnPage ? `${cursorFrom}–${cursorFrom + rowsOnPage - 1}` : '—'
          : `${from}–${to} / ${rowCount ?? 0} ta`}
      </Typography>

      <Box sx={{ flex: 1 }} />

      {cursorNav ? (
        <Stack direction="row" spacing={0.5} alignItems="center">
          <Tooltip title="Oldingi sahifa">
            <span>
              <IconButton
                disabled={!cursorNav.hasPrevious || fetching}
                onClick={cursorNav.onPrevious}
                aria-label="Oldingi sahifa"
              >
                <ChevronLeftIcon />
              </IconButton>
            </span>
          </Tooltip>
          <Tooltip title="Keyingi sahifa">
            <span>
              <IconButton
                disabled={!cursorNav.hasNext || fetching}
                onClick={cursorNav.onNext}
                aria-label="Keyingi sahifa"
              >
                <ChevronRightIcon />
              </IconButton>
            </span>
          </Tooltip>
        </Stack>
      ) : (
        <Pagination
          count={pageCount}
          page={page + 1}
          onChange={(_, value) => onPaginationModelChange?.({ page: value - 1, pageSize })}
          size="small"
          color="primary"
          siblingCount={0}
          boundaryCount={1}
          disabled={fetching}
          // Bitta sahifa bo'lsa boshqaruv keraksiz shovqin — lekin futer
          // o'zi qoladi ("Sahifada" va yozuvlar soni baribir kerak).
          sx={{ display: pageCount <= 1 ? 'none' : 'block' }}
        />
      )}
    </Stack>
  )
}

export { TableFooter as TablePager }
