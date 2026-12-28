// Regras puras das viagens: qual está em andamento, o que vem agora, dias, nomes e o link do mapa. Sem React nem rede.

import { addDaysISO, diffDays, fmtRange, isoDate } from '../../../design/core/format'
import type { IconName } from '../../../design'
import type { BudgetCategory, Itinerary, ItineraryItem, Period, TransportMode, Trip, TripProfile, TripStatus } from '../types'

export const STATUS_LABEL: Record<TripStatus, string> = { planejando: 'Planejando', confirmada: 'Confirmada', em_curso: 'Em viagem', concluida: 'Concluída', cancelada: 'Cancelada' }
export const PROFILE_LABEL: Record<TripProfile, string> = { economia: 'Economia', equilibrado: 'Equilibrado', conforto: 'Conforto' }
export const PERIOD_LABEL: Record<Period, string> = { manha: 'Manhã', tarde: 'Tarde', noite: 'Noite' }
export const PERIODS = Object.keys(PERIOD_LABEL) as Period[]

export const MODE: Record<TransportMode, { label: string; icon: IconName }> = {
  a_pe: { label: 'A pé', icon: 'steps' }, transporte_publico: { label: 'Transporte público', icon: 'run' }, app_corrida: { label: 'App de corrida', icon: 'car' },
  taxi: { label: 'Táxi', icon: 'car' }, mototaxi: { label: 'Mototáxi', icon: 'car' }, transfer: { label: 'Transfer', icon: 'people' }, outro: { label: 'Outro', icon: 'place' },
}

export const CATEGORY: Record<BudgetCategory, { label: string; icon: IconName }> = {
  transporte_ida: { label: 'Transporte de ida', icon: 'trip' }, transporte_volta: { label: 'Transporte de volta', icon: 'home' }, hospedagem: { label: 'Hospedagem', icon: 'sleep' },
  alimentacao: { label: 'Alimentação', icon: 'dining' }, mobilidade_local: { label: 'Andar por lá', icon: 'car' }, passeios: { label: 'Passeios', icon: 'cinema' }, outros: { label: 'Outros', icon: 'money' },
}
export const CATEGORIES = Object.keys(CATEGORY) as BudgetCategory[]

export const UFS = ['AC', 'AL', 'AM', 'AP', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MG', 'MS', 'MT', 'PA', 'PB', 'PE', 'PI', 'PR', 'RJ', 'RN', 'RO', 'RR', 'RS', 'SC', 'SE', 'SP', 'TO']

export const tripName = (t: Trip): string => t.title || t.city
export const tripPlace = (t: Trip): string => `${t.city}/${t.state_uf}`
export const tripRange = (t: Trip): string => `${fmtRange(t.start_date, t.end_date)} ${t.end_date.slice(0, 4)}`
/** Dia, no relógio de quem lê, de um instante do servidor. Cortar o texto erraria o dia perto da meia-noite. */
export const localDay = (instant: string): string => isoDate(new Date(instant))
export const hhmm = (time: string | null): string => (time ?? '').slice(0, 5)

/** Todos os dias da viagem, da ida à volta. */
export const tripDays = (t: Trip): string[] => Array.from({ length: Math.max(0, diffDays(t.start_date, t.end_date)) + 1 }, (_, i) => addDaysISO(t.start_date, i))

/** Viagens acontecendo hoje: pelas datas, ou marcadas "Em viagem" à mão. Pode haver mais de uma. */
export const ongoing = (trips: Trip[], today: string): Trip[] =>
  trips.filter((t) => t.status === 'em_curso' || (t.start_date <= today && today <= t.end_date && t.status !== 'cancelada' && t.status !== 'concluida'))
    .sort((a, b) => a.end_date.localeCompare(b.end_date))

/** Próxima viagem que ainda não começou. */
export const upcoming = (trips: Trip[], today: string): Trip[] =>
  trips.filter((t) => t.start_date > today && (t.status === 'planejando' || t.status === 'confirmada')).sort((a, b) => a.start_date.localeCompare(b.start_date))

/** A viagem da vez: em andamento, senão a próxima, senão a mais recente. */
export const defaultTrip = (trips: Trip[], today: string): Trip | null =>
  ongoing(trips, today)[0] ?? upcoming(trips, today)[0] ?? [...trips].filter((t) => t.status !== 'cancelada').sort((a, b) => b.start_date.localeCompare(a.start_date))[0] ?? null

/** Hora em que cada período acaba. */
const PERIOD_END: Record<Period, string> = { manha: '12:00', tarde: '18:00', noite: '24:00' }

export const periodAt = (time: string): Period => (time < '12:00' ? 'manha' : time < '18:00' ? 'tarde' : 'noite')

/** O que vem agora no roteiro. Com horário, passa quando a hora chega; sem horário, quando o período acaba. */
export function nextPlace(it: Itinerary, today: string, now: string): ItineraryItem | null {
  const over = (i: ItineraryItem): boolean => (i.start_time ? hhmm(i.start_time) < now : PERIOD_END[i.period ?? 'noite'] <= now)
  for (const day of it.days) {
    if (day.day_date < today) continue
    // Dentro do dia, o horário marcado manda; sem horário, vale a posição no período.
    const items = day.day_date === today ? day.items.filter((i) => !over(i)) : day.items
    if (items.length) return items.reduce((a, b) => (startOf(b) < startOf(a) ? b : a))
  }
  return null
}
const PERIOD_START: Record<Period, string> = { manha: '00:00', tarde: '12:00', noite: '18:00' }
const startOf = (i: ItineraryItem): string => hhmm(i.start_time) || PERIOD_START[i.period ?? 'manha']

/** Link do mapa só com o endereço: app de mapas no Android, site do Google Maps no resto. */
export function mapUrl(address: string, userAgent: string = navigator.userAgent): string {
  const q = encodeURIComponent(address.trim())
  return /Android/i.test(userAgent) ? `geo:0,0?q=${q}` : `https://www.google.com/maps/search/?api=1&query=${q}`
}

/** "Faltam 12 dias", "É hoje", "Dia 3 de 5" ou vazio, sem cobrar nada. */
export function whenText(t: Trip, today: string): string {
  const left = diffDays(today, t.start_date)
  if (left > 1) return `Faltam ${left} dias`
  if (left === 1) return 'É amanhã'
  if (today > t.end_date) return ''
  return `Dia ${1 - left} de ${tripDays(t).length}`
}
