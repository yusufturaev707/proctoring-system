import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Link, Outlet, useLocation, useNavigate } from 'react-router-dom'
import {
  AppBar, Avatar, Box, ButtonBase, Divider, Drawer, IconButton, ListItemIcon, Menu,
  MenuItem, Stack, Switch, Toolbar, Tooltip, Typography, useMediaQuery, useScrollTrigger, useTheme,
} from '@mui/material'
import MenuIcon from '@mui/icons-material/MenuRounded'
import MenuOpenIcon from '@mui/icons-material/MenuOpenRounded'
import SearchIcon from '@mui/icons-material/SearchRounded'
import DarkModeIcon from '@mui/icons-material/DarkModeOutlined'
import LogoutIcon from '@mui/icons-material/LogoutRounded'
import PersonIcon from '@mui/icons-material/ManageAccountsOutlined'
import UnfoldIcon from '@mui/icons-material/UnfoldMoreRounded'
import ShieldIcon from '@mui/icons-material/GppGoodOutlined'
import type { Theme } from '@mui/material/styles'

import { NAVIGATION, findNavEntry, prefetchRoute } from './navigation'
import type { NavGroup, NavItem as NavItemDef } from './navigation'
import CommandPalette, { Kbd } from './CommandPalette'
import { PageTransition } from '../components/motion/Transitions'
import { PageSkeleton } from '../components/feedback/Skeletons'
import { useAuth } from '../context/AuthContext'
import { useUi } from '../context/UiContext'

/** Kontentning eng katta eni (extra-large ekranda) — jadvallar uchun keng, matn uchun cheksiz emas. */
const CONTENT_MAX_WIDTH = 1920

/**
 * Ilova qobig'i — Material 3 "window size class" lari bo'yicha.
 *
 * YUQORI SARLAVHA (AppBar) faqat telefonda: kattaroq ekranda u har
 * sahifada ~7% balandlikni (1366x768) deyarli bo'sh chiziqqa sarflardi.
 * Foydalanuvchi, viloyat va tema — yon panel pastidagi kartada.
 *
 *   compact   < 600    telefon: tepada M3 "small top app bar" (joriy
 *                      sahifa nomi bilan), menyu — modal panel;
 *   medium    600–839  planshet: navigation rail (80 px), menyu tugmasi
 *   expanded  840–1199 to'liq ro'yxatni modal panelda ochadi — 26 band
 *                      ikonka bilan tanib bo'lmaydi, sensorli ekranda
 *                      tooltip esa yo'q;
 *   large     ≥ 1200   to'liq panel yoki rail — foydalanuvchi tanlaydi,
 *                      tanlov saqlanadi.
 */
