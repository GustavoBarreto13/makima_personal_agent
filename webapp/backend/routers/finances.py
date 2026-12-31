"""Router de finanças — expõe as tools da Nami como endpoints REST.

Cada endpoint embrulha diretamente uma função de tool da Nami.
As tools retornam dicts com "status": "ok"/"error" — o router
converte "error" em HTTP 400 e "ok" em HTTP 200/201.

Usage:
    # Em main.py:
    from webapp.backend.routers import finances as finances_router
    app.include_router(finances_router.router, prefix="/api/finances", tags=["finances"])
"""

import logging

# Imports do FastAPI: APIRouter (agrupa rotas), Depends (injeção de dependências),
# HTTPException (lança erros HTTP), Query (extrai query params tipados)
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query

# BaseModel é a base para todos os modelos Pydantic (validação de body da requisição)
from pydantic import BaseModel, Field, model_validator

# Optional permite que campos sejam None além do tipo normal (ex.: Optional[float] = None)
from typing import Optional

# timedelta é usado para calcular datas padrão (primeiro do mês seguinte, etc.)
from datetime import date, timedelta

# require_user é a dependência de autenticação — bloqueia rotas não autenticadas
from webapp.backend.deps import require_user

# ─── Tools da Nami — importadas diretamente (sem instanciar agente) ──────────
# Cada grupo de tools vive em um arquivo separado por domínio

# Transações, assinaturas e helpers gerais
from agents.nami.tools import (
    create_transaction,   # Registra nova transação (despesa ou receita)
    update_transaction,   # Atualiza campos de uma transação existente
    delete_transaction,   # Soft delete — marca deleted=TRUE
    query_expenses,       # Consulta transações com filtros
    get_spending_summary, # Agrupa gastos por categoria/conta/tipo
    get_spending_trend,   # Evolução mensal de gastos
    create_subscription,  # Cadastra assinatura ou conta fixa recorrente (kind, spec 044)
    list_subscriptions,   # Lista recorrências (ativa/encerrada/todas), filtro opcional por kind
    update_subscription,  # Pausa, cancela ou atualiza assinatura/conta fixa
    delete_subscription,  # Soft delete de assinatura — marca deleted=TRUE
    get_recurring_status,  # Status do ciclo corrente (paga/pendente/atrasada) — spec 044
    mark_subscription_paid,  # Confirma pagamento — cria despesa + rola vencimento (atômico, spec 044)
    undo_subscription_payment, # Desfaz o "Paguei" (spec 092)
    skip_subscription_cycle, # Pula o ciclo sem lançar despesa (spec 044)
    create_transfer,       # Par atômico débito/crédito entre contas (spec 043)
    delete_transfer,       # Apaga as duas pontas de uma transferência (spec 071)
    restore_transfer,      # Traz de volta uma transferência apagada, com os lados que tinha
    suggest_entry,         # Autocompletar lançamento a partir do histórico (spec 071)
    _today_date,           # Hoje no fuso America/Sao_Paulo (spec 040) — nunca date.today() (UTC do servidor)
)

# Lista de Compras (spec 045)
from agents.nami.tools_shopping import (
    create_shopping_list,   # Cria lista nomeada nova
    list_shopping_lists,    # Lista listas por status (ativa/arquivada/todas)
    update_shopping_list,   # Renomeia e/ou muda status da lista
    delete_shopping_list,   # Remove a lista e seus itens (bloqueia lista já finalizada)
    add_shopping_items,     # Adiciona um ou mais itens (dedupe + parse de quantidade)
    show_shopping_list,     # Itens de uma lista + contadores + total estimado
    check_shopping_item,    # Marca/desmarca item no carrinho
    update_shopping_item,   # Edita nome/quantidade/unidade/preço
    remove_shopping_item,   # Remove item (exclusão real)
    get_frequent_items,     # Itens mais recorrentes no histórico arquivado
    finish_shopping,        # Lança despesa + arquiva a lista (atômico, spec 045)
)

# Contas financeiras (corrente, poupança, dinheiro, investimento)
from agents.nami.tools_accounts import (
    create_account,       # Cadastra nova conta financeira
    list_accounts,        # Lista contas por status
    get_account_balance,  # Saldo atual de uma conta específica
    get_accounts_overview, # Saldo real de todas as contas + total (patrimônio) — spec 071
    update_account,       # Atualiza campos de uma conta (spec 043 — só faltava expor)
    delete_account,       # Encerra conta — status → 'encerrado'
)

# Cartões de crédito
from agents.nami.tools_credit_cards import (
    register_credit_card,   # Cadastra cartão vinculado a uma conta
    get_card_debt_summary,  # Resumo de dívidas em todos os cartões
    register_card_payment,  # Registra pagamento de fatura
    get_card_invoices,      # Faturas derivadas: atual, em aberto e próximas (spec 071)
    update_credit_card,     # Atualiza campos de um cartão (spec 043 — só faltava expor)
    delete_credit_card,     # Encerra cartão — status → 'encerrado'
)

# Empréstimos e financiamentos
# Plano do mês ("livre pra gastar") e estatísticas no contrato do Design System — spec 071
from agents.nami.tools_plan import get_month_plan
# Caixa "Pra conferir" e começo em 3 passos (spec 092)
from agents.nami.tools_inbox import (
    MAX_IDS, accept_inbox, get_inbox_item, ignore_inbox, list_inbox, restore_inbox, top_categories, update_inbox_item,
)
from agents.nami.dia_util import MAXIMO, proximo_dia_util
from agents.nami.tools_setup import finish_setup, get_setup, restart_tracking, skip_setup, undo_setup
from agents.nami.tools_stats import get_stats_payload

from agents.nami.tools_loans import (
    register_loan,               # Cadastra empréstimo PRICE ou SAC
    list_loans,                  # Lista empréstimos por status
    get_loan_balance,            # Saldo devedor atual de um empréstimo
    delete_loan,                 # Soft delete de empréstimo — marca deleted=TRUE
    update_loan,                 # Edita nome/notas/status/parcelas_pagas — spec 046
    register_loan_payment,       # Registra parcela paga + lança despesa — spec 046 / 092
    undo_loan_payment,           # Desfaz pagamento de parcela de empréstimo — spec 092
    simulate_early_payoff,       # Simulador: quitação antecipada — spec 046
    simulate_amortization,       # Simulador: amortização extraordinária — spec 046
    simulate_accelerated_payment, # Simulador: parcela acelerada — spec 046
    compare_payoff_priority,     # Prioridade de quitação (avalanche/bola de neve) — spec 046 / 092
)

# Minhas dívidas e plano de quitação (spec 092, US 10)
from agents.nami.tools_debts import (
    get_debts_overview,
    simulate_debt_plan,
    save_debt_plan,
    set_debt_plan_month_mode,
    pay_debt_plan_part,
    compare_renegotiation_offer,
    what_to_pay_first,
    create_invoice_installment_plan,
    undo_debt_action,
)

# Empréstimos pessoa-a-pessoa (spec 046 / 092) — mesma camada de lógica usada pelo Telegram
from agents.nami.tools_personal_loans import (
    list_personal_loans,
    create_personal_loan,
    update_personal_loan,
    register_personal_loan_payment,
    resolve_personal_loan,
    delete_personal_loan,
)

# Orçamento por categoria
from agents.nami.tools_budgets import (
    set_budget,        # Define limite mensal para uma categoria
    get_budget_status, # Status de todas as categorias com orçamento no mês
    delete_budget,     # Hard delete de envelope de orçamento
)

# Score de saúde financeira
from agents.nami.tools_health import (
    get_financial_health_score, # Calcula score 0-100 em 4 dimensões
)

# Compras parceladas e comprometimentos futuros
from agents.nami.tools_installments import (
    create_installment,           # Cria grupo + N transações parceladas
    list_installments,            # Lista grupos de parcelamentos
    get_installment_detail,       # Detalhe do grupo + linha do tempo das parcelas (spec 041)
    get_future_commitments,       # Soma parcelas + assinaturas de um mês futuro
    get_card_installments,        # Parcelamentos ativos de um cartão + comprometimento mensal (spec 041)
    cancel_installment_group,     # Cancela parcelas futuras (mantém histórico)
    update_installment_group,     # Atualiza nome/notas do grupo (valores financeiros são imutáveis)
    delete_installment_group_full, # Soft delete completo do grupo (passadas + futuras)
)


# Motivo do erro devolvido pela tool -> código HTTP (o que não estiver aqui vira 400).
_HTTP_POR_ERRO = {"not_found": 404, "conflict": 409, "unavailable": 503}


# ─── Helper interno ───────────────────────────────────────────────────────────

def _celula(texto: str | None) -> str:
    """Impedir que um nome vindo de fora vire fórmula ao abrir o CSV no Excel

    Args:
        texto: Texto que vai para a planilha.

    Returns:
        O mesmo texto, com um apóstrofo na frente se começar como fórmula (=, +, -, @, tabulação).

    Example:
        >>> _celula("=1+1"), _celula("Loja-1")
        ("'=1+1", 'Loja-1')
    """
    limpo = str(texto or "")
    return f"'{limpo}" if limpo.lstrip(" ")[:1] in ("=", "+", "-", "@", "\t", "\r") else limpo


def _check_result(result: dict) -> dict:
    """Verificar o resultado de uma tool da Nami e lançar exceção se houve erro.

    As tools da Nami sempre retornam um dict com "status": "ok" ou "status": "error".
    Esta função centraliza a conversão para exceções HTTP, evitando repetição em
    cada endpoint.

    O código HTTP de sucesso (200 ou 201) é controlado pelo decorador da rota
    (`status_code=201`), não por esta função.

    Args:
        result: Dicionário retornado pela tool da Nami.

    Returns:
        O próprio `result` se status == "ok".

    Raises:
        HTTPException: Se a tool retornou "status": "error": 404, 409 ou 503 conforme o `code`; sem `code`, 400.

    Example:
        >>> _check_result({"status": "ok", "id": "abc"})
        {"status": "ok", "id": "abc"}
    """
    # Se a tool sinalizou erro, converte para o código HTTP que combina com o motivo
    if result.get("status") == "error":
        raise HTTPException(
            status_code=_HTTP_POR_ERRO.get(result.get("code", ""), 400),
            detail=result.get("message", "Erro desconhecido"),
        )
    # Retorna o resultado sem modificação para o cliente
    return result


# ─── Criação do router ────────────────────────────────────────────────────────

# O prefixo "/api/finances" é adicionado em main.py quando este router é incluído
log = logging.getLogger("webapp.finances")

router = APIRouter()


# ═════════════════════════════════════════════════════════════════════════════
# MODELOS PYDANTIC — Validação dos corpos das requisições POST/PATCH
# ═════════════════════════════════════════════════════════════════════════════

class CreateTransactionBody(BaseModel):
    """Corpo da requisição para criar uma transação financeira."""
    name: str                   # Descrição da transação (obrigatório)
    valor: float                # Valor em reais (obrigatório)
    tipo: str                   # "Despesa" ou "Receita" (obrigatório)
    categoria: str = "Inbox"    # Categoria (padrão: Inbox = sem categoria definida)
    conta: str = ""             # Conta de origem/destino (vazio = resolução automática)
    data: str = ""              # Data no formato YYYY-MM-DD (vazio = hoje)
    notes: str = ""             # Observações opcionais
    card_id: str = ""           # ID do cartão (quando a transação é de cartão de crédito)
    person_ids: list[str] = []  # UUIDs de pessoas a vincular (spec 014/047) — opcional, nunca bloqueia


class UpdateTransactionBody(BaseModel):
    """Corpo da requisição para atualizar campos de uma transação.

    Todos os campos são opcionais — só os enviados serão alterados.
    """
    name: str = ""              # Novo nome (vazio = não altera)
    valor: Optional[float] = None  # Novo valor (None = não altera)
    tipo: str = ""              # Novo tipo (vazio = não altera)
    categoria: str = ""         # Nova categoria (vazio = não altera)
    conta: str = ""             # Nova conta (vazio = não altera)
    data: str = ""              # Nova data (vazio = não altera)
    notes: str = ""             # Novas observações (vazio = não altera)
    card_id: str = ""           # Novo cartão de origem (spec 043) — tem prioridade sobre conta


class CreateAccountBody(BaseModel):
    """Corpo da requisição para cadastrar uma conta financeira."""
    name: str                       # Nome da conta (ex.: "NuConta", "Itaú")
    type: str                       # Tipo: "corrente" | "poupanca" | "dinheiro" | "investimento"
    data_inicio: str = ""           # Data de início no formato YYYY-MM-DD (vazio = hoje)
    balance_inicial: float = 0.0   # Saldo inicial em reais
    # Campos visuais adicionados pela webapp (migração 002)
    color: Optional[str] = None     # Cor de fundo do avatar (ex.: "#3B82C4" ou "oklch(...)")
    short: Optional[str] = None     # Sigla curta para o avatar (máx 2-3 chars, ex.: "NU", "IT")
    icon_url: Optional[str] = None  # URL de ícone personalizado (upload ou URL pública)


