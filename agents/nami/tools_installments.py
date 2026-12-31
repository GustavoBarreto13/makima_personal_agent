"""Ferramentas de controle de compras parceladas para o agente Nami.

Permite registrar compras parceladas (ex.: 12x no cartão), acompanhar
parcelas pagas/pendentes e consultar compromissos futuros por mês.

Usage:
    Importado automaticamente pelo nami_agent em agents/nami/agent.py.
"""

import uuid
import calendar
from datetime import date

# Importa os helpers PostgreSQL compartilhados
from agents.db import run_select, run_dml, get_conn

# Importa os helpers privados e constantes compartilhados do módulo principal
from agents.nami.tools import (
    _match_category, _resolve_account, _load_cards,
    CATEGORIES,
)


def split_installments(total: float, n: int) -> tuple[float, float]:
    """Divide um total em n parcelas sem perder centavos — função pura.

    Devolve (valor_das_demais, valor_da_primeira). A divisão arredonda para 2 casas e a
    diferença acumulada vai para a 1ª parcela, então a soma das n parcelas é sempre
    exatamente o total (ex.: 100,00 em 3x → 33,34 + 33,33 + 33,33; antes dava 99,99).
    """
    base = round(total / n, 2)
    primeira = round(total - base * (n - 1), 2)
    return base, primeira


def parcela_date(first: date, i: int) -> date:
    """Data da parcela `i` (0 = primeira): soma i meses sem passar do último dia do mês — função pura.

    Example:
        >>> parcela_date(date(2027, 1, 31), 1)
        datetime.date(2027, 2, 28)
    """
    total_months = first.month - 1 + i
    year, month = first.year + total_months // 12, total_months % 12 + 1
    return date(year, month, min(first.day, calendar.monthrange(year, month)[1]))


def create_installment_on_cursor(
    cur,
    *,
    name: str,
    total_valor: float,
    num_parcelas: int,
    origem_nome: str,
    account_id: str | None,
    card_id: str | None,
    categoria: str,
    first_due: str,
    notes: str = "",
    source: str = "telegram",
    parcela_inicial: int = 1,
) -> tuple[str, list[str]]:
    """Gravar o grupo e as parcelas num cursor já aberto (sem commit: quem chama decide).

    Recebe origem e categoria já conferidas. Existe para que a caixa "Pra conferir" (spec 092) crie a
    compra parcelada na mesma transação em que marca a pendência como confirmada.

    Args:
        cur: Cursor psycopg2 dentro da transação de quem chama.
        name: Nome da compra.
        total_valor: Valor total em reais.
        num_parcelas: Quantidade de parcelas (2 ou mais).
        origem_nome: Nome da conta ou do cartão, para exibir.
        account_id: Conta de origem, ou None se for cartão.
        card_id: Cartão de origem, ou None se for conta.
        categoria: Categoria válida.
        first_due: Data da parcela `parcela_inicial` (AAAA-MM-DD); quase sempre, a 1ª.
        notes: Observações.
        source: De onde veio o registro.
        parcela_inicial: Primeira parcela a gravar. Na compra que a Nami conheceu no meio ("4 de 6"), as anteriores já
            foram pagas em faturas antigas e não viram lançamento.

    Returns:
        ``(group_id, ids das parcelas em ordem)``.
    """
    valor_parcela, primeira_parcela = split_installments(float(total_valor), num_parcelas)
    group_id = str(uuid.uuid4())
    first_date = date.fromisoformat(first_due)
    cur.execute(
        """
        INSERT INTO installment_groups
          (id, name, total_valor, num_parcelas, valor_parcela, conta, account_id, card_id,
           categoria, first_due, notes, created_at, deleted)
        VALUES (%(id)s, %(name)s, %(total_valor)s, %(num_parcelas)s, %(valor_parcela)s, %(conta)s,
                %(account_id)s, %(card_id)s, %(categoria)s, %(first_due)s, %(notes)s, NOW(), FALSE)
        """,
        {
            "id": group_id, "name": name, "total_valor": float(total_valor), "num_parcelas": int(num_parcelas),
            "valor_parcela": valor_parcela, "conta": origem_nome, "account_id": account_id, "card_id": card_id,
            "categoria": categoria, "notes": notes or None,
            # O grupo guarda sempre o dia da 1ª parcela, mesmo que ela não tenha sido gravada
            "first_due": parcela_date(first_date, 1 - parcela_inicial).isoformat(),
        },
    )
    # account_id/card_id de cada parcela espelham a origem do grupo
    sql_tx = """
        INSERT INTO transactions
          (id, name, valor, tipo, categoria, conta, account_id, card_id, data, source,
           notes, subscription_id, installment_group_id, created_at, deleted)
        VALUES (%(id)s, %(name)s, %(valor)s, 'Despesa', %(categoria)s, %(conta)s, %(account_id)s,
                %(card_id)s, %(data)s, %(source)s, %(notes)s, NULL, %(group_id)s, NOW(), FALSE)
    """
    tx_ids: list[str] = []
    for i in range(parcela_inicial - 1, num_parcelas):
        rotulo = f"{i + 1}/{num_parcelas}"
        tx_ids.append(str(uuid.uuid4()))
        cur.execute(sql_tx, {
            "id": tx_ids[-1], "name": f"{name} ({rotulo})",
            # Os centavos que sobram da divisão ficam na 1ª parcela
            "valor": primeira_parcela if i == 0 else valor_parcela,
            "categoria": categoria, "conta": origem_nome, "account_id": account_id, "card_id": card_id,
            "data": parcela_date(first_date, i + 1 - parcela_inicial).isoformat(), "source": source,
            "notes": f"Parcela {rotulo}" + (f" — {notes}" if notes else ""), "group_id": group_id,
        })
    return group_id, tx_ids


