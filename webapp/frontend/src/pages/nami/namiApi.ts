// Wrapper tipado sobre lib/api.ts para todos os endpoints de /api/finances/*.
// Centraliza URLs e tipos de resposta — componentes não conhecem a URL diretamente.

import { api, authFetch } from '../../lib/api'
import { writeOrQueue } from '../../lib/offlineWrites'
import type {
  Transaction, Account, Card, BudgetEnvelope, Subscription, RecurringKind,
  PersonalLoan, BankLoan, PayoffPriorityItem, Category,
  Installment, InstallmentDetail, CardInstallment,
  RecurringStatusResponse, ShoppingList, ShoppingListDetail, ShoppingItem, FrequentItem,
  Plan, CardInvoices, AccountsOverview, EntrySuggestion, NamiStats,
  InboxItem, InboxPatch, InboxChoice, InboxAcceptResult, SetupInfo, SetupBody,
  DebtsOverview, DebtPlanOptions, DebtOrder, SaveDebtPlanBody, PayDebtBody, PayDebtResult, RenegotiationResult, PayFirst,
} from './types'

export const namiApi = {

  // ── Plano do mês e resumo (spec 071) ─────────────────────────────────────────

  /** Plano do mês: renda, gasto, o que ainda vai sair e quanto está livre na semana e no mês. Mês vazio = corrente. */
  getPlan: (month: string = ''): Promise<Plan> =>
    api.get(`/api/finances/plan${month ? `?month=${month}` : ''}`),

  /** Retrospectiva no contrato StatsPayload do Design System. Sem `month` = ano inteiro. */
  getStats: (year: number, month?: number): Promise<NamiStats> =>
    api.get(`/api/finances/stats?year=${year}${month ? `&month=${month}` : ''}`),

  // ── "Pra conferir" (spec 092) ─────────────────────────────────────────────────

  /** Pendências do banco, as mais antigas primeiro. `total` conta todas; `items` traz só até `limit`. */
  getInbox: (limit: number = 3): Promise<{ items: InboxItem[]; total: number; total_valor: number }> =>
    api.get(`/api/finances/inbox?limit=${limit}`),

  /** Corrige uma pendência (categoria, valor, nome…) sem lançar nada ainda. */
  // `antes`: só os campos que mudaram, com o valor antigo. Mandar `antes` de volta desfaz a edição inteira.
  updateInbox: (id: string, body: InboxPatch): Promise<{ item: InboxItem; antes: InboxPatch }> =>
    api.patch(`/api/finances/inbox/${id}`, body),

  /** "Tá certo": vira lançamento. `forceIds` = "é outro gasto", lança mesmo parecendo repetido. */
  acceptInbox: (ids: string[], choice: InboxChoice = {}): Promise<InboxAcceptResult> =>
    api.post('/api/finances/inbox/accept', { ids, ...choice }),

  /** Tira da caixa sem lançar. */
  ignoreInbox: (ids: string[]): Promise<{ ignored: string[]; undo_ids: string[] }> =>
    api.post('/api/finances/inbox/ignore', { ids }),

  /** Desfazer de aceitar ou ignorar: a pendência volta e o lançamento criado some. */
  restoreInbox: (ids: string[]): Promise<{ restored: InboxItem[] }> =>
    api.post('/api/finances/inbox/restore', { ids }),

  /** Categorias mais usadas nos últimos 90 dias, para trocar com um toque. */
  getTopCategories: (limit: number = 6): Promise<{ items: string[] }> =>
    api.get(`/api/finances/categories/top?limit=${limit}`),

  // ── Começo e recomeço (spec 092) ──────────────────────────────────────────────

  getSetup: (): Promise<SetupInfo> => api.get('/api/finances/setup'),

  /** Grava o assistente inteiro de uma vez; o `undo_token` desfaz tudo o que foi criado. */
  saveSetup: (body: SetupBody): Promise<{ undo_token: string; tracking_since: string }> =>
    api.post('/api/finances/setup', body),

  /** Não mostrar o assistente de novo. */
  skipSetup: (): Promise<{ undo_token: string }> => api.post('/api/finances/setup/skip', {}),

  /** "Recomeçar de hoje": os números contam a partir de hoje; nada é apagado. */
  restartSetup: (): Promise<{ undo_token: string; tracking_since: string }> => api.post('/api/finances/setup/restart', {}),

  undoSetup: (undoToken: string): Promise<{ status: string }> =>
    api.post('/api/finances/setup/undo', { undo_token: undoToken }),

  // ── Categorias ───────────────────────────────────────────────────────────────

  getCategories: (): Promise<Category[]> =>
    api.get('/api/finances/categories'),

  // ── Transações ───────────────────────────────────────────────────────────────

  /**
   * Lançamentos num intervalo, com busca no servidor (nome e notas, em todos os meses) e filtro por
   * conta/cartão. `limit` busca uma a mais para saber se há mais páginas (`has_more`).
   */
  listTransactions: (opts: {
    start?: string; end?: string; q?: string; tipo?: string; categoria?: string
    account_id?: string; card_id?: string; limit?: number; offset?: number
  } = {}): Promise<{ transactions: Transaction[]; has_more?: boolean }> => {
    const params = new URLSearchParams()
    if (opts.start)      params.set('start_date', opts.start)
    if (opts.end)        params.set('end_date', opts.end)
    if (opts.q)          params.set('q', opts.q)
    if (opts.tipo)       params.set('tipo', opts.tipo)
    if (opts.categoria)  params.set('categoria', opts.categoria)
    if (opts.account_id) params.set('account_id', opts.account_id)
    if (opts.card_id)    params.set('card_id', opts.card_id)
    if (opts.limit)      params.set('limit', String(opts.limit))
    if (opts.offset)     params.set('offset', String(opts.offset))
    return api.get(`/api/finances/transactions?${params.toString()}`)
  },

  /** Monta a URL de exportação CSV — navegação same-origin já leva o cookie de sessão. */
  exportTransactionsUrl: (opts: { start?: string; end?: string; categoria?: string; tipo?: string } = {}): string => {
    const params = new URLSearchParams()
    if (opts.start)     params.set('start_date', opts.start)
    if (opts.end)       params.set('end_date', opts.end)
    if (opts.categoria) params.set('categoria', opts.categoria)
    if (opts.tipo)      params.set('tipo', opts.tipo)
    return `/api/finances/transactions/export?${params.toString()}`
  },

  /** Como lançar algo parecido com o que já foi lançado (categoria e conta/cartão da última vez). */
  suggestEntry: (q: string): Promise<{ suggestions: EntrySuggestion[] }> =>
    api.get(`/api/finances/suggest?q=${encodeURIComponent(q)}`),

  createTransaction: (body: {
    name: string; valor: number; tipo: string; categoria: string;
    conta?: string; card_id?: string; data?: string; notes?: string;
    person_ids?: string[];
  }, key?: string): Promise<{ status: string; id: string }> =>
    // Funciona sem internet: guarda no aparelho e envia depois (id vazio = ainda não existe no servidor).
    writeOrQueue<{ status: string; id: string }>('POST', '/api/finances/transactions', body, key)
      .then((w) => (w.queued ? { status: 'queued', id: '' } : w.data)),

  updateTransaction: (id: string, body: {
    name?: string; valor?: number; tipo?: string; categoria?: string;
    conta?: string; card_id?: string; data?: string; notes?: string;
  }): Promise<{ status: string }> =>
    api.patch(`/api/finances/transactions/${id}`, body),

  deleteTransaction: (id: string): Promise<{ status: string }> =>
    api.del(`/api/finances/transactions/${id}`),

  /**
   * Transferência atômica: conta → conta, ou conta → cartão (`to_card`, que é pagar a fatura).
   * Não conta como receita nem despesa; origem sai negativa e destino entra positivo.
   */
  createTransfer: (body: {
    from_account: string; to_account?: string; to_card?: string; valor: number; data?: string; notes?: string;
  }): Promise<{ status: string; transfer_id: string }> =>
    api.post('/api/finances/transfers', body),

  /** Apaga a transferência (ou o pagamento de fatura) inteira: as duas pontas de uma vez. */
  deleteTransfer: (transferId: string): Promise<{ status: string; deleted: number }> =>
    api.del(`/api/finances/transfers/${transferId}`),

  // ── Contas ───────────────────────────────────────────────────────────────────

  getAccounts: (): Promise<{ accounts: Account[] }> =>
    api.get('/api/finances/accounts'),

  /** Saldo REAL de cada conta (saldo inicial + movimentos) e o total — spec 071. */
  getAccountsOverview: (): Promise<AccountsOverview> =>
    api.get('/api/finances/accounts/overview'),

  createAccount: (body: {
    name: string; type: string; balance_inicial: number;
    color?: string; short?: string; icon_url?: string;
  }): Promise<{ status: string }> =>
    api.post('/api/finances/accounts', body),

  updateAccount: (id: string, body: {
    name?: string; institution?: string; notes?: string; balance_inicial?: number;
    color?: string; short?: string; icon_url?: string;
  }): Promise<{ status: string }> =>
    api.patch(`/api/finances/accounts/${id}`, body),

  deleteAccount: (id: string): Promise<{ status: string }> =>
    api.del(`/api/finances/accounts/${id}`),

  // ── Cartões ──────────────────────────────────────────────────────────────────

  getCards: (): Promise<{ cards: Card[] }> =>
    api.get('/api/finances/cards'),

  createCard: (body: {
    name: string; account_name: string; limite: number;
    closing_day: number; due_day: number; taxa_juros_mensal?: number;
    brand?: string; last4?: string; grad?: string;
  }): Promise<{ status: string }> =>
    api.post('/api/finances/cards', body),

  updateCard: (id: string, body: {
    name?: string; limite?: number; taxa_juros_mensal?: number;
    closing_day?: number; due_day?: number;
    brand?: string; last4?: string; grad?: string;
  }): Promise<{ status: string }> =>
    api.patch(`/api/finances/cards/${id}`, body),

  deleteCard: (id: string): Promise<{ status: string }> =>
    api.del(`/api/finances/cards/${id}`),

  /**
   * Paga a fatura: transferência da conta vinculada ao cartão (ou `fromAccount`) para o cartão.
   * Debita a conta e abate a dívida, sem contar como receita nem despesa (spec 071).
   */
  payCardBill: (cardId: string, valor: number, opts: { data?: string; fromAccount?: string } = {}): Promise<{ status: string; transfer_id: string }> =>
    api.post(`/api/finances/cards/${cardId}/payment`, { valor, data: opts.data ?? '', from_account: opts.fromAccount ?? '' }),

  /** Faturas derivadas: atual, anteriores em aberto e as próximas já comprometidas (spec 071). */
  getCardInvoices: (cardId: string, months: number = 3): Promise<CardInvoices> =>
    api.get(`/api/finances/cards/${cardId}/invoices?months=${months}`),

  // ── Orçamentos ───────────────────────────────────────────────────────────────

  /** Envelopes do mês: limite, gasto e % usado de cada categoria com orçamento. */
  getBudgets: (month: string): Promise<{ month: string; envelopes: BudgetEnvelope[] }> =>
    api.get(`/api/finances/budgets?month=${month}`),

  createBudget: (body: {
    month: string; categoria: string; limite: number;
  }): Promise<{ status: string }> =>
    api.post('/api/finances/budgets', body),

  deleteBudget: (month: string, categoria: string): Promise<{ status: string }> =>
    api.del(`/api/finances/budgets/${month}/${categoria}`),

  // ── Assinaturas ──────────────────────────────────────────────────────────────

  /** kind: 'assinatura' | 'conta_fixa' | 'renda' — vazio/omitido traz todos. */
  getSubscriptions: (status: string = 'ativa', kind?: RecurringKind): Promise<{ subscriptions: Subscription[] }> =>
    api.get(`/api/finances/subscriptions?status=${status}${kind ? `&kind=${kind}` : ''}`),

  createSubscription: (body: {
    name: string; valor: number; ciclo: string;
    next_billing?: string; next_billing_day?: number; categoria?: string;
    color?: string; icon_url?: string; conta?: string;
    kind?: RecurringKind; auto_lancar?: boolean;
  }): Promise<{ status: string }> =>
    api.post('/api/finances/subscriptions', body),

  updateSubscription: (id: string, body: {
    name?: string; valor?: number; ciclo?: string; next_billing?: string;
    conta?: string; status?: string; notes?: string;
    color?: string; icon_url?: string; next_billing_day?: number;
    kind?: RecurringKind; auto_lancar?: boolean;
  }): Promise<{ status: string }> =>
    api.patch(`/api/finances/subscriptions/${id}`, body),

  deleteSubscription: (id: string): Promise<{ status: string }> =>
    api.del(`/api/finances/subscriptions/${id}`),

  // ── Contas Fixas (spec 044) ────────────────────────────────────────────────

  /** Status do ciclo corrente de cada recorrência (paga/pendente/atrasada/agendada). */
  getRecurringStatus: (kind?: RecurringKind): Promise<RecurringStatusResponse> =>
    api.get(`/api/finances/recurring-status${kind ? `?kind=${kind}` : ''}`),

  /** Confirma o pagamento com o valor real — lança a despesa e rola o vencimento (atômico). */
  paySubscription: (id: string, body: { valor: number; data?: string; conta?: string; vencimento?: string }): Promise<{ status: string; transaction_id: string; already?: boolean }> =>
    api.post(`/api/finances/subscriptions/${id}/pay`, body),

  /** Desfaz o "Paguei": apaga o lançamento e devolve o vencimento anterior. */
  undoPaySubscription: (id: string, transactionId: string): Promise<{ status: string }> =>
    api.post(`/api/finances/subscriptions/${id}/pay/undo`, { transaction_id: transactionId }),

  /** Pula o ciclo corrente sem lançar despesa. */
  skipSubscriptionCycle: (id: string): Promise<{ status: string }> =>
    api.post(`/api/finances/subscriptions/${id}/skip`, {}),

  // ── Empréstimos pessoa-a-pessoa (spec 046) ────────────────────────────────────

  getPersonalLoans: (direction?: string): Promise<{ loans: PersonalLoan[] }> =>
    api.get(`/api/finances/personal-loans${direction ? `?direction=${direction}` : ''}`),

  createPersonalLoan: (body: {
    direction: string; person_name: string; total_amount: number;
    installments: number; paid_installments?: number;
    next_due_day?: number; note?: string; due_date?: string; monthly_amount?: number;
  }): Promise<{ status: string; id: string }> =>
    api.post('/api/finances/personal-loans', body),

  updatePersonalLoan: (id: string, body: {
    person_name?: string; total_amount?: number; installments?: number;
    paid_installments?: number; next_due_day?: number; clear_schedule?: boolean; note?: string;
  }): Promise<{ status: string }> =>
    api.patch(`/api/finances/personal-loans/${id}`, body),

  /** Registra parcela paga do empréstimo p2p — só avança o contador, sem lançar despesa. */
  payPersonalLoanInstallment: (id: string): Promise<{ status: string; paid_installments: number; installments: number; undo_token?: string }> =>
    api.post(`/api/finances/personal-loans/${id}/payment`, {}),

  deletePersonalLoan: (id: string): Promise<{ status: string }> =>
    api.del(`/api/finances/personal-loans/${id}`),

  // ── Empréstimos bancários / financiamentos unificados (spec 046) ─────────────

  getLoans: (status: string = 'ativo'): Promise<{ loans: BankLoan[]; count: number }> =>
    api.get(`/api/finances/loans?status=${status}`),

  registerLoan: (body: {
    desconto_folha?: boolean;
    nome: string; tipo: string; sistema?: string; valor_original: number;
    taxa_juros_mensal: number; prazo_meses: number; parcelas_pagas?: number;
    valor_parcela: number; data_inicio?: string; conta: string;
  }): Promise<{ status: string; id: string }> =>
    api.post('/api/finances/loans', body),

  /** Edita o contrato. `conta` tira da folha (obrigatória se ele não tinha conta); o `undo_token` desfaz só o que mudou. */
  updateLoan: (id: string, body: {
    name?: string; notes?: string; status?: string; parcelas_pagas?: number; desconto_folha?: boolean; conta?: string;
  }): Promise<{ status: string; undo_token?: string; conta?: string; account_id?: string | null; desconto_folha?: boolean; parcelas_pagas?: number }> =>
    api.patch(`/api/finances/loans/${id}`, body),

  deleteLoan: (id: string): Promise<{ status: string }> =>
    api.del(`/api/finances/loans/${id}`),

  /** Registra a parcela do mês — avança o contador, recalcula saldo e lança a despesa. */
  payLoanInstallment: (id: string, data?: string): Promise<{
    status: string; parcelas_pagas: number; parcelas_restantes: number;
    saldo_restante: number; transaction_id: string; message: string; undo_token: string
  }> =>
    api.post(`/api/finances/loans/${id}/payment`, { data: data ?? '' }),

  simulatePayoff: (id: string): Promise<{
    valor_quitacao: number; custo_continuar_pagando: number; economia_quitando_agora: number; message: string
  }> =>
    api.post(`/api/finances/loans/${id}/simulate/payoff`, {}),

  simulateAmortization: (id: string, extra_value: number): Promise<{
    parcelas_eliminadas: number; economia_juros: number; message: string
  }> =>
    api.post(`/api/finances/loans/${id}/simulate/amortization`, { extra_value }),

  simulateAccelerated: (id: string, extra_monthly: number): Promise<{
    meses_atual: number; meses_novo: number; meses_economizados: number; economia_juros: number; message: string
  }> =>
    api.post(`/api/finances/loans/${id}/simulate/accelerated`, { extra_monthly }),

  getPayoffPriority: (): Promise<{ priority: PayoffPriorityItem[]; recomendacao: string }> =>
    api.get('/api/finances/loans/priority'),

  // ── Minhas dívidas (spec 092, US 10) ──────────────────────────────────────────

  /** Cartões, empréstimos e dívidas com pessoas numa lista só, com os totais e o plano ativo. */
  getDebts: (): Promise<DebtsOverview> => api.get('/api/finances/debts'),

  /** Os ritmos possíveis. `gasto`: gasto do dia a dia, quando ainda não há histórico. */
  getDebtPlan: (ordem?: DebtOrder, gasto?: number): Promise<DebtPlanOptions> => {
    const q = new URLSearchParams()
    if (ordem) q.set('ordem', ordem)
    if (gasto !== undefined) q.set('gasto_dia_a_dia', String(gasto))
    return api.get(`/api/finances/debts/plan${q.size > 0 ? `?${q}` : ''}`)
  },

  saveDebtPlan: (body: SaveDebtPlanBody): Promise<{ undo_token: string }> => api.post('/api/finances/debts/plan', body),

  /** "Este mês só o mínimo" e a volta ao ritmo normal. */
  setDebtMonthMode: (modo: 'minimo' | 'normal'): Promise<{ undo_token: string }> => api.post('/api/finances/debts/plan/month-mode', { modo }),

  /** Paga a parte do mês de uma dívida; o "livre" não muda. */
  payDebt: (body: PayDebtBody): Promise<PayDebtResult> => api.post('/api/finances/debts/plan/pay', body),

  compareRenegotiation: (parcelas: number, valor: number): Promise<RenegotiationResult> =>
    api.post('/api/finances/debts/renegotiation/compare', { proposta_parcelas: parcelas, proposta_valor_parcela: valor }),

  getPayFirst: (): Promise<PayFirst> => api.get('/api/finances/debts/pay-first'),

  /** Desfaz qualquer ação de dívida pelo recibo dela. */
  undoDebt: (undoToken: string): Promise<{ status: string }> => api.post('/api/finances/debts/undo', { undo_token: undoToken }),

  /** Registra que uma fatura foi parcelada com o banco: ela sai do atraso e as parcelas vão para os próximos meses. */
  parcelInvoice: (cardId: string, invoiceId: string, body: { num_parcelas: number; valor_parcela: number }): Promise<{ undo_token: string }> =>
    api.post(`/api/finances/cards/${cardId}/invoices/${invoiceId}/installment-plan`, body),

  /** Dívida com pessoa perdoada ou acertada por fora: sai da lista sem lançar gasto. */
  resolvePersonalLoan: (id: string): Promise<{ undo_token: string }> => api.post(`/api/finances/personal-loans/${id}/resolve`, {}),

  // ── Parcelamentos (compras parceladas) ────────────────────────────────────────

  getInstallments: (status: string = 'ativo'): Promise<{ installments: Installment[] }> =>
    api.get(`/api/finances/installments?status=${status}`),

  getInstallmentDetail: (id: string): Promise<InstallmentDetail> =>
    api.get(`/api/finances/installments/${id}`),

  createInstallment: (body: {
    name: string; valor_total: number; num_parcelas: number;
    conta?: string; card_id?: string; categoria?: string; data_inicio?: string;
  }): Promise<{ status: string; group_id: string }> =>
    api.post('/api/finances/installments', body),

  /** Edita nome/notas do grupo — valores financeiros são imutáveis. */
  updateInstallment: (id: string, body: { name?: string; notes?: string }): Promise<{ status: string }> =>
    api.patch(`/api/finances/installments/${id}`, body),

  cancelInstallment: (id: string): Promise<{ status: string }> =>
    api.post(`/api/finances/installments/${id}/cancel`, {}),

  deleteInstallment: (id: string): Promise<{ status: string }> =>
    api.del(`/api/finances/installments/${id}`),

  getFutureCommitments: (month: string): Promise<{
    month: string; total_parcelas: number; total_assinaturas: number; total: number
  }> =>
    api.get(`/api/finances/commitments/${month}`),

  getCardInstallments: (cardId: string): Promise<{
    installments: CardInstallment[]; monthly_commitment: number; ends_month: string | null
  }> =>
    api.get(`/api/finances/cards/${cardId}/installments`),

  // ── Lista de Compras (spec 045) ────────────────────────────────────────────

  getShoppingLists: (status: string = 'ativa'): Promise<{ lists: ShoppingList[] }> =>
    api.get(`/api/finances/shopping-lists?status=${status}`),

  createShoppingList: (name: string): Promise<{ status: string; id: string }> =>
    api.post('/api/finances/shopping-lists', { name }),

  /** Renomeia e/ou muda o status da lista (não permite reabrir uma lista já finalizada). */
  updateShoppingList: (listId: string, body: { name?: string; status?: string }): Promise<{ status: string }> =>
    api.patch(`/api/finances/shopping-lists/${listId}`, body),

  /** Remove a lista e seus itens — bloqueado no backend se a lista já foi finalizada. */
  deleteShoppingList: (listId: string): Promise<{ status: string }> =>
    api.del(`/api/finances/shopping-lists/${listId}`),

  getShoppingList: (listId: string): Promise<ShoppingListDetail> =>
    api.get(`/api/finances/shopping-lists/${listId}`),

  /** Adiciona um ou mais itens numa frase só (ex.: "arroz, feijão 2kg, leite"). */
  addShoppingItems: (listId: string, items: string): Promise<{ status: string; items: ShoppingItem[] }> =>
    api.post(`/api/finances/shopping-lists/${listId}/items`, { items }),

  updateShoppingItem: (itemId: string, body: {
    name?: string; quantidade?: string; unidade?: string; preco_estimado?: number; checked?: boolean;
  }): Promise<{ status: string }> =>
    api.patch(`/api/finances/shopping-items/${itemId}`, body),

  deleteShoppingItem: (itemId: string): Promise<{ status: string }> =>
    api.del(`/api/finances/shopping-items/${itemId}`),

  /** Lança a despesa (Supermercado) e arquiva a lista — atômico; abre a próxima lista ativa. */
  finishShopping: (listId: string, body: { valor_total: number; conta?: string; card_id?: string }): Promise<{
    status: string; transaction_id: string; new_list_id: string
  }> =>
    api.post(`/api/finances/shopping-lists/${listId}/finish`, body),

  getFrequentItems: (limit: number = 10): Promise<{ items: FrequentItem[] }> =>
    api.get(`/api/finances/shopping-lists/frequent?limit=${limit}`),

  // ── Upload de ícone ───────────────────────────────────────────────────────────

  uploadIcon: async (file: File): Promise<{ url: string }> => {
    // Usa authFetch pois api.post não suporta multipart/form-data (ele já envia cookie/bearer)
    const form = new FormData()
    form.append('file', file)
    const res = await authFetch('/api/finances/uploads/icon', {
      method: 'POST',
      body: form,
    })
    if (!res.ok) {
      const err = await res.json().catch(() => ({}))
      throw new Error(err.detail ?? 'Erro ao enviar imagem')
    }
    return res.json()
  },
}
