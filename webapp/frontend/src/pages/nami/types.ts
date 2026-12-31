// Tipos TypeScript para todas as entidades da seção Nami (finanças).
// Espelham os shapes retornados pela API /api/finances/*.

import type { StatsPayload } from '../../design/core/stats'

// ── Categoria ─────────────────────────────────────────────────────────────────

/** Uma das 15 categorias fixas de transação (seed no backend). */
export interface Category {
  id: string       // slug: "mercado", "salario", etc.
  name: string     // nome em português: "Mercado"
  icon: string     // nome do ícone Lucide: "ShoppingCart"
  color: string    // oklch(…) — cor de fundo do badge
  kind: 'in' | 'out'  // "in" = receita, "out" = despesa
}

// ── Transação ─────────────────────────────────────────────────────────────────

/** Uma transação financeira (despesa ou receita). */
export interface Transaction {
  id: string
  name: string        // descrição / estabelecimento
  valor: number       // valor em reais (positivo para despesa e receita)
  tipo: string        // "Despesa" | "Receita" | "Transferencia" (spec 043)
  categoria: string   // id da categoria (ex.: "restaurante")
  conta: string       // nome da conta ou cartão de origem
  data: string        // YYYY-MM-DD
  notes?: string
  account_id?: string // preenchido quando a transação é de conta bancária (spec 043)
  card_id?: string    // preenchido quando a transação é de cartão
  transfer_id?: string | null  // liga as duas pontas de uma transferência / pagamento de fatura (spec 071)
  people?: { id: string; name: string }[]  // pessoas vinculadas (spec 014/047)
  source?: string     // de onde veio o registro; "meta" = compra paga com dinheiro de uma meta (spec 092)
}

// ── Conta ─────────────────────────────────────────────────────────────────────

/** Conta financeira (corrente, poupança, investimentos, dinheiro). */
export interface Account {
  id: string
  name: string
  institution?: string
  type: string        // "corrente" | "poupanca" | "dinheiro" | "investimento"
  balance_inicial: number  // saldo inicial / snapshot atual
  status: string
  // Campos novos adicionados pela migração 002-nami-financas:
  color?: string      // oklch/hex para barra de acento lateral
  short?: string      // sigla de 2 letras (fallback quando sem ícone)
  icon_url?: string   // URL do logo personalizado
}

// ── Cartão de crédito ────────────────────────────────────────────────────────

/** Cartão de crédito com plástico visual. GET /cards só devolve os ativos, por isso não há `status` aqui. */
export interface Card {
  id: string
  name: string
  account_id?: string
  limite: number
  closing_day: number    // dia de fechamento da fatura (1–28)
  due_day: number        // dia de vencimento (1–28)
  // Campos novos adicionados pela migração 002-nami-financas:
  brand?: string | null  // "Mastercard" | "Visa" | "Elo" | "American Express"
  last4?: string | null  // últimos 4 dígitos
  grad?: string | null   // CSS gradient string para o plástico
  // Calculados por get_card_debt_summary (spec 042) — presentes em GET /cards:
  divida_atual?: number     // dívida no ciclo de faturamento atual
  utilizacao_pct?: number   // 0-100, limite usado: dívida + parcelas a vencer
  taxa_juros_mensal?: number
}

// ── Orçamento ────────────────────────────────────────────────────────────────

/** Envelope de orçamento do mês, como o backend devolve (GET /budgets → `envelopes`). */
export interface BudgetEnvelope {
  categoria: string     // id da categoria
  limite: number        // limite em reais
  gasto: number         // quanto já foi gasto no mês
  restante: number      // limite − gasto (negativo se estourou)
  pct_usado: number     // 0–100+
  estourado: boolean
}

// ── Assinatura ───────────────────────────────────────────────────────────────

/** Serviço recorrente com cobrança periódica. */
export interface Subscription {
  id: string
  name: string
  valor: number
  ciclo: string         // "mensal" | "anual"
  next_billing?: string // DATE (YYYY-MM-DD) — mantido para compatibilidade com o bot
  categoria: string
  status: string
  conta?: string        // nome da conta ou cartão de pagamento vinculado
  // Campos novos adicionados pela migração 002-nami-financas:
  color?: string
  icon_url?: string
  next_billing_day?: number  // dia do mês (1–28)
  dia_util?: number | null   // 5 = quinto dia útil: a data muda a cada mês e vem pronta do servidor
  // Campos da spec 044 (Contas Fixas) — mesma tabela reaproveitada:
  kind?: RecurringKind                  // default 'assinatura' (compat. com dados antigos)
  auto_lancar?: boolean                 // indicador para o job de lançamento automático (spec 048, futuro)
}