class UpdateAccountBody(BaseModel):
    """Corpo da requisição para atualizar campos de uma conta existente (spec 043).

    Todos os campos são opcionais — só os enviados serão alterados.
    """
    name: Optional[str] = None
    institution: Optional[str] = None
    notes: Optional[str] = None
    balance_inicial: Optional[float] = None
    color: Optional[str] = None
    short: Optional[str] = None
    icon_url: Optional[str] = None


class RegisterCreditCardBody(BaseModel):
    """Corpo da requisição para cadastrar um cartão de crédito."""
    name: str                          # Nome do cartão (ex.: "Nubank", "Itaú Platinum")
    account_name: str                  # Conta corrente/poupança vinculada
    limite: float = 0.0               # Limite total do cartão
    taxa_juros_mensal: float = 0.0    # Taxa de juros mensal decimal (ex.: 0.15 = 15%)
    closing_day: int = 1              # Dia do fechamento da fatura (1-31)
    due_day: int = 10                 # Dia do vencimento da fatura (1-31)
    divida_inicial: float = 0.0      # Dívida atual em reais (padrão: 0)
    # Campos visuais adicionados pela webapp (migração 002)
    brand: Optional[str] = None        # Bandeira do cartão (ex.: "Mastercard", "Visa")
    last4: Optional[str] = None        # Últimos 4 dígitos do cartão (exibidos no plástico)
    grad: Optional[str] = None         # Gradiente CSS do plástico (ex.: "linear-gradient(...)")


class UpdateCardBody(BaseModel):
    """Corpo da requisição para atualizar campos de um cartão existente (spec 043).

    Todos os campos são opcionais — só os enviados serão alterados.
    """
    name: Optional[str] = None
    limite: Optional[float] = None
    taxa_juros_mensal: Optional[float] = None
    closing_day: Optional[int] = None
    due_day: Optional[int] = None
    brand: Optional[str] = None
    last4: Optional[str] = None
    grad: Optional[str] = None


class CardPaymentBody(BaseModel):
    """Corpo da requisição para registrar pagamento de fatura de cartão."""
    valor: float    # Valor pago em reais (obrigatório)
    data: str = ""  # Data do pagamento (vazio = hoje)
    from_account: str = ""  # Conta de onde sai o dinheiro (vazio = a conta vinculada ao cartão)


class RegisterLoanBody(BaseModel):
    """Corpo da requisição para cadastrar um empréstimo ou financiamento."""
    nome: str                    # Nome do empréstimo (ex.: "Carro Onix")
    tipo: str                    # "veiculo" | "consignado" | "pessoal" | "imobiliario" | "outro"
    sistema: str = "PRICE"       # Sistema de amortização: "PRICE" (parcela fixa) ou "SAC"
    valor_original: float = 0.0  # Valor total financiado em reais
    taxa_juros_mensal: float = 0.0  # Taxa mensal decimal (ex.: 0.0099 = 0.99%)
    prazo_meses: int = 0         # Total de parcelas do contrato
    parcelas_pagas: int = 0      # Quantas parcelas já foram pagas
    valor_parcela: float = 0.0   # Valor da parcela atual
    data_inicio: str = ""        # Data da 1ª parcela (vazio = hoje)
    conta: str = ""              # Conta de débito das parcelas
    desconto_folha: bool = False  # True = descontado direto no salário (FR-050)


class UpdateLoanBody(BaseModel):
    """Corpo da requisição para editar um empréstimo/financiamento (spec 046 / 092)."""
    name: str = ""
    notes: str = ""
    status: str = ""                        # "ativo" ou "quitado"
    parcelas_pagas: Optional[int] = None
    desconto_folha: Optional[bool] = None   # True = já sai direto do salário (FR-050)
    conta: Optional[str] = None             # Conta de débito (obrigatória ao sair da folha sem conta)


class RegisterLoanPaymentBody(BaseModel):
    """Corpo da requisição para registrar parcela paga de um empréstimo (spec 046 / 092)."""
    data: str = ""                # Data do pagamento YYYY-MM-DD (vazio = hoje)
    valor: Optional[float] = None  # Valor real pago (opcional; padrão = parcela do contrato)


class UndoLoanPaymentBody(BaseModel):
    """Qual pagamento de parcela de empréstimo desfazer (spec 092, FR-077)."""
    transaction_id: str = ""
    undo_token: str = ""


class InvoiceInstallmentPlanBody(BaseModel):
    """Corpo da requisição para registrar o parcelamento de uma fatura (spec 092, FR-054)."""
    num_parcelas: int = Field(ge=2, le=60)
    valor_parcela: float = Field(gt=0)
    taxa_juros_mensal: Optional[float] = None
    first_due: str = ""


class SaveDebtPlanBody(BaseModel):
    """Corpo da requisição para salvar/atualizar o plano de quitação de dívidas (spec 092, US 10)."""
    ritmo: str = "equilibrado"
    ordem: str = "mais_cara"
    extra_mensal: Optional[float] = None
    folga_mensal: Optional[float] = None
    gasto_dia_a_dia: Optional[float] = None
    origem_nota: Optional[str] = None
    marcar_origem_perguntada: bool = False


class DebtPlanMonthModeBody(BaseModel):
    """Corpo da requisição para alternar um mês entre 'minimo' e 'normal' (US 10, cenário 13)."""
    modo: str = "minimo"
    month: str = ""


class PayDebtPlanBody(BaseModel):
    """Corpo da requisição para registrar o pagamento da parte do mês de uma dívida (FR-071/SC-016)."""
    tipo: str  # "cartao" | "emprestimo" | "emprestimo_extra" | "pessoa"
    debt_id: str
    valor: Optional[float] = None
    data: str = ""
    from_account: str = ""
    lanca_despesa: bool = False
    vencimento: str = ""  # Vencimento que a tela mostrou, em empréstimo e pessoa (vazio = cliente antigo)


class CompareRenegotiationBody(BaseModel):
    """Corpo da requisição para comparar uma proposta de renegociação com o plano atual (FR-070)."""
    proposta_parcelas: int = Field(ge=1, le=240)
    proposta_valor_parcela: float = Field(gt=0)
    debt_ids: Optional[list[str]] = None
    saldo_alvo: Optional[float] = None
    taxa_atual_mensal: Optional[float] = None


class DebtUndoBody(BaseModel):
    """Token de Desfazer de qualquer ação de Minhas dívidas (FR-077)."""
    undo_token: str


class SimulateAmortizationBody(BaseModel):
    """Corpo da requisição do simulador de amortização extraordinária (spec 046)."""
    extra_value: float


class SimulateAcceleratedBody(BaseModel):
    """Corpo da requisição do simulador de parcela acelerada (spec 046)."""
    extra_monthly: float


class SetBudgetBody(BaseModel):
    """Corpo da requisição para definir orçamento mensal de uma categoria."""
    month: str        # Mês no formato YYYY-MM (ex.: "2026-06")
    categoria: str    # Nome da categoria (deve estar em CATEGORIES)
    limite: float     # Limite máximo de gastos em reais


class CreateSubscriptionBody(BaseModel):
    """Corpo da requisição para cadastrar uma recorrência (assinatura ou conta fixa)."""
    name: str                         # Nome da assinatura/conta (ex.: "Netflix", "Luz")
    valor: float                      # Valor mensal ou anual em reais (esperado, se conta fixa)
    conta: str = ""                   # Conta de débito (vazio = resolução automática)
    ciclo: str = "mensal"             # "mensal" ou "anual"
    next_billing: str = ""            # Data da próxima cobrança no formato YYYY-MM-DD (vazio = 1º do mês seguinte)
    categoria: str = "Assinaturas"   # Categoria (padrão: Assinaturas)
    # Campos visuais adicionados pela webapp (migração 002)
    color: Optional[str] = None          # Cor de fundo do ícone (ex.: "#E50914" para Netflix)
    icon_url: Optional[str] = None       # URL de ícone do serviço (upload ou URL pública)
    next_billing_day: Optional[int] = None  # Dia do mês de cobrança (1-28, para cálculo de dias restantes)
    # Campos da spec 044 (Contas Fixas)
    kind: str = "assinatura"             # "assinatura", "conta_fixa" ou "renda"
    auto_lancar: Optional[bool] = None   # None = usa o padrão por kind (assinatura=True, conta_fixa=False)
    dia_util: Optional[int] = None       # 5 = cai no quinto dia útil; a data é calculada no servidor


class UpdateSubscriptionBody(BaseModel):
    """Campos opcionais para atualizar uma assinatura existente.

    Todos os campos são opcionais — só os enviados (não-vazios/não-None) serão alterados.
    """
    name: str = ""               # Novo nome do serviço (vazio = não altera)
    valor: Optional[float] = None  # Novo valor em reais (None = não altera)
    ciclo: str = ""              # Novo ciclo: "mensal" ou "anual" (vazio = não altera)
    next_billing: str = ""       # Nova data de cobrança YYYY-MM-DD (vazio = não altera)
    conta: str = ""              # Nova conta de débito (vazio = não altera)
    status: str = ""             # Novo status: "ativa" | "pausada" | "cancelada" (vazio = não altera)
    notes: str = ""              # Novas observações (vazio = não altera)
    # Campos visuais (spec 043 — a tool update_subscription não os conhece, mesmo
    # padrão do POST: UPDATE direto após a tool cuidar dos campos de negócio)
    color: Optional[str] = None
    icon_url: Optional[str] = None
    next_billing_day: Optional[int] = None
    # Campos da spec 044 (Contas Fixas)
    kind: str = ""                       # "assinatura", "conta_fixa" ou "renda" (vazio = não altera)
    auto_lancar: Optional[bool] = None    # None = não altera
    dia_util: Optional[int] = None        # 5 = passa ao quinto dia útil; 0 = volta ao dia fixo; None = não altera


class MarkSubscriptionPaidBody(BaseModel):
    """Corpo da requisição para confirmar o pagamento de uma recorrência (spec 044)."""
    valor: float          # Valor real pago em reais (pode diferir do valor esperado)
    data: str = ""        # Data do pagamento YYYY-MM-DD (vazio = hoje)
    conta: str = ""       # Conta/cartão de pagamento (vazio = usa o pagador já cadastrado)
    vencimento: str = ""  # Vencimento que a tela mostrou (vazio = cliente antigo): mês já pago não é lançado de novo



class UndoPaymentBody(BaseModel):
    """Qual pagamento desfazer (spec 092)."""
    transaction_id: str   # O `transaction_id` devolvido por POST /subscriptions/{id}/pay


class InboxIdsBody(BaseModel):
    """Pendências para ignorar ou devolver à caixa (spec 092)."""
    ids: list[str] = Field(max_length=MAX_IDS)


class InboxAcceptBody(BaseModel):
    """Pendências para confirmar (spec 092).

    `force_ids`: o dono disse "é outro" (ou "estorno comum"). `recurrence_ids`: {pendência: recorrência} do "é esse".
    `installment_refund_ids`: {pendência: grupo de parcelas} do "é o estorno desta compra".
    `loan_ids`: {pendência: empréstimo} do "é a parcela deste empréstimo" (FR-051).
    Um id pode vir em `force_ids` junto com um dos mapas quando havia duplicidade e ligação ao mesmo tempo.
    """
    ids: list[str] = Field(default=[], max_length=MAX_IDS)
    force_ids: list[str] = Field(default=[], max_length=MAX_IDS)
    recurrence_ids: dict[str, str] = Field(default={}, max_length=MAX_IDS)
    installment_refund_ids: dict[str, str] = Field(default={}, max_length=MAX_IDS)
    loan_ids: dict[str, str] = Field(default={}, max_length=MAX_IDS)


class InboxPatchBody(BaseModel):
    """Correção de uma pendência: só os campos enviados mudam (spec 092)."""
    categoria: Optional[str] = None
    valor: Optional[float] = None
    merchant: Optional[str] = None
    kind: Optional[str] = None
    account_id: Optional[str] = None
    card_id: Optional[str] = None
    data: Optional[str] = None


class SetupRendaBody(BaseModel):
    """Renda mensal informada no começo: cai num dia fixo ou num dia útil."""
    valor: float
    dia: Optional[int] = None        # Dia do mês
    dia_util: Optional[int] = None   # 5 = quinto dia útil (vale no lugar de `dia`)

    @model_validator(mode="after")
    def _precisa_de_um_dia(self) -> "SetupRendaBody":
        """Recusar a renda que não diz quando cai"""
        if self.dia is None and self.dia_util is None:
            raise ValueError("Diga o dia em que cai.")
        return self


