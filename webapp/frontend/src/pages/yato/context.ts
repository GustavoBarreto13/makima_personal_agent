// O que todas as telas do Yato compartilham: rota, viagens, preferências, formulários e o Desfazer.

import { createContext, useContext } from 'react'
import type { Loaded } from '../mai/lib/useLoad'
import type { ExpenseDraft } from './lib/expense'
import type { ItineraryItem, NavState, Period, Trip, Undoable, YatoView } from './types'

export interface YatoPrefs {
  art: string
  layout: 'grid' | 'list'
  /** Última conta usada em um gasto, já escolhida no próximo. */
  account: string
}

/** Dia, período ou lugar com que o formulário de lugar abre. */
export interface PlacePreset { item?: ItineraryItem; day?: string | null; period?: Period; title?: string; notes?: string }

export interface YatoCtx {
  /** Sobe a cada gravação; as telas buscam de novo quando muda. */
  rev: number
  reload: () => void
  today: string
  nav: NavState
  goto: (view: YatoView, param?: string | null) => void
  trips: Trip[]
  tripsState: Loaded<Trip[]>
  retryTrips: () => void
  prefs: YatoPrefs
  setPrefs: (patch: Partial<YatoPrefs>) => void
  openTripForm: (trip?: Trip) => void
  openPlace: (trip: Trip, preset?: PlacePreset) => void
  openExpense: (trip: Trip, draft?: ExpenseDraft) => void
  /** Roda uma gravação, avisa e oferece Desfazer. Devolve o resultado, ou null se falhou (já avisado). */
  act: <T>(run: () => Promise<T>, done: string | ((r: T) => string), undo?: (r: T) => Promise<unknown>) => Promise<T | null>
  /** O mesmo, para o que o servidor devolve com `previous`. */
  change: <T extends Undoable>(tripId: string, run: () => Promise<T>, done: string | ((r: T) => string)) => Promise<T | null>
  topQuery: string
  clearTopQuery: () => void
}

export const YatoContext = createContext<YatoCtx | null>(null)

/** Contexto do Yato; só existe dentro do YatoShell. */
export function useYato(): YatoCtx {
  const ctx = useContext(YatoContext)
  if (!ctx) throw new Error('useYato só funciona dentro do YatoShell')
  return ctx
}
