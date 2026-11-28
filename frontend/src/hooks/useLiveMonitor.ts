import { useCallback, useEffect, useRef, useState } from 'react'
import { tokens } from '../api/client'
import { auth, sessions as sessionsApi } from '../api/endpoints'
import type { ApiRecord, Id } from '../types/api'

export interface LiveMonitorOptions {
  // Faqat binolar: server hodisani bino guruhiga yuboradi (viloyat
  // guruhi yo'q) — viloyat tanlansa sahifa uni binolar ro'yxatiga aylantiradi.
  zones?: Id[]
  enabled?: boolean
  maxEvents?: number
}

// STANDART — SAHIFANING O'Z MANZILI (`/ws/` ni production'da nginx, dev'da
// Vite proxy uzatadi). Ilgari `ws://<host>:8001` edi: HTTPS sahifada brauzer
// shifrlanmagan `ws://` ni bloklaydi (mixed content) va jonli kuzatuv
// production'da umuman ulanmasdi, 8001-port esa tashqariga ochiq bo'lishi
// kerak bo'lib qolardi. Boshqa host kerak bo'lsa — `VITE_WS_URL`.
export const WS_URL =
  import.meta.env.VITE_WS_URL ||
  `${window.location.protocol === 'https:' ? 'wss' : 'ws'}://${window.location.host}`

// Backend `consumers.py` dagi yopilish kodlari.
export const CLOSE_UNAUTHORIZED = 4401
export const CLOSE_FORBIDDEN = 4403

// Yangi access token ochiq ulanishga shu oraliqda tekshirib yuboriladi.
// Server muddatdan keyin 120 s kutadi (`consumers.TOKEN_GRACE_S`), token
// esa 10 s lik so'rovning 401 javobida yangilanadi — zaxira yetarli.
const TOKEN_CHECK_MS = 5000
// To'ldirish oynasi uzilish lahzasidan shuncha OLDIN boshlanadi: uzilishni
// brauzer kechroq sezadi. Takrorlar kalit bo'yicha tashlanadi.
const BACKFILL_MARGIN_MS = 15000
// Ikkinchi to'ldirish: o'rta jiddiylikdagi hodisa bazaga Redis oqimi orqali
// ~5 s da yetadi (`flush_event_buffer`), kritiklari esa darhol.
const BACKFILL_SECOND_PASS_MS = 8000

/** Server vaqti -> ms. Mikrosoniyalar kesiladi (ba'zi brauzerlar 6 xonani o'qimaydi). */
function toMs(value: unknown): number {
  if (typeof value !== 'string') return NaN
  return Date.parse(value.replace(/(\.\d{3})\d+/, '$1'))
}

/** WebSocket va to'ldirishdan kelgan BIR hodisa bir xil kalit beradi. */
function eventKey(event: ApiRecord): string {
  return `${event.session_id}|${event.event_type}|${toMs(event.occurred_at)}`
}