class SetupContaBody(BaseModel):
    """Uma conta fixa marcada no começo."""
    name: str
    categoria: str
    valor: float
    dia: int
    aproximado: bool = False   # O dono não sabe o valor exato


class SetupCartaoBody(BaseModel):
    """Um cartão informado no começo."""
    name: str
    last4: Optional[str] = None
    due_day: int


class SetupBody(BaseModel):
    """Respostas do começo em 3 passos: tudo é opcional (spec 092)."""
    renda: Optional[SetupRendaBody] = None
    saldo: Optional[float] = None
    contas: list[SetupContaBody] = []
    cartoes: list[SetupCartaoBody] = []


class SetupUndoBody(BaseModel):
    """Token devolvido pelo começo, pelo "Pular por agora" ou pelo "Recomeçar de hoje"."""
    undo_token: str


class CreateTransferBody(BaseModel):
    """Corpo da requisição para registrar uma transferência entre contas (spec 043)."""
    from_account: str    # Nome da conta de origem
    to_account: str = ""  # Nome da conta de destino (ignorado se `to_card` vier)
    to_card: str = ""     # Nome do cartão de destino — transferir para um cartão é pagar a fatura (spec 071)
    valor: float          # Valor transferido em reais
    data: str = ""        # Data no formato YYYY-MM-DD (vazio = hoje)
    notes: str = ""        # Observações opcionais


class CreateShoppingListBody(BaseModel):
    """Corpo da requisição para criar uma nova lista de compras (spec 045)."""
    name: str    # Nome da lista (ex.: "Mercado", "Farmácia")


class UpdateShoppingListBody(BaseModel):
    """Corpo da requisição para renomear/mudar status de uma lista de compras."""
    name: str = ""
    status: str = ""    # "ativa" ou "arquivada" (vazio = não altera)


class AddShoppingItemsBody(BaseModel):
    """Corpo da requisição para adicionar itens a uma lista de compras (spec 045)."""
    items: str    # Um ou mais itens separados por vírgula (ex.: "arroz, feijão 2kg, leite")


class UpdateShoppingItemBody(BaseModel):
    """Corpo da requisição para editar um item de lista de compras (spec 045)."""
    name: str = ""
    quantidade: str = ""
    unidade: str = ""
    preco_estimado: Optional[float] = None
    checked: Optional[bool] = None    # Quando informado, marca/desmarca o item no carrinho


class FinishShoppingBody(BaseModel):
    """Corpo da requisição para finalizar uma compra (spec 045)."""
    valor_total: float    # Valor total real gasto na compra
    conta: str = ""       # Conta de pagamento (vazio = resolução automática)
    card_id: str = ""     # Cartão de pagamento (mutuamente exclusivo com conta)


class CreateInstallmentBody(BaseModel):
    """Corpo da requisição para registrar uma compra parcelada.

    A origem é uma conta OU um cartão de crédito (spec 041) — quando `card_id`
    é informado, `conta` é ignorado e a compra é vinculada ao cartão.
    """
    name: str                   # Nome da compra (ex.: "Notebook Dell")
    valor_total: float          # Valor total em reais
    num_parcelas: int           # Número de parcelas (mínimo 2)
    conta: str = ""             # Nome da conta (ignorado se card_id for informado)
    card_id: Optional[str] = None  # UUID do cartão de crédito (mutuamente exclusivo com conta)
    categoria: str = "Inbox"   # Categoria da compra
    data_inicio: str = ""       # Data da 1ª parcela (vazio = hoje)


class UpdateInstallmentBody(BaseModel):
    """Corpo da requisição para editar um grupo de parcelamento.

    Valores financeiros (total, número de parcelas, valor da parcela) são
    imutáveis — só nome e notas podem ser corrigidos, mesma regra de
    `update_installment_group`.
    """
    name: str = ""
    notes: str = ""


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS — TRANSAÇÕES (/transactions)
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/transactions")
def list_transactions(
    # Parâmetros opcionais de filtro via query string (ex.: ?start_date=2026-06-01)
    start_date: str = Query(default="", description="Data inicial no formato YYYY-MM-DD"),
    end_date: str = Query(default="", description="Data final no formato YYYY-MM-DD"),
    categoria: str = Query(default="", description="Filtra por categoria exata (spec 043)"),
    tipo: str = Query(default="", description="Filtra por 'Despesa'/'Receita'/'Transferencia' (spec 043)"),
    limit: int = Query(default=0, description="Tamanho da página — 0 = sem paginação (spec 043)"),
    offset: int = Query(default=0, description="Deslocamento da página (spec 043)"),
    q: str = Query(default="", description="Busca por trecho no nome ou nas notas (spec 071)"),
    account_id: str = Query(default="", description="Só transações desta conta (spec 071)"),
    card_id: str = Query(default="", description="Só transações deste cartão (spec 071)"),
    # Dependência de autenticação — retorna 401 se o cookie de sessão for inválido
    user: dict = Depends(require_user),
) -> dict:
    """Consultar transações financeiras com filtros opcionais de período.

    Retorna a lista de transações não deletadas no período informado.
    Sem filtros, retorna as transações do mês atual (comportamento padrão da tool).

    Args:
        start_date: Data inicial (YYYY-MM-DD). Vazio = 1º dia do mês atual.
        end_date: Data final (YYYY-MM-DD). Vazio = hoje.
        categoria: Filtro exato de categoria (vazio = todas).
        tipo: Filtro exato de tipo (vazio = todos).
        limit: Tamanho da página (0 = sem paginação — retorna tudo, comportamento antigo).
        offset: Deslocamento da página (ignorado se limit=0).
        user: Dados do usuário autenticado (injetado automaticamente pelo Depends).

    Returns:
        Dicionário com "status": "ok", a lista de transações e "has_more" (paginação).

    Raises:
        HTTPException: 400 se os filtros forem inválidos.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Chama a tool da Nami passando os filtros de período recebidos
    result = query_expenses(
        start_date=start_date,
        end_date=end_date,
        categoria=categoria,
        tipo=tipo,
        limit=limit,
        offset=offset,
        q=q,
        account_id=account_id,
        card_id=card_id,
    )
    return _check_result(result)


@router.get("/suggest")
def suggest_endpoint(
    q: str = Query(description="Trecho da descrição (mínimo 2 caracteres)"),
    user: dict = Depends(require_user),
) -> dict:
    """Sugestões de lançamento a partir do histórico (categoria e conta/cartão da última vez)."""
    return _check_result(suggest_entry(q))


@router.get("/plan")
def plan_endpoint(
    month: str = Query(default="", description="Mês AAAA-MM — vazio = mês corrente"),
    user: dict = Depends(require_user),
) -> dict:
    """Plano do mês: renda, gasto, o que ainda vai sair e quanto está livre pra gastar (spec 071)."""
    return _check_result(get_month_plan(month))


# ─── Caixa "Pra conferir" e começo (spec 092) ─────────────────────────────────

@router.get("/inbox")
def inbox_endpoint(limit: int = Query(default=3, ge=1, le=MAX_IDS), user: dict = Depends(require_user)) -> dict:
    """Listar o que espera conferência, das mais antigas às mais novas: {items, total, total_valor}."""
    return _check_result(list_inbox(limit))


@router.patch("/inbox/{item_id}")
def inbox_patch_endpoint(item_id: str, body: InboxPatchBody, user: dict = Depends(require_user)) -> dict:
    """Corrigir uma pendência; 404 se não existe, 409 se já foi resolvida."""
    # exclude_unset separa "não mandou o campo" de "mandou vazio" (que apaga o valor).
    return _check_result(update_inbox_item(item_id, body.model_dump(exclude_unset=True)))


def _notice(change: str, ids: list[str]) -> None:
    """Contar à Central que as compras foram resolvidas (`resolve`) ou voltaram (`reopen`); nunca levanta erro (spec 100)"""
    try:
        from notifications import store

        # Só o que mudou de verdade: uma compra que não pôde ser aceita continua pedindo resposta.
        ids = [i.split("~")[0] for i in ids]  # o Desfazer manda o recibo, que começa pelo id
        done = {i for i in ids if (get_inbox_item(i).get("item") or {}).get("status") != "pending"}
        subjects = [f"nami_inbox:{i}" for i in ids if (i in done) == (change == "resolve")]
        getattr(store, change)(*subjects)
    except Exception as exc:  # noqa: BLE001
        log.warning("não consegui atualizar o aviso de uma compra (%s)", type(exc).__name__)


@router.post("/inbox/accept")
def inbox_accept_endpoint(body: InboxAcceptBody, tasks: BackgroundTasks, user: dict = Depends(require_user)) -> dict:
    """Confirmar pendências ("Tá certo"): cada uma vira um lançamento; repetir não duplica."""
    result = _check_result(
        accept_inbox(body.ids, body.force_ids, body.recurrence_ids, body.installment_refund_ids, body.loan_ids)
    )
    if result.get("accepted"):
        tasks.add_task(_notice, "resolve", body.ids)
    return result


@router.post("/inbox/ignore")
def inbox_ignore_endpoint(body: InboxIdsBody, tasks: BackgroundTasks, user: dict = Depends(require_user)) -> dict:
    """Ignorar pendências; repetir não muda nada."""
    result = _check_result(ignore_inbox(body.ids))
    tasks.add_task(_notice, "resolve", body.ids)
    return result


@router.post("/inbox/restore")
def inbox_restore_endpoint(body: InboxIdsBody, tasks: BackgroundTasks, user: dict = Depends(require_user)) -> dict:
    """Desfazer "Tá certo" ou "Ignorar"; repetir não muda nada."""
    result = _check_result(restore_inbox(body.ids))
    tasks.add_task(_notice, "reopen", body.ids)
    return result


@router.get("/categories/top")
def top_categories_endpoint(limit: int = Query(default=6, ge=1, le=20), user: dict = Depends(require_user)) -> dict:
    """Listar as categorias de gasto mais usadas nos últimos 90 dias."""
    return _check_result(top_categories(limit))


@router.get("/setup")
def setup_get_endpoint(user: dict = Depends(require_user)) -> dict:
    """Dizer se o começo em 3 passos deve aparecer e quais contas sugerir."""
    return _check_result(get_setup())


@router.post("/setup")
def setup_post_endpoint(body: SetupBody, user: dict = Depends(require_user)) -> dict:
    """Gravar as respostas do começo de uma vez: ou entra tudo, ou nada."""
    return _check_result(finish_setup(**body.model_dump()))


@router.get("/business-day")
def business_day_endpoint(
    n: int = Query(ge=1, le=MAXIMO, description="Qual dia útil: 5 = quinto"),
    user: dict = Depends(require_user),
) -> dict:
    """Dizer em que data cai o próximo n-ésimo dia útil, para a tela mostrar antes de salvar."""
    return {"status": "ok", "data": proximo_dia_util(n, _today_date()).isoformat()}


@router.post("/setup/skip")
def setup_skip_endpoint(user: dict = Depends(require_user)) -> dict:
    """Pular o começo por agora."""
    return _check_result(skip_setup())


@router.post("/setup/restart")
def setup_restart_endpoint(user: dict = Depends(require_user)) -> dict:
    """Recomeçar a contagem de hoje, sem apagar nada."""
    return _check_result(restart_tracking())


@router.post("/setup/undo")
def setup_undo_endpoint(body: SetupUndoBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer começo, pular ou recomeço; 409 se algo criado já foi usado num lançamento."""
    return _check_result(undo_setup(body.undo_token))


@router.post("/subscriptions/{sub_id}/pay/undo")
def pay_undo_endpoint(sub_id: str, body: UndoPaymentBody, user: dict = Depends(require_user)) -> dict:
    """Desfazer um "Paguei": apaga o lançamento e devolve o vencimento anterior; repetir não muda nada."""
    return _check_result(undo_subscription_payment(sub_id, body.transaction_id))