/** Tipo de recorrência: 'renda' (spec 071) é entrada recorrente, como salário. */
export type RecurringKind = 'assinatura' | 'conta_fixa' | 'renda'

// ── Status do ciclo corrente (spec 044) ─────────────────────────────────────

/** Uma recorrência (assinatura ou conta fixa) enriquecida com o status do mês. */
export interface RecurringStatusItem extends Subscription {
  cycle_status: 'paga' | 'pendente' | 'atrasada' | 'agendada'
  /** O vencimento deste ciclo. `next_billing` pode ser de um mês que ficou para trás. */
  vence?: string | null
  /** Só quando a conta deste mês chegou com outro valor: aí `valor` é o deste mês e este é o de sempre. */
  valor_cadastrado?: number
}

/** Shape do GET /api/finances/recurring-status */
export interface RecurringStatusResponse {
  items: RecurringStatusItem[]
  custo_fixo_mensal: number
  pendentes_count: number
  /** Soma das rendas recorrentes ainda não recebidas neste ciclo (spec 071). */
  renda_pendente: number
}

// ── Empréstimo pessoa-a-pessoa ───────────────────────────────────────────────

/** Empréstimo informal entre pessoas (completamente separado de Financing). */
export interface PersonalLoan {
  id: string
  direction: 'lent' | 'borrowed'  // "lent" = emprestei, "borrowed" = peguei
  person_name: string
  total_amount: number
  installments: number
  paid_installments: number
  next_due_day?: number    // dia do mês (1–28)
  note?: string
  created_at?: string
}

// ── Empréstimo/Financiamento bancário (PRICE/SAC) — spec 046 ────────────────

/** Dívida bancária unificada — substitui o antigo `financings` (spec 046). */
export interface BankLoan {
  id: string
  name: string
  tipo: string                    // "veiculo" | "consignado" | "pessoal" | "imobiliario" | "outro"
  sistema_amortizacao: 'PRICE' | 'SAC'
  valor_original: number
  taxa_juros_mensal: number        // fração decimal (0.0099 = 0.99%)
  num_parcelas_total: number
  parcelas_pagas: number
  valor_parcela: number
  primeiro_vencimento: string      // YYYY-MM-DD
  conta?: string
  desconto_folha: boolean
  status: string                   // "ativo" | "quitado"
  notes?: string
  saldo_devedor: number            // calculado pelo backend
  parcelas_restantes: number       // calculado pelo backend
  proximo_vencimento?: string | null  // a parcela que "Paguei" quita
  proxima_parcela?: number         // quanto ela custa (no SAC muda todo mês)
}

/** Item da prioridade de quitação (GET /loans/priority) — empréstimo OU cartão. */
export interface PayoffPriorityItem {
  tipo: 'emprestimo' | 'cartao'
  name: string
  taxa_juros_mensal: number
  taxa_juros_anual: number
  saldo_devedor: number
}

// ── Parcelamento (compra parcelada) — spec 041 ──────────────────────────────

/** Grupo de parcelamento com progresso agregado, como listado em GET /installments. */
export interface Installment {
  id: string
  name: string
  total_valor: number
  num_parcelas: number
  valor_parcela: number
  conta: string           // nome de exibição da origem (conta ou cartão)
  account_id?: string | null
  card_id?: string | null
  categoria: string
  first_due: string       // YYYY-MM-DD
  notes?: string | null
  parcelas_pagas: number
  parcelas_pendentes: number
}

/** Uma parcela individual dentro do drill-down de um grupo. */
export interface InstallmentParcela {
  id: string
  numero: number
  data: string    // YYYY-MM-DD
  valor: number
  pago: boolean
  mes_corrente: boolean
}

/** Resposta de GET /installments/{id} — cabeçalho do grupo + linha do tempo. */
export interface InstallmentDetail {
  group: Installment
  parcelas: InstallmentParcela[]
  parcelas_pagas: number
  parcelas_pendentes: number
}