/**
 * Proktor dashboard'i uchun WebSocket ulanishi.
 *
 * Muhim detallar:
 *  - Avtomatik qayta ulanish EXPONENTIAL backoff bilan. Server qayta ishga
 *    tushganda 500 ta dashboard bir vaqtda urilsa, u yana yiqiladi.
 *  - Hodisalar buferi cheklangan (200 ta). Cheksiz massiv soatlab ochiq
 *    turgan brauzerda xotirani yeb qo'yadi.
 *  - Token query parametrida — brauzer WebSocket API'si header qo'shishga
 *    imkon bermaydi.
 *  - "Ulangan" = OBUNA TASDIQLANGAN (`subscribed`), socket ochilgani emas.
 *    Server obunada yiqilsa socket ochilib darhol yopiladi; ilgari
 *    panel shu oraliqda "ulangan" ko'rsatar va backoff har ochilishda
 *    nolga tushib, 1 soniyali cheksiz siklga aylanardi.
 *  - TOKEN QAYTA ULANMASDAN YANGILANADI: interceptor yangi access token
 *    olgach u ochiq ulanishga `{"action": "auth"}` bilan yuboriladi. Ilgari
 *    ulanish token muddatida (30 daq) uzilib, shu oraliqdagi hodisalar
 *    lentadan yo'qolardi. O'zimiz refresh QILMAYMIZ: interceptor bilan
 *    bir vaqtdagi ikkinchi refresh (rotatsiya + blacklist) xodimni chiqarib
 *    yuborardi.
 *  - UZILISHDAN KEYIN LENTA TO'LDIRILADI (`sessions/live-events/`): channel
 *    layer xabarni saqlamaydi, ya'ni tarmoq/server uzilishi yoki fondagi
 *    tab paytidagi hodisalar (banner ham) aks holda hech qachon chiqmasdi.
 *    Oyna server soatida (`subscribed.server_time`), ikki bosqichda.
 *  - 4401 (token eskirgan) — avval token yangilanadi: eski token bilan
 *    qayta urinish hech qachon o'tmaydi. 4403 — qayta urinilmaydi.
 */
