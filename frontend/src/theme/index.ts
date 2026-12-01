import { alpha, createTheme } from '@mui/material/styles'
import type { CSSObject, Shadows, Theme } from '@mui/material/styles'
import type {
  M3Roles, MotionTokens, ShapeTokens, SidebarTokens, StateLayerTokens,
} from './tokens'
import { CHART_COLORS, DEFAULT_PALETTE, PALETTES, RISK_SCALE } from './palettes'
import type { ModeColors, PaletteKey, ThemeMode } from './palettes'

export { PALETTES, PALETTE_KEYS, DEFAULT_PALETTE, CHART_COLORS, RISK_SCALE } from './palettes'

/**
 * Harakat (motion) tokenlari — M3 "standard" va "emphasized" egri chiziqlari.
 *
 * Qisqa davomiylik ataylab: admin paneli — ish quroli, animatsiya
 * "chiroyli" emas, "sezilmaydigan" bo'lishi kerak. 150–300 ms oralig'i
 * (M3 "short4"–"medium2") silliqlik beradi, lekin kutish hosil qilmaydi.
 */
export const MOTION: MotionTokens = {
  fast: 150,
  base: 200,
  slow: 300,
  easing: 'cubic-bezier(0.2, 0, 0, 1)',
  emphasized: 'cubic-bezier(0.05, 0.7, 0.1, 1)',
}

/** Zichlik rejimlari — foydalanuvchi profilda tanlaydi. */
export type DensityKey = 'comfortable' | 'compact'

export const DENSITY: Record<DensityKey, { spacing: number; rowHeight: number; headerHeight: number; fontScale: number }> = {
  comfortable: { spacing: 8, rowHeight: 48, headerHeight: 52, fontScale: 1 },
  compact: { spacing: 7, rowHeight: 40, headerHeight: 44, fontScale: 0.94 },
}

/** Yon panel kengliklari (M3: navigation drawer / navigation rail = 80). */
export const SIDEBAR: SidebarTokens = { expanded: 280, rail: 80 }

/** M3 shakl shkalasi. */
export const SHAPES: ShapeTokens = { none: 0, xs: 4, sm: 8, md: 12, lg: 16, xl: 28, full: 999 }

/** M3 holat qatlamlari. */
export const STATE_LAYER: StateLayerTokens = { hover: 0.08, focus: 0.1, pressed: 0.1, dragged: 0.16 }

/**
 * M3 oyna o'lcham sinflari (window size classes) — MUI breakpoint'lari.
 *
 *   xs  < 600   compact   — telefon: modal menyu, kartali ro'yxatlar;
 *   sm  600     medium    — planshet (tik): navigation rail;
 *   md  840     expanded  — planshet (yotiq), kichik noutbuk;
 *   lg  1200    large     — noutbuk/monitor: to'liq navigatsiya paneli;
 *   xl  1600    extra-large — katta monitor: kengroq kontent.
 *
 * MUI standarti (900/1536) M3 chegaralariga mos emas edi: 840–900 px
 * planshet "telefon" rejimiga tushardi.
 */
export const BREAKPOINTS = { xs: 0, sm: 600, md: 840, lg: 1200, xl: 1600 }

/**
 * Ikki HEX rangni aralashtiradi (`amount` — ikkinchisining ulushi).
 *
 * Material 3 tonal sirtlari (`surfaceContainer*`, `*Container`) — asosiy
 * rangning fon ustidagi QATTIQ rangdagi aralashmasi, shaffof qatlam
 * emas. Shaffoflik (`alpha`) ustma-ust tushganda (menyu kartada, karta
 * fonda) har safar boshqa rang berardi va sirtlar darajasi yo'qolardi.
 * Aralashma HISOBLANADI, palitrada qo'lda yozilmaydi: 5 sxema x 2 rejim
 * uchun o'nlab qo'shimcha rangni qo'lda moslab bo'lmasdi.
 */
function mix(base: string, tint: string, amount: number): string {
  const a = parseHex(base)
  const b = parseHex(tint)
  const channel = (i: number) => Math.round(a[i] + (b[i] - a[i]) * amount).toString(16).padStart(2, '0')
  return `#${channel(0)}${channel(1)}${channel(2)}`
}

function parseHex(hex: string): number[] {
  const value = hex.replace('#', '')
  return [0, 2, 4].map((i) => parseInt(value.slice(i, i + 2), 16))
}

/**
 * Rang tusini (hue) buradi — M3 uchlamchi (tertiary) rangi uchun.
 *
 * M3 da tertiary — asosiy rangga qo'shni, lekin boshqa tusdagi urg'u
 * (grafik, ikkinchi darajali belgi). Palitralarda yo'q, shuning uchun
 * asosiy rangdan 60° burib hisoblanadi: yashil sxemada moviy, moviyda
 * binafsha — har sxemada uyg'un.
 */
function rotateHue(hex: string, degrees: number): string {
  const [r, g, b] = parseHex(hex).map((v) => v / 255)
  const max = Math.max(r, g, b)
  const min = Math.min(r, g, b)
  const l = (max + min) / 2
  const d = max - min
  let h = 0
  let s = 0
  if (d !== 0) {
    s = d / (1 - Math.abs(2 * l - 1))
    if (max === r) h = ((g - b) / d) % 6
    else if (max === g) h = (b - r) / d + 2
    else h = (r - g) / d + 4
    h *= 60
  }
  h = (h + degrees + 360) % 360
  const c = (1 - Math.abs(2 * l - 1)) * s
  const x = c * (1 - Math.abs(((h / 60) % 2) - 1))
  const m = l - c / 2
  const [r1, g1, b1] =
    h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x]
      : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x]
  const hex2 = (v: number) => Math.round((v + m) * 255).toString(16).padStart(2, '0')
  return `#${hex2(r1)}${hex2(g1)}${hex2(b1)}`
}

/**
 * Material 3 rang rollari — mavjud palitradan chiqariladi.
 *
 * Rejimga qarab ulush boshqacha: tungi rejimda past to'yinganlik
 * yetarli emas (ko'z farqni sezmaydi), kunduzgisida esa yuqori ulush
 * katta yuzalarni "bo'yab" yuborardi.
 */