@router.get("/transactions/export")
def export_transactions(
    start_date: str = Query(default="", description="Data inicial no formato YYYY-MM-DD"),
    end_date: str = Query(default="", description="Data final no formato YYYY-MM-DD"),
    categoria: str = Query(default="", description="Filtra por categoria exata"),
    tipo: str = Query(default="", description="Filtra por 'Despesa'/'Receita'/'Transferencia'"),
    user: dict = Depends(require_user),
):
    """Exportar as transações filtradas como CSV compatível com Excel em português (spec 043).

    Usa `;` como separador de coluna (não `,`) porque o Excel em locale pt-BR usa
    vírgula como separador decimal — com `,` como delimitador de coluna o Excel
    quebraria os valores numéricos ao abrir o arquivo. O BOM UTF-8 no início do
    arquivo garante que acentos apareçam corretos (não uma leitura Latin-1).

    Args:
        start_date: Data inicial (YYYY-MM-DD). Vazio = 1º dia do mês atual.
        end_date: Data final (YYYY-MM-DD). Vazio = hoje.
        categoria: Filtro exato de categoria (vazio = todas).
        tipo: Filtro exato de tipo (vazio = todos).
        user: Dados do usuário autenticado.

    Returns:
        Response text/csv com Content-Disposition de anexo.

    Raises:
        HTTPException: 400 se os filtros forem inválidos.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    import csv
    import io
    from fastapi import Response

    result = _check_result(query_expenses(
        start_date=start_date, end_date=end_date, categoria=categoria, tipo=tipo,
    ))

    # StringIO + csv.writer — mais seguro que montar strings na mão (escapa
    # aspas/`;` dentro dos campos de texto automaticamente)
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Data", "Descrição", "Tipo", "Categoria", "Conta", "Valor", "Notas"])
    for tx in result.get("transactions", []):
        # Vírgula decimal (padrão BR) — coerente com o separador `;` de coluna
        valor_str = f"{tx['valor']:.2f}".replace(".", ",")
        writer.writerow([
            tx["data"], _celula(tx["name"]), tx["tipo"], _celula(tx["categoria"]),
            _celula(tx["conta"]), valor_str, _celula(tx.get("notes")),
        ])

    # BOM UTF-8 na frente do conteúdo — sem ele o Excel abre acentos como lixo
    csv_bytes = "﻿".encode("utf-8") + buf.getvalue().encode("utf-8")

    filename = f"extrato_{start_date or 'mes'}_{end_date or 'atual'}.csv"
    return Response(
        content=csv_bytes,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


class ReceiptBody(BaseModel):
    """Texto de um recibo, lido da foto pelo próprio celular."""

    text: str = Field(default="", max_length=20_000)


class SimilarBody(BaseModel):
    """O que a pessoa está prestes a lançar."""

    name: str = Field(max_length=200)
    valor: float = Field(gt=0)
    data: date


@router.post("/receipt/parse")
def parse_receipt_route(body: ReceiptBody, user: dict = Depends(require_user)) -> dict:
    """Ler loja, valor e data do texto de um recibo (spec 099). Não grava; campo incerto volta vazio."""
    from agents.nami.receipt_parse import parse_receipt

    return parse_receipt(body.text, _today_date())


@router.post("/transactions/similar")
def similar_transaction(body: SimilarBody, user: dict = Depends(require_user)) -> dict:
    """Achar um gasto já lançado que parece este: `{"similar": {id, name, valor, data} | None}`."""
    from agents.nami.tools_entradas import gasto_parecido

    return {"similar": gasto_parecido(body.name, body.valor, body.data)}


@router.post("/transactions", status_code=201)
def create_transaction_endpoint(
    body: CreateTransactionBody,
    user: dict = Depends(require_user),
) -> dict:
    """Criar uma nova transação financeira (despesa ou receita).

    Args:
        body: Dados da transação (nome, valor, tipo são obrigatórios).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e o ID da transação criada.

    Raises:
        HTTPException: 400 se os dados forem inválidos (categoria inexistente, etc.).
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Resolve a conta padrão quando o cliente não enviou nenhuma (ex.: QuickAdd ou "— Automático —").
    # A tool create_transaction faz fallback para "Generico", que pode não existir no banco.
    # Em vez disso, pegamos a primeira conta ativa cadastrada — é sempre a escolha mais segura.
    conta = body.conta
    if not conta and not body.card_id:
        # Busca a conta ativa mais antiga como padrão (a mais provável de ser a "principal")
        default_rows = run_select(
            "SELECT name FROM accounts WHERE status = 'ativo' ORDER BY created_at LIMIT 1"
        )
        if default_rows:
            # Usa o nome da conta para que _resolve_account dentro da tool encontre corretamente
            conta = default_rows[0]["name"]

    # Repassa todos os campos do body para a tool da Nami
    result = create_transaction(
        name=body.name,
        valor=body.valor,
        tipo=body.tipo,
        categoria=body.categoria,
        conta=conta,          # pode ser o padrão resolvido acima ou o enviado pelo cliente
        data=body.data,
        notes=body.notes,
        card_id=body.card_id,
        person_ids=body.person_ids or None,
    )
    return _check_result(result)


