// Rotas do ritual da semana (spec 092, US 7): dia e hora do aviso, e o lançamento aberto pelo "Corrigir" do aviso.

import { api } from '../../lib/api'
import type { Transaction } from './types'

/** Aviso semanal. `dow`: 0 = segunda … 6 = domingo. `time`: "HH:MM" em São Paulo. */
export interface WeeklyReview { on: boolean; dow: number; time: string }

export const ritualApi = {
  getReview: (): Promise<WeeklyReview> => api.get('/api/finances/review'),
  /** `undo_token` null = nada mudou. O Desfazer é o mesmo das preferências da Nami (`undoSetup`). */
  setReview: (patch: Partial<WeeklyReview>): Promise<WeeklyReview & { undo_token: string | null }> => api.patch('/api/finances/review', patch),
  getPayment: (id: string): Promise<{ transaction: Transaction }> => api.get(`/api/finances/payments/${encodeURIComponent(id)}`),
}