export default function AppLayout() {
  const theme = useTheme()
  const isLarge = useMediaQuery(theme.breakpoints.up('lg'))
  const isCompact = useMediaQuery(theme.breakpoints.down('sm'))
  const { can } = useAuth()
  const { sidebarCollapsed, setPreference } = useUi()

  const [modalOpen, setModalOpen] = useState(false)
  const [paletteOpen, setPaletteOpen] = useState(false)

  const rail = !isCompact && (!isLarge || sidebarCollapsed)
  const width = rail ? theme.sidebar.rail : theme.sidebar.expanded

  // Ekran kattalashib modal panel keraksiz bo'lsa — yopiladi (ochiq
  // qolsa, keng ekranda ikkita menyu ustma-ust chiqardi).
  useEffect(() => {
    if (isLarge && !sidebarCollapsed) setModalOpen(false)
  }, [isLarge, sidebarCollapsed])

  // Ctrl+K / Cmd+K — tezkor o'tish. Matn maydonida ham ishlaydi: bu
  // kombinatsiya brauzerda matn tahririga bog'lanmagan.
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setPaletteOpen((prev) => !prev)
      }
    }
    window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
  }, [])

  const visibleGroups = useMemo(
    () =>
      NAVIGATION.map((group) => ({
        ...group,
        items: group.items.filter((item) => !item.permission || can(item.permission)),
      })).filter((group) => group.items.length > 0),
    [can],
  )

  const openSearch = useCallback(() => { setModalOpen(false); setPaletteOpen(true) }, [])
  // Rail'dagi menyu tugmasi: katta ekranda panelni yoyadi (tanlov
  // saqlanadi), kichigida — to'liq ro'yxatni modal panelda ochadi.
  const handleMenu = useCallback(() => {
    if (isLarge) setPreference('sidebarCollapsed', !sidebarCollapsed)
    else setModalOpen(true)
  }, [isLarge, setPreference, sidebarCollapsed])

  const paperSx = {
    width,
    boxSizing: 'border-box',
    border: 0,
    bgcolor: 'm3.surfaceContainerLow',
    overflowX: 'hidden',
    transition: theme.transitions.create('width', { duration: theme.motion.base, easing: theme.motion.easing }),
  }

  return (
    <Box sx={{ display: 'flex', minHeight: '100dvh', bgcolor: 'background.default' }}>
      <SkipLink />

      {isCompact && <TopAppBar onMenu={() => setModalOpen(true)} onSearch={() => setPaletteOpen(true)} />}

      {!isCompact && (
        <Box
          component="nav"
          aria-label="Asosiy menyu"
          sx={{
            width, flexShrink: 0,
            transition: theme.transitions.create('width', { duration: theme.motion.base, easing: theme.motion.easing }),
          }}
        >
          <Drawer variant="permanent" open PaperProps={{ sx: paperSx }}>
            <SidebarContent
              groups={visibleGroups}
              rail={rail}
              menuExpanded={isLarge && !sidebarCollapsed}
              onMenu={handleMenu}
              onOpenSearch={openSearch}
            />
          </Drawer>
        </Box>
      )}

      {/* M3 modal navigation drawer: telefonda va rail rejimidagi
          planshetda to'liq ro'yxat (nomlar bilan). */}
      <Drawer
        variant="temporary"
        open={modalOpen && !(isLarge && !sidebarCollapsed)}
        onClose={() => setModalOpen(false)}
        ModalProps={{ keepMounted: true }}
        PaperProps={{
          sx: {
            ...paperSx,
            width: Math.min(theme.sidebar.expanded + 24, 360),
            maxWidth: 'calc(100vw - 56px)',
            borderRadius: `0 ${theme.shapes.lg}px ${theme.shapes.lg}px 0`,
            bgcolor: 'm3.surfaceContainerLow',
          },
        }}
      >
        <SidebarContent
          groups={visibleGroups}
          rail={false}
          modal
          onMenu={() => setModalOpen(false)}
          onNavigate={() => setModalOpen(false)}
          onOpenSearch={openSearch}
        />
      </Drawer>

      <Box
        component="main"
        id="main-content"
        tabIndex={-1}
        sx={{
          flexGrow: 1,
          // `minWidth: 0` — flex bolasi sifatida DataGrid kengligini
          // o'zi hisoblashi uchun; usiz keng jadval butun sahifani
          // gorizontal suradi.
          minWidth: 0,
          minHeight: '100dvh',
          outline: 'none',
          // M3 chetlari: compact 16, medium/expanded 24, large+ 32.
          pt: { xs: 9, sm: 3 },
          pb: { xs: 3, sm: 4 },
          px: { xs: 2, sm: 3, lg: 4 },
        }}
      >
        <Box sx={{ maxWidth: CONTENT_MAX_WIDTH, mx: 'auto' }}>
          <Suspense fallback={<PageSkeleton />}>
            <PageTransition>
              <Outlet />
            </PageTransition>
          </Suspense>
        </Box>
      </Box>

      <CommandPalette open={paletteOpen} onClose={() => setPaletteOpen(false)} can={can} />
    </Box>
  )
}

/** Klaviatura foydalanuvchisi uchun: menyuni o'tkazib, darhol kontentga (faqat fokusda ko'rinadi). */
function SkipLink() {
  return (
    <Box
      component="a"
      href="#main-content"
      sx={{
        position: 'fixed', top: 8, left: 8, zIndex: (t) => t.zIndex.tooltip + 1,
        px: 2, py: 1, borderRadius: (t) => `${t.shapes.full}px`,
        bgcolor: 'm3.inverseSurface', color: 'm3.inverseOnSurface',
        typography: 'labelLarge', textDecoration: 'none',
        transform: 'translateY(-200%)',
        '&:focus-visible': { transform: 'none' },
      }}
    >
      Asosiy kontentga o‘tish
    </Box>
  )
}