@router.patch("/transactions/{tx_id}")
def update_transaction_endpoint(
    tx_id: str,                         # ID da transação, vem na URL (ex.: /transactions/abc-123)
    body: UpdateTransactionBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualizar campos de uma transação existente.

    Só altera os campos informados no body — os demais permanecem inalterados.

    Args:
        tx_id: ID único da transação a ser atualizada.
        body: Campos a atualizar (todos opcionais).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.

    Raises:
        HTTPException: 400 se a transação não for encontrada ou os dados forem inválidos.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Passa o ID da URL e os campos do body para a tool da Nami
    result = update_transaction(
        id=tx_id,
        name=body.name,
        valor=body.valor,
        tipo=body.tipo,
        categoria=body.categoria,
        conta=body.conta,
        data=body.data,
        notes=body.notes,
        card_id=body.card_id,
    )
    return _check_result(result)


@router.delete("/transactions/{tx_id}")
def delete_transaction_endpoint(
    tx_id: str,                         # ID da transação a ser deletada
    user: dict = Depends(require_user),
) -> dict:
    """Soft delete de uma transação (marca deleted=TRUE, não apaga do banco).

    Os dados são preservados no PostgreSQL para auditoria — só o campo `deleted`
    é marcado como TRUE, o que a exclui de todas as consultas normais.

    Args:
        tx_id: ID único da transação a ser deletada.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.

    Raises:
        HTTPException: 400 se a transação não for encontrada.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Chama delete_transaction com o ID da URL
    result = delete_transaction(id=tx_id)
    return _check_result(result)


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS — RESUMOS (/summary, /trend, /health, /commitments)
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/summary")
def summary(
    period: str = Query(default="month", description="Período: 'month', 'week', 'year'"),
    group_by: str = Query(default="categoria", description="Agrupar por: 'categoria', 'conta', 'tipo'"),
    user: dict = Depends(require_user),
) -> dict:
    """Obter resumo de gastos agrupados por categoria, conta ou tipo.

    Args:
        period: Período de análise ("month" = mês atual, "week" = semana, "year" = ano).
        group_by: Campo de agrupamento ("categoria", "conta" ou "tipo").
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e a lista de grupos com totais.

    Raises:
        HTTPException: 400 se os parâmetros forem inválidos.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Chama a tool de resumo com os parâmetros de agrupamento
    result = get_spending_summary(period=period, group_by=group_by)
    return _check_result(result)


@router.get("/trend")
def trend(
    months: int = Query(default=3, description="Número de meses de histórico"),
    user: dict = Depends(require_user),
) -> dict:
    """Obter evolução mensal de gastos com projeção do mês atual.

    Args:
        months: Quantos meses de histórico retornar (padrão: 3).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", histórico mensal e projeção.

    Raises:
        HTTPException: 400 se os parâmetros forem inválidos.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Retorna os últimos N meses + projeção do mês corrente
    result = get_spending_trend(months=months)
    return _check_result(result)


@router.get("/health")
def health_score(
    month: str = Query(
        default="",
        description="Mês no formato YYYY-MM (padrão: mês atual)"
    ),
    user: dict = Depends(require_user),
) -> dict:
    """Calcular o score de saúde financeira do mês (0-100).

    O score é composto por 4 dimensões (25 pts cada):
    1. Taxa de gasto (despesas / receita)
    2. Taxa de poupança (receita - despesas) / receita
    3. Comprometimento futuro (parcelas + assinaturas / receita)
    4. Dívida de cartão (dívida / limite)

    Args:
        month: Mês a analisar no formato YYYY-MM. Vazio = usa mês atual.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com score total, breakdown por dimensão e mensagem interpretativa.

    Raises:
        HTTPException: 400 se o formato do mês for inválido.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Se o mês não foi informado, usa o mês atual no formato YYYY-MM — fuso
    # America/Sao_Paulo (_today_date), nunca date.today() (UTC do servidor)
    if not month:
        month = _today_date().strftime("%Y-%m")

    result = get_financial_health_score(month=month)
    return _check_result(result)


@router.get("/commitments/{month}")
def future_commitments(
    month: str,                         # Mês no formato YYYY-MM (vem na URL)
    user: dict = Depends(require_user),
) -> dict:
    """Obter compromissos financeiros futuros de um mês específico.

    Soma parcelas de compras parceladas + assinaturas que vencem no mês informado.
    Usado para planejar o fluxo de caixa dos próximos meses.

    Args:
        month: Mês no formato YYYY-MM (ex.: "2026-08").
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", total de comprometimentos e detalhes.

    Raises:
        HTTPException: 400 se o mês estiver em formato inválido.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Consulta parcelas + assinaturas do mês especificado
    result = get_future_commitments(month=month)
    return _check_result(result)


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS — CONTAS (/accounts)
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/accounts")
def list_accounts_endpoint(
    status: str = Query(default="ativo", description="Status: 'ativo', 'encerrado', 'todos'"),
    user: dict = Depends(require_user),
) -> dict:
    """Listar contas financeiras cadastradas.

    Args:
        status: Filtrar por status da conta ("ativo", "encerrado" ou "todos").
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e lista de contas.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Chama a tool de listagem com o filtro de status
    result = list_accounts(status=status)
    return _check_result(result)


@router.post("/accounts", status_code=201)
def create_account_endpoint(
    body: CreateAccountBody,
    user: dict = Depends(require_user),
) -> dict:
    """Cadastrar uma nova conta financeira.

    Contas são entidades separadas de cartões de crédito. Tipos válidos:
    "corrente", "poupanca", "dinheiro", "investimento".

    Args:
        body: Dados da conta (name e type são obrigatórios).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e o ID da conta criada.

    Raises:
        HTTPException: 400 se o tipo for inválido ou o nome já existir.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Cadastra a conta com os dados do body.
    # data_inicio é obrigatório no banco (coluna DATE) — usa hoje como fallback
    # para evitar 500 quando o campo não é enviado pelo cliente.
    result = create_account(
        name=body.name,
        type=body.type,
        data_inicio=body.data_inicio or _today_date().strftime("%Y-%m-%d"),
        balance_inicial=body.balance_inicial,
    )
    _check_result(result)

    # Preenche os campos visuais (color, short, icon_url) que a tool não conhece.
    # Roda UPDATE somente se ao menos um dos campos foi enviado pelo cliente.
    if any([body.color, body.short, body.icon_url]):
        from agents.db import run_dml as _run_dml
        _run_dml(
            """
            UPDATE accounts
               SET color    = COALESCE(%(color)s,    color),
                   short    = COALESCE(%(short)s,    short),
                   icon_url = COALESCE(%(icon_url)s, icon_url)
             WHERE id = %(id)s
            """,
            {"color": body.color, "short": body.short,
             "icon_url": body.icon_url, "id": result["id"]},
        )
    return result


@router.get("/accounts/overview")
def accounts_overview_endpoint(user: dict = Depends(require_user)) -> dict:
    """Saldo real de cada conta ativa e o total (spec 071)."""
    return _check_result(get_accounts_overview())


@router.get("/accounts/{account_id}/balance")
def account_balance(
    account_id: str,                    # ID da conta, vem na URL
    user: dict = Depends(require_user),
) -> dict:
    """Obter o saldo atual de uma conta financeira.

    Saldo = balance_inicial + receitas - despesas desde data_inicio.

    Args:
        account_id: ID único da conta.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e o saldo calculado.

    Raises:
        HTTPException: 400 se a conta não for encontrada.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Calcula e retorna o saldo da conta especificada
    result = get_account_balance(account_id=account_id)
    return _check_result(result)


@router.patch("/accounts/{account_id}")
def update_account_endpoint(
    account_id: str,
    body: UpdateAccountBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualizar campos de uma conta financeira existente (spec 043).

    Preserva o histórico de transações vinculadas — edição, não recriação.

    Args:
        account_id: ID único da conta.
        body: Campos a atualizar (todos opcionais).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.

    Raises:
        HTTPException: 400 se a conta não for encontrada ou nenhum campo for enviado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    result = update_account(
        account_id=account_id,
        name=body.name or "",
        institution=body.institution or "",
        notes=body.notes or "",
        balance_inicial=body.balance_inicial,
    )
    _check_result(result)

    # Campos visuais (color/short/icon_url) — a tool não os conhece, mesmo padrão do POST
    if any([body.color, body.short, body.icon_url]):
        from agents.db import run_dml as _run_dml
        _run_dml(
            """
            UPDATE accounts
               SET color    = COALESCE(%(color)s,    color),
                   short    = COALESCE(%(short)s,    short),
                   icon_url = COALESCE(%(icon_url)s, icon_url)
             WHERE id = %(id)s
            """,
            {"color": body.color, "short": body.short,
             "icon_url": body.icon_url, "id": account_id},
        )
    return result


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS — TRANSFERÊNCIAS (/transfers)
# ═════════════════════════════════════════════════════════════════════════════

@router.post("/transfers", status_code=201)
def create_transfer_endpoint(
    body: CreateTransferBody,
    user: dict = Depends(require_user),
) -> dict:
    """Registrar uma transferência entre duas contas (spec 043, User Story 4).

    Cria um par atômico débito/crédito vinculado por `transfer_id` — excluído
    automaticamente de receita/despesa em relatórios (tipo='Transferencia').

    Args:
        body: Conta de origem, conta de destino, valor e data opcional.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e o transfer_id gerado.

    Raises:
        HTTPException: 400 se as contas forem iguais, não existirem ou o valor for inválido.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(create_transfer(
        from_account=body.from_account,
        to_account=body.to_account,
        to_card=body.to_card,
        valor=body.valor,
        data=body.data,
        notes=body.notes,
    ))


@router.delete("/transfers/{transfer_id}")
def delete_transfer_endpoint(
    transfer_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Apagar uma transferência (ou pagamento de fatura) inteira: as duas pontas de uma vez (spec 071)."""
    return _check_result(delete_transfer(transfer_id))


@router.post("/transfers/{transfer_id}/restore")
def restore_transfer_endpoint(
    transfer_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Trazer de volta uma transferência apagada, com os lados que ela tinha: é o Desfazer da exclusão."""
    return _check_result(restore_transfer(transfer_id))


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS — CARTÕES (/cards)
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/cards")
def cards_summary(
    user: dict = Depends(require_user),
) -> dict:
    """Obter resumo de dívidas de todos os cartões de crédito cadastrados.

    Retorna, para cada cartão: dívida atual, limite, percentual utilizado
    e status (dentro/acima do limite).

    Args:
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", lista de cartões e totais.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Consulta a dívida de todos os cartões via tool (calcula fatura do ciclo atual)
    result = get_card_debt_summary()
    _check_result(result)

    # Enriquece cada cartão com os campos visuais (brand, last4, grad) que a tool não retorna.
    # Faz um único SELECT para todos os IDs ativos em vez de N queries individuais.
    from agents.db import run_select as _run_select
    if result.get("cards"):
        ids = [c["id"] for c in result["cards"]]
        # ANY(%(ids)s::text[]) filtra por lista de IDs — colunas id são text (não uuid) no schema
        extra_rows = _run_select(
            "SELECT id, brand, last4, grad FROM credit_cards WHERE id = ANY(%(ids)s::text[])",
            {"ids": ids},
        )
        # Índice id → campos extras para merge O(1)
        extra_map = {r["id"]: r for r in extra_rows}
        for card in result["cards"]:
            extras = extra_map.get(card["id"], {})
            card["brand"] = extras.get("brand")
            card["last4"] = extras.get("last4")
            card["grad"]  = extras.get("grad")

    return result


@router.post("/cards", status_code=201)
def register_card_endpoint(
    body: RegisterCreditCardBody,
    user: dict = Depends(require_user),
) -> dict:
    """Cadastrar um novo cartão de crédito.

    O cartão é vinculado a uma conta corrente ou poupança existente.
    Se houver dívida inicial, ela é registrada como transação de despesa.

    Args:
        body: Dados do cartão (name e account_name são obrigatórios).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e o ID do cartão criado.

    Raises:
        HTTPException: 400 se a conta vinculada não existir.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Cadastra o cartão com os dados do body
    result = register_credit_card(
        name=body.name,
        account_name=body.account_name,
        limite=body.limite,
        taxa_juros_mensal=body.taxa_juros_mensal,
        closing_day=body.closing_day,
        due_day=body.due_day,
        current_debt=body.divida_inicial,
    )
    _check_result(result)

    # Preenche campos visuais (brand, last4, grad) que a tool não conhece.
    if any([body.brand, body.last4, body.grad]):
        from agents.db import run_dml as _run_dml
        _run_dml(
            """
            UPDATE credit_cards
               SET brand = COALESCE(%(brand)s, brand),
                   last4 = COALESCE(%(last4)s, last4),
                   grad  = COALESCE(%(grad)s,  grad)
             WHERE id = %(id)s
            """,
            {"brand": body.brand, "last4": body.last4,
             "grad": body.grad, "id": result["id"]},
        )
    return result


@router.patch("/cards/{card_id}")
def update_card_endpoint(
    card_id: str,
    body: UpdateCardBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualizar campos de um cartão de crédito existente (spec 043).

    Preserva o histórico de transações vinculadas ao cartão.

    Args:
        card_id: ID único do cartão.
        body: Campos a atualizar (todos opcionais).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.

    Raises:
        HTTPException: 400 se o cartão não for encontrado ou nenhum campo for enviado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    result = update_credit_card(
        card_id=card_id,
        name=body.name or "",
        limite=body.limite,
        taxa_juros_mensal=body.taxa_juros_mensal,
        closing_day=body.closing_day,
        due_day=body.due_day,
    )
    _check_result(result)

    # Campos visuais (brand/last4/grad) — a tool não os conhece, mesmo padrão do POST
    if any([body.brand, body.last4, body.grad]):
        from agents.db import run_dml as _run_dml
        _run_dml(
            """
            UPDATE credit_cards
               SET brand = COALESCE(%(brand)s, brand),
                   last4 = COALESCE(%(last4)s, last4),
                   grad  = COALESCE(%(grad)s,  grad)
             WHERE id = %(id)s
            """,
            {"brand": body.brand, "last4": body.last4,
             "grad": body.grad, "id": card_id},
        )
    return result


@router.post("/cards/{card_id}/payment", status_code=201)
def card_payment_endpoint(
    card_id: str,                       # ID do cartão, vem na URL
    body: CardPaymentBody,
    user: dict = Depends(require_user),
) -> dict:
    """Registrar pagamento de fatura de um cartão de crédito.

    O pagamento é uma transferência da conta vinculada ao cartão para o cartão (spec 071):
    debita a conta e reduz a dívida, sem contar como receita nem despesa.

    Args:
        card_id: ID único do cartão.
        body: Valor pago e data opcional.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e a transação criada.

    Raises:
        HTTPException: 400 se o cartão não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    result = register_card_payment(
        card_id=card_id,
        valor=body.valor,
        data=body.data,
        from_account=body.from_account,
    )
    return _check_result(result)


@router.get("/cards/{card_id}/invoices")
def card_invoices_endpoint(
    card_id: str,
    months: int = Query(default=3, ge=0, le=12, description="Faturas futuras além da atual"),
    user: dict = Depends(require_user),
) -> dict:
    """Faturas do cartão: atual, anteriores em aberto e próximas já comprometidas (spec 071 / 092)."""
    return _check_result(get_card_invoices(card_id, months))


@router.post("/cards/{card_id}/invoices/{invoice_id}/installment-plan", status_code=201)
def create_invoice_installment_plan_endpoint(
    card_id: str,
    invoice_id: str,
    body: InvoiceInstallmentPlanBody,
    user: dict = Depends(require_user),
) -> dict:
    """Registrar que uma fatura do cartão foi parcelada (spec 092, FR-054, com Desfazer)."""
    return _check_result(create_invoice_installment_plan(
        card_id=card_id,
        invoice_id=invoice_id,
        num_parcelas=body.num_parcelas,
        valor_parcela=body.valor_parcela,
        taxa_juros_mensal=body.taxa_juros_mensal,
        first_due=body.first_due,
    ))


@router.get("/cards/{card_id}/installments")
def card_installments_endpoint(
    card_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Listar os parcelamentos ativos de um cartão + comprometimento mensal da fatura.

    Usado pela tela Cartões (spec 041, User Story 3) para mostrar, dentro de
    cada cartão, quanto da fatura já está comprometido com compras parceladas
    e até quando.

    Args:
        card_id: ID único do cartão.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", lista "installments", "monthly_commitment"
        e "ends_month".

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(get_card_installments(card_id=card_id))


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS — EMPRÉSTIMOS (/loans)
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/loans")
def list_loans_endpoint(
    status: str = Query(default="ativo", description="Status: 'ativo', 'quitado', 'todos'"),
    user: dict = Depends(require_user),
) -> dict:
    """Listar empréstimos e financiamentos cadastrados.

    Args:
        status: Filtrar por status do empréstimo ("ativo", "quitado" ou "todos").
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e lista de empréstimos.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Chama a tool com o filtro de status
    result = list_loans(status=status)
    return _check_result(result)


@router.post("/loans", status_code=201)
def register_loan_endpoint(
    body: RegisterLoanBody,
    user: dict = Depends(require_user),
) -> dict:
    """Registrar um empréstimo ou financiamento.

    Suporta os sistemas PRICE (parcela fixa) e SAC (amortização constante).

    Args:
        body: Dados do empréstimo (nome, tipo, valor são obrigatórios).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e o ID do empréstimo criado.

    Raises:
        HTTPException: 400 se os dados forem inválidos (conta não encontrada, etc.).
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Cadastra o empréstimo com os dados do body
    result = register_loan(
        name=body.nome,
        tipo=body.tipo,
        sistema_amortizacao=body.sistema,
        valor_original=body.valor_original,
        taxa_juros_mensal=body.taxa_juros_mensal,
        num_parcelas=body.prazo_meses,
        parcelas_pagas=body.parcelas_pagas,
        valor_parcela=body.valor_parcela,
        primeiro_vencimento=body.data_inicio,
        conta=body.conta,
        desconto_folha=body.desconto_folha,
    )
    return _check_result(result)


@router.get("/loans/{loan_id}/balance")
def loan_balance(
    loan_id: str,                       # ID do empréstimo, vem na URL
    user: dict = Depends(require_user),
) -> dict:
    """Obter o saldo devedor atual de um empréstimo.

    Calcula o saldo devedor com base no sistema de amortização (PRICE ou SAC)
    e no número de parcelas já pagas.

    Args:
        loan_id: ID único do empréstimo.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e o saldo devedor calculado.

    Raises:
        HTTPException: 400 se o empréstimo não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Calcula e retorna o saldo devedor do empréstimo especificado
    result = get_loan_balance(loan_id=loan_id)
    return _check_result(result)


@router.patch("/loans/{loan_id}", status_code=200)
def update_loan_endpoint(
    loan_id: str,
    body: UpdateLoanBody,
    user: dict = Depends(require_user),
) -> dict:
    """Editar nome, notas, status ou contador de parcelas pagas de um empréstimo.

    Args:
        loan_id: ID único do empréstimo.
        body: Campos a atualizar (todos opcionais).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok".

    Raises:
        HTTPException: 400 se o empréstimo não for encontrado ou os dados forem inválidos.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(update_loan(
        loan_id=loan_id, name=body.name, notes=body.notes,
        status=body.status, parcelas_pagas=body.parcelas_pagas,
        desconto_folha=body.desconto_folha, conta=body.conta,
    ))


@router.post("/loans/{loan_id}/payment", status_code=201)
def register_loan_payment_endpoint(
    loan_id: str,
    body: RegisterLoanPaymentBody,
    user: dict = Depends(require_user),
) -> dict:
    """Registrar o pagamento da parcela do mês — avança o contador, recalcula o
    saldo devedor, lança a despesa ligada e devolve undo_token (spec 046 / 092).

    Args:
        loan_id: ID único do empréstimo.
        body: Data e valor opcional do pagamento.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", parcelas pagas/restantes, saldo restante e undo_token.

    Raises:
        HTTPException: 400/404/409 se o empréstimo não for encontrado, estiver quitado ou inativo.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(register_loan_payment(loan_id=loan_id, data=body.data, valor=body.valor))


@router.post("/loans/{loan_id}/payment/undo")
def undo_loan_payment_endpoint(
    loan_id: str,
    body: UndoLoanPaymentBody,
    user: dict = Depends(require_user),
) -> dict:
    """Desfazer um pagamento de parcela de empréstimo (idempotente — spec 092, FR-077)."""
    return _check_result(undo_loan_payment(
        loan_id=loan_id,
        transaction_id=body.transaction_id,
        undo_token=body.undo_token,
    ))


@router.get("/loans/priority")
def loan_payoff_priority(
    strategy: str = Query(default="avalanche", description="Ordem: 'avalanche'/'mais_cara' ou 'snowball'/'menor_primeiro'"),
    user: dict = Depends(require_user),
) -> dict:
    """Prioridade de quitação — mais cara primeiro (padrão) ou menor primeiro (spec 046 / 092)."""
    return _check_result(compare_payoff_priority(strategy=strategy))


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS — MINHAS DÍVIDAS E PLANO DE QUITAÇÃO (/debts) — spec 092, US 10
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/debts")
def debts_overview_endpoint(user: dict = Depends(require_user)) -> dict:
    """Visão única Minhas dívidas: cartões, empréstimos, pessoas, totais e término (FR-052)."""
    return _check_result(get_debts_overview())


@router.get("/debts/plan")
def debts_plan_get_endpoint(
    ordem: str = Query(default="", description="Ordem: 'mais_cara' ou 'menor_primeiro'"),
    gasto_dia_a_dia: Optional[float] = Query(default=None, ge=0),
    folga: Optional[float] = Query(default=None, ge=0),
    renda: Optional[float] = Query(default=None, ge=0),
    contas_fixas: Optional[float] = Query(default=None, ge=0),
    extra_mensal: Optional[float] = Query(default=None, ge=0),
    user: dict = Depends(require_user),
) -> dict:
    """Simular os 3 ritmos (Leve, Equilibrado, Rápido) e comparar as duas ordens (FR-056/067/068)."""
    return _check_result(simulate_debt_plan(
        ordem=ordem,
        gasto_dia_a_dia=gasto_dia_a_dia,
        folga=folga,
        renda=renda,
        contas_fixas=contas_fixas,
        extra_mensal=extra_mensal,
    ))


@router.post("/debts/plan")
def debts_plan_save_endpoint(
    body: SaveDebtPlanBody,
    user: dict = Depends(require_user),
) -> dict:
    """Salvar ou atualizar o plano de dívidas, congelando os cartões (FR-071, com Desfazer)."""
    return _check_result(save_debt_plan(
        ritmo=body.ritmo,
        ordem=body.ordem,
        extra_mensal=body.extra_mensal,
        folga_mensal=body.folga_mensal,
        gasto_dia_a_dia=body.gasto_dia_a_dia,
        origem_nota=body.origem_nota,
        marcar_origem_perguntada=body.marcar_origem_perguntada,
    ))


@router.post("/debts/plan/month-mode")
def debts_plan_month_mode_endpoint(
    body: DebtPlanMonthModeBody,
    user: dict = Depends(require_user),
) -> dict:
    """Alternar o mês entre 'Este mês só o mínimo' e o ritmo normal, sem culpa (US 10, cenário 13)."""
    return _check_result(set_debt_plan_month_mode(modo=body.modo, month=body.month))


@router.post("/debts/plan/pay", status_code=201)
def debts_plan_pay_endpoint(
    body: PayDebtPlanBody,
    user: dict = Depends(require_user),
) -> dict:
    """Registrar pagamento da parte do mês de uma dívida (delta R$ 0 no livre, com Desfazer)."""
    return _check_result(pay_debt_plan_part(
        tipo=body.tipo,
        debt_id=body.debt_id,
        valor=body.valor,
        data=body.data,
        from_account=body.from_account,
        lanca_despesa=body.lanca_despesa,
        vencimento=body.vencimento,
    ))


@router.post("/debts/renegotiation/compare")
def debts_renegotiation_compare_endpoint(
    body: CompareRenegotiationBody,
    user: dict = Depends(require_user),
) -> dict:
    """Comparar proposta de renegociação do banco com o plano atual (FR-070, cenário 11)."""
    return _check_result(compare_renegotiation_offer(
        proposta_parcelas=body.proposta_parcelas,
        proposta_valor_parcela=body.proposta_valor_parcela,
        debt_ids=body.debt_ids,
        saldo_alvo=body.saldo_alvo,
        taxa_atual_mensal=body.taxa_atual_mensal,
    ))


@router.get("/debts/pay-first")
def debts_pay_first_endpoint(
    valor_disponivel: Optional[float] = Query(default=None, ge=0),
    user: dict = Depends(require_user),
) -> dict:
    """Ordenar o que pagar primeiro em mês apertado pelo custo de atrasar (FR-058, cenário 8)."""
    return _check_result(what_to_pay_first(valor_disponivel=valor_disponivel))


@router.post("/debts/undo")
def debts_undo_endpoint(
    body: DebtUndoBody,
    user: dict = Depends(require_user),
) -> dict:
    """Desfazer qualquer ação gravada em Minhas dívidas (idempotente — FR-077)."""
    return _check_result(undo_debt_action(body.undo_token))


@router.post("/loans/{loan_id}/simulate/payoff")
def simulate_loan_payoff_endpoint(
    loan_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Simular a quitação antecipada do empréstimo hoje (spec 046, US2).

    Args:
        loan_id: ID único do empréstimo.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com valor de quitação, custo se continuar pagando e economia.

    Raises:
        HTTPException: 400 se o empréstimo não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(simulate_early_payoff(loan_id=loan_id))


@router.post("/loans/{loan_id}/simulate/amortization")
def simulate_loan_amortization_endpoint(
    loan_id: str,
    body: SimulateAmortizationBody,
    user: dict = Depends(require_user),
) -> dict:
    """Simular o impacto de uma amortização extraordinária (spec 046, US2).

    Args:
        loan_id: ID único do empréstimo.
        body: Valor extra a amortizar hoje.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com parcelas eliminadas e economia de juros.

    Raises:
        HTTPException: 400 se o empréstimo não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(simulate_amortization(loan_id=loan_id, extra_value=body.extra_value))


@router.post("/loans/{loan_id}/simulate/accelerated")
def simulate_loan_accelerated_endpoint(
    loan_id: str,
    body: SimulateAcceleratedBody,
    user: dict = Depends(require_user),
) -> dict:
    """Simular nova data de quitação pagando um valor extra por mês (spec 046, US2).

    Args:
        loan_id: ID único do empréstimo.
        body: Valor extra a pagar por mês.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com meses economizados e economia de juros.

    Raises:
        HTTPException: 400 se o empréstimo não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(simulate_accelerated_payment(loan_id=loan_id, extra_monthly=body.extra_monthly))


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS — ORÇAMENTOS (/budgets)
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/budgets")
def budget_status(
    month: str = Query(
        default="",
        description="Mês no formato YYYY-MM (padrão: mês atual)"
    ),
    user: dict = Depends(require_user),
) -> dict:
    """Obter status de orçamento de todas as categorias no mês.

    Retorna, para cada categoria com orçamento definido: limite, gasto atual
    e percentual utilizado.

    Args:
        month: Mês no formato YYYY-MM. Vazio = usa mês atual.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e o status de cada categoria.

    Raises:
        HTTPException: 400 se o mês estiver em formato inválido.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Se o mês não foi informado, usa o mês atual
    if not month:
        month = _today_date().strftime("%Y-%m")

    result = get_budget_status(month=month)
    return _check_result(result)


@router.post("/budgets", status_code=201)
def set_budget_endpoint(
    body: SetBudgetBody,
    user: dict = Depends(require_user),
) -> dict:
    """Definir ou atualizar o limite de orçamento para uma categoria em um mês.

    Args:
        body: Mês, categoria e limite são todos obrigatórios.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e confirmação.

    Raises:
        HTTPException: 400 se a categoria for inválida.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Define o orçamento para a categoria e mês informados
    result = set_budget(
        month=body.month,
        categoria=body.categoria,
        limite=body.limite,
    )
    return _check_result(result)


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS — ASSINATURAS (/subscriptions)
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/subscriptions")
def list_subscriptions_endpoint(
    status: str = Query(default="ativa", description="Status: 'ativa', 'pausada', 'encerrada', 'todas'"),
    kind: str = Query(default="", description="Filtro opcional: 'assinatura' ou 'conta_fixa' (spec 044)"),
    user: dict = Depends(require_user),
) -> dict:
    """Listar recorrências (assinaturas e/ou contas fixas) cadastradas.

    Args:
        status: Filtrar por status da recorrência.
        kind: Filtro opcional por tipo — vazio retorna ambos (spec 044).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e lista de recorrências com próxima cobrança.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Chama a tool de listagem com os filtros de status/kind
    result = list_subscriptions(status=status, kind=kind)
    _check_result(result)

    # Enriquece com campos visuais (color, icon_url, next_billing_day) que a tool não retorna.
    from agents.db import run_select as _run_select
    subs = result.get("subscriptions", [])
    if subs:
        ids = [s["id"] for s in subs]
        extra_rows = _run_select(
            "SELECT id, color, icon_url, next_billing_day FROM subscriptions WHERE id = ANY(%(ids)s::text[])",
            {"ids": ids},
        )
        extra_map = {r["id"]: r for r in extra_rows}
        for sub in subs:
            extras = extra_map.get(sub["id"], {})
            sub["color"]            = extras.get("color")
            sub["icon_url"]         = extras.get("icon_url")
            sub["next_billing_day"] = extras.get("next_billing_day")

    return result


@router.post("/subscriptions", status_code=201)
def create_subscription_endpoint(
    body: CreateSubscriptionBody,
    user: dict = Depends(require_user),
) -> dict:
    """Cadastrar uma nova assinatura recorrente.

    Args:
        body: Dados da assinatura (name e valor são obrigatórios).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e o ID da assinatura criada.

    Raises:
        HTTPException: 400 se os dados forem inválidos.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Se next_billing não foi informado, usa o 1º dia do mês seguinte como padrão.
    # A tool create_subscription exige esse campo no formato YYYY-MM-DD.
    if body.next_billing or body.dia_util:
        next_billing = body.next_billing
    else:
        # Avança para o primeiro dia do mês seguinte somando dias suficientes
        today = _today_date()
        # replace(day=1) vai ao início do mês atual; + timedelta(days=31) pula para o mês seguinte
        next_month_first = (today.replace(day=1) + timedelta(days=32)).replace(day=1)
        next_billing = next_month_first.strftime("%Y-%m-%d")

    # Cadastra a assinatura/conta fixa com os dados do body
    result = create_subscription(
        name=body.name,
        valor=body.valor,
        ciclo=body.ciclo,
        next_billing=next_billing,
        conta=body.conta,
        categoria=body.categoria,
        kind=body.kind,
        auto_lancar=body.auto_lancar,
        dia_util=body.dia_util,
    )
    _check_result(result)

    # Preenche campos visuais (color, icon_url, next_billing_day) que a tool não conhece.
    if any([body.color, body.icon_url, body.next_billing_day is not None]):
        from agents.db import run_dml as _run_dml
        _run_dml(
            """
            UPDATE subscriptions
               SET color            = COALESCE(%(color)s,            color),
                   icon_url         = COALESCE(%(icon_url)s,         icon_url),
                   next_billing_day = COALESCE(%(next_billing_day)s, next_billing_day)
             WHERE id = %(id)s
            """,
            {"color": body.color, "icon_url": body.icon_url,
             "next_billing_day": body.next_billing_day, "id": result["id"]},
        )
    return result


@router.patch("/subscriptions/{sub_id}", status_code=200)
def update_subscription_endpoint(
    sub_id: str,                        # ID da assinatura, vem na URL (ex.: /subscriptions/abc-123)
    body: UpdateSubscriptionBody,
    user: dict = Depends(require_user),
) -> dict:
    """Atualizar status, valor ou outros campos de uma assinatura existente.

    Só altera os campos fornecidos no body — os demais permanecem inalterados.
    Permite pausar ("pausada"), cancelar ("cancelada") ou reativar ("ativa") uma assinatura.

    Args:
        sub_id: ID único da assinatura a ser atualizada.
        body: Campos a atualizar (todos opcionais).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.

    Raises:
        HTTPException: 400 se a assinatura não for encontrada ou os dados forem inválidos.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Monta o dicionário de argumentos para a tool, incluindo apenas os campos
    # que foram preenchidos (não-vazios / não-None) — a tool update_subscription
    # só altera o que for informado, ignorando strings vazias e None.
    kwargs: dict = {"id": sub_id}  # O parâmetro da tool se chama "id", não "sub_id"

    if body.name:
        kwargs["name"] = body.name
    if body.valor is not None:
        kwargs["valor"] = body.valor
    if body.ciclo:
        kwargs["ciclo"] = body.ciclo
    if body.next_billing:
        kwargs["next_billing"] = body.next_billing
    if body.conta:
        kwargs["conta"] = body.conta
    if body.status:
        kwargs["status"] = body.status
    if body.notes:
        kwargs["notes"] = body.notes
    if body.kind:
        kwargs["kind"] = body.kind
    if body.auto_lancar is not None:
        kwargs["auto_lancar"] = body.auto_lancar
    if body.dia_util is not None:
        kwargs["dia_util"] = body.dia_util

    # Chama a tool de atualização com os kwargs montados acima
    result = update_subscription(**kwargs)
    _check_result(result)

    # Campos visuais (spec 043) — a tool não os conhece, mesmo padrão do POST
    if any([body.color, body.icon_url, body.next_billing_day is not None]):
        from agents.db import run_dml as _run_dml
        _run_dml(
            """
            UPDATE subscriptions
               SET color            = COALESCE(%(color)s,            color),
                   icon_url         = COALESCE(%(icon_url)s,         icon_url),
                   next_billing_day = COALESCE(%(next_billing_day)s, next_billing_day)
             WHERE id = %(id)s
            """,
            {"color": body.color, "icon_url": body.icon_url,
             "next_billing_day": body.next_billing_day, "id": sub_id},
        )
    return result


@router.get("/recurring-status")
def recurring_status_endpoint(
    kind: str = Query(default="", description="Filtro opcional: 'assinatura' ou 'conta_fixa'"),
    user: dict = Depends(require_user),
) -> dict:
    """Status do ciclo corrente de cada recorrência — paga/pendente/atrasada/agendada (spec 044).

    Usado pela tela Contas Fixas e pelo card "Custo fixo mensal" do Dashboard.

    Args:
        kind: Filtro opcional por tipo — vazio retorna ambos.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "items" (cada um com "cycle_status"), "custo_fixo_mensal" e
        "pendentes_count".

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(get_recurring_status(kind=kind))


@router.post("/subscriptions/{sub_id}/pay", status_code=201)
def pay_subscription_endpoint(
    sub_id: str,
    body: MarkSubscriptionPaidBody,
    user: dict = Depends(require_user),
) -> dict:
    """Confirmar o pagamento de uma recorrência — cria a despesa e rola o vencimento (spec 044).

    Operação atômica (FR-005/SC-003): ou os dois lados são gravados, ou nenhum.

    Args:
        sub_id: ID da recorrência.
        body: Valor real pago, data opcional e conta de pagamento opcional.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e o id da despesa criada.

    Raises:
        HTTPException: 400 se a recorrência não for encontrada ou o valor for inválido.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(mark_subscription_paid(
        id=sub_id, valor=body.valor, data=body.data, conta=body.conta, vencimento=body.vencimento,
    ))


@router.post("/subscriptions/{sub_id}/skip", status_code=200)
def skip_subscription_endpoint(
    sub_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Pular o ciclo corrente sem lançar despesa (spec 044, edge case).

    Args:
        sub_id: ID da recorrência.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok".

    Raises:
        HTTPException: 400 se a recorrência não for encontrada.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(skip_subscription_cycle(id=sub_id))


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS — PARCELAS (/installments)
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/installments")
def list_installments_endpoint(
    status: str = Query(default="ativo", description="Status: 'ativo', 'quitado', 'todos'"),
    user: dict = Depends(require_user),
) -> dict:
    """Listar grupos de compras parceladas.

    Args:
        status: Filtrar por status do grupo de parcelas.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e lista de grupos com progresso das parcelas.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Chama a tool de listagem com o filtro de status
    result = list_installments(status=status)
    return _check_result(result)


@router.get("/installments/{group_id}")
def get_installment_detail_endpoint(
    group_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Detalhar um grupo de parcelamento — drill-down com a linha do tempo das parcelas.

    Args:
        group_id: ID do grupo de parcelas.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", os dados do grupo e a lista "parcelas".

    Raises:
        HTTPException: 400 se o grupo não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(get_installment_detail(group_id=group_id))


@router.post("/installments", status_code=201)
def create_installment_endpoint(
    body: CreateInstallmentBody,
    user: dict = Depends(require_user),
) -> dict:
    """Registrar uma compra parcelada, criando todas as parcelas automaticamente.

    Cria um grupo de parcelamento + N transações com datas mensais consecutivas
    a partir da data informada. Aceita conta OU cartão de crédito como origem
    (spec 041) — mutuamente exclusivos.

    Args:
        body: Dados da compra parcelada (name, valor_total e num_parcelas são obrigatórios).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", group_id e lista de transaction_ids.

    Raises:
        HTTPException: 400 se a conta/cartão não existir ou o número de parcelas for < 2.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Cria o grupo de parcelamento com os dados do body
    # Nota: a tool usa "total_valor" e "first_due" — adaptamos os nomes do body
    result = create_installment(
        name=body.name,
        total_valor=body.valor_total,
        num_parcelas=body.num_parcelas,
        conta=body.conta,
        categoria=body.categoria,
        first_due=body.data_inicio,
        card_id=body.card_id or "",
    )
    return _check_result(result)


@router.patch("/installments/{group_id}", status_code=200)
def update_installment_endpoint(
    group_id: str,
    body: UpdateInstallmentBody,
    user: dict = Depends(require_user),
) -> dict:
    """Editar nome/notas de um grupo de parcelamento.

    Valores financeiros (total, número de parcelas, valor da parcela) são
    imutáveis — a tool `update_installment_group` já existia sem endpoint
    HTTP correspondente.

    Args:
        group_id: ID do grupo de parcelas.
        body: Nome e/ou notas a atualizar.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok".

    Raises:
        HTTPException: 400 se o grupo não for encontrado ou nenhum campo for informado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(update_installment_group(id=group_id, name=body.name, notes=body.notes))


@router.post("/installments/{group_id}/cancel", status_code=200)
def cancel_installment_endpoint(
    group_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Cancelar as parcelas futuras de um grupo de parcelamento.

    Diferente da exclusão total: parcelas já pagas continuam no histórico,
    apenas as futuras (data > hoje no fuso do Brasil) são removidas.

    Args:
        group_id: ID do grupo de parcelas.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e quantidade de parcelas futuras canceladas.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(cancel_installment_group(id=group_id))


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS DELETE — encerramento/remoção de entidades
# ═════════════════════════════════════════════════════════════════════════════

@router.delete("/accounts/{account_id}", status_code=200)
def delete_account_endpoint(
    account_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Encerrar uma conta financeira (status → 'encerrado').

    Args:
        account_id: ID único da conta.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.

    Raises:
        HTTPException: 400 se a conta não for encontrada.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(delete_account(account_id=account_id))


@router.delete("/cards/{card_id}", status_code=200)
def delete_card_endpoint(
    card_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Encerrar um cartão de crédito (status → 'encerrado').

    Args:
        card_id: ID único do cartão.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.

    Raises:
        HTTPException: 400 se o cartão não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(delete_credit_card(card_id=card_id))


@router.delete("/loans/{loan_id}", status_code=200)
def delete_loan_endpoint(
    loan_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Remover um empréstimo (soft delete — marca deleted=TRUE).

    Args:
        loan_id: ID único do empréstimo.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.

    Raises:
        HTTPException: 400 se o empréstimo não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(delete_loan(loan_id=loan_id))


@router.delete("/subscriptions/{sub_id}", status_code=200)
def delete_subscription_endpoint(
    sub_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Remover uma assinatura (soft delete — marca deleted=TRUE).

    Args:
        sub_id: ID único da assinatura.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.

    Raises:
        HTTPException: 400 se a assinatura não for encontrada.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(delete_subscription(id=sub_id))


@router.delete("/budgets/{month}/{categoria}", status_code=200)
def delete_budget_endpoint(
    month: str,
    categoria: str,
    user: dict = Depends(require_user),
) -> dict:
    """Remover o envelope de orçamento de uma categoria em um mês (hard delete).

    Args:
        month: Mês no formato "YYYY-MM".
        categoria: Categoria do envelope (ex.: "Lazer", "Alimentacao").
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e mensagem de confirmação.

    Raises:
        HTTPException: 400 se o envelope não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(delete_budget(month=month, categoria=categoria))


@router.delete("/installments/{group_id}", status_code=200)
def delete_installment_endpoint(
    group_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Remover um parcelamento completo — todas as parcelas (passadas + futuras).

    Diferente do cancelamento (que preserva parcelas já pagas), esta rota apaga
    o grupo inteiro. Use apenas quando o parcelamento foi cadastrado por engano.

    Args:
        group_id: ID único do grupo de parcelas.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e quantidade de parcelas removidas.

    Raises:
        HTTPException: 400 se o grupo não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(delete_installment_group_full(id=group_id))


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS NOVOS — NamiShell redesign (spec 002-nami-financas)
# Não usam tools do ADK — fazem SQL direto via agents.db (mesmo PostgreSQL)
# ═════════════════════════════════════════════════════════════════════════════

# Imports adicionais para os novos endpoints
import os
import uuid
import shutil

from fastapi import UploadFile, File

# run_select e run_dml executam SQL no PostgreSQL compartilhado
from agents.db import run_select, run_dml

# ── Categorias fixas com metadata visual ─────────────────────────────────────
# Espelham CATEGORIES de agents/nami/tools.py com campos adicionais (kind, color, icon).
# Mantidas aqui como lista hardcoded para não criar dependência em tempo de runtime.

_CATEGORIES_META = [
    {"id": "Alimentacao",  "name": "Alimentação",  "icon": "UtensilsCrossed", "color": "oklch(0.92 0.06 42)",  "kind": "out"},
    {"id": "Comer Fora",   "name": "Comer Fora",   "icon": "Coffee",          "color": "oklch(0.92 0.06 42)",  "kind": "out"},
    {"id": "Saude",        "name": "Saúde",         "icon": "Heart",           "color": "oklch(0.93 0.06 162)", "kind": "out"},
    {"id": "Lazer",        "name": "Lazer",         "icon": "Gamepad2",        "color": "oklch(0.92 0.07 300)", "kind": "out"},
    {"id": "Transporte",   "name": "Transporte",    "icon": "Car",             "color": "oklch(0.92 0.05 250)", "kind": "out"},
    {"id": "Moradia",      "name": "Moradia",       "icon": "Home",            "color": "oklch(0.92 0.05 230)", "kind": "out"},
    {"id": "Roupas",       "name": "Roupas",        "icon": "Shirt",           "color": "oklch(0.93 0.06 300)", "kind": "out"},
    {"id": "Educacao",     "name": "Educação",      "icon": "BookOpen",        "color": "oklch(0.93 0.06 230)", "kind": "out"},
    {"id": "Assinaturas",  "name": "Assinaturas",   "icon": "Repeat",          "color": "oklch(0.92 0.07 280)", "kind": "out"},
    {"id": "Viagem",       "name": "Viagem",        "icon": "Plane",           "color": "oklch(0.92 0.06 200)", "kind": "out"},
    {"id": "Presente",     "name": "Presente",      "icon": "Gift",            "color": "oklch(0.93 0.07 15)",  "kind": "out"},
    {"id": "Beleza",       "name": "Beleza",        "icon": "Sparkles",        "color": "oklch(0.93 0.06 320)", "kind": "out"},
    {"id": "Academia",     "name": "Academia",      "icon": "Dumbbell",        "color": "oklch(0.93 0.05 140)", "kind": "out"},
    {"id": "Farmacia",     "name": "Farmácia",      "icon": "Pill",            "color": "oklch(0.93 0.06 162)", "kind": "out"},
    {"id": "Supermercado", "name": "Supermercado",  "icon": "ShoppingCart",    "color": "oklch(0.92 0.06 80)",  "kind": "out"},
    {"id": "Eletronicos",  "name": "Eletrônicos",   "icon": "Cpu",             "color": "oklch(0.92 0.04 250)", "kind": "out"},
    {"id": "Pet",          "name": "Pet",           "icon": "PawPrint",        "color": "oklch(0.93 0.05 60)",  "kind": "out"},
    {"id": "Investimento", "name": "Investimento",  "icon": "TrendingUp",      "color": "oklch(0.93 0.06 162)", "kind": "out"},
    {"id": "Receita",      "name": "Receita",       "icon": "Wallet",          "color": "oklch(0.93 0.06 162)", "kind": "in"},
    {"id": "Inbox",        "name": "Inbox",         "icon": "Inbox",           "color": "oklch(0.92 0.03 250)", "kind": "out"},
]


@router.get("/categories")
def list_categories(user: dict = Depends(require_user)) -> list:
    """Listar categorias fixas com metadata visual (ícone, cor, tipo in/out).

    Retorna a lista completa de categorias válidas para transações,
    enriquecida com campos de UI (icon, color, kind) para o frontend.

    Args:
        user: Dados do usuário autenticado.

    Returns:
        Lista de dicionários com id, name, icon, color e kind.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Retorna a lista hardcoded — não precisa consultar o banco
    return _CATEGORIES_META


# ── Stats mensais ─────────────────────────────────────────────────────────────

@router.get("/stats")
def get_stats(
    year: int = Query(default=0, description="Ano da retrospectiva (0 = ano corrente em America/Sao_Paulo)"),
    month: int = Query(default=0, ge=0, le=12, description="Mês 1-12 para focar num mês do ano (0 = ano inteiro)"),
    user: dict = Depends(require_user),
) -> dict:
    """Retrospectiva financeira no contrato `StatsPayload` do Design System (tela Resumo, spec 071).

    KPIs com delta contra o mesmo trecho do ano anterior, taxa de poupança, patrimônio líquido
    real (saldo das contas − dívida dos cartões), gasto e entrada por mês, mapa de calor diário,
    ranking de categorias e recordes. Toda a lógica vive em `agents.nami.tools_stats`.

    Args:
        year: Ano. 0 = ano corrente.
        month: Mês do ano (1-12). 0 = ano inteiro.
        user: Dados do usuário autenticado.

    Raises:
        HTTPException: 400 se o mês for inválido.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(get_stats_payload(year, month or None))


# ── Upload de ícone ───────────────────────────────────────────────────────────

@router.post("/uploads/icon")
async def upload_icon(
    file: UploadFile = File(...),
    user: dict = Depends(require_user),
) -> dict:
    """Fazer upload de ícone personalizado para conta ou assinatura.

    Aceita PNG ou JPEG (máx 1 MB). Salva em webapp/uploads/icons/ e
    retorna a URL pública servida pelo endpoint /uploads/icons/<filename>.

    Args:
        file: Arquivo de imagem (PNG ou JPEG).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com {"url": "/uploads/icons/<filename>"}.

    Raises:
        HTTPException: 400 se o tipo de arquivo não for permitido ou exceder o limite.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # Valida tipo MIME — aceita apenas imagens
    if file.content_type not in ("image/png", "image/jpeg", "image/webp", "image/gif"):
        raise HTTPException(status_code=400, detail="Tipo de arquivo não permitido. Use PNG, JPEG ou WebP.")

    # Lê o conteúdo do arquivo para verificar o tamanho
    content = await file.read()
    if len(content) > 1 * 1024 * 1024:  # 1 MB
        raise HTTPException(status_code=400, detail="Arquivo muito grande. Máximo: 1 MB.")

    # Gera nome único para o arquivo usando UUID
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in (file.filename or "") else "png"
    filename = f"{uuid.uuid4().hex[:12]}.{ext}"

    # Determina o diretório de destino relativo a este arquivo
    _this_dir   = os.path.dirname(__file__)   # webapp/backend/routers/
    _uploads_dir = os.path.normpath(os.path.join(_this_dir, "..", "..", "uploads", "icons"))
    os.makedirs(_uploads_dir, exist_ok=True)

    # Salva o arquivo no diretório de uploads
    dest_path = os.path.join(_uploads_dir, filename)
    with open(dest_path, "wb") as f:
        f.write(content)

    # Retorna a URL pública do ícone
    return {"url": f"/uploads/icons/{filename}"}


# ── Empréstimos pessoa-a-pessoa (personal_loans) — spec 046 ───────────────────
# Passa a chamar agents.nami.tools_personal_loans em vez de SQL direto (FR-006):
# a mesma camada de lógica agora atende webapp e Telegram.

class CreatePersonalLoanBody(BaseModel):
    """Corpo da requisição para registrar empréstimo informal entre pessoas (spec 046 / 092)."""
    direction: str                          # "lent" (emprestei) | "borrowed" (peguei emprestado)
    person_name: str                        # Nome da pessoa envolvida
    total_amount: float                     # Valor total do empréstimo
    installments: int = 1                   # Número de parcelas (1 = sem parcelamento)
    paid_installments: int = 0              # Quantas parcelas já foram quitadas
    next_due_day: Optional[int] = None      # Dia do mês de vencimento (1-28)
    due_date: Optional[str] = None          # Data de vencimento YYYY-MM-DD (FR-055)
    monthly_amount: Optional[float] = None  # Valor mensal combinado (FR-055)
    note: str = ""                          # Observação livre


class UpdatePersonalLoanBody(BaseModel):
    """Corpo da requisição para editar um empréstimo pessoa-a-pessoa (spec 046 / 092)."""
    person_name: str = ""
    total_amount: Optional[float] = None
    installments: Optional[int] = None
    paid_installments: Optional[int] = None
    next_due_day: Optional[int] = None
    due_date: Optional[str] = None
    monthly_amount: Optional[float] = None
    clear_schedule: bool = False
    note: str = ""


class RegisterPersonalLoanPaymentBody(BaseModel):
    """Corpo opcional para pagar parcela/parte de dívida com pessoa (spec 092)."""
    valor: Optional[float] = None
    data: str = ""
    lanca_despesa: bool = False
    conta: str = ""


class ResolvePersonalLoanBody(BaseModel):
    """Marcar dívida com pessoa como perdoada ou acertada por fora (sem lançar gasto)."""
    motivo: str = ""


@router.get("/personal-loans")
def list_personal_loans_endpoint(
    direction: str = Query(default="", description="Filtro opcional: 'lent' ou 'borrowed'"),
    include_resolved: bool = Query(default=False, description="Incluir quitados e resolvidos"),
    user: dict = Depends(require_user),
) -> dict:
    """Listar empréstimos pessoa-a-pessoa não deletados."""
    result = _check_result(list_personal_loans(direction=direction, include_resolved=include_resolved))
    return {"loans": result["loans"]}


@router.post("/personal-loans", status_code=201)
def create_personal_loan_endpoint(
    body: CreatePersonalLoanBody,
    user: dict = Depends(require_user),
) -> dict:
    """Registrar um novo empréstimo pessoa-a-pessoa (FR-055)."""
    return _check_result(create_personal_loan(
        direction=body.direction, person_name=body.person_name,
        total_amount=body.total_amount, installments=body.installments,
        paid_installments=body.paid_installments, next_due_day=body.next_due_day,
        due_date=body.due_date, monthly_amount=body.monthly_amount, note=body.note,
    ))


@router.patch("/personal-loans/{loan_id}", status_code=200)
def update_personal_loan_endpoint(
    loan_id: str,
    body: UpdatePersonalLoanBody,
    user: dict = Depends(require_user),
) -> dict:
    """Editar campos de um empréstimo pessoa-a-pessoa (spec 046 / 092)."""
    return _check_result(update_personal_loan(
        id=loan_id, person_name=body.person_name, total_amount=body.total_amount,
        installments=body.installments, paid_installments=body.paid_installments,
        next_due_day=body.next_due_day, due_date=body.due_date,
        monthly_amount=body.monthly_amount, clear_schedule=body.clear_schedule, note=body.note,
    ))


@router.post("/personal-loans/{loan_id}/payment", status_code=201)
def register_personal_loan_payment_endpoint(
    loan_id: str,
    body: Optional[RegisterPersonalLoanPaymentBody] = None,
    user: dict = Depends(require_user),
) -> dict:
    """Registrar pagamento de parcela/parte do empréstimo p2p (spec 046 / 092, com Desfazer)."""
    b = body or RegisterPersonalLoanPaymentBody()
    return _check_result(register_personal_loan_payment(
        id=loan_id, valor=b.valor, data=b.data, lanca_despesa=b.lanca_despesa, conta=b.conta,
    ))


@router.post("/personal-loans/{loan_id}/resolve", status_code=200)
def resolve_personal_loan_endpoint(
    loan_id: str,
    body: Optional[ResolvePersonalLoanBody] = None,
    user: dict = Depends(require_user),
) -> dict:
    """Marcar dívida com pessoa como resolvida/perdoada sem lançar gasto (com Desfazer)."""
    b = body or ResolvePersonalLoanBody()
    return _check_result(resolve_personal_loan(id=loan_id, motivo=b.motivo))


@router.delete("/personal-loans/{loan_id}", status_code=200)
def delete_personal_loan_endpoint(
    loan_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Soft delete de empréstimo pessoa-a-pessoa (marca deleted=TRUE).

    Args:
        loan_id: ID único do empréstimo.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok".

    Raises:
        HTTPException: 400 se o empréstimo não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(delete_personal_loan(id=loan_id))


# ═════════════════════════════════════════════════════════════════════════════
# ENDPOINTS — LISTA DE COMPRAS (/shopping-lists) — spec 045
# ═════════════════════════════════════════════════════════════════════════════

@router.get("/shopping-lists")
def list_shopping_lists_endpoint(
    status: str = Query(default="ativa", description="'ativa', 'arquivada' ou 'todas'"),
    user: dict = Depends(require_user),
) -> dict:
    """Listar listas de compras.

    Args:
        status: Filtro de status.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e a lista de listas.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(list_shopping_lists(status=status))


@router.post("/shopping-lists", status_code=201)
def create_shopping_list_endpoint(
    body: CreateShoppingListBody,
    user: dict = Depends(require_user),
) -> dict:
    """Criar uma nova lista de compras nomeada.

    Args:
        body: Nome da lista.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e o ID criado.

    Raises:
        HTTPException: 400 se o nome for inválido.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(create_shopping_list(name=body.name))


@router.patch("/shopping-lists/{list_id}", status_code=200)
def update_shopping_list_endpoint(
    list_id: str,
    body: UpdateShoppingListBody,
    user: dict = Depends(require_user),
) -> dict:
    """Renomear e/ou mudar o status de uma lista de compras.

    Uma lista já finalizada (com `transaction_id` vinculado) não pode ser
    reaberta — o histórico da compra é imutável.

    Args:
        list_id: ID da lista.
        body: Nome e/ou status a atualizar.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok".

    Raises:
        HTTPException: 400 se a lista não for encontrada, o status for inválido,
            ou nenhum campo for informado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(update_shopping_list(list_id=list_id, name=body.name, status=body.status))


@router.delete("/shopping-lists/{list_id}", status_code=200)
def delete_shopping_list_endpoint(
    list_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Remover uma lista de compras e seus itens.

    Bloqueia listas já finalizadas (com `transaction_id` vinculado) — o
    histórico da compra é preservado.

    Args:
        list_id: ID da lista.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok".

    Raises:
        HTTPException: 400 se a lista não for encontrada ou já estiver finalizada.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(delete_shopping_list(list_id=list_id))


@router.get("/shopping-lists/frequent")
def get_frequent_shopping_items_endpoint(
    limit: int = Query(default=10, description="Quantidade máxima de itens"),
    user: dict = Depends(require_user),
) -> dict:
    """Itens mais recorrentes nas listas já arquivadas (histórico).

    Args:
        limit: Quantidade máxima de itens a retornar.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e a lista de itens frequentes.

    Raises:
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(get_frequent_items(limit=limit))


@router.get("/shopping-lists/{list_id}")
def get_shopping_list_endpoint(
    list_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Detalhe de uma lista de compras: itens, contadores e total estimado.

    Args:
        list_id: ID da lista.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", "list", "items", "pendentes_count",
        "checked_count" e "total_estimado".

    Raises:
        HTTPException: 400 se a lista não for encontrada.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(show_shopping_list(list_id=list_id))


@router.post("/shopping-lists/{list_id}/items", status_code=201)
def add_shopping_items_endpoint(
    list_id: str,
    body: AddShoppingItemsBody,
    user: dict = Depends(require_user),
) -> dict:
    """Adicionar um ou mais itens a uma lista de compras existente.

    Args:
        list_id: ID da lista.
        body: Texto com um ou mais itens separados por vírgula.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok" e os itens criados.

    Raises:
        HTTPException: 400 se nenhum item for informado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(add_shopping_items(items=body.items, list_id=list_id))


@router.post("/shopping-lists/{list_id}/finish", status_code=201)
def finish_shopping_endpoint(
    list_id: str,
    body: FinishShoppingBody,
    user: dict = Depends(require_user),
) -> dict:
    """Finalizar a compra: lança a despesa (Supermercado) e arquiva a lista — atômico.

    Args:
        list_id: ID da lista a finalizar.
        body: Valor total real, e conta ou cartão de pagamento.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok", o ID da transação criada e o ID da nova
        lista ativa (herda os itens não marcados).

    Raises:
        HTTPException: 400 se o valor for inválido ou a lista não for encontrada.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(finish_shopping(
        valor_total=body.valor_total, conta=body.conta, card_id=body.card_id, list_id=list_id,
    ))


@router.patch("/shopping-items/{item_id}", status_code=200)
def update_shopping_item_endpoint(
    item_id: str,
    body: UpdateShoppingItemBody,
    user: dict = Depends(require_user),
) -> dict:
    """Editar um item (nome/quantidade/unidade/preço) ou marcar/desmarcar no carrinho.

    Args:
        item_id: ID do item.
        body: Campos a atualizar (todos opcionais).
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok".

    Raises:
        HTTPException: 400 se o item não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    # "checked" é tratado por check_shopping_item; os demais campos por update_shopping_item.
    if body.checked is not None:
        _check_result(check_shopping_item(item_id=item_id, checked=body.checked))

    if any([body.name, body.quantidade, body.unidade, body.preco_estimado is not None]):
        return _check_result(update_shopping_item(
            item_id=item_id, name=body.name, quantidade=body.quantidade,
            unidade=body.unidade, preco_estimado=body.preco_estimado,
        ))
    return {"status": "ok", "message": "Item atualizado"}


@router.delete("/shopping-items/{item_id}", status_code=200)
def delete_shopping_item_endpoint(
    item_id: str,
    user: dict = Depends(require_user),
) -> dict:
    """Remover um item de uma lista de compras.

    Args:
        item_id: ID do item.
        user: Dados do usuário autenticado.

    Returns:
        Dicionário com "status": "ok".

    Raises:
        HTTPException: 400 se o item não for encontrado.
        HTTPException: 401 se o usuário não estiver autenticado.
    """
    return _check_result(remove_shopping_item(item_id=item_id))