/** Um parcelamento ativo dentro de um cartão (GET /cards/{id}/installments). */
export interface CardInstallment {
  id: string
  name: string
  valor_parcela: number
  num_parcelas: number
  parcelas_pagas: number
  parcelas_pendentes: number
}

// ── Resumo / retrospectiva (spec 071) ────────────────────────────────────────

/** GET /api/finances/stats?year=: StatsPayload do Design System + extensões da Nami. */
export interface NamiStats extends StatsPayload {
  /** Receita por mês (1-12) — `monthly` traz a despesa. */
  monthly_income: { month: number; value: number }[]
  net_worth: { saldo_contas: number; divida_cartoes: number; patrimonio_liquido: number }
}

// ── Lista de Compras (spec 045) ──────────────────────────────────────────────

/** Uma lista de compras nomeada (ativa ou arquivada). */
export interface ShoppingList {
  id: string
  name: string
  status: 'ativa' | 'arquivada'
  transaction_id?: string | null  // preenchido quando a lista foi finalizada
  created_at?: string
}

/** Um item dentro de uma lista de compras. */
export interface ShoppingItem {
  id: string
  name: string
  quantidade?: string | null      // texto livre — ex.: "2kg" (não parseável vira parte do nome)
  unidade?: string | null
  preco_estimado?: number | null
  checked: boolean                // true = no carrinho
  ordem: number
}

/** Shape do GET /api/finances/shopping-lists/{id} */
export interface ShoppingListDetail {
  list: ShoppingList
  items: ShoppingItem[]
  pendentes_count: number
  checked_count: number
  total_estimado: number
}

/** Um item frequente derivado do histórico de listas arquivadas. */
export interface FrequentItem {
  name: string
  count: number
}

// ── Plano do mês — "livre esta semana" (specs 071 e 092) ─────────────────────────────

/** Item de "A pagar": conta fixa, assinatura ou fatura de cartão que vence em breve (ou já venceu). */
export interface PlanPayable {
  kind: 'conta' | 'assinatura' | 'fatura' | 'emprestimo' | 'pessoa'   // os dois últimos são dívidas (US 10)
  id: string            // id da recorrência, do cartão (fatura), do empréstimo ou da dívida com pessoa
  name: string
  valor: number
  due: string           // YYYY-MM-DD
  status: 'pendente' | 'atrasada'
  invoice?: string      // só fatura: "AAAA-MM" do fechamento
  parcela_numero?: number   // só empréstimo: qual parcela é esta
  num_parcelas?: number     // só empréstimo: de quantas
  plano_divida?: boolean    // só fatura: true = `valor` é a parte do mês no plano de dívidas, não a fatura inteira
}

/** Shape do GET /api/finances/plan */
export interface Plan {
  month: string         // YYYY-MM
  is_current: boolean
  renda_recebida: number
  renda_pendente: number
  renda_total: number
  gasto: number
  agendado: number
  pendente: number
  a_sair: number        // agendado + pendente
  livre: number         // pode ser negativo
  livre_por_dia: number | null
  // Só no mês corrente (fora dele vêm nulos), spec 092 US 4:
  semanas_restantes: number | null
  reservado_metas_semana: number | null   // o que as metas pedem nesta semana; já descontado dos dois livres
  metas_separado_mes?: number             // separado para metas neste mês, menos o que voltou; idem
  metas_mes?: { guardado: number; saiu: number }   // renda_total + saiu = gasto + a_sair + guardado + livre
  metas_semana?: { id: string; name: string; icon: string; valor: number }[]
  livre_semana: number | null             // pode ser negativo
  dias_restantes: number
  estourou: boolean
  barra: { gasto: number; a_sair: number; livre: number }
  saldo_contas: number | null
  a_pagar: PlanPayable[]
  top_categorias: { categoria: string; total: number; pct: number }[]
  // Campos da spec 092 (primeira entrega):
  inbox_pendente: number        // reais das compras ainda sem conferir, JÁ descontados de `livre`
  inbox_count: number           // quantas pendências existem no total
  base: 'mes' | 'estimativa'    // "estimativa" = começou (ou recomeçou) no meio deste mês
  tracking_since: string | null // desde que dia a Nami está contando (AAAA-MM-DD)
  needs_setup: boolean          // true = mostrar o assistente de começo no lugar dos números
  loans_fora_do_livre: boolean  // true = há empréstimo ativo que o "livre" ainda não desconta (FR-075)
  // Dívidas (US 10): dizem quando o Início mostra o caminho para "Minhas dívidas" (FR-059).
  tem_divida_atrasada?: boolean
  tem_parcela_divida_mes?: boolean
}