// --------------------------------------------------------------------------
// Yon panel
// --------------------------------------------------------------------------
interface SidebarContentProps {
  groups: NavGroup[]
  rail: boolean
  /** Doimiy panel to'liq yoyilgan (menyu tugmasi "yig'ish" ni ko'rsatadi). */
  menuExpanded?: boolean
  /** Modal panel (telefon/planshet) — menyu tugmasi uni yopadi. */
  modal?: boolean
  onMenu: () => void
  onNavigate?: () => void
  onOpenSearch: () => void
}

function SidebarContent({
  groups, rail, menuExpanded = false, modal = false, onMenu, onNavigate, onOpenSearch,
}: SidebarContentProps) {
  const location = useLocation()
  const scrollRef = useRef<HTMLDivElement | null>(null)
  const activePath = findNavEntry(location.pathname)?.item.path

  // Faol band ko'rinishda bo'lishi kerak: "Audit jurnali" menyuning eng
  // pastida va sahifa yangilanganda panel tepadan boshlanardi —
  // foydalanuvchi o'zi qayerdaligini ko'rmasdi.
  useEffect(() => {
    scrollRef.current
      ?.querySelector('[aria-current="page"]')
      ?.scrollIntoView({ block: 'nearest' })
  }, [activePath, rail])

  return (
    <Box sx={{ height: '100%', display: 'flex', flexDirection: 'column' }}>
      <Brand rail={rail} expanded={menuExpanded} modal={modal} onMenu={onMenu} />

      <Box sx={{ px: rail ? 0 : 1.5, pb: 1 }}>
        <SearchTrigger rail={rail} onClick={onOpenSearch} />
      </Box>

      <Box
        ref={scrollRef}
        sx={{
          flex: 1, overflowY: 'auto', overflowX: 'hidden', px: rail ? 0 : 1.5, pb: 2,
          // Ingichka skroll — panel tor, standart skroll uning ~5% ini
          // egallardi. Rail'da (80 px) umuman ko'rinmaydi: chiziq
          // ikonkalar ustunini qiyshaytirardi; g'ildirak/barmoq bilan suriladi.
          '&::-webkit-scrollbar': { width: rail ? 0 : 6 },
          scrollbarWidth: rail ? 'none' : 'thin',
        }}
      >
        {groups.map((group, index) => (
          <Box key={group.section} component="section" aria-label={group.section}>
            {rail ? (
              index > 0 && <Divider sx={{ mx: 2.5, my: 1 }} />
            ) : (
              <Typography
                component="h2"
                variant="titleSmall"
                sx={{ px: 2, pt: index === 0 ? 1 : 2, pb: 0.75, color: 'text.secondary' }}
              >
                {group.section}
              </Typography>
            )}
            {group.items.map((item) => (
              <NavItem
                key={item.path}
                item={item}
                rail={rail}
                active={activePath === item.path}
                onNavigate={onNavigate}
              />
            ))}
          </Box>
        ))}
      </Box>

      <Box sx={{ p: rail ? 1 : 1.5, pt: 1 }}>
        <UserCard rail={rail} onNavigate={onNavigate} />
      </Box>
    </Box>
  )
}

/**
 * Logotip va menyu tugmasi. Tema tugmasi bu yerda YO'Q — u
 * foydalanuvchi menyusida: brend qatorida ikkita tugma nomni
 * "Imtihon nazor…" gacha qisqartirardi.
 */
