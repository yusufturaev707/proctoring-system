import type { ReactNode } from 'react'
import { useLocation } from 'react-router-dom'
import { Box, Stack, Tooltip, Typography } from '@mui/material'
import InfoIcon from '@mui/icons-material/InfoOutlined'
import ChevronIcon from '@mui/icons-material/ChevronRightRounded'

import { findNavEntry } from '../layout/navigation'

/**
 * Sahifa sarlavhasi (M3: "headline small" + yo'l satri).
 *
 * YUQORIDA — BO'LIM NOMI (`Infratuzilma › Kameralar`). Yuqori sarlavha
 * olib tashlangach bu yagona "men qayerdaman?" belgisi: yon panel
 * yig'ilgan bo'lsa, faol ikonka o'zi bo'limni aytmaydi. Qiymat menyu
 * tuzilishidan olinadi (`findNavEntry`) — sahifalar uni qo'lda
 * uzatmaydi va menyu qayta guruhlanganda ular ajralib ketmaydi.
 *
 * "i" BELGISI — menyudagi tavsif ("bu sahifa NIMA UCHUN"). Sahifaning
 * o'z `subtitle` i boshqa savolga javob beradi va ko'pincha texnik
 * qoidani aytadi, shuning uchun ular birlashtirilmaydi.
 *
 * Telefonda (< 600) amallar sarlavha OSTIDA va o'raladi; sarlavha bir
 * bosqich kichik ("title large") — tepada app bar ham sahifa nomini aytadi.
 */
export interface PageHeaderProps {
  title: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
}

export default function PageHeader({ title, subtitle, actions }: PageHeaderProps) {
  const location = useLocation()
  const entry = findNavEntry(location.pathname)
  // Tafsilot sahifasida (`/sessions/42`) ota sahifa nomi ham ko'rinadi.
  const nested = entry && entry.item.path !== location.pathname && entry.item.label !== title

  return (
    <Stack
      direction={{ xs: 'column', md: 'row' }}
      justifyContent="space-between"
      alignItems={{ xs: 'stretch', md: 'flex-end' }}
      spacing={{ xs: 1.5, md: 2 }}
      sx={{ mb: { xs: 2, sm: 3 } }}
    >
      <Box sx={{ minWidth: 0 }}>
        {entry && (
          <Stack
            direction="row"
            alignItems="center"
            spacing={0.25}
            sx={{ mb: 0.5, color: 'text.secondary', display: { xs: nested ? 'flex' : 'none', sm: 'flex' } }}
            aria-label="Joylashuv"
          >
            <Typography variant="labelMedium" component="span">{entry.section}</Typography>
            {nested && (
              <>
                <ChevronIcon sx={{ fontSize: 16 }} />
                <Typography variant="labelMedium" component="span">{entry.item.label}</Typography>
              </>
            )}
          </Stack>
        )}

        <Stack direction="row" alignItems="center" spacing={0.75} sx={{ minWidth: 0 }}>
          <Typography
            variant="headlineSmall"
            component="h1"
            sx={{
              typography: { xs: 'titleLarge', sm: 'headlineSmall' },
              overflowWrap: 'anywhere',
            }}
          >
            {title}
          </Typography>
          {entry?.item.description && !nested && (
            <Tooltip title={entry.item.description} placement="bottom-start">
              <InfoIcon
                tabIndex={0}
                aria-label={entry.item.description}
                sx={{ fontSize: 20, color: 'text.disabled', cursor: 'help', flexShrink: 0, '&:hover': { color: 'text.secondary' } }}
              />
            </Tooltip>
          )}
        </Stack>

        {subtitle && (
          <Typography variant="bodyMedium" color="text.secondary" sx={{ mt: 0.5, maxWidth: 860 }}>
            {subtitle}
          </Typography>
        )}
      </Box>

      {actions && (
        <Stack
          direction="row"
          spacing={1}
          alignItems="center"
          flexWrap="wrap"
          useFlexGap
          // `minWidth: 0` — telefonda segmentli guruh sarlavha kengligidan
          // oshmasin va o'z ichida surilsin (tema: `MuiToggleButtonGroup`).
          sx={{ flexShrink: 0, minWidth: 0, maxWidth: '100%', rowGap: 1 }}
        >
          {actions}
        </Stack>
      )}
    </Stack>
  )
}