function buildM3Roles(colors: ModeColors, isLight: boolean): M3Roles {
  const bg = colors.background.default
  const primary = colors.primary.main
  const secondary = colors.secondary.main
  const tertiary = rotateHue(primary, 60)
  const ink = isLight ? '#000000' : '#FFFFFF'
  const container = (color: string) => mix(bg, color, isLight ? 0.16 : 0.28)
  const onContainer = (set: { dark: string; light: string }) => (isLight ? mix(set.dark, ink, 0.15) : set.light)
  const onSolid = isLight ? '#FFFFFF' : mix(bg, '#000000', 0.4)

  return {
    primary,
    onPrimary: colors.primary.contrastText || onSolid,
    primaryContainer: container(primary),
    onPrimaryContainer: isLight ? colors.primary.dark : colors.primary.light,
    inversePrimary: isLight ? colors.primary.light : colors.primary.dark,

    secondary,
    onSecondary: colors.secondary.contrastText || onSolid,
    secondaryContainer: mix(bg, secondary, isLight ? 0.18 : 0.3),
    onSecondaryContainer: isLight ? mix(colors.secondary.dark, ink, 0.2) : colors.secondary.light,

    tertiary,
    onTertiary: onSolid,
    tertiaryContainer: container(tertiary),
    onTertiaryContainer: isLight ? mix(tertiary, ink, 0.45) : mix(tertiary, '#FFFFFF', 0.5),

    error: colors.error.main,
    onError: onSolid,
    errorContainer: container(colors.error.main),
    onErrorContainer: onContainer(colors.error),
    warningContainer: mix(bg, colors.warning.main, isLight ? 0.2 : 0.28),
    onWarningContainer: onContainer(colors.warning),
    successContainer: container(colors.success.main),
    onSuccessContainer: onContainer(colors.success),
    infoContainer: container(colors.info.main),
    onInfoContainer: onContainer(colors.info),

    // Sirt darajalari: eng pastidan eng balandigacha. Karta — "lowest",
    // yon panel — "low", menyu — "container", dialog — "high".
    // Tungi rejimda M3 dagi "lowest" (fondan TO'Q) ishlatilmaydi:
    // sinovda kartalar sahifaga "botib" ko'rindi. Karta fondan biroz
    // OCHROQ — ko'z uni ko'tarilgan sirt deb o'qiydi.
    surface: bg,
    surfaceDim: isLight ? mix(bg, primary, 0.1) : bg,
    surfaceBright: isLight ? mix(bg, '#FFFFFF', 0.6) : mix(bg, '#FFFFFF', 0.1),
    surfaceContainerLowest: isLight ? '#FFFFFF' : colors.background.paper,
    surfaceContainerLow: mix(bg, primary, isLight ? 0.035 : 0.05),
    surfaceContainer: mix(bg, primary, isLight ? 0.06 : 0.08),
    surfaceContainerHigh: isLight ? mix('#FFFFFF', primary, 0.05) : mix(bg, primary, 0.12),
    surfaceContainerHighest: mix(bg, primary, isLight ? 0.11 : 0.16),
    onSurface: colors.text.primary,
    onSurfaceVariant: colors.text.secondary,
    surfaceTint: primary,

    // Teskari sirt — snackbar va tooltip (to'q fonda och matn va aksincha).
    inverseSurface: isLight ? mix('#2B3230', primary, 0.06) : mix('#E3E8E5', primary, 0.04),
    inverseOnSurface: isLight ? '#EEF2EF' : '#1A201D',

    outline: mix(bg, colors.text.secondary, isLight ? 0.55 : 0.5),
    outlineVariant: mix(bg, colors.text.secondary, isLight ? 0.2 : 0.25),
    scrim: '#000000',
  }
}

/** M3 tipografiya bosqichi: o'lcham/qator (px), qalinlik, harf oralig'i (em). */
// `type`, `interface` emas: MUI uslub turlari indeks imzosini kutadi.
type TypeStyle = {
  fontSize: string
  lineHeight: number
  fontWeight: number
  letterSpacing: string
}

function typeStyle(size: number, line: number, weight: number, tracking: number, scale: number): TypeStyle {
  return {
    fontSize: `${(size * scale) / 16}rem`,
    lineHeight: line / size,
    fontWeight: weight,
    letterSpacing: `${tracking}em`,
  }
}

/**
 * M3 tipografiya shkalasi (Inter uchun moslangan).
 *
 * O'lcham va qator balandligi — M3 qiymatlari. Harf oralig'i Roboto'niki
 * emas: Inter katta o'lchamda manfiy, kichikda biroz musbat oraliq bilan
 * o'qiladi (Roboto'ning `0.5px` i Inter'da "sochilib" ketardi). Sarlavhalar
 * M3 "emphasized" qalinlikda (500): panel 8 soat o'qiladi va 400 li
 * yupqa sarlavha zich jadval ustida yo'qolardi. `titleLarge` 22 emas 20 —
 * karta sarlavhasi uchun panelning zich ritmiga mos.
 */
function buildTypeScale(scale: number) {
  return {
    displayLarge: typeStyle(57, 64, 400, -0.02, scale),
    displayMedium: typeStyle(45, 52, 400, -0.02, scale),
    displaySmall: typeStyle(36, 44, 400, -0.02, scale),
    headlineLarge: typeStyle(32, 40, 500, -0.02, scale),
    headlineMedium: typeStyle(28, 36, 500, -0.02, scale),
    headlineSmall: typeStyle(24, 32, 500, -0.015, scale),
    titleLarge: typeStyle(20, 28, 500, -0.01, scale),
    titleMedium: typeStyle(16, 24, 600, -0.005, scale),
    titleSmall: typeStyle(14, 20, 600, 0, scale),
    bodyLarge: typeStyle(16, 24, 400, 0, scale),
    bodyMedium: typeStyle(14, 20, 400, 0.005, scale),
    bodySmall: typeStyle(12, 16, 400, 0.015, scale),
    labelLarge: typeStyle(14, 20, 500, 0.005, scale),
    labelMedium: typeStyle(12, 16, 500, 0.02, scale),
    labelSmall: typeStyle(11, 16, 500, 0.03, scale),
  }
}

export interface AppThemeOptions {
  palette?: string
  mode?: ThemeMode
  density?: string
}