function Brand({
  rail, expanded, modal, onMenu,
}: { rail: boolean; expanded: boolean; modal: boolean; onMenu: () => void }) {
  const logo = (
    <Box
      sx={{
        width: 40, height: 40, borderRadius: (t) => `${t.shapes.md}px`, display: 'grid', placeItems: 'center',
        flexShrink: 0, bgcolor: 'primary.main', color: 'primary.contrastText',
      }}
    >
      <ShieldIcon sx={{ fontSize: 22 }} />
    </Box>
  )

  const label = modal || expanded ? 'Menyuni yopish' : 'Menyuni ochish'
  const menuButton = (
    <Tooltip title={label} placement="right">
      <IconButton onClick={onMenu} aria-label={label}>
        {modal || expanded ? <MenuOpenIcon /> : <MenuIcon />}
      </IconButton>
    </Tooltip>
  )

  if (rail) {
    // M3 rail: tepada menyu tugmasi, ostida brend belgisi.
    return (
      <Stack alignItems="center" spacing={1.5} sx={{ pt: 1.5, pb: 2 }}>
        {menuButton}
        {logo}
      </Stack>
    )
  }

  return (
    <Stack direction="row" alignItems="center" spacing={1.5} sx={{ pl: 2.5, pr: 1.5, pt: 2, pb: 1.5 }}>
      {logo}
      <Box sx={{ minWidth: 0, flex: 1 }}>
        <Typography variant="titleMedium" component="div" noWrap>
          Proctoring
        </Typography>
        <Typography variant="bodySmall" component="div" color="text.secondary" noWrap>
          Imtihon nazorati tizimi
        </Typography>
      </Box>
      {menuButton}
    </Stack>
  )
}

/** M3 search bar (to'liq kapsula) — rail'da faqat ikonka tugmasi. */
function SearchTrigger({ rail, onClick }: { rail: boolean; onClick: () => void }) {
  if (rail) {
    return (
      <Tooltip title="Sahifa qidirish (Ctrl+K)" placement="right">
        <ButtonBase
          onClick={onClick}
          aria-label="Sahifa qidirish"
          sx={{
            display: 'flex', mx: 'auto', width: 56, height: 40, borderRadius: (t) => `${t.shapes.full}px`,
            bgcolor: 'm3.surfaceContainerHigh', color: 'text.secondary',
            transition: (t) => t.transitions.create('background-color', { duration: t.motion.fast }),
            '&:hover': { bgcolor: 'm3.surfaceContainerHighest' },
          }}
        >
          <SearchIcon fontSize="small" />
        </ButtonBase>
      </Tooltip>
    )
  }
  return (
    <ButtonBase
      onClick={onClick}
      aria-label="Sahifa qidirish"
      sx={{
        width: '100%', height: 44, px: 2, borderRadius: (t) => `${t.shapes.full}px`, justifyContent: 'flex-start', gap: 1.5,
        bgcolor: 'm3.surfaceContainerHigh', color: 'text.secondary',
        transition: (t) => t.transitions.create('background-color', { duration: t.motion.fast }),
        '&:hover': { bgcolor: 'm3.surfaceContainerHighest' },
      }}
    >
      <SearchIcon fontSize="small" />
      <Typography variant="bodyMedium" component="span" sx={{ flex: 1, textAlign: 'left' }}>Sahifa qidirish</Typography>
      <Kbd>Ctrl K</Kbd>
    </ButtonBase>
  )
}

/**
 * Menyu bandi — Material 3 navigation drawer / rail.
 *
 * Faol band — `secondaryContainer` dagi "active indicator": panelda
 * to'liq kenglikdagi kapsula, rail'da 56x32 kapsula ikonka ostida.
 * Balandlik 40 px (M3 dagi 56 emas): menyuda 26 ta band bor va 56 px
 * bilan ularning yarmi 900 px li ekranga sig'masdi.
 *
 * Rail'da nom YO'Q, shuning uchun tooltip nomni ham, VAZIFANI ham
 * aytadi: ikonka o'zi "kalit" nima ekanini tushuntirmaydi.
 */