def create_installment(
    name: str,
    total_valor: float,
    num_parcelas: int,
    conta: str,
    categoria: str,
    first_due: str,
    notes: str = "",
    card_id: str = "",
) -> dict:
    """Registra uma compra parcelada e gera todas as parcelas no PostgreSQL.

    Cria uma linha em `installment_groups` e `num_parcelas` transações
    individuais em `transactions`, cada uma com data mensal a partir de
    `first_due`. A origem é uma conta OU um cartão de crédito — mutuamente
    exclusivos, mesma regra já usada em `create_transaction` (spec 041).

    Args:
        name: Nome da compra (ex.: "Notebook Dell")
        total_valor: Valor total em reais (ex.: 3600.00)
        num_parcelas: Número de parcelas — mínimo 2
        conta: Nome da conta (resolvido dinamicamente) — ignorado se `card_id` for informado
        categoria: Categoria da compra (deve estar em CATEGORIES)
        first_due: Data da 1ª parcela no formato AAAA-MM-DD
        notes: Observações opcionais
        card_id: UUID do cartão de crédito — quando informado, a compra é vinculada
            ao cartão (account_id fica NULL) em vez de resolver `conta` como conta bancária

    Returns:
        Dicionário com "status": "ok", group_id e lista de transaction_ids,
        ou "status": "error" com mensagem descritiva.

    Example:
        >>> create_installment("Notebook", 3600.0, 12, "Cartao Nu", "Eletronicos", "2026-06-10")
        {"status": "ok", "group_id": "...", "transaction_ids": [...]}
    """
    # Resolve a origem: cartão (se card_id foi passado, por UUID já conhecido do
    # frontend) ou conta bancária (por nome, resolução dinâmica).
    # Mutuamente exclusivos — mesma regra de transactions/subscriptions.
    account_id = None
    origem_nome = conta
    if card_id:
        card_obj = next((c for c in _load_cards() if c["id"] == card_id), None)
        if card_obj is None:
            return {"status": "error", "message": f"Cartão não encontrado: '{card_id}'. Use list_cards() para ver os cartões disponíveis."}
        origem_nome = card_obj["name"]
    else:
        acc_obj = _resolve_account(conta)
        if acc_obj is None:
            return {"status": "error", "message": f"Conta ou cartão não encontrado: '{conta}'. Cadastre com create_account ou register_credit_card."}
        account_id = acc_obj["id"]
        origem_nome = acc_obj["name"]

    cat = _match_category(categoria)
    if cat is None:
        return {"status": "error", "message": f"Categoria inválida: '{categoria}'. Opções: {', '.join(CATEGORIES)}"}

    if num_parcelas < 2:
        return {"status": "error", "message": "num_parcelas deve ser >= 2"}

    try:
        date.fromisoformat(first_due)
    except (ValueError, TypeError):
        return {"status": "error", "message": f"first_due inválido: '{first_due}'. Use o formato AAAA-MM-DD."}

    try:
        # Tudo numa transação só (spec 071): se qualquer parcela falhar, o grupo e as parcelas
        # anteriores sofrem rollback — antes sobrava um grupo "pela metade" no banco.
        with get_conn() as conn:
            with conn.cursor() as cur:
                group_id, tx_ids = create_installment_on_cursor(
                    cur, name=name, total_valor=total_valor, num_parcelas=num_parcelas,
                    origem_nome=origem_nome, account_id=account_id, card_id=card_id or None,
                    categoria=cat, first_due=first_due, notes=notes,
                )
    except Exception as e:
        return {"status": "error", "message": f"Erro ao criar a compra parcelada: {e}"}

    valor_parcela, _ = split_installments(float(total_valor), num_parcelas)
    return {
        "status": "ok",
        "group_id": group_id,
        "transaction_ids": tx_ids,
        "message": f"Compra parcelada criada: {name} R${float(total_valor):.2f} em {num_parcelas}x de R${valor_parcela:.2f}",
    }