export function useLiveMonitor({ zones = [], enabled = true, maxEvents = 200 }: LiveMonitorOptions = {}) {
  const [connected, setConnected] = useState(false)
  const [events, setEvents] = useState<ApiRecord[]>([])
  const [updates, setUpdates] = useState<Record<string, ApiRecord>>({})

  const socketRef = useRef<WebSocket | null>(null)
  const retryRef = useRef(0)
  const timerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const backfillTimerRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const subscriptionRef = useRef({ zones })
  const disposedRef = useRef(false)
  // Ochiq ulanish qaysi token bilan autentifikatsiyadan o'tgan.
  const sentTokenRef = useRef<string | null>(null)
  // Server soati - brauzer soati (ms); `subscribed` da yangilanadi.
  const clockOffsetRef = useRef(0)
  const subscribedRef = useRef(false)
  // Obunali ulanish uzilgan lahza (SERVER soatida, ms); to'ldirilgach `null`.
  const lostAtRef = useRef<number | null>(null)

  subscriptionRef.current = { zones }

  const mergeEvents = useCallback((items: ApiRecord[]) => {
    if (!items.length) return
    setEvents((prev) => {
      const seen = new Set(prev.map(eventKey))
      const now = Date.now()
      const fresh = items
        .filter((item) => !seen.has(eventKey(item)))
        // `receivedAt` — HOZIR: proktor bu hodisani hali ko'rmagan, ya'ni
        // u avval «ko'rildi» deb belgilangan bannerni ham qayta ochishi kerak.
        .map((item): ApiRecord => ({ ...item, receivedAt: now }))
      if (!fresh.length) return prev
      return [...fresh, ...prev]
        .sort((a, b) => (toMs(b.occurred_at) || 0) - (toMs(a.occurred_at) || 0))
        .slice(0, maxEvents)
    })
  }, [maxEvents])

  const backfill = useCallback(async (since: string, zoneIds: Id[]) => {
    if (!zoneIds.length) return
    try {
      const data = await sessionsApi.liveEvents({ zones: zoneIds.join(','), since })
      if (!disposedRef.current) mergeEvents(data?.results || [])
    } catch {
      // Lenta to'ldirilmadi — hodisalar bazada (sessiya tafsilotida), jadval
      // esa 10 s lik so'rov bilan holat va ballni baribir yangilaydi.
    }
  }, [mergeEvents])

  const connect = useCallback((): void => {
    const token = tokens.access()
    if (!token || !enabled) return

    const socket = new WebSocket(`${WS_URL}/ws/monitor/?token=${encodeURIComponent(token)}`)
    socketRef.current = socket
    sentTokenRef.current = token

    socket.onopen = () => {
      const { zones: z } = subscriptionRef.current
      socket.send(JSON.stringify({ action: 'subscribe', zones: z }))
    }

    socket.onmessage = (raw) => {
      let message: ApiRecord
      try {
        message = JSON.parse(raw.data)
      } catch {
        return
      }

      if (message.type === 'subscribed') {
        setConnected(true)
        retryRef.current = 0
        const serverNow = toMs(message.server_time)
        if (!Number.isNaN(serverNow)) clockOffsetRef.current = serverNow - Date.now()
        subscribedRef.current = true

        const lostAt = lostAtRef.current
        if (lostAt !== null) {
          lostAtRef.current = null
          const since = new Date(lostAt - BACKFILL_MARGIN_MS).toISOString()
          const zoneIds = subscriptionRef.current.zones
          void backfill(since, zoneIds)
          clearTimeout(backfillTimerRef.current)
          backfillTimerRef.current = setTimeout(() => void backfill(since, zoneIds), BACKFILL_SECOND_PASS_MS)
        }
      } else if (message.type === 'event') {
        setEvents((prev) => [
          { ...message.payload, receivedAt: Date.now() },
          ...prev.slice(0, maxEvents - 1),
        ])
      } else if (message.type === 'session_update') {
        setUpdates((prev) => ({ ...prev, [message.payload.session_id]: message.payload }))
      }
    }

    socket.onclose = async (closeEvent) => {
      setConnected(false)
      if (subscribedRef.current) {
        // Birinchi uzilish lahzasi saqlanadi: qayta ulanish bir necha marta
        // yiqilsa ham oyna o'sha joydan to'ldiriladi.
        lostAtRef.current ??= Date.now() + clockOffsetRef.current
        subscribedRef.current = false
      }
      if (!enabled || disposedRef.current) return
      if (closeEvent.code === CLOSE_FORBIDDEN) return

      if (closeEvent.code === CLOSE_UNAUTHORIZED) {
        // Oddiy autentifikatsiyali so'rov axios interceptor'i orqali
        // tokenni yangilaydi (refresh ham eskirgan bo'lsa — login'ga).
        try {
          await auth.me()
        } catch {
          // Interceptor o'zi hal qiladi; qayta urinish backoff bilan.
        }
        if (disposedRef.current) return
      }

      // 1s, 2s, 4s, 8s ... maksimum 30s.
      const delay = Math.min(1000 * 2 ** retryRef.current, 30000)
      retryRef.current += 1
      timerRef.current = setTimeout(connect, delay)
    }

    socket.onerror = () => socket.close()
  }, [enabled, maxEvents, backfill])

  useEffect(() => {
    disposedRef.current = false
    connect()
    return () => {
      disposedRef.current = true
      clearTimeout(timerRef.current)
      clearTimeout(backfillTimerRef.current)
      const socket = socketRef.current
      if (socket) {
        socket.onclose = null
        socket.close()
      }
    }
  }, [connect])

  // Yangi access token (interceptor yangilagan yoki boshqa tab) — ochiq
  // ulanishga qayta ulanmasdan beriladi.
  useEffect(() => {
    const timer = setInterval(() => {
      const socket = socketRef.current
      const token = tokens.access()
      if (socket?.readyState === WebSocket.OPEN && token && token !== sentTokenRef.current) {
        socket.send(JSON.stringify({ action: 'auth', token }))
        sentTokenRef.current = token
      }
    }, TOKEN_CHECK_MS)
    return () => clearInterval(timer)
  }, [])

  // Obuna o'zgarganda serverga xabar beramiz (qayta ulanmasdan).
  useEffect(() => {
    const socket = socketRef.current
    if (socket?.readyState === WebSocket.OPEN) {
      socket.send(JSON.stringify({ action: 'subscribe', zones }))
    }
  }, [zones.join(',')]) // eslint-disable-line react-hooks/exhaustive-deps

  const clearEvents = useCallback(() => setEvents([]), [])

  return { connected, events, updates, clearEvents }
}