// ── "Pra conferir": pendências vindas do banco (spec 092) ────────────────────

/** Tipo da pendência. "nao_entendi" = o aviso do banco chegou, mas a Nami não soube ler. */
export type InboxKind = 'gasto' | 'entrada' | 'estorno' | 'nao_entendi'

/** Uma movimentação que o banco avisou e que espera o "Tá certo". Ainda não é um lançamento. */
export interface InboxItem {
  id: string
  kind: InboxKind
  source: string
  valor: number | null
  merchant: string | null
  forma: 'credito' | 'debito' | 'pix' | 'boleto' | null
  installments: number
  parcela_inicial?: number      // 4 = a Nami conheceu a compra na 4ª parcela
  occurred_at: string           // instante com fuso
  data: string                  // AAAA-MM-DD, já no dia de São Paulo
  categoria: string
  categoria_origem: 'regra' | 'parecido' | 'lista' | 'nenhuma'
  account_id: string | null
  card_id: string | null
  origem_nome: string | null    // "Nubank"
  /** O gasto (já lançado, ou outra pendência) que parece ser este mesmo. */
  maybe_duplicate_of: { kind: 'transaction' | 'inbox'; id: string; name: string; valor: number; data: string } | null
  /** A conta fixa (ou renda) que este gasto (ou entrada) parece estar pagando. */
  maybe_recurrence: { id: string; name: string; valor: number; due: string } | null
  /** Compras parceladas que este estorno parece cancelar: uma, ou várias iguais, da mais nova para a mais antiga. */
  maybe_installment_refund: InstallmentRefundOption[] | null
  /** A parcela de empréstimo que este débito parece ser (FR-051). `valor_diferente`: o valor não bate com o previsto. */
  maybe_loan?: { id: string; name: string; valor: number; due: string; parcela_numero: number; num_parcelas: number; valor_diferente: boolean } | null
  raw_text: string | null       // texto original do banco (só em "nao_entendi")
  status: 'pending' | 'accepted' | 'ignored'
  transaction_id: string | null
}

/** Uma compra parcelada que um estorno pode cancelar, com o que já foi cobrado e o que ainda viria. */
export interface InstallmentRefundOption {
  id: string                    // o grupo de parcelas: vai em `installment_refund_ids`
  name: string
  total_valor: number
  num_parcelas: number
  first_due: string             // AAAA-MM-DD da 1ª parcela
  parcelas_cobradas: number
  valor_cobrado: number         // o que volta como estorno
  parcelas_futuras: number      // as que serão canceladas
  valor_futuro: number
}

/** Campos que a tela pode corrigir numa pendência (PATCH /inbox/{id}). */
export type InboxPatch = Partial<Pick<InboxItem, 'categoria' | 'valor' | 'merchant' | 'kind' | 'account_id' | 'card_id' | 'data'>>

/** O que a pessoa respondeu às perguntas "é o mesmo?", "é a sua conta?" e "é o estorno desta compra?", por id de pendência. */
export interface InboxChoice {
  /** "É outro gasto" / "É outra": lança separado. */
  force_ids?: string[]
  /** "É essa": id da pendência → id da recorrência que ela paga. */
  recurrence_ids?: Record<string, string>
  /** "É essa" num estorno: id da pendência → id da compra parcelada que ele cancela. */
  installment_refund_ids?: Record<string, string>
  /** "É essa" numa parcela: id da pendência → id do empréstimo que ela paga. */
  loan_ids?: Record<string, string>
}

/** Resposta do POST /inbox/accept. Uma chamada pode dar certo para uns ids e não para outros. */
export interface InboxAcceptResult {
  /** `transaction_id` é null quando o estorno só cancelou parcelas futuras: nada tinha sido cobrado. */
  accepted: { id: string; transaction_id: string | null }[]
  needs_confirmation: InboxItem[]                // parecem repetidos, uma conta fixa ou estorno de parcelado: a tela pergunta antes
  failed: { id: string; message: string }[]
  undo_ids: string[]                             // texto opaco: guardar e devolver inteiro para /inbox/restore
}