function NavItem({
  item, rail, active, onNavigate,
}: { item: NavItemDef; rail: boolean; active: boolean; onNavigate?: () => void }) {
  // Menyu bandlarida belgi doim bor (`NAVIGATION`); profil bandi bu yerga kelmaydi.
  const Icon = item.icon!

  const common = {
    component: Link,
    to: item.path,
    'aria-current': active ? ('page' as const) : undefined,
    onMouseEnter: () => prefetchRoute(item.path),
    onFocus: () => prefetchRoute(item.path),
    onClick: onNavigate,
  }

  const stateLayer = {
    color: active ? 'm3.onSecondaryContainer' : 'text.secondary',
    bgcolor: active ? 'm3.secondaryContainer' : 'transparent',
    transition: (t: Theme) =>
      t.transitions.create(['background-color', 'color'], { duration: t.motion.fast }),
    '&:hover': { bgcolor: active ? 'm3.secondaryContainer' : 'action.hover', color: active ? 'm3.onSecondaryContainer' : 'text.primary' },
  }

  if (rail) {
    return (
      <Tooltip
        placement="right"
        title={
          <Box>
            <Typography variant="labelLarge" component="div">{item.label}</Typography>
            <Typography variant="bodySmall" component="div" sx={{ opacity: 0.85 }}>{item.description}</Typography>
          </Box>
        }
      >
        <ButtonBase
          {...common}
          aria-label={item.label}
          sx={{
            display: 'flex', mx: 'auto', width: 56, height: 32, my: 0.75,
            borderRadius: (t) => `${t.shapes.full}px`,
            ...stateLayer,
          }}
        >
          <Icon sx={{ fontSize: 22 }} />
        </ButtonBase>
      </Tooltip>
    )
  }

  return (
    <ButtonBase
      {...common}
      sx={{
        width: '100%', minHeight: 40, pl: 2, pr: 1.5, mb: 0.25,
        borderRadius: (t) => `${t.shapes.full}px`,
        justifyContent: 'flex-start', gap: 1.5, textAlign: 'left',
        ...stateLayer,
      }}
    >
      <Icon sx={{ fontSize: 22, flexShrink: 0 }} />
      <Typography
        variant="labelLarge"
        component="span"
        noWrap
        sx={{ fontWeight: active ? 600 : 500, color: active ? 'inherit' : 'text.primary' }}
      >
        {item.label}
      </Typography>
    </ButtonBase>
  )
}

/**
 * Foydalanuvchi kartasi — yon panel PASTIDA.
 *
 * Karta kim ekanini doim ko'rsatib turadi (ism, rol, viloyat). Viloyat
 * doirasi har bir ro'yxatni cheklaydi, ya'ni "nega bu binoni
 * ko'rmayapman?" degan savolning javobi shu yerda.
 */
