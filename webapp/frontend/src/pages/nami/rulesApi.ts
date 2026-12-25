// "Minhas regras" (spec 092, US 12): tipos e chamadas de /api/finances/rules.
// Fica fora de namiApi.ts para cada parte da Nami crescer no seu arquivo.

import { api } from '../../lib/api'

/** As quatro regras que mudam a conta. O valor mora no plano de dívidas; aqui é só outra porta para ele. */
export type RuleKind = 'folga' | 'gasto_dia_a_dia' | 'ritmo' | 'ordem'

export interface Rule {
  id: RuleKind
  nome: string
  /** Reais por mês, a opção escolhida, ou null quando a Nami calcula sozinha. */
  valor: number | string | null
  /** O valor já escrito para a pessoa ler. */
  texto: string
  /** Está no padrão da Nami (a pessoa ainda não escolheu). */
  padrao: boolean
}

export interface Instruction { id: string; tipo: 'gasto_protegido' | 'conversa'; texto: string; valor: number | null }

/** Uma mudança que ainda vale; o recibo serve para desfazer mesmo dias depois. */
export interface RuleChange { undo_token: string; nome: string; antes: string | null; depois: string | null; quando: string }

export interface Rules { regras: Rule[]; protegidos: Instruction[]; conversa: Instruction[]; historico: RuleChange[] }

export interface RuleBody { tipo: RuleKind | Instruction['tipo']; texto?: string; valor?: number | null; id?: string }

/** `changed: false` = já era assim, então não há o que desfazer. */
export interface RuleSaved { changed: boolean; undo_token: string | null }

export const rulesApi = {
  list: (): Promise<Rules> => api.get('/api/finances/rules'),
  save: (body: RuleBody): Promise<RuleSaved> => api.post('/api/finances/rules', body),
  remove: (id: string): Promise<RuleSaved> => api.del(`/api/finances/rules/${encodeURIComponent(id)}`),
  undo: (undoToken: string): Promise<{ changed: boolean }> => api.post('/api/finances/rules/undo', { undo_token: undoToken }),
}

// ─── Dicas da base e sugestão da semana (US 13) ───

export interface Tip { id: string; texto: string; situacao: string; fonte: string; data: string }

/** No máximo uma por semana. `efeito` já vem escrito e calculado pela Nami. */
export interface TipSuggestion { id: string; texto: string; motivo: string; fonte: string; efeito: string[] }

export interface Tips { pausado: boolean; dicas: Tip[]; sugestao: TipSuggestion | null }

/** O Desfazer destas ações é o mesmo das regras: `rulesApi.undo`. */
export const tipsApi = {
  list: (): Promise<Tips> => api.get('/api/finances/tips'),
  pause: (pausar: boolean): Promise<RuleSaved> => api.post('/api/finances/tips/pause', { pausar }),
  remove: (id: string): Promise<RuleSaved> => api.del(`/api/finances/tips/${encodeURIComponent(id)}`),
  answer: (id: string, aplicar: boolean): Promise<RuleSaved> => api.post(`/api/finances/tips/suggestion/${encodeURIComponent(id)}`, { aplicar }),
}
