/** Tema tokenlari turlari (`theme/index.ts` hisoblaydi, `mui.d.ts` e'lon qiladi). */

/**
 * Material 3 rang rollari — `theme.palette.m3`.
 *
 * To'liq ro'yxat (M3 "color roles"): asosiy/ikkilamchi/uchlamchi juftliklar,
 * semantik konteynerlar, sirt darajalari, teskari sirt, kontur va scrim.
 * `sx` da satr bilan ishlatiladi: `bgcolor: 'm3.secondaryContainer'`.
 */
export interface M3Roles {
  primary: string
  onPrimary: string
  primaryContainer: string
  onPrimaryContainer: string
  inversePrimary: string

  secondary: string
  onSecondary: string
  secondaryContainer: string
  onSecondaryContainer: string

  tertiary: string
  onTertiary: string
  tertiaryContainer: string
  onTertiaryContainer: string

  error: string
  onError: string
  errorContainer: string
  onErrorContainer: string
  // M3 da yo'q, lekin panelga kerak: holat chiplari va ogohlantirish bloklari
  // bir xil "konteyner" qoidasida bo'lsin (ilgari har joyda `alpha(...)`).
  warningContainer: string
  onWarningContainer: string
  successContainer: string
  onSuccessContainer: string
  infoContainer: string
  onInfoContainer: string

  surface: string
  surfaceDim: string
  surfaceBright: string
  surfaceContainerLowest: string
  surfaceContainerLow: string
  surfaceContainer: string
  surfaceContainerHigh: string
  surfaceContainerHighest: string
  onSurface: string
  onSurfaceVariant: string
  surfaceTint: string

  inverseSurface: string
  inverseOnSurface: string

  outline: string
  outlineVariant: string
  scrim: string
}

/**
 * M3 shakl shkalasi (burchak radiusi, px).
 *
 * `theme.shape.borderRadius` (12) `sx` dagi SON radiusni ko'paytiradi —
 * aniq qiymat uchun shu tokenlardan satr (`${shapes.xs}px`) ishlating.
 */
export interface ShapeTokens {
  none: number
  /** Matn maydoni, menyu, tooltip, snackbar. */
  xs: number
  /** Chip, kichik konteyner. */
  sm: number
  /** Karta, kichik dialog bloki. */
  md: number
  /** FAB, navigatsiya paneli, yon varaq. */
  lg: number
  /** Dialog, pastki varaq. */
  xl: number
  /** Tugma, qidiruv satri, faol indikator. */
  full: number
}

/** M3 holat qatlamlari (state layers) — kontent rangining shaffofligi. */
export interface StateLayerTokens {
  hover: number
  focus: number
  pressed: number
  dragged: number
}

export interface SurfaceColors {
  subtle: string
  raised: string
  sunken: string
}

export interface ChartTokens {
  colors: string[]
  risk: string[]
  grid: string
  axis: string
}

export interface DensityTokens {
  spacing: number
  rowHeight: number
  headerHeight: number
  fontScale: number
  key: 'comfortable' | 'compact'
}

export interface MotionTokens {
  fast: number
  base: number
  slow: number
  easing: string
  /** M3 "emphasized decelerate" — kirish animatsiyasi. */
  emphasized: string
}

export interface SidebarTokens {
  expanded: number
  rail: number
}
