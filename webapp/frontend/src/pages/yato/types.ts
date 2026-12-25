/**
 * types.ts — Yato · Viagens (fatia 066)
 *
 * Interfaces TypeScript que espelham os contratos de dados do backend
 * (/api/travel/*, ver specs/066-travel-agent/contracts/api-travel.md).
 */

// ── Enums de domínio ─────────────────────────────────────────────────────────

// Veredito de verificação de um item do dossiê de mobilidade.
export type Verdict = 'confirmado' | 'ausente' | 'inconclusivo' | 'pendente' | 'na'

// Chaves das verificações padrão de mobilidade de uma cidade.
export type CheckKey =
  | 'porte_cidade' | 'uber' | '99' | 'indrive'
  | 'transporte_publico' | 'hospedagem_transfer' | 'deslocamentos'

// Origem da evidência usada para confirmar uma verificação de mobilidade.
export type CheckSource =
  | 'simulacao_in_app' | 'pagina_oficial' | 'google_maps' | 'moovit'
  | 'contato_hospedagem' | 'relato_local' | 'outro'

// Perfil de orçamento e conforto desejado para a viagem.
export type TripProfile = 'economia' | 'equilibrado' | 'conforto'

// Estado do ciclo de vida de uma viagem.
export type TripStatus = 'planejando' | 'confirmada' | 'em_curso' | 'concluida' | 'cancelada'

// Período do dia para organização do roteiro.
export type Period = 'manha' | 'tarde' | 'noite'

// Meio de transporte usado em um item do roteiro.
export type TransportMode =
  | 'a_pe' | 'transporte_publico' | 'app_corrida' | 'taxi' | 'mototaxi' | 'transfer' | 'outro'

// Categoria de orçamento e gasto de viagem.
export type BudgetCategory =
  | 'transporte_ida' | 'transporte_volta' | 'hospedagem' | 'alimentacao'
  | 'mobilidade_local' | 'passeios' | 'outros'

// Estratégia principal recomendada para locomoção na cidade.
export type MobilityStrategy =
  | 'caminhavel' | 'transporte_publico' | 'app_corrida'
  | 'taxi_mototaxi' | 'transfer_hospedagem' | 'carro_alugado'

// Porte da cidade de destino.
export type CitySize = 'capital' | 'media' | 'pequena'

// Classe de conforto recomendada para transporte rodoviário.
export type ComfortClass = 'convencional' | 'executivo' | 'semi_leito' | 'leito' | 'leito_cama'

// ── Telas e tweaks (sem persistência no servidor) ───────────────────────────

// Telas principais do módulo Yato.
export type YatoView = 'home' | 'trips' | 'trip' | 'mobility' | 'budget' | 'checklist'

// Modo de tema visual do módulo.
export type ThemeMode = 'dark' | 'light'
// Paleta de cor de destaque selecionável pelo usuário.
export type Accent = 'azul' | 'ouro' | 'carmim' | 'musgo'
// Densidade visual dos cartões e listas.
export type Density = 'large' | 'medium' | 'compact'
// Critério de ordenação da lista de viagens.
export type TripSort = 'recent' | 'upcoming' | 'title'

// Preferências visuais e de ordenação salvas localmente no navegador.
export interface Tweaks {
  tema: 'Escuro' | 'Claro'
  acento: 'Azul-cachecol' | 'Ouro' | 'Carmim' | 'Musgo'
  densidade: 'Grande' | 'Médio' | 'Compacto'
  textura: boolean
  ordenacao: 'Data de ida' | 'Criada' | 'Prontidão' | 'Orçamento'
}

// Estado de navegação interno do Yato (tela ativa e parâmetro opcional).
export interface NavState {
  view: YatoView
  param: string | null
}

// ── Entidade: Trip ───────────────────────────────────────────────────────────

// Dados principais de uma viagem cadastrada.
export interface Trip {
  id: string
  title: string | null
  city: string
  state_uf: string
  start_date: string   // YYYY-MM-DD
  end_date: string     // YYYY-MM-DD
  profile: TripProfile
  status: TripStatus
  notes: string | null
}

