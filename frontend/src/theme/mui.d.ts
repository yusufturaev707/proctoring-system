/**
 * MUI temasini kengaytirish — `theme/index.ts` qo'shadigan tokenlar.
 *
 * `palette.m3` (Material 3 rollari) `sx` da `bgcolor: 'm3.surfaceContainerLow'`
 * kabi satr bilan ham ishlatiladi; bu yerda e'lon qilinmasa
 * `theme.palette.m3.*` ga to'g'ridan-to'g'ri murojaat kompilyatsiya
 * xatosi bo'lardi. DataGrid ham tema orqali sozlanadi
 * (`components.MuiDataGrid`) — uning kengaytmasi alohida import.
 *
 * M3 tipografiya shkalasi `Typography` variantlari sifatida ham bor:
 * `<Typography variant="titleMedium">`. Eski variantlar (`h5`, `body2`...)
 * shu shkalaning mos bosqichiga bog'langan (`theme/index.ts`).
 */
import type { CSSProperties } from 'react'
import '@mui/material/styles'
import '@mui/material/Typography'
import '@mui/material/Button'
import type {} from '@mui/x-data-grid/themeAugmentation'
// Kengaytma YANGI nom e'lon qila olmaydi (faqat mavjud interfeysni
// to'ldiradi) — token turlari oddiy modulda.
import type {
  ChartTokens, DensityTokens, M3Roles, MotionTokens, ShapeTokens, SidebarTokens,
  StateLayerTokens, SurfaceColors,
} from './tokens'

type M3TypeScale = {
  displayLarge: CSSProperties
  displayMedium: CSSProperties
  displaySmall: CSSProperties
  headlineLarge: CSSProperties
  headlineMedium: CSSProperties
  headlineSmall: CSSProperties
  titleLarge: CSSProperties
  titleMedium: CSSProperties
  titleSmall: CSSProperties
  bodyLarge: CSSProperties
  bodyMedium: CSSProperties
  bodySmall: CSSProperties
  labelLarge: CSSProperties
  labelMedium: CSSProperties
  labelSmall: CSSProperties
}

declare module '@mui/material/styles' {
  interface Palette {
    m3: M3Roles
    surface: SurfaceColors
  }

  interface PaletteOptions {
    m3?: M3Roles
    surface?: SurfaceColors
  }

  interface Theme {
    chart: ChartTokens
    density: DensityTokens
    motion: MotionTokens
    sidebar: SidebarTokens
    shapes: ShapeTokens
    stateLayer: StateLayerTokens
  }

  // eslint-disable-next-line @typescript-eslint/no-empty-object-type
  interface TypographyVariants extends M3TypeScale {}
  // eslint-disable-next-line @typescript-eslint/no-empty-object-type
  interface TypographyVariantsOptions extends Partial<M3TypeScale> {}
}

// M3 "filled tonal" tugma: `<Button variant="tonal">` — ikkilamchi muhim amal.
declare module '@mui/material/Button' {
  interface ButtonPropsVariantOverrides {
    tonal: true
  }
}

declare module '@mui/material/Typography' {
  interface TypographyPropsVariantOverrides {
    displayLarge: true
    displayMedium: true
    displaySmall: true
    headlineLarge: true
    headlineMedium: true
    headlineSmall: true
    titleLarge: true
    titleMedium: true
    titleSmall: true
    bodyLarge: true
    bodyMedium: true
    bodySmall: true
    labelLarge: true
    labelMedium: true
    labelSmall: true
  }
}
