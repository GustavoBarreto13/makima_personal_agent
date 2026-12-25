"""Lista de tools públicas da Nami, para exposição via MCP (mcp_servers/makima).

Extraído de agents/nami/agent.py (mesma lista passada a Agent(tools=[...])) — nenhuma
lógica nova aqui, só o registro. Usado por mcp_servers/makima/registry.py (Etapa E1 da
spec 064) e continua sendo importado por agent.py, que não muda de comportamento.

Exclui variantes `*_on_cursor` (recebem cursor psycopg2 aberto, não serializáveis por
MCP) — essas seguem privadas, chamadas internamente pelas fachadas públicas.
"""

from agents.nami.tools import (
    create_transaction,
    query_expenses,
    update_transaction,
    delete_transaction,
    get_spending_summary,
    get_spending_trend,
    create_subscription,
    list_subscriptions,
    update_subscription,
    delete_subscription,
    get_recurring_status,
    mark_subscription_paid,
    skip_subscription_cycle,
    undo_subscription_payment,
    create_transfer,
    delete_transfer,
)
from agents.nami.tools_installments import (
    create_installment,
    list_installments,
    get_future_commitments,
    cancel_installment_group,
    update_installment_group,
    delete_installment_group_full,
)
from agents.nami.tools_accounts import (
    create_account,
    list_accounts,
    get_account_balance,
    get_accounts_overview,
    update_account,
    delete_account,
)
from agents.nami.tools_credit_cards import (
    register_credit_card,
    get_card_debt_summary,
    register_card_payment,
    simulate_debt_payoff,
    get_minimum_payment_cost,
    update_credit_card,
    delete_credit_card,
    get_card_invoices,
)
from agents.nami.tools_loans import (
    register_loan,
    list_loans,
    get_loan_balance,
    simulate_early_payoff,
    simulate_amortization,
    simulate_accelerated_payment,
    compare_payoff_priority,
    register_loan_payment,
    undo_loan_payment,
    update_loan,
    delete_loan,
)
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
from agents.nami.tools_goals import (
    add_to_goal,
    archive_goal,
    create_goal,
    get_goal,
    list_goals,
    simulate_goal,
    take_from_goal,
    undo_goal_action,
    update_goal,
    use_goal_money,
)
from agents.nami.tools_budgets import (
    set_budget,
    get_budget_status,
    check_category_budget,
    delete_budget,
)
from agents.nami.tools_health import get_financial_health_score
from agents.nami.tools_boletos import accept_boleto, edit_boleto, ignore_boleto, list_boletos, undo_boleto
from agents.nami.tools_entradas import desfazer_entrada
from agents.nami.tools_importar import ignore_old_inbox
from agents.nami.tools_inbox import accept_inbox, edit_inbox_item, ignore_inbox, list_inbox, restore_inbox
from agents.nami.tools_instructions import list_instructions, remove_instruction, save_instruction, undo_instruction
from agents.nami.tools_plan import get_month_plan
from agents.nami.tools_tips import answer_tip_suggestion, list_tips, pause_tips, preparar_dicas, remove_tip, salvar_dicas
from agents.nami.tools_ritual import get_weekly_review, set_weekly_review
from agents.nami.tools_setup import restart_tracking, undo_setup
from agents.nami.tools_personal_loans import (
    list_personal_loans,
    create_personal_loan,
    update_personal_loan,
    register_personal_loan_payment,
    resolve_personal_loan,
    delete_personal_loan,
)
from agents.nami.tools_shopping import (
    create_shopping_list,
    list_shopping_lists,
    update_shopping_list,
    delete_shopping_list,
    add_shopping_items,
    show_shopping_list,
    check_shopping_item,
    update_shopping_item,
    remove_shopping_item,
    get_frequent_items,
    finish_shopping,
)