export function createAppTheme({
  palette: paletteKey = DEFAULT_PALETTE,
  mode = 'light',
  density = 'comfortable',
}: AppThemeOptions = {}): Theme {
  // Kalit `localStorage` dan keladi — eskirgan/buzilgan qiymat standartga tushadi.
  const variant = PALETTES[paletteKey as PaletteKey] || PALETTES[DEFAULT_PALETTE]
  const colors = variant[mode] || variant.light
  const densityKey: DensityKey = density === 'compact' ? 'compact' : 'comfortable'
  const densityConfig = DENSITY[densityKey]
  const isLight = mode === 'light'
  const m3 = buildM3Roles(colors, isLight)
  const type = buildTypeScale(densityConfig.fontScale)
  const ease = (props: string[], duration = MOTION.fast) =>
    props.map((prop) => `${prop} ${duration}ms ${MOTION.easing}`).join(', ')
  // Holat qatlami — kontent rangining shaffof nusxasi (M3 state layer).
  const layer = (color: string, kind: keyof StateLayerTokens) => alpha(color, STATE_LAYER[kind])
  const elevation = buildElevation(isLight)
  const shadows = buildShadows(elevation)

  const theme = createTheme({
    breakpoints: { values: BREAKPOINTS },
    palette: {
      mode,
      primary: colors.primary,
      secondary: colors.secondary,
      error: colors.error,
      warning: colors.warning,
      info: colors.info,
      success: colors.success,
      background: colors.background,
      divider: m3.outlineVariant,
      text: colors.text,
      // MUI standartida yo'q, lekin bizga kerak — `theme.palette.surface`
      surface: colors.surface,
      // Material 3 rollari — `sx` da `m3.primaryContainer` kabi ishlatiladi.
      m3,
      // M3 holat qatlamlari: hover 8%, fokus 10%, tanlangan 12% — kontent
      // (matn) rangidan. Ilgari hover asosiy rangda (yashil) edi va
      // neytral sirtlarda "bo'yalgan" ko'rinardi.
      action: {
        hover: layer(colors.text.primary, 'hover'),
        hoverOpacity: STATE_LAYER.hover,
        selected: alpha(colors.primary.main, 0.12),
        selectedOpacity: 0.12,
        focus: layer(colors.text.primary, 'focus'),
        focusOpacity: STATE_LAYER.focus,
        activatedOpacity: 0.12,
      },
    },

    // 12 = M3 "medium". `sx` dagi SON radius shunga ko'paytiriladi —
    // aniq qiymat uchun `theme.shapes` (satr bilan).
    shape: { borderRadius: SHAPES.md },
    spacing: densityConfig.spacing,

    typography: {
      // Inter — paket ichida (`@fontsource-variable/inter`, `main.tsx`),
      // CDN'dan emas: imtihon markazlarining tarmog'ida internet
      // bo'lmasligi mumkin va shrift jimgina Segoe UI ga tushardi.
      fontFamily: '"Inter Variable", "Inter", "Segoe UI", system-ui, -apple-system, sans-serif',
      ...type,
      // Eski variantlar — M3 shkalasining mos bosqichi (sahifalar
      // `h5`/`body2` ishlatadi; yangi kod — M3 nomlari).
      h1: type.displaySmall,
      h2: type.headlineLarge,
      h3: type.headlineMedium,
      h4: type.headlineMedium,
      h5: type.headlineSmall,
      h6: type.titleLarge,
      subtitle1: type.titleMedium,
      subtitle2: type.titleSmall,
      body1: type.bodyLarge,
      body2: type.bodyMedium,
      caption: type.bodySmall,
      button: { ...type.labelLarge, textTransform: 'none' },
      overline: { ...type.labelSmall, fontWeight: 600, letterSpacing: '0.08em', textTransform: 'uppercase' },
    },

    shadows,

    transitions: {
      duration: {
        shortest: 100, shorter: MOTION.fast, short: MOTION.base,
        standard: MOTION.base, complex: MOTION.slow,
        enteringScreen: MOTION.slow, leavingScreen: MOTION.base,
      },
      easing: { easeInOut: MOTION.easing, easeOut: MOTION.emphasized, easeIn: MOTION.easing, sharp: MOTION.easing },
    },

    components: {
      MuiCssBaseline: {
        styleOverrides: {
          html: {
            WebkitFontSmoothing: 'antialiased',
            MozOsxFontSmoothing: 'grayscale',
            // Brauzerning o'z elementlari (skroll, sana tanlagich) ham
            // tungi rejimda to'q bo'lsin.
            colorScheme: mode,
            WebkitTextSizeAdjust: '100%',
          },
          body: { backgroundColor: m3.surface, color: m3.onSurface },
          '::selection': { backgroundColor: m3.primaryContainer, color: m3.onPrimaryContainer },
          '*::-webkit-scrollbar': { width: 10, height: 10 },
          '*::-webkit-scrollbar-track': { background: 'transparent' },
          '*::-webkit-scrollbar-thumb': {
            borderRadius: 8,
            border: '3px solid transparent',
            backgroundClip: 'content-box',
            backgroundColor: alpha(colors.text.secondary, 0.32),
          },
          '*::-webkit-scrollbar-thumb:hover': { backgroundColor: alpha(colors.text.secondary, 0.5) },
          '*::-webkit-scrollbar-corner': { background: 'transparent' },
          // Klaviatura bilan yuruvchi foydalanuvchi uchun aniq fokus halqasi
          // (M3 "focus indicator": 3 px, asosiy rang).
          ':focus-visible': { outline: `3px solid ${alpha(colors.primary.main, 0.6)}`, outlineOffset: 2 },
          // Harakatni kamaytirish so'ralgan bo'lsa — hurmat qilamiz.
          '@media (prefers-reduced-motion: reduce)': {
            '*': { animationDuration: '0.01ms !important', transitionDuration: '0.01ms !important' },
          },
        },
      },

      MuiTypography: {
        defaultProps: {
          // Standart xarita TO'LIQ qayta yoziladi (MUI uni birlashtirmaydi):
          // usiz `h5` `<span>` bo'lib qolardi.
          variantMapping: {
            h1: 'h1', h2: 'h2', h3: 'h3', h4: 'h4', h5: 'h5', h6: 'h6',
            subtitle1: 'h6', subtitle2: 'h6', body1: 'p', body2: 'p', inherit: 'p',
            displayLarge: 'h1', displayMedium: 'h1', displaySmall: 'h1',
            headlineLarge: 'h2', headlineMedium: 'h2', headlineSmall: 'h2',
            titleLarge: 'h3', titleMedium: 'h3', titleSmall: 'h4',
            bodyLarge: 'p', bodyMedium: 'p', bodySmall: 'p',
            labelLarge: 'span', labelMedium: 'span', labelSmall: 'span',
          },
        },
      },

      MuiPaper: {
        styleOverrides: {
          root: { backgroundImage: 'none' },
          outlined: { borderColor: m3.outlineVariant },
        },
      },

      // M3 "outlined card": sirt eng past darajada, chegara `outlineVariant`,
      // burchak "medium" (12). Soya YO'Q — daraja rang bilan beriladi.
      MuiCard: {
        defaultProps: { elevation: 0 },
        styleOverrides: {
          root: {
            borderRadius: SHAPES.md,
            border: `1px solid ${m3.outlineVariant}`,
            backgroundColor: m3.surfaceContainerLowest,
            transition: ease(['border-color', 'box-shadow', 'background-color']),
          },
        },
      },

      // Telefonda karta chegarasi 16 px (24 emas): sahifa chetidagi 16 px
      // bilan birga matn uchun ~300 px qoladi.
      MuiCardHeader: {
        styleOverrides: {
          root: ({ theme: t }) => ({
            paddingBottom: 8, paddingInline: 20, paddingTop: 18,
            [t.breakpoints.down('sm')]: { paddingInline: 16, paddingTop: 16 },
          }),
          // `titleTypographyProps={{ variant: 'h6' }}` bilan ham bir xil
          // ko'rinsin: karta sarlavhasi — M3 "title medium".
          title: { ...type.titleMedium, '&.MuiTypography-root': type.titleMedium },
          subheader: { ...type.bodyMedium, color: m3.onSurfaceVariant, marginTop: 2 },
          action: { alignSelf: 'center', marginTop: 0, marginRight: 0 },
        },
      },

      MuiCardContent: {
        styleOverrides: {
          root: ({ theme: t }) => ({
            paddingInline: 20,
            '&:last-child': { paddingBottom: 20 },
            [t.breakpoints.down('sm')]: { paddingInline: 16, '&:last-child': { paddingBottom: 16 } },
          }),
        },
      },

      MuiCardActions: {
        styleOverrides: { root: { paddingInline: 16, paddingBottom: 16, gap: 8 } },
      },

      // M3 tugmalari — to'liq kapsula, 40 px. Variantlar: `contained`
      // (filled), `tonal` (filled tonal — ikkilamchi muhim amal),
      // `outlined`, `text`.
      MuiButton: {
        defaultProps: { disableElevation: true },
        variants: [
          {
            props: { variant: 'tonal' },
            style: {
              backgroundColor: m3.secondaryContainer,
              color: m3.onSecondaryContainer,
              '&:hover': {
                backgroundColor: mix(m3.secondaryContainer, m3.onSecondaryContainer, STATE_LAYER.hover),
                boxShadow: elevation[1],
              },
              '&.Mui-disabled': { backgroundColor: alpha(m3.onSurface, 0.12), color: alpha(m3.onSurface, 0.38) },
            },
          },
        ],
        styleOverrides: {
          root: {
            borderRadius: SHAPES.full,
            paddingInline: 24,
            minHeight: 40,
            transition: ease(['background-color', 'box-shadow', 'border-color', 'color']),
            '&.Mui-disabled': { color: alpha(m3.onSurface, 0.38) },
          },
          sizeSmall: { minHeight: 32, paddingInline: 14, ...type.labelMedium, fontSize: type.labelLarge.fontSize },
          sizeLarge: { minHeight: 48, paddingInline: 28 },
          contained: {
            '&:hover': { boxShadow: elevation[1] },
            '&.Mui-disabled': { backgroundColor: alpha(m3.onSurface, 0.12) },
          },
          outlined: {
            borderColor: m3.outline,
            '&:hover': { borderColor: m3.outline },
            '&.Mui-disabled': { borderColor: alpha(m3.onSurface, 0.12) },
          },
          text: { paddingInline: 12 },
          // `color="inherit"` + text — M3 "text button" ikkilamchi amal.
          textInherit: {
            color: m3.onSurfaceVariant,
            '&:hover': { color: m3.onSurface },
          },
          startIcon: { marginLeft: -4, '& > *:nth-of-type(1)': { fontSize: 18 } },
          endIcon: { marginRight: -4, '& > *:nth-of-type(1)': { fontSize: 18 } },
        },
      },

      MuiIconButton: {
        styleOverrides: {
          // Rangli tugmaning hover'i MUI'niki (o'z rangida) qoladi; neytralida —
          // M3 holat qatlami `onSurfaceVariant` dan.
          root: ({ ownerState }) => ({
            transition: ease(['background-color', 'color']),
            ...(!ownerState.color || ownerState.color === 'default' || ownerState.color === 'inherit'
              ? { '&:hover': { backgroundColor: layer(m3.onSurfaceVariant, 'hover') } }
              : {}),
          }),
          sizeSmall: { padding: 6 },
        },
      },

      // M3 FAB: "large" burchak (16), asosiy konteyner rangi, 3-daraja soya.
      MuiFab: {
        styleOverrides: {
          root: {
            borderRadius: SHAPES.lg,
            boxShadow: elevation[3],
            textTransform: 'none',
            ...type.labelLarge,
            '&:hover': { boxShadow: elevation[4] },
            '&:active': { boxShadow: elevation[3] },
          },
          primary: {
            backgroundColor: m3.primaryContainer,
            color: m3.onPrimaryContainer,
            '&:hover': { backgroundColor: mix(m3.primaryContainer, m3.onPrimaryContainer, STATE_LAYER.hover) },
          },
          extended: { height: 56, paddingInline: 20, gap: 8, borderRadius: SHAPES.lg },
        },
      },

      // M3 chip: "small" burchak (8), 32 px; holat chiplari (rangli `filled`)
      // TONAL konteynerda — to'yingan fon jadvalda ko'zni tortib olardi va
      // "Jarayonda" bilan "Chetlashtirilgan" bir xil og'irlikda ko'rinardi.
      MuiChip: {
        styleOverrides: {
          root: ({ ownerState }) => {
            const tone = ownerState.color && ownerState.color !== 'default' ? ownerState.color : null
            const tonal: Record<string, [string, string]> = {
              primary: [m3.primaryContainer, m3.onPrimaryContainer],
              secondary: [m3.secondaryContainer, m3.onSecondaryContainer],
              error: [m3.errorContainer, m3.onErrorContainer],
              warning: [m3.warningContainer, m3.onWarningContainer],
              success: [m3.successContainer, m3.onSuccessContainer],
              info: [m3.infoContainer, m3.onInfoContainer],
            }
            const base: CSSObject = {
              borderRadius: SHAPES.sm,
              height: 32,
              ...type.labelLarge,
              transition: ease(['background-color', 'border-color', 'color']),
            }
            if (ownerState.variant === 'outlined') {
              return {
                ...base,
                borderColor: tone ? alpha(colors[tone as 'error'].main, 0.5) : m3.outline,
                color: tone ? (isLight ? colors[tone as 'error'].dark : colors[tone as 'error'].light) : m3.onSurfaceVariant,
              }
            }
            if (tone && tonal[tone]) {
              const [bgColor, fg] = tonal[tone]
              return {
                ...base,
                backgroundColor: bgColor,
                color: fg,
                '& .MuiChip-icon, & .MuiChip-deleteIcon': { color: fg },
                '&.MuiChip-clickable:hover': { backgroundColor: mix(bgColor, fg, STATE_LAYER.hover) },
              }
            }
            return {
              ...base,
              backgroundColor: m3.surfaceContainerHigh,
              color: m3.onSurfaceVariant,
              '&.MuiChip-clickable:hover': { backgroundColor: mix(m3.surfaceContainerHigh, m3.onSurface, STATE_LAYER.hover) },
            }
          },
          sizeSmall: { height: 24, ...type.labelMedium },
          label: { paddingInline: 12 },
          labelSmall: { paddingInline: 8 },
          outlined: { borderWidth: 1 },
          icon: { fontSize: 18, marginLeft: 8 },
          iconSmall: { fontSize: 16, marginLeft: 6 },
          deleteIcon: { fontSize: 18 },
        },
      },

      MuiTextField: { defaultProps: { size: 'small', fullWidth: true } },
      MuiSelect: { defaultProps: { size: 'small' } },
      MuiFormControl: { defaultProps: { size: 'small' } },

      // M3 outlined text field: "extra small" burchak (4), kontur `outline`,
      // hover — `onSurface`, fokus — asosiy rang 2 px.
      MuiOutlinedInput: {
        styleOverrides: {
          root: {
            borderRadius: SHAPES.xs,
            backgroundColor: m3.surfaceContainerLowest,
            ...type.bodyMedium,
            '& .MuiOutlinedInput-notchedOutline': { borderColor: m3.outline, transition: ease(['border-color']) },
            '&:hover:not(.Mui-disabled):not(.Mui-focused) .MuiOutlinedInput-notchedOutline': { borderColor: m3.onSurface },
            '&.Mui-focused .MuiOutlinedInput-notchedOutline': { borderWidth: 2 },
            '&.Mui-disabled .MuiOutlinedInput-notchedOutline': { borderColor: alpha(m3.onSurface, 0.12) },
          },
        },
      },

      // M3 filled text field: eng baland konteyner, yuqori burchaklar 4,
      // pastda indikator chizig'i.
      MuiFilledInput: {
        styleOverrides: {
          root: {
            borderRadius: `${SHAPES.xs}px ${SHAPES.xs}px 0 0`,
            backgroundColor: m3.surfaceContainerHighest,
            '&:hover': { backgroundColor: mix(m3.surfaceContainerHighest, m3.onSurface, STATE_LAYER.hover) },
            '&.Mui-focused': { backgroundColor: m3.surfaceContainerHighest },
            '&::before': { borderBottomColor: m3.onSurfaceVariant },
          },
        },
      },

      MuiInputLabel: {
        styleOverrides: {
          root: { ...type.bodyMedium, color: m3.onSurfaceVariant },
          shrink: { fontWeight: 500 },
        },
      },

      MuiFormHelperText: {
        styleOverrides: { root: { ...type.bodySmall, marginLeft: 2, marginRight: 0, color: m3.onSurfaceVariant } },
      },

      MuiFormLabel: {
        styleOverrides: { root: { ...type.titleSmall, color: m3.onSurfaceVariant } },
      },

      MuiInputAdornment: {
        styleOverrides: { root: { color: m3.onSurfaceVariant } },
      },

      // --- Jadval (oddiy `Table`) — M3 ruhidagi ma'lumotlar jadvali ---
      MuiTableCell: {
        styleOverrides: {
          root: {
            borderColor: m3.outlineVariant,
            fontVariantNumeric: 'tabular-nums',
            ...type.bodyMedium,
            color: m3.onSurface,
          },
          head: {
            ...type.titleSmall,
            fontSize: type.labelLarge.fontSize,
            whiteSpace: 'nowrap',
            backgroundColor: m3.surfaceContainer,
            color: m3.onSurfaceVariant,
          },
          sizeSmall: { paddingBlock: 8, paddingInline: 16 },
          stickyHeader: { backgroundColor: m3.surfaceContainer },
        },
      },

      MuiTableRow: {
        styleOverrides: {
          root: {
            transition: ease(['background-color'], 120),
            '&.MuiTableRow-hover:hover': { backgroundColor: layer(m3.onSurface, 'hover') },
            '&.Mui-selected, &.Mui-selected:hover': { backgroundColor: m3.secondaryContainer },
            '&:last-child td': { borderBottom: 0 },
          },
        },
      },

      // M3 "plain tooltip": teskari sirt, "extra small" burchak. U menyu
      // yig'ilganda sahifa nomini va vazifasini aytadi — o'qilishi kerak.
      MuiTooltip: {
        defaultProps: { arrow: false, enterDelay: 400, enterNextDelay: 150 },
        styleOverrides: {
          tooltip: {
            ...type.bodySmall,
            paddingBlock: 6,
            paddingInline: 10,
            borderRadius: SHAPES.xs,
            maxWidth: 320,
            backgroundColor: m3.inverseSurface,
            color: m3.inverseOnSurface,
          },
        },
      },

      // M3 snackbar: teskari sirt, "extra small" burchak, amal — teskari asosiy rang.
      MuiSnackbarContent: {
        styleOverrides: {
          root: {
            ...type.bodyMedium,
            borderRadius: SHAPES.xs,
            backgroundColor: m3.inverseSurface,
            color: m3.inverseOnSurface,
            boxShadow: elevation[3],
            '& .MuiButton-root': { color: m3.inversePrimary },
          },
        },
      },

      // M3 tabs (primary): indikator 3 px, yumaloq tepa; nofaol — `onSurfaceVariant`.
      // Tab'lar DOIM suriladigan (`scrollable`): telefonda oxirgisi yarmidan
      // kesilib, qolganlari borligi sezilmasdi.
      MuiTabs: {
        defaultProps: { variant: 'scrollable', scrollButtons: 'auto', allowScrollButtonsMobile: true },
        styleOverrides: {
          root: { minHeight: 48 },
          indicator: { height: 3, borderRadius: '3px 3px 0 0' },
          scrollButtons: { '&.Mui-disabled': { opacity: 0.3 } },
        },
      },
      MuiTab: {
        styleOverrides: {
          root: {
            ...type.titleSmall,
            minHeight: 48,
            paddingInline: 16,
            textTransform: 'none',
            color: m3.onSurfaceVariant,
            transition: ease(['background-color', 'color']),
            '&:hover': { backgroundColor: layer(m3.onSurface, 'hover'), color: m3.onSurface },
            '&.Mui-selected': { color: colors.primary.main },
          },
        },
      },

      // M3 progress: trek konteyner rangida, 4 px.
      MuiLinearProgress: {
        styleOverrides: {
          root: { borderRadius: SHAPES.full, height: 4, backgroundColor: m3.surfaceContainerHighest },
          bar: { borderRadius: SHAPES.full },
        },
      },

      MuiSkeleton: {
        defaultProps: { animation: 'wave' },
        styleOverrides: { root: { backgroundColor: alpha(m3.onSurface, isLight ? 0.08 : 0.12) } },
      },

      // Ogohlantirish bloklari — M3 semantik konteynerlarida (tonal).
      MuiAlert: {
        styleOverrides: {
          root: { borderRadius: SHAPES.md, alignItems: 'center', ...type.bodyMedium },
          standardInfo: { backgroundColor: m3.infoContainer, color: m3.onInfoContainer, '& .MuiAlert-icon': { color: colors.info.main } },
          standardWarning: { backgroundColor: m3.warningContainer, color: m3.onWarningContainer, '& .MuiAlert-icon': { color: colors.warning.main } },
          standardError: { backgroundColor: m3.errorContainer, color: m3.onErrorContainer, '& .MuiAlert-icon': { color: colors.error.main } },
          standardSuccess: { backgroundColor: m3.successContainer, color: m3.onSuccessContainer, '& .MuiAlert-icon': { color: colors.success.main } },
          outlined: { backgroundColor: m3.surfaceContainerLowest },
          message: { paddingBlock: 10 },
        },
      },

      MuiAlertTitle: {
        styleOverrides: { root: { ...type.titleSmall, marginBottom: 2 } },
      },

      // M3 dialog: "extra large" burchak (28), sirt "high", 3-daraja soya.
      MuiDialog: {
        styleOverrides: {
          paper: ({ theme: t }) => ({
            borderRadius: SHAPES.xl,
            backgroundImage: 'none',
            backgroundColor: m3.surfaceContainerHigh,
            boxShadow: elevation[3],
            // Telefonda chetlar 16 px (standart 32): 390 px ekranda ikki
            // ustunli forma maydonlari o'qib bo'lmas darajada torayardi.
            // `:not(fullScreen)` SHART: media so'rovdagi qoida CSS'da
            // `paperFullScreen` dan keyin keladi va uni bosib ketardi.
            [t.breakpoints.down('sm')]: {
              '&:not(.MuiDialog-paperFullScreen)': {
                margin: 16,
                width: 'calc(100% - 32px)',
                maxHeight: 'calc(100% - 32px)',
                borderRadius: 24,
              },
            },
          }),
          // To'liq ekranli dialog (telefonda formalar) — burchaksiz.
          paperFullScreen: { borderRadius: 0, margin: 0, width: '100%', maxHeight: '100%' },
        },
      },

      MuiDialogTitle: {
        styleOverrides: {
          root: { ...type.headlineSmall, paddingTop: 24, paddingBottom: 12, paddingInline: 24 },
        },
      },

      MuiDialogContent: {
        styleOverrides: { root: { paddingInline: 24, color: m3.onSurfaceVariant } },
      },

      MuiDialogContentText: {
        styleOverrides: { root: { ...type.bodyMedium, color: m3.onSurfaceVariant } },
      },

      MuiDialogActions: {
        styleOverrides: { root: { paddingInline: 24, paddingBottom: 20, paddingTop: 12, gap: 8, '& > :not(style) ~ :not(style)': { marginLeft: 0 } } },
      },

      // M3 scrim — 32% qora. Ko'rinmas fon (menyu, popover) tegilmaydi.
      MuiBackdrop: {
        styleOverrides: {
          root: { '&:not(.MuiBackdrop-invisible)': { backgroundColor: alpha(m3.scrim, isLight ? 0.32 : 0.5) } },
        },
      },

      MuiListItemButton: {
        styleOverrides: {
          root: {
            borderRadius: SHAPES.md,
            transition: ease(['background-color', 'color']),
            '&.Mui-selected': { backgroundColor: m3.secondaryContainer, color: m3.onSecondaryContainer },
            '&.Mui-selected:hover': { backgroundColor: mix(m3.secondaryContainer, m3.onSecondaryContainer, STATE_LAYER.hover) },
          },
        },
      },

      MuiListItemIcon: {
        styleOverrides: { root: { color: m3.onSurfaceVariant, minWidth: 36 } },
      },

      MuiListItemText: {
        styleOverrides: {
          primary: type.bodyLarge,
          secondary: { ...type.bodyMedium, color: m3.onSurfaceVariant },
        },
      },

      MuiListSubheader: {
        styleOverrides: {
          root: { ...type.titleSmall, color: m3.onSurfaceVariant, backgroundColor: 'transparent', lineHeight: '36px' },
        },
      },

      MuiPaginationItem: {
        styleOverrides: {
          root: {
            borderRadius: SHAPES.full,
            ...type.labelLarge,
            '&.Mui-selected, &.Mui-selected:hover': {
              backgroundColor: m3.secondaryContainer,
              color: m3.onSecondaryContainer,
            },
          },
        },
      },

      // M3 avatar: asosiy konteyner rangi (standart kulrang emas).
      MuiAvatar: {
        styleOverrides: {
          root: { ...type.titleMedium },
          colorDefault: { backgroundColor: m3.primaryContainer, color: m3.onPrimaryContainer },
        },
      },

      MuiBadge: {
        // `standard` — `badge` emas: u `dot` variantini ham 16 px qilardi.
        styleOverrides: { standard: { ...type.labelSmall, minWidth: 16, height: 16, paddingInline: 4 } },
      },

      // DataGrid — paneldagi asosiy element, uslubi temada (har jadvalda
      // alohida emas). M3 da ma'lumotlar jadvali yo'q, shuning uchun M3
      // tokenlari bilan: sarlavha `surfaceContainer` da "title small",
      // vertikal chiziqlar yo'q, hover — holat qatlami, tanlangan qator —
      // `secondaryContainer`, klaviatura fokusi — aniq halqa.
      MuiDataGrid: {
        styleOverrides: {
          root: {
            '--DataGrid-containerBackground': m3.surfaceContainer,
            '--DataGrid-rowBorderColor': m3.outlineVariant,
            '--DataGrid-pinnedBackground': m3.surfaceContainerLowest,
            border: 0,
            borderRadius: 0,
            color: m3.onSurface,
            fontVariantNumeric: 'tabular-nums',
            ...type.bodyMedium,
            '& .MuiDataGrid-columnHeader': {
              backgroundColor: m3.surfaceContainer,
              '&:focus, &:focus-within': { outline: 'none' },
              '&:focus-visible': { outline: `2px solid ${colors.primary.main}`, outlineOffset: -2 },
            },
            '& .MuiDataGrid-columnHeaderTitle': {
              ...type.titleSmall,
              fontSize: type.labelLarge.fontSize,
              color: m3.onSurfaceVariant,
            },
            '& .MuiDataGrid-columnHeader--sorted .MuiDataGrid-columnHeaderTitle': { color: m3.onSurface },
            '& .MuiDataGrid-sortIcon': { color: colors.primary.main },
            // Ustun ajratgichi faqat sarlavha ustida (o'lcham o'zgartirish
            // uchun) — M3 jadvalida vertikal chiziq yo'q.
            '& .MuiDataGrid-columnSeparator': { color: m3.outlineVariant, opacity: 0, transition: ease(['opacity']) },
            '& .MuiDataGrid-columnHeader:hover .MuiDataGrid-columnSeparator': { opacity: 1 },
            '& .MuiDataGrid-cell': {
              '&:focus, &:focus-within': { outline: 'none' },
              '&:focus-visible': { outline: `2px solid ${colors.primary.main}`, outlineOffset: -2 },
            },
            '& .MuiDataGrid-row': { transition: ease(['background-color'], 120) },
            '& .MuiDataGrid-row:hover': { backgroundColor: layer(m3.onSurface, 'hover') },
            '& .MuiDataGrid-row.Mui-selected': {
              backgroundColor: m3.secondaryContainer,
              '&:hover': { backgroundColor: mix(m3.secondaryContainer, m3.onSecondaryContainer, STATE_LAYER.hover) },
            },
            '& .MuiDataGrid-checkboxInput': { color: m3.onSurfaceVariant },
            '& .MuiDataGrid-overlay': { backgroundColor: 'transparent' },
          },
        },
      },

      // --- M3 segmented buttons ---
      //
      // Yaxlit kapsula, tanlangan segment `secondaryContainer`. MUI
      // standarti to'rtburchak va deyarli ko'rinmaydigan tanlov beradi.
      // Tor ekranda guruh SIQILMAYDI, suriladi: siqilganda "Barchasi · 1"
      // ikki qatorga bo'linib, segmentlar har xil balandlikda chiqardi.
      MuiToggleButtonGroup: {
        styleOverrides: {
          root: {
            borderRadius: SHAPES.full,
            border: `1px solid ${m3.outline}`,
            overflow: 'hidden',
            maxWidth: '100%',
            // Flex bolasi sifatida `min-width: auto` guruhni mazmunidan
            // tor bo'lishiga qo'ymaydi va u butun sahifani gorizontal surardi.
            minWidth: 0,
            overflowX: 'auto',
            scrollbarWidth: 'none',
            '&::-webkit-scrollbar': { display: 'none' },
          },
          // Chegara GURUHDA, tugmalarda emas: `overflow: hidden` kapsula
          // chetini qirqadi va tugmaning o'z chegarasi kesilib qolardi.
          grouped: {
            border: 0,
            borderRadius: 0,
            '&:not(:first-of-type)': { borderLeft: `1px solid ${m3.outline}`, marginLeft: 0 },
          },
        },
      },

      MuiToggleButton: {
        styleOverrides: {
          root: {
            ...type.labelLarge,
            textTransform: 'none',
            minHeight: 40,
            paddingInline: 16,
            whiteSpace: 'nowrap',
            flexShrink: 0,
            color: m3.onSurface,
            transition: ease(['background-color', 'color']),
            '&:hover': { backgroundColor: layer(m3.onSurface, 'hover') },
            '&.Mui-selected': {
              backgroundColor: m3.secondaryContainer,
              color: m3.onSecondaryContainer,
              '&:hover': { backgroundColor: mix(m3.secondaryContainer, m3.onSecondaryContainer, STATE_LAYER.hover) },
            },
          },
          sizeSmall: { minHeight: 32, paddingBlock: 4, paddingInline: 12, fontSize: type.labelLarge.fontSize },
        },
      },

      MuiAutocomplete: {
        defaultProps: { size: 'small' },
        styleOverrides: {
          paper: {
            borderRadius: SHAPES.xs,
            border: isLight ? 'none' : `1px solid ${m3.outlineVariant}`,
            boxShadow: elevation[2],
            backgroundImage: 'none',
            backgroundColor: m3.surfaceContainer,
          },
          listbox: { padding: 4 },
          option: {
            ...type.bodyMedium,
            borderRadius: SHAPES.xs,
            minHeight: 40,
            '&[aria-selected="true"]': { backgroundColor: m3.secondaryContainer },
            '&[aria-selected="true"].Mui-focused': { backgroundColor: mix(m3.secondaryContainer, m3.onSecondaryContainer, STATE_LAYER.hover) },
          },
          groupLabel: { ...type.labelMedium, color: m3.onSurfaceVariant, backgroundColor: m3.surfaceContainer, lineHeight: '32px' },
          tag: { margin: 2 },
        },
      },

      // --- M3 switch: 52x32 trek, o'chiqda 16 px kontur ichidagi tutqich,
      // yoqilganda 24 px. MUI standarti (M2) jadvalda holat indikatori
      // sifatida noaniq o'qilardi: o'chiq trek deyarli ko'rinmasdi.
      MuiSwitch: {
        styleOverrides: {
          root: ({ ownerState }) => {
            const small = ownerState.size === 'small'
            return {
              width: small ? 40 : 52,
              height: small ? 24 : 32,
              padding: 0,
              overflow: 'visible',
              margin: small ? 4 : 6,
              '& .MuiSwitch-switchBase': {
                padding: small ? 3 : 4,
                top: 0,
                left: 0,
                color: m3.outline,
                transitionTimingFunction: MOTION.easing,
                '&:hover': { backgroundColor: layer(m3.onSurface, 'hover') },
                '&.Mui-checked': {
                  transform: `translateX(${small ? 16 : 20}px)`,
                  color: m3.onPrimary,
                  '& + .MuiSwitch-track': { opacity: 1, backgroundColor: colors.primary.main, borderColor: colors.primary.main },
                  '& .MuiSwitch-thumb': { transform: 'scale(1)' },
                  '&:hover': { backgroundColor: layer(colors.primary.main, 'hover') },
                },
                '&.Mui-disabled': {
                  color: alpha(m3.onSurface, 0.38),
                  '& + .MuiSwitch-track': { opacity: 0.12 },
                  '&.Mui-checked': { color: m3.surface, '& + .MuiSwitch-track': { opacity: 0.12, backgroundColor: m3.onSurface, borderColor: 'transparent' } },
                },
              },
              '& .MuiSwitch-thumb': {
                width: small ? 18 : 24,
                height: small ? 18 : 24,
                boxShadow: 'none',
                transform: 'scale(0.667)',
                transition: `transform ${MOTION.fast}ms ${MOTION.easing}`,
              },
              '&:active .MuiSwitch-switchBase:not(.Mui-disabled) .MuiSwitch-thumb': { transform: 'scale(1.15)' },
              '& .MuiSwitch-track': {
                borderRadius: SHAPES.full,
                opacity: 1,
                backgroundColor: m3.surfaceContainerHighest,
                border: `2px solid ${m3.outline}`,
                boxSizing: 'border-box',
              },
            }
          },
        },
      },

      MuiCheckbox: {
        styleOverrides: {
          root: {
            color: m3.onSurfaceVariant,
            '&:hover': { backgroundColor: layer(m3.onSurface, 'hover') },
          },
        },
      },

      MuiRadio: {
        styleOverrides: { root: { color: m3.onSurfaceVariant } },
      },

      // M3 menyu: "extra small" burchak, `surfaceContainer`, 2-daraja soya.
      // Tungi rejimda soya ko'rinmaydi — o'rniga ingichka kontur.
      MuiMenu: {
        styleOverrides: {
          paper: {
            borderRadius: SHAPES.xs,
            border: isLight ? 'none' : `1px solid ${m3.outlineVariant}`,
            backgroundImage: 'none',
            backgroundColor: m3.surfaceContainer,
            boxShadow: elevation[2],
          },
          list: { padding: 4 },
        },
      },

      MuiPopover: {
        styleOverrides: { paper: { backgroundImage: 'none' } },
      },

      MuiMenuItem: {
        styleOverrides: {
          root: {
            ...type.bodyMedium,
            borderRadius: SHAPES.xs,
            minHeight: 40,
            paddingInline: 12,
            '&:hover': { backgroundColor: layer(m3.onSurface, 'hover') },
            '&.Mui-selected': { backgroundColor: m3.secondaryContainer, color: m3.onSecondaryContainer },
            '&.Mui-selected:hover, &.Mui-selected.Mui-focusVisible': {
              backgroundColor: mix(m3.secondaryContainer, m3.onSecondaryContainer, STATE_LAYER.hover),
            },
          },
        },
      },

      MuiDrawer: {
        styleOverrides: { paper: { backgroundImage: 'none', borderColor: m3.outlineVariant } },
      },

      // M3 top app bar: sirt rangida, soyasiz (skrollda konteyner rangiga o'tadi).
      MuiAppBar: {
        defaultProps: { elevation: 0, color: 'inherit' },
        styleOverrides: { root: { backgroundImage: 'none', backgroundColor: m3.surface, color: m3.onSurface } },
      },

      MuiDivider: {
        styleOverrides: { root: { borderColor: m3.outlineVariant } },
      },

      MuiAccordion: {
        defaultProps: { disableGutters: true, elevation: 0 },
        styleOverrides: {
          root: {
            borderRadius: SHAPES.md,
            border: `1px solid ${m3.outlineVariant}`,
            backgroundColor: m3.surfaceContainerLowest,
            '&::before': { display: 'none' },
            '& + &': { marginTop: 8 },
          },
        },
      },
    },
  })

  // Grafiklar va jadval uchun qo'shimcha tokenlar.
  theme.chart = {
    colors: CHART_COLORS[mode],
    risk: RISK_SCALE[mode],
    grid: alpha(theme.palette.text.secondary, 0.16),
    axis: theme.palette.text.secondary,
  }
  theme.density = { ...densityConfig, key: densityKey }
  theme.motion = MOTION
  theme.sidebar = SIDEBAR
  theme.shapes = SHAPES
  theme.stateLayer = STATE_LAYER

  return theme
}

