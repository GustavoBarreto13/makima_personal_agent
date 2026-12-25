// Metas da Nami (spec 092, US 5): tipos e chamadas de /api/finances/goals. Toda conta vem pronta do servidor.

import { api } from '../../lib/api'

export type GoalKind = 'juntar' | 'comprar' | 'divida'

/** Uma das duas saídas quando a meta não cabe no que costuma sobrar. */
export interface GoalWay { data: string | null; por_semana: number }

export interface DebtWay { por_mes: number; quita: boolean; mes: string | null; meses: number; juros: number }

export interface GoalFit {
  por_semana: number
  por_mes: number
  cabe_por_semana: number
  cabe: boolean
  data_estimada: string | null
  saidas: { nova_data: GoalWay | null; valor_necessario: GoalWay } | null
}

export interface Purchase {
  avista: { total: number }
  parcelado: { total: number; parcelas: number; valor_parcela: number; cabe: boolean }
  diferenca: number
}

export interface Goal extends GoalFit {
  id: string
  tipo: GoalKind
  name: string
  icon: string
  valor: number
  data_alvo: string | null
  valor_semanal: number | null
  trip_id: string | null
  /** O que está na meta agora. */
  guardado: number
  /** O que já virou compra: continua contando como caminho andado. */
  usado: number
  falta: number
  pct: number
  /** escolher_data: a data passou, e a tela só pergunta por outra. sem_ritmo: sem data nem valor por semana. */
  situacao: 'andando' | 'sem_ritmo' | 'escolher_data' | 'pronta' | 'sem_divida'
  comemorar: boolean
  arquivada: boolean
  /** Quanto falta separar nesta semana. Já saiu do livre. */
  sugestao_semana: number
  compra: Purchase | null
  divida: { tipo: string; id: string; name: string; existe: boolean; saldo: number; pagando_hoje: number; caminhos: { opcoes: DebtWay[]; economia: number | null } | null } | null
}

export interface GoalsView { metas: Goal[]; sobra: { valor: number; por_semana: number; origem: 'historico' | 'cadastro'; meses: number }; livre_semana: number | null; livre_mes: number }
export interface GoalDetailView { meta: Goal; movimentos: { id: string; tipo: 'separar' | 'devolver' | 'usar'; valor: number; data: string }[]; orcamento_viagem: number | null }
/** Resposta de toda ação que grava. `meta` vem vazia se só a releitura falhou: já está gravado. */
export interface GoalAction { undo_token: string; message: string; meta: Goal | null }
export interface NewGoal {
  name?: string; valor?: number; tipo?: GoalKind; data_alvo?: string | null; valor_semanal?: number; parcelas?: number; valor_parcela?: number
  divida?: string; trip_id?: string; request_id: string
}
/** "Usei o dinheiro da meta": o gasto e a retirada vão juntos. `conta` é o nome; no crédito vai `card_id`. */
export interface GoalPurchase { valor: number; conta?: string; card_id?: string; encerrar: boolean; request_id: string }
export type GoalPatch = Partial<{ name: string; valor: number; data_alvo: string | null; valor_semanal: number; parcelas: number; valor_parcela: number }>

const BASE = '/api/finances/goals'
const at = (id: string) => `${BASE}/${encodeURIComponent(id)}`

export const goalsApi = {
  list: (arquivadas = false): Promise<GoalsView> => api.get(`${BASE}${arquivadas ? '?arquivadas=true' : ''}`),
  get: (id: string): Promise<GoalDetailView> => api.get(at(id)),
  create: (body: NewGoal): Promise<GoalAction> => api.post(BASE, body),
  update: (id: string, body: GoalPatch): Promise<GoalAction> => api.patch(at(id), body),
  save: (id: string, valor: number, request_id: string): Promise<GoalAction> => api.post(`${at(id)}/entries`, { valor, request_id }),
  use: (id: string, body: GoalPurchase): Promise<GoalAction> => api.post(`${at(id)}/use`, body),
  take: (id: string, valor: number, request_id: string): Promise<GoalAction> => api.post(`${at(id)}/take`, { valor, request_id }),
  archive: (id: string, arquivar: boolean): Promise<GoalAction> => api.post(`${at(id)}/archive`, { arquivar }),
  celebrated: (id: string): Promise<{ primeira: boolean }> => api.post(`${at(id)}/celebrated`, {}),
  /** Desfaz o "Excluir" de uma compra feita com dinheiro de meta, sem perder a ligação com ela. */
  restorePurchase: (transaction_id: string): Promise<{ changed: boolean }> => api.post(`${BASE}/restore-purchase`, { transaction_id }),
  undo: (undo_token: string): Promise<{ changed: boolean }> => api.post(`${BASE}/undo`, { undo_token }),
}

/** Identidade de um pedido: reenviar o mesmo (internet caiu, toque duplo) não grava duas vezes. */
export const newRequestId = (): string => `meta-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`