// ── Começo em 3 passos (spec 092) ────────────────────────────────────────────

/** GET /setup: as contas fixas comuns que o assistente oferece prontas. */
export interface SetupInfo {
  needs_setup: boolean
  tracking_since: string | null
  contas_sugeridas: { key: string; name: string; categoria: string; icon: string }[]
}

/** Corpo do POST /setup. Passo pulado vai como `null` ou lista vazia. */
export interface SetupBody {
  renda: { valor: number; dia: number } | { valor: number; dia_util: number } | null
  saldo: number | null
  contas: { name: string; categoria: string; valor: number; dia: number; aproximado: boolean }[]
  cartoes: { name: string; last4: string; due_day: number }[]
}

// ── Faturas de cartão derivadas (spec 071) ───────────────────────────────────

export type InvoiceStatus = 'paga' | 'aberta' | 'fechada' | 'atrasada' | 'futura' | 'parcelada'

export interface InvoiceItem {
  id: string | null
  name: string
  valor: number
  data: string
  parcelada: boolean
}

export interface Invoice {
  id: string            // "AAAA-MM" do mês de fechamento
  start: string
  closing: string
  due: string
  total: number
  pago: number
  restante: number
  status: InvoiceStatus
  items: InvoiceItem[]
  dias_atraso?: number            // só fatura atrasada
  custo_atraso?: LateCost | null  // só fatura atrasada; sempre uma estimativa
}

/** Shape do GET /api/finances/cards/{id}/invoices */
export interface CardInvoices {
  card: {
    id: string; name: string; limite: number; closing_day: number; due_day: number
    divida_atual: number; limite_disponivel: number
    parcelas_a_vencer?: number    // já ocupam o limite, mas ainda não são dívida
  }
  invoices: Invoice[]
}

// ── Contas com saldo real (spec 071) ─────────────────────────────────────────

export interface AccountBalance {
  id: string
  name: string
  type: string
  saldo_inicial: number
  saldo_atual: number
}

export interface AccountsOverview {
  accounts: AccountBalance[]
  saldo_total: number
}

// ── Autocompletar lançamento (spec 071) ──────────────────────────────────────

export interface EntrySuggestion {
  name: string
  tipo: 'Despesa' | 'Receita'
  categoria: string
  valor: number
  conta: string
  account_id: string | null
  card_id: string | null
}

// ── Minhas dívidas (spec 092, US 10) ─────────────────────────────────────────

/** Quanto custa deixar uma fatura atrasada. É sempre uma estimativa, nunca o valor do banco. */
export interface LateCost {
  dias_atraso: number
  taxa_usada_mensal: number     // fração (0.145 = 14,5% ao mês)
  taxa_estimada: boolean        // true = o cartão não tem taxa cadastrada, então vale a média do mercado
  custo_acumulado: number
  custo_por_dia: number
  custo_por_mes: number
}

export type DebtKind = 'cartao' | 'emprestimo' | 'pessoa'
/** "mais_cara" economiza juros; "menor_primeiro" dá vitórias rápidas. */
export type DebtOrder = 'mais_cara' | 'menor_primeiro'
export type DebtPace = 'leve' | 'equilibrado' | 'rapido' | 'personalizado'

/** Uma dívida da lista única. Os campos opcionais só existem em alguns tipos. */
export interface Debt {
  id: string
  tipo: DebtKind
  name: string
  saldo: number
  valor_por_mes: number
  taxa_juros_mensal: number
  taxa_estimada: boolean
  situacao: 'atrasada' | 'antes_do_recomeco' | 'parcelada' | 'em_dia' | 'desconto_folha' | 'sem_data'
  /** Venceu antes de "Recomeçar de hoje": ninguém cobra, mas dá para pagar de propósito. */
  parcela_antiga?: { vencimento: string; valor: number } | null
  atrasada: boolean
  dias_atraso: number
  data_termino?: string | null          // AAAA-MM
  data_termino_plano?: string | null    // AAAA-MM, contando o plano
  proximo_vencimento?: string | null    // AAAA-MM-DD (empréstimo e pessoa)
  parcelas_pagas?: number
  num_parcelas_total?: number
  custo_atraso?: LateCost | null
  desconto_folha?: boolean               // true = já sai do salário: nunca pede "Paguei"
  // O mês desta dívida, contando pagamentos feitos por qualquer tela:
  pago_mes?: number
  parte_mes_plano?: number               // quanto o plano (ou a parcela) pede neste mês
  parte_mes_restante?: number            // quanto disso ainda falta
  mes_quitado?: boolean
  faturas_atrasadas?: { invoice_id: string; due: string; restante: number; dias_atraso: number }[]
}

