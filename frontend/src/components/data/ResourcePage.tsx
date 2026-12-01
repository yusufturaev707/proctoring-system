import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { MouseEvent, ReactNode } from 'react'
import type { DialogProps } from '@mui/material'
import type {
  GridColDef, GridRowHeightParams, GridRowHeightReturnValue, GridRowParams,
  GridRowSelectionModel, GridSortItem, MuiEvent,
} from '@mui/x-data-grid'
import { useQueryClient } from '@tanstack/react-query'
import {
  Badge, Box, Button, Chip, Collapse, Divider, IconButton, InputAdornment, ListItemIcon,
  MenuItem, Menu, Stack, Switch, TextField, Tooltip, Typography,
} from '@mui/material'
import AddIcon from '@mui/icons-material/Add'
import EditIcon from '@mui/icons-material/EditOutlined'
import DeleteIcon from '@mui/icons-material/DeleteOutline'
import RestoreIcon from '@mui/icons-material/RestoreFromTrashOutlined'
import SearchIcon from '@mui/icons-material/SearchOutlined'
import ClearIcon from '@mui/icons-material/ClearOutlined'
import FilterIcon from '@mui/icons-material/FilterListOutlined'
import RefreshIcon from '@mui/icons-material/RefreshOutlined'
import MoreIcon from '@mui/icons-material/MoreVertOutlined'
import DownloadIcon from '@mui/icons-material/FileDownloadOutlined'
import LinkIcon from '@mui/icons-material/LinkOutlined'
import CloseIcon from '@mui/icons-material/CloseOutlined'

import PageHeader from '../PageHeader'
import DataTable from './DataTable'
import ResourceForm from './ResourceForm'
import ConfirmDialog from '../ConfirmDialog'
import { TableSkeleton } from '../feedback/Skeletons'
import { useDeferredLoading } from '../motion/Transitions'
import { useResource } from './useResource'
import type { FilterValues, ResourceState } from './useResource'
import type {
  AppColumn, BulkAction, FieldDef, FilterDef, Option, RowClickHandler, SectionMeta,
} from './types'
import type { ApiRecord, CrudApi, ListApi, QueryParams } from '../../types/api'
import { useAuth } from '../../context/AuthContext'
import { exportCsv } from '../../utils/exportCsv'
import { useUi } from '../../context/UiContext'
import { FILTER_FIELD_SX, searchBarSx } from './responsive'

// Standart qiymatlar MODUL darajasida: `= {}` / `= []` / inline funksiya
// signaturada har renderda YANGI obyekt beradi va memo qilingan forma
// hamda jadval ustunlari (`getRowLabel` ga bog'liq) har qidiruv harfida
// qayta hisoblanardi.
const NO_DEFAULTS: ApiRecord = Object.freeze({}) as ApiRecord
const NO_FILTERS: FilterDef[] = Object.freeze([]) as unknown as FilterDef[]
const NO_CONTEXT: ApiRecord = Object.freeze({}) as ApiRecord
const defaultRowLabel = (row: ApiRecord | null) => row?.name || `#${row?.id}`
// M3 qidiruv satri (`responsive.searchBarSx`) — modul doimiysi.
const SEARCH_BAR_SX = searchBarSx(360)

/** Ustunlar — ro'yxat yoki joriy resursga bog'liq funksiya (`resource.patch` ichida). */
export type ColumnsProp =
  | AppColumn[]
  | ((ctx: { resource: ResourceState; canManage: boolean }) => AppColumn[])

export interface ResourcePageProps {
  title: ReactNode
  subtitle?: ReactNode
  queryKey: string
  api: CrudApi | ListApi
  columns: ColumnsProp
  fields: FieldDef[]
  permission: string
  defaults?: ApiRecord
  restorable?: boolean
  filters?: FilterDef[]
  defaultFilters?: FilterValues
  searchPlaceholder?: string
  searchable?: boolean
  defaultSort?: GridSortItem
  staticParams?: QueryParams
  refetchInterval?: number | false
  relatedKeys?: string[]
  height?: number | string
  getRowHeight?: (params: GridRowHeightParams) => GridRowHeightReturnValue
  rowActions?: (row: ApiRecord, resource: ResourceState) => ReactNode
  actionsWidth?: number
  deleteConfirmPhrase?: boolean
  deleteDescription?: ReactNode
  getRowLabel?: (row: ApiRecord | null) => string
  emptyDescription?: ReactNode
  formMaxWidth?: DialogProps['maxWidth']
  formDescription?: ReactNode
  formContext?: ApiRecord
  formTitle?: ReactNode | ((isEdit: boolean, row: ApiRecord | null) => ReactNode)
  formIcon?: ReactNode
  formSections?: Record<string, SectionMeta>
  canCreate?: boolean
  canDelete?: boolean
  canEdit?: boolean
  onRowClick?: RowClickHandler
  toggleField?: string
  toggleLabel?: string
  exportName?: string
  headerActions?: ReactNode
  banner?: ReactNode
  shared?: boolean
  bulkActions?: BulkAction[] | ((ctx: { filters: FilterValues }) => BulkAction[])
  // `{ row }` yetadi: tanlov paneli uni DataGrid'siz ham chaqiradi.
  isRowSelectable?: (params: { row: ApiRecord }) => boolean
}