def list_installments(status: str = "ativo") -> dict:
    """Lista grupos de parcelamento com contagem de parcelas pagas e pendentes.

    Args:
        status: "ativo" (padrão, exclui grupos cancelados) ou "all" para todos

    Returns:
        Dicionário com lista de grupos e contagem de parcelas por grupo.
    """
    # Filtra apenas grupos não-deletados quando status="ativo"
    where_clause = "ig.deleted = FALSE" if status == "ativo" else "TRUE"

    # COUNTIF do BigQuery → COUNT com filtro FILTER no PostgreSQL
    # first_due::text converte date para string — equivalente ao CAST(... AS STRING) do BigQuery
    sql = f"""
        SELECT
            ig.id, ig.name, ig.total_valor, ig.num_parcelas, ig.valor_parcela,
            ig.conta, ig.account_id, ig.card_id, ig.categoria, ig.first_due::text AS first_due, ig.notes,
            -- Compra conhecida no meio: as parcelas sem lançamento são as antigas, já pagas
            COUNT(t.id) FILTER (WHERE t.data <= (NOW() AT TIME ZONE 'America/Sao_Paulo')::date AND t.deleted = FALSE)
              + GREATEST(ig.num_parcelas - COUNT(t.id), 0) AS parcelas_pagas,
            COUNT(t.id) FILTER (WHERE t.data > (NOW() AT TIME ZONE 'America/Sao_Paulo')::date AND t.deleted = FALSE) AS parcelas_pendentes
        FROM installment_groups ig
        LEFT JOIN transactions t ON t.installment_group_id = ig.id
        WHERE {where_clause}
        GROUP BY ig.id, ig.name, ig.total_valor, ig.num_parcelas, ig.valor_parcela,
                 ig.conta, ig.account_id, ig.card_id, ig.categoria, ig.first_due, ig.notes
        ORDER BY ig.first_due DESC
    """

    try:
        rows = run_select(sql)
        return {"status": "ok", "installments": rows, "count": len(rows)}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def get_future_commitments(month: str) -> dict:
    """Soma todos os compromissos futuros de um mês específico.

    Inclui parcelas (transações com installment_group_id) e assinaturas
    com next_billing no período informado.

    Args:
        month: Mês no formato "YYYY-MM" (ex.: "2026-08")

    Returns:
        Dicionário com total de parcelas, assinaturas e total geral do mês.
    """
    # Calcula o primeiro e último dia do mês informado
    year, m = int(month[:4]), int(month[5:])
    last_day = calendar.monthrange(year, m)[1]
    start = f"{month}-01"
    end = f"{month}-{last_day:02d}"

    # Soma parcelas futuras (transações vinculadas a installment_group_id) no mês
    sql_parcelas = """
        SELECT COALESCE(SUM(valor), 0) AS total
        FROM transactions
        WHERE data BETWEEN %(start)s AND %(end)s
          AND installment_group_id IS NOT NULL
          AND deleted = FALSE
    """

    # Soma assinaturas ativas com cobrança prevista no mês
    sql_subs = """
        SELECT COALESCE(SUM(valor), 0) AS total
        FROM subscriptions
        WHERE next_billing BETWEEN %(start)s AND %(end)s
          AND status = 'ativa'
          AND (deleted = FALSE OR deleted IS NULL)
          AND COALESCE(kind, 'assinatura') <> 'renda'
    """

    params = {"start": start, "end": end}

    try:
        rows_parcelas = run_select(sql_parcelas, params)
        rows_subs = run_select(sql_subs, params)

        total_parcelas = float(rows_parcelas[0]["total"]) if rows_parcelas else 0.0
        total_subs = float(rows_subs[0]["total"]) if rows_subs else 0.0

        return {
            "status": "ok",
            "month": month,
            "total_parcelas": round(total_parcelas, 2),
            "total_assinaturas": round(total_subs, 2),
            "total": round(total_parcelas + total_subs, 2),
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def get_installment_detail(group_id: str) -> dict:
    """Detalha um grupo de parcelamento — cabeçalho + linha do tempo das parcelas.

    Usado pelo drill-down da tela "Parcelamentos" (spec 041): mostra o grupo e
    cada parcela individual com número, data e estado pago/pendente derivado
    da data local do Brasil (mesma regra de `list_installments`).

    Args:
        group_id: ID do grupo de parcelas (`installment_groups.id`).

    Returns:
        Dicionário com "status": "ok", os dados do grupo e a lista "parcelas"
        (cada uma com id, numero, data, valor, pago), ou "status": "error".
    """
    group_rows = run_select(
        """
        SELECT id, name, total_valor, num_parcelas, valor_parcela, conta,
               account_id, card_id, categoria, first_due::text AS first_due, notes,
               GREATEST(num_parcelas - (SELECT COUNT(*) FROM transactions t WHERE t.installment_group_id = installment_groups.id), 0) AS antes
        FROM installment_groups
        WHERE id = %(id)s AND deleted = FALSE
        """,
        {"id": group_id},
    )
    if not group_rows:
        return {"status": "error", "message": f"Grupo de parcelas não encontrado: {group_id}"}

    group = dict(group_rows[0])
    # Parcelas pagas antes de a Nami conhecer a compra: não têm lançamento, mas contam na numeração.
    antes = int(group.pop("antes", 0) or 0)

    # Parcelas individuais em ordem cronológica — numero é a posição (1-based) na
    # linha do tempo, não depende do parse do nome "(N/M)".
    parcelas_rows = run_select(
        """
        SELECT
            id, data::text AS data, valor,
            data <= (NOW() AT TIME ZONE 'America/Sao_Paulo')::date AS pago
        FROM transactions
        WHERE installment_group_id = %(id)s AND deleted = FALSE
        ORDER BY data ASC
        """,
        {"id": group_id},
    )
    from agents.nami.tools import _today_date
    today = _today_date()
    parcelas = []
    for i, row in enumerate(parcelas_rows):
        pdate = date.fromisoformat(row["data"])
        parcelas.append({
            "id": row["id"],
            "numero": antes + i + 1,
            "data": row["data"],
            "valor": float(row["valor"]),
            "pago": bool(row["pago"]),
            "mes_corrente": pdate.year == today.year and pdate.month == today.month,
        })

    return {
        "status": "ok",
        "group": group,
        "parcelas": parcelas,
        "parcelas_pagas": antes + sum(1 for p in parcelas if p["pago"]),
        "parcelas_pendentes": sum(1 for p in parcelas if not p["pago"]),
    }


def get_card_installments(card_id: str) -> dict:
    """Lista os parcelamentos ativos de um cartão + comprometimento mensal da fatura.

    "Ativo" aqui significa: grupo não-deletado com ao menos uma parcela pendente
    (data futura à data local do Brasil). O comprometimento mensal é a soma das
    parcelas desses grupos; o mês final é o mês da última parcela pendente entre
    todos eles (spec 041, User Story 3).

    Args:
        card_id: ID do cartão de crédito (`credit_cards.id`).

    Returns:
        Dicionário com "status": "ok", lista "installments" e "monthly_commitment"
        + "ends_month" ("YYYY-MM" ou None se não houver parcelamento ativo).
    """
    sql = """
        SELECT
            ig.id, ig.name, ig.valor_parcela, ig.num_parcelas,
            COUNT(t.id) FILTER (WHERE t.data <= (NOW() AT TIME ZONE 'America/Sao_Paulo')::date AND t.deleted = FALSE)
              + GREATEST(ig.num_parcelas - COUNT(t.id), 0) AS parcelas_pagas,
            COUNT(t.id) FILTER (WHERE t.data > (NOW() AT TIME ZONE 'America/Sao_Paulo')::date AND t.deleted = FALSE) AS parcelas_pendentes,
            MAX(t.data) FILTER (WHERE t.deleted = FALSE) AS last_date
        FROM installment_groups ig
        JOIN transactions t ON t.installment_group_id = ig.id
        WHERE ig.card_id = %(card_id)s AND ig.deleted = FALSE
        GROUP BY ig.id, ig.name, ig.valor_parcela, ig.num_parcelas
        HAVING COUNT(t.id) FILTER (WHERE t.data > (NOW() AT TIME ZONE 'America/Sao_Paulo')::date AND t.deleted = FALSE) > 0
        ORDER BY ig.name
    """
    try:
        rows = run_select(sql, {"card_id": card_id})
    except Exception as e:
        return {"status": "error", "message": str(e)}

    monthly_commitment = round(sum(float(r["valor_parcela"]) for r in rows), 2)
    ends_month = None
    if rows:
        last_date = max(r["last_date"] for r in rows)
        ends_month = last_date.strftime("%Y-%m") if hasattr(last_date, "strftime") else str(last_date)[:7]

    installments = [
        {
            "id": r["id"],
            "name": r["name"],
            "valor_parcela": float(r["valor_parcela"]),
            "num_parcelas": r["num_parcelas"],
            "parcelas_pagas": r["parcelas_pagas"],
            "parcelas_pendentes": r["parcelas_pendentes"],
        }
        for r in rows
    ]

    return {
        "status": "ok",
        "installments": installments,
        "monthly_commitment": monthly_commitment,
        "ends_month": ends_month,
    }


def update_installment_group(id: str, name: str = "", notes: str = "") -> dict:
    """Atualiza campos editáveis de um grupo de parcelamento.

    Apenas nome e notas podem ser alterados — valores financeiros são imutáveis
    pois as transações individuais já foram geradas.

    Args:
        id: ID do grupo de parcelas.
        name: Novo nome da compra (opcional).
        notes: Novas observações (opcional).

    Returns:
        Dicionário com "status": "ok" ou "status": "error".
    """
    sets = []
    params = {"id": id}

    if name:
        sets.append("name = %(name)s")
        params["name"] = name

    if notes:
        sets.append("notes = %(notes)s")
        params["notes"] = notes

    if not sets:
        return {"status": "error", "message": "Nenhum campo para atualizar"}

    sql = f"UPDATE installment_groups SET {', '.join(sets)} WHERE id = %(id)s AND deleted = FALSE"
    try:
        affected = run_dml(sql, params)
        if affected == 0:
            return {"status": "error", "message": f"Grupo de parcelas não encontrado: {id}"}
        return {"status": "ok", "message": "Grupo de parcelas atualizado"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def delete_installment_group_full(id: str) -> dict:
    """Remove completamente um grupo de parcelamento — todas as parcelas (passadas e futuras).

    Diferente de cancel_installment_group (que remove apenas parcelas futuras),
    esta função apaga o grupo inteiro incluindo parcelas já pagas.
    Use quando o parcelamento foi cadastrado por engano.

    Args:
        id: ID do grupo de parcelas a remover.

    Returns:
        Dicionário com "status": "ok" e quantidade de parcelas removidas.
    """
    # Busca nome antes de deletar para confirmação
    group_rows = run_select(
        "SELECT name, num_parcelas FROM installment_groups WHERE id = %(id)s AND deleted = FALSE",
        {"id": id},
    )
    if not group_rows:
        return {"status": "error", "message": f"Grupo de parcelas não encontrado: {id}"}

    nome = group_rows[0]["name"]

    params = {"id": id}

    # Soft delete em TODAS as transações do grupo (passadas e futuras)
    sql_tx = """
        UPDATE transactions
        SET deleted = TRUE, updated_at = NOW()
        WHERE installment_group_id = %(id)s AND deleted = FALSE
    """
    # Soft delete no grupo
    sql_group = "UPDATE installment_groups SET deleted = TRUE WHERE id = %(id)s AND deleted = FALSE"

    try:
        cancelled = run_dml(sql_tx, params)
        run_dml(sql_group, params)
        return {
            "status": "ok",
            "message": f"Grupo '{nome}' removido completamente — {cancelled} parcelas apagadas.",
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def cancel_installment_group(id: str) -> dict:
    """Cancela todas as parcelas futuras de um grupo (soft delete).

    Não apaga os registros — apenas marca como deleted=TRUE para preservar
    o histórico de parcelas já pagas.

    Args:
        id: ID do grupo de parcelas a cancelar

    Returns:
        Dicionário com quantidade de parcelas futuras canceladas.
    """
    params = {"id": id}

    # Soft delete nas parcelas futuras (data > hoje) do grupo
    sql_tx = """
        UPDATE transactions
        SET deleted = TRUE, updated_at = NOW()
        WHERE installment_group_id = %(id)s
          AND data > (NOW() AT TIME ZONE 'America/Sao_Paulo')::date
          AND deleted = FALSE
    """

    # Soft delete no próprio grupo
    sql_group = """
        UPDATE installment_groups
        SET deleted = TRUE
        WHERE id = %(id)s AND deleted = FALSE
    """

    try:
        cancelled = run_dml(sql_tx, params)
        run_dml(sql_group, params)
        return {"status": "ok", "message": f"{cancelled} parcelas futuras canceladas"}
    except Exception as e:
        return {"status": "error", "message": str(e)}