function UserCard({ rail, onNavigate }: { rail: boolean; onNavigate?: () => void }) {
  const navigate = useNavigate()
  const { user, logout } = useAuth()
  const { resolvedMode, toggleMode } = useUi()
  const [anchor, setAnchor] = useState<HTMLElement | null>(null)

  const name = user?.full_name || user?.username || '—'
  const initial = name.charAt(0).toUpperCase()
  const scope = user?.region_name || 'Barcha viloyatlar'
  const role = user?.is_superuser ? 'Superadmin' : user?.role_name || 'Rol biriktirilmagan'

  const handleLogout = useCallback(async () => {
    setAnchor(null)
    await logout()
    navigate('/login', { replace: true })
  }, [logout, navigate])

  const avatar = (
    <Avatar sx={{ width: 36, height: 36, fontSize: 15 }}>{initial}</Avatar>
  )

  return (
    <>
      {rail ? (
        <Tooltip title={`${name} · ${role}`} placement="right">
          <IconButton onClick={(event) => setAnchor(event.currentTarget)} sx={{ mx: 'auto', display: 'flex' }} aria-label="Hisob menyusi">
            {avatar}
          </IconButton>
        </Tooltip>
      ) : (
        <ButtonBase
          onClick={(event) => setAnchor(event.currentTarget)}
          aria-label="Hisob menyusi"
          sx={{
            width: '100%', p: 1, pr: 1.25, gap: 1.25, borderRadius: (t) => `${t.shapes.lg}px`, justifyContent: 'flex-start',
            textAlign: 'left', bgcolor: 'm3.surfaceContainer',
            transition: (t) => t.transitions.create('background-color', { duration: t.motion.fast }),
            '&:hover': { bgcolor: 'm3.surfaceContainerHigh' },
          }}
        >
          {avatar}
          <Box sx={{ minWidth: 0, flex: 1 }}>
            <Typography variant="labelLarge" component="div" noWrap>{name}</Typography>
            <Typography variant="bodySmall" component="div" color="text.secondary" noWrap>
              {role} · {scope}
            </Typography>
          </Box>
          <UnfoldIcon sx={{ fontSize: 18, color: 'text.secondary' }} />
        </ButtonBase>
      )}

      <Menu
        anchorEl={anchor}
        open={Boolean(anchor)}
        onClose={() => setAnchor(null)}
        anchorOrigin={{ vertical: 'top', horizontal: rail ? 'right' : 'left' }}
        transformOrigin={{ vertical: 'bottom', horizontal: 'left' }}
        slotProps={{ paper: { sx: { width: 264, mt: -1, ml: rail ? 1 : 0 } } }}
      >
        <Box sx={{ px: 1.5, pt: 1, pb: 1.25 }}>
          <Typography variant="titleSmall" component="div" noWrap>{name}</Typography>
          <Typography variant="bodySmall" component="div" color="text.secondary" noWrap>
            @{user?.username} · {role}
          </Typography>
          <Typography variant="bodySmall" component="div" color="text.secondary" noWrap>
            Ko‘rish doirasi: {scope}
          </Typography>
        </Box>
        <Divider sx={{ my: 0.5 }} />
        <MenuItem
          onClick={() => { setAnchor(null); onNavigate?.(); navigate('/profile') }}
          onMouseEnter={() => prefetchRoute('/profile')}
        >
          <ListItemIcon><PersonIcon fontSize="small" /></ListItemIcon>
          Profil va sozlamalar
        </MenuItem>
        <MenuItem onClick={toggleMode}>
          <ListItemIcon><DarkModeIcon fontSize="small" /></ListItemIcon>
          <Box sx={{ flex: 1 }}>Tungi rejim</Box>
          <Switch size="small" checked={resolvedMode === 'dark'} tabIndex={-1} />
        </MenuItem>
        <Divider sx={{ my: 0.5 }} />
        <MenuItem onClick={handleLogout} sx={{ color: 'error.main' }}>
          <ListItemIcon sx={{ color: 'inherit' }}><LogoutIcon fontSize="small" /></ListItemIcon>
          Tizimdan chiqish
        </MenuItem>
      </Menu>
    </>
  )
}

/**
 * M3 "small top app bar" — faqat telefonda (< 600).
 *
 * Sarlavha — JORIY SAHIFA nomi ("Proctoring" emas): menyu yopiq
 * bo'lganda u "men qayerdaman?" savolining yagona javobi. Skroll
 * boshlanganda sirt `surfaceContainer` ga o'tadi (M3 "on scroll"
 * holati) — kontent sarlavha ostidan o'tayotgani ko'rinadi.
 */
function TopAppBar({ onMenu, onSearch }: { onMenu: () => void; onSearch: () => void }) {
  const location = useLocation()
  const entry = findNavEntry(location.pathname)
  const scrolled = useScrollTrigger({ disableHysteresis: true, threshold: 4 })

  return (
    <AppBar
      position="fixed"
      sx={{
        bgcolor: scrolled ? 'm3.surfaceContainer' : 'background.default',
        transition: (t) => t.transitions.create('background-color', { duration: t.motion.base }),
      }}
    >
      <Toolbar sx={{ minHeight: '64px !important', gap: 0.5, px: '4px !important' }}>
        <IconButton onClick={onMenu} aria-label="Menyuni ochish">
          <MenuIcon />
        </IconButton>
        <Typography variant="titleLarge" component="div" sx={{ flex: 1, minWidth: 0, pl: 0.5 }} noWrap>
          {entry?.item.label || 'Proctoring'}
        </Typography>
        <IconButton onClick={onSearch} aria-label="Sahifa qidirish">
          <SearchIcon />
        </IconButton>
      </Toolbar>
    </AppBar>
  )
}
