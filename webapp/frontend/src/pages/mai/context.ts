// O que todas as telas da Mai compartilham: rota, catálogo, preferências e as ações comuns.

import { createContext, useContext } from 'react'
import type { CaptureResult } from '../../design/core/capture'
import type { LogDraft } from './lib/log'
import type { SeriesSort } from './lib/schemas'
import type { Loaded } from './lib/useLoad'
import type { Change, MaiView, NavState, Series } from './types'

export interface MaiPrefs {
  art: string
  layout: 'grid' | 'list'
  /** Tamanho dos pôsteres. */
  density: 'large' | 'medium' | 'compact'
  sort: SeriesSort
}

export interface MaiCtx {
  /** Sobe a cada gravação; as telas buscam de novo quando muda. */
  rev: number
  reload: () => void
  today: string
  nav: NavState
  goto: (view: MaiView, param?: string) => void
  open: (seriesId: string) => void
  /** Catálogo inteiro (vazio enquanto carrega). */
  series: Series[]
  seriesState: Loaded<Series[]>
  retrySeries: () => void
  prefs: MaiPrefs
  setPrefs: (patch: Partial<MaiPrefs>) => void
  openLog: (draft?: LogDraft | string) => void
  openAdd: (title?: string, thenLog?: boolean) => void
  /** Linha rápida: salva direto quando ficou claro, senão abre o formulário preenchido. */
  quickLog: (r: CaptureResult, forceForm?: boolean) => boolean
  /** Grava uma sessão, nova ou corrigida. Lança erro com mensagem pronta. */
  saveLog: (d: LogDraft) => Promise<void>
  /** Um toque: registra o próximo episódio da série. */
  advance: (s: Series) => Promise<void>
  /** Roda uma gravação da série, avisa e oferece Desfazer. Devolve se deu certo. */
  change: (seriesId: string, run: () => Promise<Change>, done: string) => Promise<boolean>
  topQuery: string
  clearTopQuery: () => void
}

export const MaiContext = createContext<MaiCtx | null>(null)

/** Contexto da Mai; só existe dentro do MaiShell. */
export function useMai(): MaiCtx {
  const ctx = useContext(MaiContext)
  if (!ctx) throw new Error('useMai só funciona dentro do MaiShell')
  return ctx
}