/** O próximo ponto de chegada: a primeira dívida que acaba. */
export interface DebtMilestone { divida_id: string; divida_nome: string; tipo: DebtKind; meses: number; prazo_texto: string; data_termino: string }
/** A dívida que recebe o valor extra agora. */
export interface NextDebt { id: string; tipo: DebtKind; name: string; saldo: number; valor_mes: number; extra_mes: number; meses_quitacao: number; data_termino: string }

export interface ActiveDebtPlan {
  ordem: DebtOrder
  ritmo: DebtPace
  extra_mensal: number
  parte_mes: number
  pago_mes?: number             // quanto já foi pago neste mês, por qualquer tela
  modo_mes_atual: 'normal' | 'minimo'
  quanto_ja_diminuiu: number
  proximo_marco: DebtMilestone | null
  proxima_divida: NextDebt | null
  data_termino: string | null
}

/** GET /debts */
export interface DebtsOverview {
  total_devido: number
  total_por_mes: number
  data_termino_ritmo_atual: string | null
  cobre_juros_ritmo_atual: boolean
  tem_atrasada: boolean
  proximo_marco: DebtMilestone | null
  plano_ativo: ActiveDebtPlan | null
  dividas: Debt[]
}

export interface DebtPaceOption {
  id: Exclude<DebtPace, 'personalizado'>
  nome: string
  marcado: boolean
  extra_mensal: number
  valor_por_mes: number
  sobra_com_folga: number
  data_termino: string | null
  juros_total: number
}

/** GET /debts/plan: os ritmos possíveis para o que cabe no mês. */
export interface DebtPlanOptions {
  capacidade: { renda: number; cabe_extra?: number; cabe_extra_positivo: number }
  precisa_gasto_dia_a_dia: boolean
  ordem: DebtOrder
  ritmos: DebtPaceOption[]
  ritmos_bloqueados?: string[]  // ritmos que não cobrem os juros e por isso não vieram
  minimo_para_cair: number      // só a parte além das parcelas
  minimo_total_mes?: number     // o total por mês a partir do qual a dívida começa a cair
  renegociar_recomendado: boolean
  nao_cabe_no_orcamento: boolean
  valor_possivel_oferecer: number
  comparacao_ordens: { economia_juros_mais_cara: number }
}

/** Corpo do POST /debts/plan. */
export interface SaveDebtPlanBody { ritmo: DebtPace; ordem: DebtOrder; extra_mensal?: number; gasto_dia_a_dia?: number }
/** Corpo do POST /debts/plan/pay. `emprestimo_extra` = além da parcela normal. */
export interface PayDebtBody { tipo: DebtKind | 'emprestimo_extra'; debt_id: string; valor?: number; data?: string; from_account?: string; lanca_despesa?: boolean; /** O vencimento que a tela mostrou: se já foi pago, o servidor avisa em vez de lançar de novo. */ vencimento?: string }
export interface PayDebtResult { /** Já estava pago: nada foi lançado e não há o que desfazer. */ already?: boolean; undo_token: string; quitou?: boolean; valor_liberado_mensal?: number; proxima_divida?: NextDebt | null }

/** POST /debts/renegotiation/compare */
export interface RenegotiationResult {
  saldo_alvo: number
  proposta: { total_pago: number; juros_total: number; taxa_implicita_mensal: number; data_termino: string; cabe_no_mes: boolean | null }
  plano_atual: { quitavel: boolean; juros_total: number | null; data_termino: string | null }
  economia_juros: number | null
  vale_a_pena: boolean
}

/** GET /debts/pay-first */
export interface PayFirst { ordem: { id: string; tipo: DebtKind; name: string; valor_mes: number; atrasada: boolean; cabe_no_valor: boolean | null }[] }