// ── Entidade: ItineraryItem (trip_items) ────────────────────────────────────

// Item individual do roteiro de um dia de viagem.
export interface ItineraryItem {
  id: string
  trip_id?: string
  day_date?: string   // presente em endpoints que não agrupam por dia; ausente dentro de ItineraryDay.items
  period: Period
  start_time: string | null   // HH:MM ou null — nunca inventar
  title: string
  address: string | null
  transport_mode: TransportMode | null
  cost_estimate: number | null
  notes?: string | null
  position: number
}

// Agrupamento de itens do roteiro por data.
export interface ItineraryDay {
  day_date: string
  items: ItineraryItem[]
}

// ── Dossiê de mobilidade ─────────────────────────────────────────────────────

// Resultado de uma verificação específica de mobilidade na cidade.
export interface MobilityCheck {
  check_key: CheckKey
  verdict: Verdict
  source: CheckSource | null
  evidence: string | null
  checked_at: string | null
}

// Dossiê consolidado de mobilidade de uma cidade.
export interface MobilityDossier {
  id?: string
  city: string
  state_uf: string
  city_size: CitySize | null
  pedestrian_scale: boolean
  summary: string | null
  last_checked_at: string | null
  stale: boolean
}

// Resposta da API com o dossiê e suas verificações.
export interface DossierResponse {
  dossier: MobilityDossier
  checks: MobilityCheck[]
}

// Recomendação de estratégia de mobilidade e verificações pendentes.
export interface MobilityStrategyResponse {
  strategy: MobilityStrategy | null
  pending_checks: CheckKey[]
  rationale: string
}

// Aplicativo ou serviço de mobilidade disponível no destino.
export interface MobilityApp {
  name: string
  kind: 'app_corrida' | 'transporte_publico' | 'taxi'
  coverage_scope: 'nacional' | 'regiao' | 'uf' | 'cidades'
  url: string | null
  label: string   // "cobertura declarada — confirmar in-app"
}

// ── Checklist ────────────────────────────────────────────────────────────────

// Item do checklist de preparação de uma viagem.
export interface TripChecklistItem {
  id: string
  trip_id?: string
  label: string
  category: string | null
  done: boolean
  origin: 'dossie' | 'manual'
  position: number
}

// ── Orçamento e gastos ───────────────────────────────────────────────────────

// Resumo de orçamento estimado vs. realizado por categoria.
export interface BudgetItem {
  category: BudgetCategory
  estimated: number
  actual: number
  balance: number
  over_budget: boolean
}

// Resposta completa do orçamento da viagem com totais.
export interface BudgetResponse {
  items: BudgetItem[]
  total_estimated: number
  total_actual: number
  total_balance: number
  /** Meta da Nami ligada a esta viagem (spec 092): quanto já foi juntado. */
  meta?: { id: string; name: string; valor: number; guardado: number; falta: number; pct: number } | null
}

// Gasto real de viagem vinculado a uma transação da Nami.
export interface TripExpense {
  // Sem `id` próprio — list_trip_expenses lê direto da tabela transactions da
  // Nami; o identificador único da linha é nami_transaction_id.
  category: BudgetCategory
  amount: number
  description: string
  date: string
  nami_transaction_id: string
}

// Recomendação de classe de conforto com justificativa e fila de ROI.
export interface ComfortResponse {
  recommended_class: ComfortClass
  rationale: string
  roi_queue: string[]
}

// Indicadores de prontidão da viagem (checklist, dossiê e orçamento).
export interface TripReadiness {
  readiness_pct: number
  checklist_done: number
  checklist_total: number
  dossier_pending: number
  budget_defined: boolean
}

// ── Respostas de listagem ────────────────────────────────────────────────────

// Resposta paginada/listada de viagens.
export interface TripsListResponse {
  trips: Trip[]
  total: number
}

// Resposta quando uma alteração de datas deixa itens do roteiro fora do intervalo.
export interface OrphansPendingResponse {
  status: 'orphans_pending'
  orphan_count: number
  orphan_item_ids: string[]
  message: string
}