/**
 * Model uchun to'liq CRUD sahifasi.
 *
 * Bir joyda: qidiruv, filtrlar, server sahifalash/saralash, forma,
 * o'chirish tasdig'i, ruxsat tekshiruvi, eksport va klaviatura. Har bir
 * model uchun bularni qayta yozish 300+ qator takrorlangan kod va har
 * birida boshqacha xato demak.
 */
export default function ResourcePage({
  title,
  subtitle,
  queryKey,
  api,
  columns,
  fields,
  permission,
  defaults = NO_DEFAULTS,
  /**
   * Model `SoftDeleteModel` bo'lsa `true`. Shunda:
   *   - "O'chirilganlar" filtri paydo bo'ladi (`?deleted=only|all`);
   *   - o'chirilgan qatorda tahrirlash/o'chirish o'rniga "Tiklash".
   * Backendda `SoftDeleteRestoreMixin` ulangan bo'lishi shart.
   */
  restorable = false,
  filters: filterDefs = NO_FILTERS,
  defaultFilters,
  searchPlaceholder = 'Qidirish…',
  searchable = true,
  defaultSort,
  staticParams,
  /** Ro'yxatni o'zi yangilash oralig'i (ms) — `useResource` ga uzatiladi. */
  refetchInterval = false,
  /** Saqlashda qo'shimcha yangilanadigan so'rov kalitlari — `useResource` ga uzatiladi. */
  relatedKeys,
  height,
  /**
   * Qator balandligi (`DataGrid getRowHeight`, piksel). Standart zich
   * qator ikki qatorli katakka (yirik nom + manzil) sig'maydi. MODUL
   * DOIMIYSI bering — inline funksiya jadvalni har renderda qayta chizadi.
   */
  getRowHeight,
  rowActions,
  // Amallar ustuni kengligi: bir nechta tugmali sahifalar uchun.
  actionsWidth = 170,
  deleteConfirmPhrase,
  deleteDescription = 'Bu amalni qaytarib bo‘lmaydi.',
  getRowLabel = defaultRowLabel,
  emptyDescription,
  formMaxWidth = 'sm',
  formDescription,
  formContext = NO_CONTEXT,
  /** Forma sarlavhasi: matn yoki `(isEdit, row) => matn` (`ResourceForm.title`). */
  formTitle,
  /** MD3 forma: sarlavha belgisi va bo'lim kartalari (`ResourceForm.icon` / `sections`). */
  formIcon,
  formSections,
  canCreate = true,
  canDelete = true,
  /**
   * Tahrirlash tugmasi. Audit kabi o'zgartirib bo'lmaydigan resurslarda
   * `false` — aks holda ekranda hech qachon ishlamaydigan tugma qoladi.
   */
  canEdit = true,
  onRowClick,
  /**
   * Ro'yxatdan turib bitta mantiqiy maydonni almashtirish
   * (masalan `is_active`). Optimistik: UI darhol o'zgaradi, server
   * rad etsa avvalgi holat qaytariladi.
   */
  toggleField,
  toggleLabel = 'Faol',
  /** Eksport fayl nomi. Berilmasa `queryKey` ishlatiladi. */
  exportName,
  headerActions,
  /**
   * Sarlavha bilan jadval orasidagi izoh (odatda `Alert`).
   *
   * Jadvaldan KEYIN qo'yilganda u 600 px balandlikdagi gridning ostida
   * qolib ketadi va hech kim o'qimaydi — kontekst esa aynan jadvalni
   * ko'rishdan oldin kerak.
   */
  banner,
  /**
   * Yozuv BARCHA viloyatlar uchun bitta (rol, sozlama, imtihon). Shunda
   * o'zgartirish faqat respublika darajasida — backend `RepublicLevelWrite`
   * bilan bir xil qoida (`AuthContext.canShared`).
   */
  shared = false,
  /**
   * OMMAVIY AMALLAR — berilsa jadvalda belgilash katakchalari paydo
   * bo'ladi va tanlovda asboblar qatori o'rniga MD3 kontekst paneli
   * chiqadi. Har amal: `{ key, label, icon, color, confirmTitle,
   * description(count), confirmLabel, confirmPhrase?(count),
   * run({ ids, all, params }) -> Promise, success(result) -> matn }`.
   * Funksiya bo'lsa — `{ filters }` bilan chaqiriladi (masalan "Savat"da
   * o'chirish amali ma'nosiz). Faqat `canManage` bo'lsa ko'rinadi.
   */
  bulkActions,
  /** Qaysi qatorni belgilash mumkin (masalan faqat kutayotgan qurilma). */
  isRowSelectable,
}: ResourcePageProps) {
  const { can, canShared, user } = useAuth()
  const { notify, notifyError } = useUi()
  const canManage = shared ? canShared(permission) : can(permission)

  const resource = useResource({
    key: queryKey,
    api,
    defaultSort,
    defaultFilters,
    staticParams,
    searchable,
    refetchInterval,
    relatedKeys,
    urlNamespace: '',
  })
  const showSkeleton = useDeferredLoading(resource.isLoading)

  // BARQAROR `resource`. `useResource` har renderda YANGI obyekt
  // qaytaradi (qidiruv qiymati, `isFetching`...). Ustunlar va callback'lar
  // unga bog'lansa, qidiruvga har harf yozilganda jadval ustunlari qayta
  // yaratilib, DataGrid barcha kataklarni qayta chizardi (React Scan:
  // 10 harf = ~8 500 katak renderi). Fasad o'zgarmaydi, lekin har
  // murojaatda ENG SO'NGGI qiymatni beradi — ustun ichidagi
  // `resource.patch(...)` va `rowActions(row, resource)` to'g'ri ishlaydi.
  const resourceRef = useRef(resource)
  resourceRef.current = resource
  const stableResource = useMemo(
    () => new Proxy({} as ResourceState, {
      get: (_target, key) => resourceRef.current[key as keyof ResourceState],
    }),
    [],
  )

  const queryClient = useQueryClient()
  const [editing, setEditing] = useState<ApiRecord | null>(null)
  const [deleting, setDeleting] = useState<ApiRecord | null>(null)
  const [filtersOpen, setFiltersOpen] = useState(false)

  // "Savat" filtri. Server `?deleted=` parametrini kutadi
  // (`SoftDeleteRestoreMixin`): standart holat — faqat tiriklar,
  // shuning uchun bo'sh qiymat ham to'g'ri ishlaydi.
  const allFilterDefs = useMemo(
    (): FilterDef[] =>
      restorable
        ? [
            ...filterDefs,
            {
              name: 'deleted',
              label: 'Savat',
              type: 'select',
              options: [
                { value: 'only', label: 'Faqat o‘chirilganlar' },
                { value: 'all', label: 'Hammasi' },
              ],
            },
          ]
        : filterDefs,
    [filterDefs, restorable],
  )
  // Viloyat foydalanuvchisiga viloyat filtri KO'RSATILMAYDI (`regionScope`):
  // server unga faqat o'z viloyatini beradi va bitta variantli tanlov
  // ekranda joy egallab, "boshqa viloyatni ham ko'ra olamanmi?" degan
  // noto'g'ri savol tug'dirardi. Bog'liq bino filtri o'shanda barcha
  // binolarni ko'rsatadi — ular baribir shu viloyatniki.
  const visibleFilterDefs = useMemo(
    () => allFilterDefs.filter((filter) => !(filter.regionScope && user?.is_region_scoped)),
    [allFilterDefs, user],
  )

  /**
   * Filtr qiymati + unga BOG'LIQ filtrlarni tozalash (`resets`).
   *
   * Viloyat almashganda eski bino qoldirilsa, so'rov "Andijon viloyati +
   * Toshkentdagi bino" bo'lib ketardi va jadval sababsiz bo'sh chiqardi.
   */
  const changeFilter = useCallback(
    (filter: FilterDef, value: unknown) => {
      stableResource.setFilters((prev) => {
        const next = { ...prev, [filter.name]: value }
        for (const child of filter.resets || []) next[child] = ''
        return next
      })
    },
    [stableResource],
  )
  const [menuAnchor, setMenuAnchor] = useState<HTMLElement | null>(null)
  const searchRef = useRef<HTMLInputElement | null>(null)

  // --- Ommaviy tanlov ---------------------------------------------------
  const actions = useMemo((): BulkAction[] => {
    if (!canManage || !bulkActions) return []
    return typeof bulkActions === 'function' ? bulkActions({ filters: resource.filters }) : bulkActions
  }, [canManage, bulkActions, resource.filters])
  const selectable = actions.length > 0
  const [selection, setSelection] = useState<GridRowSelectionModel>([])
  // `true` — "filtrga mos HAMMASI" (faqat joriy sahifa emas). Server
  // to'plamni filtr parametrlaridan o'zi yig'adi (`BulkSelectionMixin`).
  const [selectAll, setSelectAll] = useState(false)
  const [bulkPending, setBulkPending] = useState<BulkAction | null>(null)
  const [bulkBusy, setBulkBusy] = useState(false)
  const clearSelection = useCallback(() => {
    setSelection([])
    setSelectAll(false)
  }, [])
  // Filtr yoki qidiruv o'zgarsa tanlov TOZALANADI: "hammasi" rejimi
  // eski filtrga tegishli edi va uni yangi ro'yxatga qo'llash ekranda
  // ko'rinmagan yozuvlarga amal qilish bo'lardi.
  const scopeKey = JSON.stringify(resource.scopeParams)
  useEffect(() => { clearSelection() }, [scopeKey, clearSelection])

  const pageIds = resource.rows
    .filter((row) => !isRowSelectable || isRowSelectable({ row }))
    .map((row) => row.id)
  const pageFullySelected = pageIds.length > 0 && pageIds.every((id) => selection.includes(id))
  const selectedCount = selectAll ? (resource.total ?? selection.length) : selection.length

  const runBulk = useCallback(async () => {
    const action = bulkPending
    if (!action?.run) return
    setBulkBusy(true)
    try {
      const result = await action.run({
        ids: selectAll ? undefined : selection,
        all: selectAll,
        params: resource.scopeParams,
      })
      notify(action.success ? action.success(result) : 'Bajarildi')
      setBulkPending(null)
      clearSelection()
      queryClient.invalidateQueries({ queryKey: [queryKey] })
    } catch (error) {
      notifyError(error)
    } finally {
      setBulkBusy(false)
    }
  }, [
    bulkPending, selectAll, selection, resource.scopeParams, notify, notifyError,
    clearSelection, queryClient, queryKey,
  ])

  const activeFilterCount = useMemo(
    () => Object.values(resource.filters).filter((value) => value !== '' && value != null).length,
    [resource.filters],
  )

  const openCreate = useCallback(() => {
    stableResource.clearServerError()
    setEditing({})
  }, [stableResource])

  const openEdit = useCallback((row: ApiRecord) => {
    stableResource.clearServerError()
    setEditing(row)
  }, [stableResource])
  const closeForm = useCallback(() => setEditing(null), [])

  // Filtrlar to'plami bo'sh bo'lmasa panelni ochiq holda ko'rsatamiz —
  // havola orqali kelgan odam qaysi filtr qo'llanganini darrov ko'rsin,
  // "nega ro'yxat qisqa" degan savol tug'ilmasin.
  const hadInitialFilters = useRef(activeFilterCount > 0)
  useEffect(() => {
    if (hadInitialFilters.current) setFiltersOpen(true)
  }, [])

  /**
   * Klaviatura: `/` qidiruvga o'tadi, `n` yangi yozuv ochadi.
   *
   * Kun bo'yi shu ekranda ishlaydigan odam uchun sichqonchaga uzatilgan
   * har bir harakat qimmat. Maydon ichida yozayotganda yorliqlar
   * ishlamaydi — aks holda "n" harfini yozib bo'lmaydi.
   */
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null
      const typing =
        target?.isContentEditable ||
        ['INPUT', 'TEXTAREA', 'SELECT'].includes(target?.tagName ?? '')
      if (typing || event.ctrlKey || event.metaKey || event.altKey) return
      if (editing || deleting) return

      if (event.key === '/' && searchable) {
        event.preventDefault()
        searchRef.current?.focus()
      } else if (event.key === 'n' && canManage && canCreate) {
        event.preventDefault()
        openCreate()
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [editing, deleting, searchable, canManage, canCreate, openCreate])

  const handleSubmit = useCallback(
    (payload: ApiRecord) => {
      const onDone = { onSuccess: () => setEditing(null) }
      if (payload.id) stableResource.update(payload, onDone)
      else stableResource.create(payload, onDone)
    },
    [stableResource],
  )

  const baseColumns = useMemo(
    () => (typeof columns === 'function' ? columns({ resource: stableResource, canManage }) : columns),
    [columns, stableResource, canManage],
  )

  const gridColumns = useMemo((): AppColumn[] => {
    const result: AppColumn[] = [...baseColumns]

    if (toggleField) {
      result.push({
        field: toggleField,
        headerName: toggleLabel,
        width: 105,
        sortable: false,
        filterable: false,
        // Ruxsati yo'q foydalanuvchiga ustunni butunlay yashirmaymiz —
        // holatni KO'RISH huquqi bor, faqat o'zgartirish yo'q. Yashirilsa
        // "nega bu yozuv ishlamayapti" degan savol javobsiz qoladi.
        renderCell: (params) => (
          <Tooltip title={canManage ? '' : 'O‘zgartirish uchun ruxsat yo‘q'}>
            <span>
              <Switch
                size="small"
                checked={Boolean(params.value)}
                disabled={!canManage}
                onClick={(event) => event.stopPropagation()}
                onChange={(event) =>
                  stableResource.patch({ id: params.row.id, [toggleField]: event.target.checked })
                }
                inputProps={{ 'aria-label': `${toggleLabel}: ${getRowLabel(params.row)}` }}
              />
            </span>
          </Tooltip>
        ),
      })
    }

    const hasActions = canManage && (canEdit || canDelete || Boolean(rowActions))
    if (!hasActions) return result

    return [
      ...result,
      {
        field: '__actions',
        headerName: '',
        width: rowActions ? actionsWidth : 96,
        sortable: false,
        filterable: false,
        align: 'right',
        headerAlign: 'right',
        renderCell: (params) => {
          // O'chirilgan qatorda tahrirlash ham, qayta o'chirish ham
          // ma'nosiz — yagona mumkin bo'lgan amal tiklash.
          if (restorable && params.row.deleted_at) {
            return (
              <Stack direction="row" onClick={(event) => event.stopPropagation()}>
                <Tooltip title="Tiklash">
                  <IconButton
                    size="small"
                    color="success"
                    onClick={() => resource.restore(params.row.id)}
                  >
                    <RestoreIcon fontSize="small" />
                  </IconButton>
                </Tooltip>
              </Stack>
            )
          }
          return (
            <Stack direction="row" spacing={0.25} alignItems="center" sx={{ height: '100%' }} onClick={(event) => event.stopPropagation()}>
              {rowActions?.(params.row, stableResource)}
              {canEdit && (
                <Tooltip title="Tahrirlash">
                  <IconButton size="small" onClick={() => openEdit(params.row)}>
                    <EditIcon fontSize="small" />
                  </IconButton>
                </Tooltip>
              )}
              {canDelete && (
                <Tooltip title="O‘chirish">
                  <IconButton size="small" color="error" onClick={() => setDeleting(params.row)}>
                    <DeleteIcon fontSize="small" />
                  </IconButton>
                </Tooltip>
              )}
            </Stack>
          )
        },
      },
    ]
  }, [
    baseColumns, canManage, rowActions, actionsWidth, stableResource, openEdit, canDelete, canEdit,
    toggleField, toggleLabel, getRowLabel, restorable,
  ])

  // Jadvalga ketadigan qolgan props ham barqaror — `DataGrid` (memo)
  // qidiruv yozilayotganda umuman render bo'lmasin.
  const onRowClickRef = useRef(onRowClick)
  onRowClickRef.current = onRowClick
  const hasRowClick = Boolean(onRowClick)
  const handleRowClick = useCallback(
    (params: GridRowParams<ApiRecord>, event: MuiEvent<MouseEvent>) =>
      onRowClickRef.current?.(params, { event, openEdit }),
    [openEdit],
  )
  const selectionRef = useRef(selection)
  selectionRef.current = selection
  const handleSelectionChange = useCallback((model: GridRowSelectionModel) => {
    // Qo'lda katak olib tashlandi — endi "hammasi" emas.
    if (model.length < selectionRef.current.length) setSelectAll(false)
    setSelection(model)
  }, [])
  const filtered = Boolean(activeFilterCount || resource.search)

  // Faol filtr qiymatlari o'qiladigan yorliq bilan ("Bino: 12-maktab").
  const activeFilterChips = useMemo(() => visibleFilterDefs.flatMap((filter) => {
    const value = resource.filters[filter.name]
    if (value === undefined || value === null || value === '') return []
    const options: Option[] = typeof filter.options === 'function'
      ? filter.options(resource.filters)
      : filter.options || []
    const option = options.find((item) => String(item.value) === String(value))
    return [{ filter, label: `${filter.label}: ${option ? option.label : String(value)}` }]
  }), [visibleFilterDefs, resource.filters])
  const emptyAction = useMemo(() => {
    if (canManage && canCreate && !filtered) return { label: 'Birinchi yozuvni qo‘shish', onClick: openCreate }
    if (filtered) return { label: 'Filtrni tozalash', onClick: () => stableResource.resetFilters() }
    return undefined
  }, [canManage, canCreate, filtered, openCreate, stableResource])
  const cursorNav = useMemo(
    () => (resource.isCursorMode
      ? {
          hasNext: resource.hasNext,
          hasPrevious: resource.hasPrevious,
          onNext: resource.goNextPage,
          onPrevious: resource.goPreviousPage,
          pageIndex: resource.cursorPageIndex,
          pageSize: resource.paginationModel.pageSize,
          onPageSizeChange: (size: number) =>
            stableResource.setPaginationModel((prev) => ({ ...prev, pageSize: size })),
        }
      : undefined),
    [
      resource.isCursorMode, resource.hasNext, resource.hasPrevious, resource.goNextPage,
      resource.goPreviousPage, resource.cursorPageIndex, resource.paginationModel.pageSize,
      stableResource,
    ],
  )

  const handleExport = useCallback(() => {
    // Ataylab FAQAT joriy sahifa eksport qilinadi. "Hammasini yuklab
    // olish" tugmasi milliondan ortiq qatorli jadvalda brauzerni ham,
    // serverni ham yiqitadi — to'liq eksport backend vazifasi bo'lishi
    // kerak (fon jarayoni + fayl havolasi).
    exportCsv(baseColumns, resource.rows, exportName || queryKey)
    notify(`${resource.rows.length} ta qator CSV ga saqlandi`)
    setMenuAnchor(null)
  }, [baseColumns, resource.rows, exportName, queryKey, notify])

  const handleCopyLink = useCallback(async () => {
    setMenuAnchor(null)
    try {
      await navigator.clipboard.writeText(window.location.href)
      notify('Havola nusxalandi — filtrlar bilan birga ochiladi')
    } catch {
      notify('Havolani nusxalab bo‘lmadi', 'warning')
    }
  }, [notify])

  // MD3 KONTEKST PANELI: tanlov bor paytda asboblar qatori o'rnida
  // turadi — amal tugmalari tanlangan qatorlar ustida, ko'z qayerda
  // bo'lsa o'sha yerda. Filtr paneli shu payt yig'iladi: filtrni
  // o'zgartirish tanlovni baribir tozalaydi.
  const selectionBar = selectedCount > 0 && (
    <Stack
      direction="row"
      alignItems="center"
      flexWrap="wrap"
      useFlexGap
      columnGap={1}
      rowGap={1}
      sx={{
        px: { xs: 1, sm: 1.5 }, py: 1.25, minHeight: { sm: 72 },
        bgcolor: 'm3.secondaryContainer', color: 'm3.onSecondaryContainer',
      }}
    >
      <Tooltip title="Tanlovni bekor qilish">
        <IconButton onClick={clearSelection} sx={{ color: 'inherit' }} aria-label="Tanlovni bekor qilish">
          <CloseIcon />
        </IconButton>
      </Tooltip>
      <Typography sx={{ fontWeight: 700, fontVariantNumeric: 'tabular-nums', mr: 0.5 }}>
        {selectedCount} ta tanlandi
      </Typography>
      {!selectAll && pageFullySelected && (resource.total ?? 0) > pageIds.length && (
        <Button size="small" onClick={() => setSelectAll(true)} sx={{ borderRadius: 999 }}>
          Filtrga mos barcha {resource.total} tasini tanlash
        </Button>
      )}
      {selectAll && (
        <Button size="small" onClick={() => setSelectAll(false)} sx={{ borderRadius: 999 }}>
          Faqat sahifadagilar
        </Button>
      )}
      <Box sx={{ flex: 1 }} />
      {actions.map((action) => (
        <Button
          key={action.key}
          variant="contained"
          color={action.color || 'primary'}
          startIcon={action.icon}
          disableElevation
          onClick={() => {
            if (!action.open) {
              setBulkPending(action)
              return
            }
            action.open(
              {
                ids: selectAll ? undefined : selection,
                all: selectAll,
                params: resource.scopeParams,
                count: selectedCount,
              },
              () => {
                clearSelection()
                queryClient.invalidateQueries({ queryKey: [queryKey] })
              },
            )
          }}
          sx={{ borderRadius: 999 }}
        >
          {action.label}
        </Button>
      ))}
    </Stack>
  )

  const toolbar = (
    <Box sx={{ borderBottom: 1, borderColor: 'divider' }}>
      {selectionBar || (<>
      {/* Telefonda qidiruv BUTUN qatorni oladi, tugmalar keyingi qatorga
          o'tadi. Ilgari hammasi bitta qatorda edi va 390 px ekranda
          qidiruv maydoniga ~110 px qolardi — placeholder "Raq…" bo'lib,
          nima bo'yicha qidirish mumkinligi ko'rinmasdi. */}
      <Stack
        direction="row"
        alignItems="center"
        flexWrap="wrap"
        useFlexGap
        columnGap={1.5}
        rowGap={1.25}
        sx={{ p: { xs: 1.5, sm: 2 } }}
      >
        {searchable && (
          <TextField
            inputRef={searchRef}
            value={resource.search}
            onChange={(event) => resource.setSearch(event.target.value)}
            placeholder={searchPlaceholder}
            inputProps={{ 'aria-label': searchPlaceholder || 'Qidirish' }}
            sx={SEARCH_BAR_SX}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon fontSize="small" color="disabled" />
                </InputAdornment>
              ),
              endAdornment: resource.search ? (
                <InputAdornment position="end">
                  <IconButton size="small" onClick={() => resource.setSearch('')} tabIndex={-1}>
                    <ClearIcon fontSize="small" />
                  </IconButton>
                </InputAdornment>
              ) : (
                // Telefonda klaviatura yorlig'i ma'nosiz — `/` tugmasi yo'q.
                <InputAdornment position="end" sx={{ display: { xs: 'none', md: 'flex' } }}>
                  <Box
                    component="kbd"
                    sx={{
                      px: 0.75, py: 0.1, borderRadius: '6px', fontSize: 11,
                      border: 1, borderColor: 'divider', color: 'text.disabled',
                      fontFamily: 'monospace', lineHeight: 1.6,
                    }}
                  >
                    /
                  </Box>
                </InputAdornment>
              ),
            }}
          />
        )}

        {visibleFilterDefs.length > 0 && (
          <Badge badgeContent={activeFilterCount} color="primary">
            <Button
              variant={filtersOpen ? 'tonal' : 'outlined'}
              startIcon={<FilterIcon />}
              onClick={() => setFiltersOpen((prev) => !prev)}
              aria-expanded={filtersOpen}
              size="medium"
            >
              Filtr
            </Button>
          </Badge>
        )}

        <Box sx={{ flex: 1 }} />

        {/* Yozuvlar soni futerda ko'rsatiladi — jadval balandligi qat'iy
            bo'lgani uchun futer doim ko'rinib turadi, ya'ni uni bu yerda
            takrorlash ortiqcha shovqin. */}

        {/* O'chirilgan tugma hodisa yubormaydi — Tooltip uni `span`
            o'ramisiz "ushlay" olmaydi va MUI ogohlantirish beradi. */}
        <Tooltip title="Yangilash">
          <span>
            <IconButton onClick={() => resource.refetch()} disabled={resource.isFetching}>
              <RefreshIcon />
            </IconButton>
          </span>
        </Tooltip>

        <Tooltip title="Boshqa amallar">
          <IconButton onClick={(event) => setMenuAnchor(event.currentTarget)}>
            <MoreIcon />
          </IconButton>
        </Tooltip>

        <Menu anchorEl={menuAnchor} open={Boolean(menuAnchor)} onClose={() => setMenuAnchor(null)}>
          <MenuItem onClick={handleExport} disabled={!resource.rows.length}>
            <ListItemIcon><DownloadIcon fontSize="small" /></ListItemIcon>
            Joriy sahifani CSV ga
          </MenuItem>
          <MenuItem onClick={handleCopyLink}>
            <ListItemIcon><LinkIcon fontSize="small" /></ListItemIcon>
            Filtrli havolani nusxalash
          </MenuItem>
        </Menu>
      </Stack>
      {/* Faol filtrlar — M3 "input chip" lar: panel yopiq bo'lsa ham
          jadval NIMA bo'yicha qisqarganini ko'rsatadi va bitta bosishda
          olib tashlanadi. Ilgari faqat tugmadagi son bor edi va "nega
          ro'yxat bo'sh?" degan savolga javob uchun panelni ochish kerak edi. */}
      {!filtersOpen && activeFilterChips.length > 0 && (
        <Stack
          direction="row"
          flexWrap="wrap"
          useFlexGap
          gap={1}
          sx={{ px: { xs: 1.5, sm: 2 }, pb: 1.5, mt: -0.5 }}
        >
          {activeFilterChips.map(({ filter, label }) => (
            <Chip
              key={filter.name}
              label={label}
              variant="outlined"
              onDelete={() => changeFilter(filter, '')}
              onClick={() => setFiltersOpen(true)}
              sx={{ maxWidth: '100%' }}
            />
          ))}
        </Stack>
      )}
      </>)}

      <Collapse in={filtersOpen && !selectionBar}>
        <Divider />
        <Stack
          direction="row"
          spacing={2}
          flexWrap="wrap"
          useFlexGap
          sx={{ px: { xs: 1.5, sm: 2 }, pb: 2, pt: 2, bgcolor: 'm3.surfaceContainerLow' }}
        >
          {visibleFilterDefs.map((filter) => {
            // `options` funksiya bo'lsa — joriy filtrlardan (viloyat ->
            // shu viloyatning binolari), `formFields` dagi naqsh bilan bir xil.
            const options: Option[] = typeof filter.options === 'function'
              ? filter.options(resource.filters)
              : filter.options || []
            return (
              <TextField
                key={filter.name}
                select={filter.type === 'select'}
                type={filter.type === 'select' ? undefined : filter.type || 'text'}
                label={filter.label}
                value={resource.filters[filter.name] ?? ''}
                onChange={(event) => changeFilter(filter, event.target.value)}
                sx={FILTER_FIELD_SX}
                InputLabelProps={filter.type === 'date' ? { shrink: true } : undefined}
                SelectProps={filter.type === 'select' ? { MenuProps: { PaperProps: { sx: { maxHeight: 420 } } } } : undefined}
              >
                {filter.type === 'select' &&
                  [{ value: '', label: filter.allLabel || 'Barchasi' }, ...options].map((option) => (
                    <MenuItem key={String(option.value)} value={option.value}>
                      {option.label}
                    </MenuItem>
                  ))}
              </TextField>
            )
          })}
          {activeFilterCount > 0 && (
            <Button color="inherit" startIcon={<ClearIcon />} onClick={resource.resetFilters}>
              Tozalash
            </Button>
          )}
        </Stack>
      </Collapse>
    </Box>
  )

  return (
    <>
      <PageHeader
        title={title}
        subtitle={subtitle}
        actions={
          <Stack direction="row" spacing={1} alignItems="center" sx={{ minWidth: 0, maxWidth: '100%' }}>
            {headerActions}
            {canManage && canCreate && (
              <Tooltip title="Klaviaturada: N">
                <Button variant="contained" startIcon={<AddIcon />} onClick={openCreate}>
                  Qo‘shish
                </Button>
              </Tooltip>
            )}
          </Stack>
        }
      />

      {banner && <Box sx={{ mb: 2.5 }}>{banner}</Box>}

      {showSkeleton ? (
        <TableSkeleton rows={8} columns={Math.min(gridColumns.length, 7)} />
      ) : (
        <DataTable
          rows={resource.rows}
          columns={gridColumns as GridColDef<ApiRecord>[]}
          loading={resource.isLoading}
          fetching={resource.isFetching}
          error={resource.error}
          onRetry={resource.refetch}
          // Ikkinchi argument - sahifa amallari: tafsilot oynasidan
          // "Tahrirlash" shu sahifaning formasini ochadi (ikkinchi forma
          // yasamasdan).
          onRowClick={hasRowClick ? handleRowClick : undefined}
          rowCount={resource.total}
          paginationModel={resource.paginationModel}
          onPaginationModelChange={resource.setPaginationModel}
          sortModel={resource.sortModel}
          onSortModelChange={resource.setSortModel}
          height={height}
          getRowHeight={getRowHeight}
          toolbar={toolbar}
          {...(selectable
            ? {
                checkboxSelection: true,
                // Tanlov sahifadan sahifaga o'tganda SAQLANADI.
                keepNonExistentRowsSelected: true,
                rowSelectionModel: selection,
                onRowSelectionModelChange: handleSelectionChange,
                isRowSelectable,
              }
            : {})}
          cursorNav={cursorNav}
          emptyDescription={
            emptyDescription ||
            (filtered ? 'Filtr shartlariga mos yozuv yo‘q' : 'Hozircha yozuvlar mavjud emas')
          }
          emptyAction={emptyAction}
        />
      )}

      <ResourceForm
        open={Boolean(editing)}
        row={editing?.id ? editing : null}
        fields={fields}
        defaults={defaults}
        submitting={resource.isSaving}
        serverError={resource.serverError}
        onSubmit={handleSubmit}
        onClose={closeForm}
        maxWidth={formMaxWidth}
        title={formTitle}
        description={formDescription}
        context={formContext}
        icon={formIcon}
        sections={formSections}
      />

      <ConfirmDialog
        open={Boolean(bulkPending)}
        title={bulkPending?.confirmTitle || bulkPending?.label || ''}
        description={bulkPending?.description?.(selectedCount)}
        details={
          <Stack spacing={0.25}>
            <Typography variant="caption" color="text.secondary">Tanlangan</Typography>
            <Typography variant="body2" fontWeight={650}>
              {selectAll ? `Filtrga mos barcha yozuvlar — ${selectedCount} ta` : `${selectedCount} ta yozuv`}
            </Typography>
          </Stack>
        }
        color={bulkPending?.color || 'primary'}
        confirmLabel={bulkPending?.confirmLabel || bulkPending?.label}
        confirmPhrase={bulkPending?.confirmPhrase?.(selectedCount) || null}
        loading={bulkBusy}
        onConfirm={runBulk}
        onClose={() => setBulkPending(null)}
      />

      <ConfirmDialog
        open={Boolean(deleting)}
        title="O‘chirishni tasdiqlang"
        description={deleteDescription}
        details={
          deleting ? (
            <Stack spacing={0.5}>
              <Typography variant="caption" color="text.secondary">O‘chiriladigan yozuv</Typography>
              <Typography variant="body2" fontWeight={600}>{getRowLabel(deleting)}</Typography>
            </Stack>
          ) : null
        }
        color="error"
        confirmLabel="O‘chirish"
        confirmPhrase={deleteConfirmPhrase ? getRowLabel(deleting) : null}
        loading={resource.isDeleting}
        onConfirm={() => deleting && resource.remove(deleting.id, { onSuccess: () => setDeleting(null) })}
        onClose={() => setDeleting(null)}
      />
    </>
  )
}

export { ResourcePage }
