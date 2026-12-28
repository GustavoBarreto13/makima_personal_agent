// Cliente das rotas /api/travel/*. Componentes nunca fazem fetch direto: usam este objeto.
// As gravações da viagem devolvem `previous`, que volta ao servidor em `undo` quando a pessoa desfaz.

import type { StatsPayload } from '../../design/core/stats'
import { api } from '../../lib/api'
import type {
  BudgetCategory, BudgetResponse, CheckKey, CheckSource, ComfortResponse, DossierResponse, Itinerary, ItineraryItem, MobilityApp, MobilityCheck,
  MobilityStrategyResponse, OrphansPendingResponse, Period, TransportMode, Trip, TripChecklistItem, TripExpense, TripProfile, TripReadiness,
  TripSort, TripStatus, TripsListResponse, Undoable, Verdict,
} from './types'

export interface CreateTripBody {
  title?: string | null
  city: string
  state_uf: string
  start_date: string
  end_date: string
  profile?: TripProfile
  notes?: string | null
}

/** O que fazer com o que ficou fora das novas datas. */
export type OrphanAction = 'move' | 'unschedule' | 'remove'

export type UpdateTripBody = Partial<Omit<CreateTripBody, 'city' | 'state_uf'>> & { status?: TripStatus; orphan_action?: OrphanAction }

/** Campo ausente fica como está; `null` esvazia. */
export interface PlaceBody {
  title: string
  day_date?: string | null
  period?: Period
  start_time?: string | null
  address?: string | null
  transport_mode?: TransportMode | null
  cost_estimate?: number | null
  notes?: string | null
}

export interface ExpenseBody {
  category: BudgetCategory
  amount: number
  description: string
  account: string
  date?: string
}

export type CheckBody = { verdict: Exclude<Verdict, 'pendente' | 'na'>; source: CheckSource; evidence?: string | null }
export type CheckChange = { check: MobilityCheck; previous: object }

const BASE = '/api/travel'
const trip = (id: string) => `${BASE}/trips/${encodeURIComponent(id)}`
const dossier = (uf: string, city: string) => `${BASE}/dossiers/${encodeURIComponent(uf)}/${encodeURIComponent(city)}`

/** Monta "?a=1&b=2" só com o que foi informado. */
const query = (params: Record<string, string | number | boolean | undefined>): string => {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '') q.set(k, String(v))
  return q.toString() ? `?${q}` : ''
}

export const yatoApi = {
  // ── viagens ──
  listTrips: (params: { status?: string; sort?: TripSort; limit?: number } = {}) => api.get<TripsListResponse>(`${BASE}/trips${query(params)}`),
  createTrip: (body: CreateTripBody) => api.post<{ trip: Trip }>(`${BASE}/trips`, body).then((r) => r.trip),
  updateTrip: (id: string, body: UpdateTripBody) => api.patch<({ status: 'ok'; trip: Trip } & Undoable) | OrphansPendingResponse>(trip(id), body),
  deleteTrip: (id: string) => api.del(trip(id)),
  restoreTrip: (id: string) => api.post(`${trip(id)}/restore`, {}),
  undo: (id: string, previous: Undoable['previous']) => api.post(`${trip(id)}/undo`, { previous }),
  getReadiness: (id: string) => api.get<TripReadiness>(`${trip(id)}/readiness`),
  stats: (year: number) => api.get<StatsPayload & { first_year: number }>(`${BASE}/stats${query({ year })}`),

  // ── roteiro ──
  listItinerary: (id: string) => api.get<Itinerary>(`${trip(id)}/itinerary`),
  addPlace: (id: string, body: PlaceBody) => api.post<{ item: ItineraryItem } & Undoable>(`${trip(id)}/itinerary`, body),
  updatePlace: (itemId: string, body: Partial<PlaceBody>) => api.patch<{ item: ItineraryItem } & Undoable>(`${BASE}/itinerary/${itemId}`, body),
  deletePlace: (itemId: string) => api.del(`${BASE}/itinerary/${itemId}`),
  restorePlace: (itemId: string) => api.post(`${BASE}/itinerary/${itemId}/restore`, {}),

  // ── checklist ──
  listChecklist: (id: string, done?: boolean) => api.get<{ items: TripChecklistItem[] }>(`${trip(id)}/checklist${query({ done })}`),
  addCheckItem: (id: string, body: { label: string; category?: string | null }) => api.post<Undoable>(`${trip(id)}/checklist`, body),
  updateCheckItem: (itemId: string, body: { done?: boolean; label?: string }) => api.patch<Undoable>(`${BASE}/checklist/${itemId}`, body),
  deleteCheckItem: (itemId: string) => api.del(`${BASE}/checklist/${itemId}`),
  restoreCheckItem: (itemId: string) => api.post(`${BASE}/checklist/${itemId}/restore`, {}),
  regenerateChecklist: (id: string) => api.post<{ added: number } & Undoable>(`${trip(id)}/checklist/regenerate`, {}),

  // ── orçamento e gastos (o gasto entra e sai junto na Nami) ──
  getBudget: (id: string) => api.get<BudgetResponse>(`${trip(id)}/budget`),
  setBudget: (id: string, items: { category: BudgetCategory; estimated: number }[]) => api.put<Undoable>(`${trip(id)}/budget`, { items }),
  listExpenses: (id: string) => api.get<{ expenses: TripExpense[] }>(`${trip(id)}/expenses`),
  logExpense: (id: string, body: ExpenseBody) => api.post<{ nami_transaction_id: string }>(`${trip(id)}/expenses`, body),
  deleteExpense: (id: string, tx: string) => api.del<{ nami_transaction_id: string; category: BudgetCategory }>(`${trip(id)}/expenses/${encodeURIComponent(tx)}`),
  restoreExpense: (id: string, nami_transaction_id: string, category: BudgetCategory) => api.post(`${trip(id)}/expenses/restore`, { nami_transaction_id, category }),

  // ── chegar e se locomover ──
  getDossier: (uf: string, city: string) => api.get<DossierResponse>(dossier(uf, city)),
  getStrategy: (uf: string, city: string) => api.get<MobilityStrategyResponse>(`${dossier(uf, city)}/strategy`),
  saveCheck: (uf: string, city: string, key: CheckKey, body: CheckBody) => api.put<CheckChange>(`${dossier(uf, city)}/checks/${key}`, body),
  undoCheck: (uf: string, city: string, c: CheckChange) => api.post(`${dossier(uf, city)}/checks/${c.check.check_key}/undo`, { previous: c.previous, expected_checked_at: c.check.checked_at }),
  suggestApps: (uf: string, city: string) => api.get<{ apps: MobilityApp[] }>(`${BASE}/apps${query({ uf, city })}`),
  getComfort: (p: { hours: number; night?: boolean; profile?: string; has_ride_app?: boolean }) => api.get<ComfortResponse>(`${BASE}/comfort${query(p)}`),
}