/**
 * M3 soya darajalari (elevation 0–5), MUI'ning 25 bosqichiga bog'langan.
 *
 * MUI komponentlari o'z indeksini ishlatadi (karta 1, menyu 8, snackbar
 * 6, modal menyu 16, dialog 24) — ular M3 darajasiga xarita orqali
 * tushadi: menyu — 2, dialog/snackbar — 3, modal menyu — 1. Soya
 * yumshoq va sxema rangida: elevation asosan rang bilan beriladi.
 */
function buildElevation(isLight: boolean): string[] {
  const key = isLight ? 'rgba(18, 38, 30, 0.14)' : 'rgba(0, 0, 0, 0.45)'
  const ambient = isLight ? 'rgba(18, 38, 30, 0.08)' : 'rgba(0, 0, 0, 0.3)'
  return [
    'none',
    `0px 1px 2px ${key}, 0px 1px 3px 1px ${ambient}`,
    `0px 1px 2px ${key}, 0px 2px 6px 2px ${ambient}`,
    `0px 1px 3px ${key}, 0px 4px 8px 3px ${ambient}`,
    `0px 2px 3px ${key}, 0px 6px 10px 4px ${ambient}`,
    `0px 4px 4px ${key}, 0px 8px 12px 6px ${ambient}`,
  ]
}

