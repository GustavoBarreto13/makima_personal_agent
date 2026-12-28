// As 5 situações de uma série: nome, ícone, tom do chip e ordem na tela.

import type { IconName, Status } from '../../../design'
import type { MaiStatus } from '../types'

export const STATUS: Record<MaiStatus, { label: string; icon: IconName; tone: Status | null }> = {
  assistindo: { label: 'Assistindo', icon: 'episode', tone: null },
  pausada: { label: 'Pausada', icon: 'pause', tone: 'paused' },
  quero_assistir: { label: 'Quero assistir', icon: 'watchlist', tone: 'planned' },
  concluida: { label: 'Concluída', icon: 'check', tone: 'done' },
  abandonada: { label: 'Largada', icon: 'drop', tone: 'dropped' },
}

/** O que está em andamento primeiro. */
export const STATUS_ORDER = Object.keys(STATUS) as MaiStatus[]

/** Situação da série aberta fora do TMDB (`series_status`). */
export const AIRING: Record<string, string> = { no_ar: 'No ar', finalizada: 'Finalizada', cancelada: 'Cancelada', nao_lancada: 'Ainda não estreou' }