# Lista única de tools que o agente ADK e o host MCP (Hermes) enxergam. Cada função vira uma tool:
# o NOME e a DOCSTRING dela são o que o modelo lê para decidir quando chamar, então docstring é contrato.
# Ficam de fora, de propósito, as funções "só webapp" (ex.: get_installment_detail, get_card_installments,
# suggest_entry, get_month_plan usa o mesmo módulo mas é exposta aqui) e as variantes *_on_cursor.
# A ordem abaixo só agrupa por assunto; não tem significado funcional.
TOOLS = [
    # Contas financeiras
    create_account,
    list_accounts,
    get_account_balance,
    get_accounts_overview,
    update_account,
    delete_account,
    # Transações e consultas
    create_transaction,
    create_transfer,
    delete_transfer,
    query_expenses,
    update_transaction,
    delete_transaction,
    get_spending_summary,
    get_spending_trend,
    # Assinaturas e Contas Fixas (spec 044)
    create_subscription,
    list_subscriptions,
    update_subscription,
    delete_subscription,
    get_recurring_status,
    mark_subscription_paid,
    skip_subscription_cycle,
    undo_subscription_payment,
    # Parcelas
    create_installment,
    list_installments,
    get_future_commitments,
    cancel_installment_group,
    update_installment_group,
    delete_installment_group_full,
    # Cartões de crédito
    register_credit_card,
    get_card_debt_summary,
    register_card_payment,
    simulate_debt_payoff,
    get_minimum_payment_cost,
    update_credit_card,
    delete_credit_card,
    get_card_invoices,
    # Empréstimos e financiamentos
    register_loan,
    list_loans,
    get_loan_balance,
    simulate_early_payoff,
    simulate_amortization,
    simulate_accelerated_payment,
    compare_payoff_priority,
    register_loan_payment,
    undo_loan_payment,
    update_loan,
    delete_loan,
    # Minhas dívidas e plano de quitação (spec 092, US 10)
    get_debts_overview,
    simulate_debt_plan,
    save_debt_plan,
    set_debt_plan_month_mode,
    pay_debt_plan_part,
    compare_renegotiation_offer,
    what_to_pay_first,
    create_invoice_installment_plan,
    undo_debt_action,
    # Regras e instruções do dono (spec 092, US 12)
    list_instructions,
    save_instruction,
    remove_instruction,
    undo_instruction,
    # Dicas da base e sugestão da semana (spec 092, US 13)
    preparar_dicas,
    salvar_dicas,
    list_tips,
    remove_tip,
    pause_tips,
    answer_tip_suggestion,
    # Orçamento por categoria
    set_budget,
    get_budget_status,
    check_category_budget,
    delete_budget,
    # Plano do mês — "quanto ainda posso gastar" (spec 071)
    get_month_plan,
    # Caixa "Pra conferir" e "Recomeçar de hoje", com os seus desfazer (spec 092)
    list_inbox,
    edit_inbox_item,
    accept_inbox,
    ignore_inbox,
    restore_inbox,
    restart_tracking,
    undo_setup,
    # Entradas: boletos do e-mail, pendências antigas e o desfazer delas (spec 092, US 2, 9 e 11)
    list_boletos,
    edit_boleto,
    accept_boleto,
    ignore_boleto,
    undo_boleto,
    ignore_old_inbox,
    desfazer_entrada,
    # Dia e hora do aviso semanal; desfaz com undo_setup (spec 092, US 7)
    get_weekly_review,
    set_weekly_review,
    # Score de saúde financeira
    get_financial_health_score,
    # Empréstimos pessoa-a-pessoa (spec 046 / 092)
    list_personal_loans,
    create_personal_loan,
    update_personal_loan,
    register_personal_loan_payment,
    resolve_personal_loan,
    delete_personal_loan,
    # Lista de Compras (spec 045)
    create_shopping_list,
    list_shopping_lists,
    update_shopping_list,
    delete_shopping_list,
    add_shopping_items,
    show_shopping_list,
    check_shopping_item,
    update_shopping_item,
    remove_shopping_item,
    get_frequent_items,
    finish_shopping,
    # Metas de dinheiro (spec 092, US 5)
    list_goals,
    get_goal,
    simulate_goal,
    create_goal,
    add_to_goal,
    use_goal_money,
    take_from_goal,
    update_goal,
    archive_goal,
    undo_goal_action,
]