function buildShadows(level: string[]): Shadows {
  const toM3 = (index: number): number => {
    if (index === 0) return 0
    if (index === 1) return 1
    if (index <= 4 || index === 8) return 2
    if (index === 16) return 1
    if (index <= 12 || index === 24) return 3
    return 4
  }
  // MUI 25 elementli kortej kutadi.
  return Array.from({ length: 25 }, (_, index) => level[toM3(index)]) as Shadows
}

// --------------------------------------------------------------------------
// Domen yorliqlari va rang xaritalari
// --------------------------------------------------------------------------
/** `theme.palette[...]` dagi to'liq rang guruhlari (`main`/`light`/`dark`). */
export type PaletteColorKey = 'primary' | 'secondary' | 'error' | 'warning' | 'info' | 'success'

/** MUI `Chip`/`Alert` rang nomlari. */
export type StatusTone = 'default' | 'primary' | 'secondary' | 'info' | 'success' | 'warning' | 'error'

export const STATUS_COLOR: Record<string, StatusTone> = {
  pending: 'default',
  face_check: 'info',
  ready: 'info',
  in_progress: 'success',
  finished: 'default',
  terminated: 'error',
  technical_problem: 'warning',
  expired: 'default',
}

export const STATUS_LABEL: Record<string, string> = {
  pending: 'Kutilmoqda',
  face_check: 'Yuz tekshiruvi',
  ready: 'Tayyor',
  in_progress: 'Jarayonda',
  finished: 'Tugatilgan',
  terminated: 'Chetlashtirilgan',
  technical_problem: 'Texnik muammo',
  expired: 'Muddati tugagan',
}

export const SEVERITY_LABEL: Record<number, string> = {
  0: 'Ma’lumot', 1: 'Past', 2: 'O‘rta', 3: 'Yuqori', 4: 'Kritik',
}

export const SEVERITY_COLOR: Record<number, StatusTone> = {
  0: 'default', 1: 'info', 2: 'warning', 3: 'error', 4: 'error',
}

/** Xavf balli (0–100) -> MUI rang nomi. */
export const riskColor = (score: number): 'error' | 'warning' | 'info' | 'success' => {
  if (score >= 70) return 'error'
  if (score >= 40) return 'warning'
  if (score >= 15) return 'info'
  return 'success'
}

/** Xavf balli -> aniq HEX (grafiklar uchun). */
export const riskHex = (theme: Theme, score: number): string => {
  const scale = theme.chart.risk
  if (score >= 80) return scale[4]
  if (score >= 60) return scale[3]
  if (score >= 40) return scale[2]
  if (score >= 20) return scale[1]
  return scale[0]
}
