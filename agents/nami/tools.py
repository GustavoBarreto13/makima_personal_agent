"""Ferramentas do agente Nami para gerenciamento de finanças pessoais.

Todas as operações financeiras — criar, editar, deletar e consultar
transações e assinaturas — são feitas aqui e armazenadas no PostgreSQL.

Usage:
    As ferramentas deste módulo são registradas automaticamente no
    nami_agent e chamadas pelo modelo de IA conforme necessário.
    Não é necessário chamá-las diretamente.
"""

import json     # Para guardar o "como estava antes" do Desfazer
import uuid     # Para gerar IDs únicos para cada transação/assinatura
from datetime import date, datetime, timedelta  # Para obter a data de hoje no fuso local
from zoneinfo import ZoneInfo      # Para trabalhar com fuso horário (horário de Brasília)

# Importa os helpers PostgreSQL compartilhados — substituem o BigQuery _run_select/_run_dml.
# get_conn permite transações que compartilham cursor (ex.: pagamento atômico da Kaguya:
# completar a tarefa + lançar a despesa numa única transação).
import psycopg2.extras  # Para ler linhas como dicionário
import psycopg2  # Para reconhecer falha de banco e responder com texto amigável

from agents.db import run_select, run_dml, get_conn
from agents.nami.dia_util import MAXIMO, dia_util_do_mes, proximo_dia_util
from agents.nami.recomeco import antes_do_recomeco
from agents.nami.schema import ensure_schema, sem_erro_cru

# Fuso horário de São Paulo / Brasília — usado para garantir que as datas
# registradas sejam no horário brasileiro, não no UTC do servidor
_TZ = ZoneInfo("America/Sao_Paulo")

# Lista de categorias válidas para classificar uma transação.
# Qualquer valor fora dessa lista será rejeitado para manter consistência nos dados.
# Tipos de recorrência. "renda" (spec 071) é entrada recorrente (salário): não entra no custo
# fixo mensal e, ao confirmar, grava Receita em vez de Despesa.
RECURRING_KINDS = ("assinatura", "conta_fixa", "renda")

CATEGORIES = [
    "Alimentacao", "Comer Fora", "Saude", "Lazer", "Transporte",
    "Moradia", "Roupas", "Educacao", "Assinaturas", "Viagem",
    "Presente", "Beleza", "Academia", "Farmacia", "Supermercado",
    "Eletronicos", "Pet", "Investimento", "Receita", "Inbox",
]

# Lista hardcoded mantida apenas para compatibilidade com testes legados.
# A fonte canônica de contas agora é a tabela `accounts` no PostgreSQL.
ACCOUNTS = ["Cartao Nu", "Cartao Itau", "Itau", "Mercado Pago", "Generico", "Dinheiro"]

# Cache das contas carregadas da tabela `accounts` no PostgreSQL.
# None = não carregado ainda; lista vazia = nenhuma conta cadastrada.
_accounts_cache: list[dict] | None = None


def _touch_calendar() -> None:
    """Reconcilia o calendário-espelho "Nami — Finanças" no Google (spec 069).

    Best-effort, debounced e fora do caminho crítico — lazy import + try/except,
    mesmo padrão de `gcal_sync.push_task`. Chamado no fim das mutações que
    produzem item de calendário (transações, assinaturas, vencimentos de cartão).
    """
    try:
        from agents.kaguya import gcal_mirror as _gm
        _gm.mark_dirty("nami")
    except Exception:
        pass


def _load_accounts() -> list[dict]:
    """Carrega contas ativas do PostgreSQL e armazena em cache para evitar queries repetidas."""
    global _accounts_cache
    if _accounts_cache is None:
        try:
            # Busca contas ativas — usa run_select do módulo agents.db (PostgreSQL)
            rows = run_select(
                "SELECT id, name FROM accounts WHERE status = 'ativo'",
            )
            _accounts_cache = rows
        except Exception:
            # Se a tabela ainda não existir (ex.: ambiente de testes sem banco),
            # retorna lista vazia em vez de lançar exceção
            _accounts_cache = []
    return _accounts_cache


def _invalidate_accounts_cache() -> None:
    """Invalida o cache de contas para forçar recarga na próxima chamada."""
    global _accounts_cache
    _accounts_cache = None


# Cache de cartões ativos — mesmo padrão do cache de contas.
# None = ainda não carregado; lista = já carregado (pode ser vazia).
_cards_cache: list[dict] | None = None


def _load_cards() -> list[dict]:
    """Carrega cartões ativos do PostgreSQL e armazena em cache para evitar queries repetidas."""
    global _cards_cache
    if _cards_cache is None:
        try:
            # Busca cartões ativos — usa run_select do módulo agents.db (PostgreSQL)
            rows = run_select(
                "SELECT id, name FROM credit_cards WHERE status = 'ativo'",
            )
            _cards_cache = rows
        except Exception:
            # Se a tabela ainda não existir, retorna lista vazia
            _cards_cache = []
    return _cards_cache


def _invalidate_cards_cache() -> None:
    """Invalida o cache de cartões para forçar recarga na próxima chamada."""
    global _cards_cache
    _cards_cache = None


def _resolve_credit_card(name: str) -> dict | None:
    """Resolve nome de cartão para {id, name} consultando credit_cards.

    Aceita correspondência exata ou por prefixo (case-insensitive, sem acentos).
    Retorna None se não encontrar ou se houver ambiguidade (mais de 1 match).

    Args:
        name: Nome ou prefixo do cartão digitado pelo usuário.

    Returns:
        Dicionário {"id": ..., "name": ...} ou None.
    """
    norm = _norm(name)
    cards = _load_cards()
    matches = [c for c in cards if _norm(c["name"]) == norm or _norm(c["name"]).startswith(norm)]
    return matches[0] if len(matches) == 1 else None


def _resolve_account(name: str) -> dict | None:
    """Resolve nome de conta para {id, name} consultando a tabela accounts.

    Aceita correspondência exata ou por prefixo (case-insensitive, sem acentos).
    Retorna None se não encontrar ou se houver ambiguidade (mais de 1 match).

    Args:
        name: Nome ou prefixo da conta digitado pelo usuário.

    Returns:
        Dicionário {"id": ..., "name": ...} ou None.
    """
    norm = _norm(name)
    accounts = _load_accounts()
    # Nome idêntico vence: "Nubank" não fica ambíguo só porque também existe "Nubank PJ".
    exact = [a for a in accounts if _norm(a["name"]) == norm]
    if len(exact) == 1:
        return exact[0]
    matches = [a for a in accounts if _norm(a["name"]) == norm or _norm(a["name"]).startswith(norm)]
    return matches[0] if len(matches) == 1 else None


def _norm(s: str) -> str:
    """Normaliza uma string removendo acentos e convertendo para minúsculas.

    Usado para comparações flexíveis: "Alimentação" e "alimentacao" devem
    ser tratados como o mesmo valor ao buscar uma categoria ou conta.
    """
    import unicodedata

    # NFD decompõe os caracteres acentuados (ex.: "ã" → "a" + til combinante)
    # encode("ascii", "ignore") descarta os acentos (caracteres não-ASCII)
    # decode() converte de volta para string Python
    # lower() transforma em minúsculas para comparação case-insensitive
    return unicodedata.normalize("NFD", s).encode("ascii", "ignore").decode().lower()


def _today_date() -> date:
    """Retorna a data de hoje no fuso de São Paulo (UTC-3).

    date.today() retornaria a data do servidor (UTC no container), que após
    as 21h locais já aponta para o dia seguinte — regra mandatória do projeto.
    """
    return datetime.now(_TZ).date()


def _today() -> str:
    """Retorna a data de hoje no formato 'AAAA-MM-DD' (padrão aceito pelo PostgreSQL)."""
    return _today_date().strftime("%Y-%m-%d")


def _month_start() -> str:
    """Retorna o primeiro dia do mês atual no formato 'AAAA-MM-DD'.

    Usado como data de início padrão em consultas mensais.
    """
    # replace(day=1) troca apenas o dia para 1, mantendo mês e ano atuais
    return _today_date().replace(day=1).strftime("%Y-%m-%d")


def _match_category(name: str) -> str | None:
    """Tenta encontrar uma categoria válida a partir de um texto digitado pelo usuário.

    Aceita correspondência exata ou prefixo (ex.: "alim" encontra "Alimentacao").
    Retorna None se não encontrar nenhuma correspondência única — assim o sistema
    pode pedir ao usuário que seja mais específico em vez de assumir errado.
    """
    # Normaliza o texto digitado para comparação sem acentos e em minúsculas
    norm = _norm(name)

    # Filtra as categorias que são iguais ao texto OU começam com ele
    matches = [c for c in CATEGORIES if _norm(c) == norm or _norm(c).startswith(norm)]

    # Só retorna se houver exatamente 1 correspondência — evita ambiguidade
    return matches[0] if len(matches) == 1 else None


# ─────────────────────────────────────────────────────────────────────────────
# FERRAMENTAS PÚBLICAS — chamadas pelo agente Nami via ADK
# ─────────────────────────────────────────────────────────────────────────────

def create_transaction_on_cursor(
    cur,
    name: str,
    valor: float,
    tipo: str,
    categoria: str = "Inbox",
    conta: str = "",
    data: str = "",
    notes: str = "",
    subscription_id: str = "",
    card_id: str = "",
    source: str = "telegram",
    person_ids: list[str] | None = None,
    account_id: str = "",
) -> dict:
    """Insere uma transação usando um cursor já aberto (sem abrir conexão própria).

    Mesma validação e SQL de ``create_transaction``, mas operando no ``cur`` recebido.
    Permite que a Kaguya lance a despesa **na mesma transação** em que completa a tarefa
    de pagamento (atomicidade tudo-ou-nada — FR-014). NÃO faz commit: quem chama controla.

    Aceita ``person_ids`` opcional: lista de UUIDs de pessoas (spec 014). Quando fornecida,
    grava os vínculos em ``person_links`` no mesmo cursor — tudo-ou-nada.

    Args:
        cur: Cursor psycopg2 ativo (dentro de uma transação do chamador).
        name: Descrição da transação.
        valor: Valor em reais.
        tipo: "Despesa" ou "Receita".
        categoria: Categoria (deve casar com CATEGORIES).
        conta: Conta/meio de pagamento (resolvido por nome).
        data: Data AAAA-MM-DD (padrão: hoje).
        notes: Observações.
        subscription_id: Assinatura vinculada (opcional).
        card_id: Cartão de crédito (opcional; quando dado, account_id fica NULL).
        source: Origem do registro (ex.: "telegram", "kaguya").
        person_ids: Lista de UUIDs de pessoas a vincular à transação (opcional).
        account_id: Conta já conhecida pelo id (spec 092). Pula a busca por nome; `conta` vira só o
            nome mostrado. Ignorado quando há `card_id`.

    Returns:
        ``{"status": "ok", "id": <uuid>}`` ou ``{"status": "error", "message": ...}``.
        Em caso de erro, o chamador deve abortar a transação (não commitar).
    """
    # Valida a categoria contra a lista canônica.
    cat = _match_category(categoria)
    if cat is None:
        return {"status": "error", "message": f"Categoria inválida: '{categoria}'. Opções: {', '.join(CATEGORIES)}"}

    # Resolve conta vs. cartão (mutuamente exclusivos).
    if card_id:
        acc = conta
        acc_id = None
    elif account_id:
        # Quem chamou já conferiu a conta no banco: usa o id direto, sem depender do cache de nomes.
        acc = conta
        acc_id = account_id
    else:
        acc_obj = _resolve_account(conta or "Generico")
        if acc_obj is None:
            return {"status": "error", "message": f"Conta inválida: '{conta}'. Use list_accounts() para ver as contas disponíveis."}
        acc = acc_obj["name"]
        acc_id = acc_obj["id"]

    if tipo not in ("Despesa", "Receita"):
        return {"status": "error", "message": "tipo deve ser 'Despesa' ou 'Receita'"}

    tx_id = str(uuid.uuid4())
    tx_date = data or _today()
    sql = """
        INSERT INTO transactions (id, name, valor, tipo, categoria, conta, account_id, card_id, data, source, notes, subscription_id, created_at, deleted)
        VALUES (%(id)s, %(name)s, %(valor)s, %(tipo)s, %(categoria)s, %(conta)s, %(account_id)s, %(card_id)s, %(data)s, %(source)s, %(notes)s, %(subscription_id)s, NOW(), FALSE)
    """
    params = {
        "id": tx_id, "name": name, "valor": float(valor), "tipo": tipo,
        "categoria": cat, "conta": acc, "account_id": acc_id, "card_id": card_id or None,
        "data": tx_date, "source": source, "notes": notes or None,
        "subscription_id": subscription_id or None,
    }
    # Executa no cursor recebido — quem chama decide commit/rollback.
    cur.execute(sql, params)

    # Grava vínculos de pessoas na mesma transação — tudo-ou-nada (spec 014 / FR-009).
    # Import lazy para evitar ciclo agents.nami → agents.komi → agents.nami.
    if person_ids:
        from agents.komi.integration import link_people  # noqa: PLC0415
        link_people(cur, "transaction", tx_id, person_ids)

    return {"status": "ok", "id": tx_id, "message": f"Transação criada: {name} R${float(valor):.2f} ({cat})"}


def create_transaction(
    name: str,
    valor: float,
    tipo: str,
    categoria: str = "Inbox",
    conta: str = "",
    data: str = "",
    notes: str = "",
    subscription_id: str = "",
    card_id: str = "",
    person_ids: list[str] | None = None,
) -> dict:
    """Cria uma nova transação financeira (despesa ou receita) no PostgreSQL.

    Parâmetros:
        name          — Descrição da transação (ex.: "Almoço no bandejão")
        valor         — Valor em reais (ex.: 25.50)
        tipo          — "Despesa" ou "Receita"
        categoria     — Categoria da transação (deve estar na lista CATEGORIES)
        conta         — Conta/meio de pagamento (padrão: resolução automática)
        data          — Data no formato AAAA-MM-DD (padrão: hoje)
        notes         — Observações opcionais
        subscription_id — ID de assinatura vinculada (opcional)
        card_id       — ID do cartão de crédito (opcional). Quando fornecido,
                        account_id fica NULL — a transação pertence ao cartão,
                        não a uma conta bancária.
        person_ids    — Lista de UUIDs de pessoas a vincular (spec 014 / FR-009).

    Retorna um dicionário com "status": "ok" e o ID gerado, ou "status": "error"
    com uma mensagem descritiva se algo for inválido.
    """
    # Delega ao helper transacional, abrindo a própria conexão (uma transação completa).
    # Comportamento externo inalterado: mesma validação, mesmo retorno. A diferença é só
    # que agora a lógica de INSERT mora em create_transaction_on_cursor (reuso pela Kaguya).
    try:
        with get_conn() as conn:                       # get_conn faz commit ao sair sem erro
            with conn.cursor() as cur:
                result = create_transaction_on_cursor(
                    cur, name=name, valor=valor, tipo=tipo, categoria=categoria,
                    conta=conta, data=data, notes=notes,
                    subscription_id=subscription_id, card_id=card_id,
                    person_ids=person_ids,
                )
                # Se a validação falhou, aborta a transação (não persiste nada).
                if result.get("status") == "error":
                    conn.rollback()
                    return result
        # Commit OK — reconcilia o calendário-espelho (spec 069)
        _touch_calendar()
        return result
    except Exception as e:
        # Captura qualquer erro do banco e retorna como mensagem amigável
        return {"status": "error", "message": str(e)}


def update_transaction(
    id: str,
    name: str = "",
    valor: float = None,
    tipo: str = "",
    categoria: str = "",
    conta: str = "",
    data: str = "",
    notes: str = "",
    card_id: str = "",
) -> dict:
    """Atualiza campos de uma transação existente no PostgreSQL.

    Só altera os campos que forem informados (não-vazios / não-None).
    O campo `updated_at` é sempre atualizado para registrar quando ocorreu a mudança.

    Parâmetros:
        id       — ID da transação a ser editada (obrigatório)
        card_id  — Novo cartão de crédito de origem. Quando informado, tem prioridade
                   sobre `conta`: atualiza card_id e conta (nome do cartão), zera
                   account_id. Se omitido e `conta` for informado, resolve como conta
                   bancária: atualiza account_id e conta, zera card_id. Mutuamente
                   exclusivos, mesmo padrão de create_transaction_on_cursor.
        Os demais parâmetros são opcionais — só os informados serão alterados.

    Retorna "status": "ok" se atualizado, "status": "error" se não encontrado ou inválido.
    """
    # Lista de cláusulas SET do SQL — começa sempre com updated_at para registrar a edição
    sets = ["updated_at = NOW()"]

    # Parâmetros da query — começa com o ID para o WHERE no final
    params = {"id": id}

    # Para cada campo opcional, só adiciona ao SET se o valor foi informado
    if name:
        sets.append("name = %(name)s")
        params["name"] = name

    if valor is not None:
        # Verifica explicitamente None (não string vazia) porque 0.0 é um valor válido
        sets.append("valor = %(valor)s")
        params["valor"] = float(valor)

    if tipo:
        # Valida o tipo antes de aceitar
        if tipo not in ("Despesa", "Receita"):
            return {"status": "error", "message": "tipo deve ser 'Despesa' ou 'Receita'"}
        sets.append("tipo = %(tipo)s")
        params["tipo"] = tipo

    if categoria:
        # Valida e normaliza o nome da categoria
        cat = _match_category(categoria)
        if cat is None:
            return {"status": "error", "message": f"Categoria inválida: '{categoria}'"}
        sets.append("categoria = %(categoria)s")
        params["categoria"] = cat

    # Origem: cartão tem prioridade sobre conta (mutuamente exclusivos — mesma regra
    # de create_transaction_on_cursor). Antes desta correção, só o campo display `conta`
    # era atualizado — account_id/card_id ficavam presos na origem antiga.
    if card_id:
        card_obj = next((c for c in _load_cards() if c["id"] == card_id), None)
        if card_obj is None:
            return {"status": "error", "message": f"Cartão não encontrado: '{card_id}'"}
        sets.append("conta = %(conta)s")
        params["conta"] = card_obj["name"]
        sets.append("card_id = %(card_id)s")
        params["card_id"] = card_id
        sets.append("account_id = NULL")
    elif conta:
        # Valida e resolve a conta — precisa do id para popular account_id corretamente
        acc_obj = _resolve_account(conta)
        if acc_obj is None:
            return {"status": "error", "message": f"Conta inválida: '{conta}'"}
        sets.append("conta = %(conta)s")
        params["conta"] = acc_obj["name"]
        sets.append("account_id = %(account_id)s")
        params["account_id"] = acc_obj["id"]
        sets.append("card_id = NULL")

    if data:
        sets.append("data = %(data)s")
        params["data"] = data

    if notes:
        sets.append("notes = %(notes)s")
        params["notes"] = notes

    # Se só o updated_at foi adicionado, não há campos reais para mudar — aborta
    if len(sets) == 1:
        return {"status": "error", "message": "Nenhum campo para atualizar"}

    # Monta o UPDATE com todos os campos coletados acima
    # AND deleted = FALSE garante que não atualizamos transações já deletadas
    sql = f"UPDATE transactions SET {', '.join(sets)} WHERE id = %(id)s AND deleted = FALSE"

    try:
        affected = run_dml(sql, params)

        # Se nenhuma linha foi afetada, o ID não existe ou já foi deletado
        if affected == 0:
            return {"status": "error", "message": f"Transação não encontrada: {id}"}

        _touch_calendar()
        return {"status": "ok", "message": "Transação atualizada"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def delete_transaction(id: str) -> dict:
    """Remove uma transação do histórico financeiro (soft delete — não apaga do banco).

    Ao invés de apagar fisicamente o registro, marca o campo `deleted = TRUE`.
    Isso preserva o histórico e permite auditoria futura.

    Lançamento que pagou um empréstimo ou uma dívida com pessoa também desfaz o efeito nela, na mesma
    gravação do banco: o saldo devido volta, e o Desfazer do pagamento não tira de novo.

    Parâmetros:
        id — ID da transação a ser removida

    Retorna "status": "ok" se removida, "status": "error" se não encontrada.
    """
    # Soft delete: atualiza o flag `deleted` para TRUE em vez de usar DELETE
    # Também registra o momento da remoção em `updated_at`
    # O que está ligado a um empréstimo ou a uma pessoa fica de fora daqui: precisa desfazer o pagamento junto (logo abaixo)
    sql = (
        "UPDATE transactions SET deleted = TRUE, updated_at = NOW() "
        "WHERE id = %(id)s AND deleted = FALSE AND loan_id IS NULL AND personal_loan_id IS NULL"
    )
    params = {"id": id}

    try:
        # As colunas `loan_id` e `personal_loan_id` nascem com o schema das dívidas; garante que elas existam.
        from agents.nami.schema import ensure_schema  # noqa: PLC0415
        ensure_schema()
        affected = run_dml(sql, params)
        if affected == 0:
            # Import aqui dentro evita ciclo: os dois módulos já importam este.
            from agents.nami.tools_loans import delete_loan_transaction  # noqa: PLC0415
            from agents.nami.tools_personal_loans import delete_personal_loan_transaction  # noqa: PLC0415
            affected = int(delete_loan_transaction(id) or delete_personal_loan_transaction(id))

        # Se 0 linhas foram afetadas, o ID não existe ou já estava deletado
        if affected == 0:
            return {"status": "error", "message": f"Transação não encontrada: {id}"}

        _touch_calendar()
        return {"status": "ok", "message": "Transação removida"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def restore_transaction(id: str) -> dict:
    """Traz de volta uma transação removida (o Refazer do registro rápido, spec 097).

    Só vale para lançamento simples. O que está ligado a empréstimo, dívida, assinatura, parcela, transferência
    ou meta mexe em outro saldo e tem o próprio caminho de desfazer; restaurar só a linha deixaria a conta errada.

    Args:
        id: ID da transação que está na lixeira.

    Returns:
        `{"status": "ok"}` ou `{"status": "error", "message": ...}` se não houver o que restaurar.
    """
    try:
        # As colunas de dívida nascem com esse schema; garante que elas existam antes de filtrar por elas.
        from agents.nami.schema import ensure_schema  # noqa: PLC0415
        ensure_schema()
        affected = run_dml(
            "UPDATE transactions SET deleted = FALSE, updated_at = NOW() WHERE id = %(id)s AND deleted = TRUE "
            "AND loan_id IS NULL AND personal_loan_id IS NULL AND subscription_id IS NULL "
            "AND installment_group_id IS NULL AND transfer_id IS NULL AND COALESCE(source, '') <> 'meta'",
            {"id": id},
        )
        if affected == 0:
            return {"status": "error", "message": "Esse lançamento não pode ser trazido de volta por aqui."}
        _touch_calendar()
        return {"status": "ok", "message": "Transação restaurada"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def query_expenses(
    start_date: str = "",
    end_date: str = "",
    categoria: str = "",
    tipo: str = "",
    limit: int = 0,
    offset: int = 0,
    q: str = "",
    account_id: str = "",
    card_id: str = "",
) -> dict:
    """Busca todas as transações em um período e retorna a lista com o total.

    Se as datas não forem informadas, usa o mês atual (do dia 1 até hoje).

    Parâmetros:
        start_date — Data de início no formato AAAA-MM-DD (padrão: primeiro dia do mês)
        end_date   — Data de fim no formato AAAA-MM-DD (padrão: hoje)
        categoria  — Filtra por categoria exata (vazio = todas, spec 043)
        tipo       — Filtra por "Despesa"/"Receita"/"Transferencia" (vazio = todos)
        limit      — Tamanho da página (spec 043). 0 = sem paginação (retorna tudo)
        offset     — Deslocamento da página (ignorado se limit=0)
        q          — Busca por trecho no nome ou nas notas (sem diferenciar maiúsculas) — spec 071
        account_id — Só transações dessa conta bancária (spec 071)
        card_id    — Só transações desse cartão (spec 071)

    Retorna lista de transações, quantidade, soma total dos valores e `has_more`
    (True quando existem mais linhas além da página pedida).
    """
    # Define o período de busca: datas informadas ou padrão (mês atual)
    start = start_date or _month_start()
    end = end_date or _today()

    where = ["data BETWEEN %(start)s AND %(end)s", "deleted = FALSE"]
    params: dict = {"start": start, "end": end}

    if categoria:
        where.append("categoria = %(categoria)s")
        params["categoria"] = categoria
    if tipo:
        where.append("tipo = %(tipo)s")
        params["tipo"] = tipo
    if account_id:
        where.append("account_id = %(account_id)s")
        params["account_id"] = account_id
    if card_id:
        where.append("card_id = %(card_id)s")
        params["card_id"] = card_id
    if q.strip():
        # Escapa % e _ digitados pelo usuário — senão "50%" viraria curinga
        where.append("(name ILIKE %(q)s ESCAPE '!' OR notes ILIKE %(q)s ESCAPE '!')")
        params["q"] = _like_pattern(q.strip())

    # account_id/card_id no SELECT — sem eles o formulário de edição não sabe
    # se a transação é de conta ou de cartão (bug descoberto na spec 043)
    # data::text converte o campo date para string (equivalente ao CAST(data AS STRING) do BigQuery)
    sql = f"""
        SELECT id, name, valor, tipo, categoria, conta, account_id, card_id,
               data::text AS data, source, notes, subscription_id, transfer_id
        FROM transactions
        WHERE {' AND '.join(where)}
        ORDER BY data DESC, created_at DESC
    """

    # Busca 1 linha a mais que o limite pedido — se vier, sabemos que há mais
    # páginas sem precisar de uma segunda query de COUNT
    if limit > 0:
        sql += " LIMIT %(limit)s OFFSET %(offset)s"
        params["limit"] = limit + 1
        params["offset"] = offset

    try:
        rows = run_select(sql, params)

        has_more = False
        if limit > 0 and len(rows) > limit:
            has_more = True
            rows = rows[:limit]

        # Anexa as pessoas vinculadas a cada transação (spec 014/047) — 1 query
        # extra em lote, nunca N+1. Nenhuma transação tem pessoas → dict vazio,
        # não quebra nada (o vínculo é sempre opcional).
        if rows:
            tx_ids = [r["id"] for r in rows]
            people_rows = run_select(
                """
                SELECT pl.entity_id AS tx_id, p.id AS person_id, p.name AS person_name
                  FROM person_links pl
                  JOIN people p ON p.id = pl.person_id
                 WHERE pl.entity_type = 'transaction' AND pl.entity_id = ANY(%(tx_ids)s)
                """,
                {"tx_ids": tx_ids},
            )
            people_by_tx: dict[str, list[dict]] = {}
            for pr in people_rows:
                people_by_tx.setdefault(pr["tx_id"], []).append(
                    {"id": pr["person_id"], "name": pr["person_name"]}
                )
            for r in rows:
                r["people"] = people_by_tx.get(r["id"], [])

        # Soma todos os valores das transações para calcular o total do período
        # (inclui transferências — esta é a soma bruta do extrato, não um total de
        # receita/despesa; esses ficam nas queries que filtram tipo explicitamente)
        total = sum(r["valor"] for r in rows)

        return {
            "status": "ok", "transactions": rows, "count": len(rows),
            "total": total, "has_more": has_more,
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def _like_pattern(text: str) -> str:
    """Padrão ILIKE "contém" com os curingas do texto neutralizados (use com ESCAPE '!').

    `%`, `_` e o próprio `!` digitados pelo usuário viram literais — sem isso "50%" casaria
    com qualquer coisa que começasse por "50".
    """
    escaped = text.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{escaped}%"


def suggest_entry(q: str, limit: int = 6) -> dict:
    """Sugere como lançar algo parecido com o que já foi lançado antes (autocompletar).

    Procura nos lançamentos avulsos (sem parcela nem recorrência) descrições que contenham
    `q` e devolve, para cada descrição, categoria, conta/cartão e valor do uso mais recente —
    quem digita "ifood" já recebe a categoria e o cartão que usou da última vez (spec 071).

    Args:
        q: Trecho da descrição (mínimo 2 caracteres).
        limit: Máximo de sugestões (padrão 6).

    Returns:
        {"status": "ok", "suggestions": [{name, tipo, categoria, valor, conta, account_id,
        card_id}]} — mais recentes primeiro.
    """
    q = (q or "").strip()
    if len(q) < 2:
        return {"status": "ok", "suggestions": []}
    try:
        rows = run_select(
            """
            SELECT DISTINCT ON (LOWER(name))
                   name, tipo, categoria, valor, conta, account_id, card_id, data
              FROM transactions
             WHERE deleted = FALSE
               AND tipo IN ('Despesa', 'Receita')
               AND installment_group_id IS NULL
               AND subscription_id IS NULL
               AND name ILIKE %(q)s ESCAPE '!'
             ORDER BY LOWER(name), data DESC, created_at DESC
            """,
            {"q": _like_pattern(q)},
        )
        rows.sort(key=lambda r: r["data"], reverse=True)
        suggestions = [
            {k: r[k] for k in ("name", "tipo", "categoria", "valor", "conta", "account_id", "card_id")}
            for r in rows[: max(1, limit)]
        ]
        return {"status": "ok", "suggestions": suggestions}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def _insert_transfer_pair(
    cur,
    *,
    origin: dict,
    dest: dict,
    dest_is_card: bool,
    valor: float,
    data: str,
    notes: str,
    names: tuple[str, str],
    source: str = "webapp",
) -> str:
    """Grava os dois lados de uma transferência no cursor recebido — retorna o transfer_id.

    Convenção de sinal (spec 071): `tipo='Transferencia'` guarda `valor` COM SINAL — negativo
    no lado de origem (sai da conta) e positivo no destino (entra na conta ou abate o cartão).
    Assim somar `valor` já dá o efeito líquido no saldo, sem precisar de coluna de direção.

    `origin` é sempre uma conta bancária {id, name}; `dest` é conta ou cartão ({id, name}),
    conforme `dest_is_card` (account_id/card_id são mutuamente exclusivos em transactions).
    """
    transfer_id = str(uuid.uuid4())
    sql = """
        INSERT INTO transactions
          (id, name, valor, tipo, categoria, conta, account_id, card_id,
           data, source, notes, transfer_id, created_at, deleted)
        VALUES
          (%(id)s, %(name)s, %(valor)s, 'Transferencia', 'Transferencia',
           %(conta)s, %(account_id)s, %(card_id)s, %(data)s, %(source)s, %(notes)s,
           %(transfer_id)s, NOW(), FALSE)
    """
    common = {"data": data, "source": source, "notes": notes or None, "transfer_id": transfer_id}
    cur.execute(sql, {
        **common, "id": str(uuid.uuid4()), "name": names[0], "valor": -abs(float(valor)),
        "conta": origin["name"], "account_id": origin["id"], "card_id": None,
    })
    cur.execute(sql, {
        **common, "id": str(uuid.uuid4()), "name": names[1], "valor": abs(float(valor)),
        "conta": dest["name"],
        "account_id": None if dest_is_card else dest["id"],
        "card_id": dest["id"] if dest_is_card else None,
    })
    return transfer_id


def create_transfer(
    from_account: str,
    valor: float,
    to_account: str = "",
    data: str = "",
    notes: str = "",
    to_card: str = "",
) -> dict:
    """Registra uma transferência entre contas — ou de uma conta para um cartão — par atômico.

    Grava duas transações `tipo='Transferencia'` ligadas por `transfer_id`: a de origem com
    `valor` NEGATIVO e a de destino com `valor` POSITIVO (spec 071). Transferência não é
    receita nem despesa: os relatórios filtram por tipo e a ignoram, mas o saldo das contas
    e a dívida do cartão a consideram. Atômico via get_conn(): os dois lados ou nenhum.

    Args:
        from_account: Nome da conta de origem (débito).
        valor: Valor transferido em reais (positivo).
        to_account: Nome da conta de destino (crédito). Ignorado se `to_card` for informado.
        data: Data da transferência AAAA-MM-DD (padrão: hoje).
        notes: Observações opcionais.
        to_card: Nome do cartão de destino — é assim que se paga uma fatura (spec 071).

    Returns:
        {"status": "ok", "transfer_id": ...} ou {"status": "error", "message": ...}.
    """
    if valor <= 0:
        return {"status": "error", "message": "Valor da transferência deve ser positivo"}

    acc_from = _resolve_account(from_account)
    if acc_from is None:
        return {"status": "error", "message": f"Conta de origem não encontrada: '{from_account}'"}

    if to_card:
        dest = _resolve_credit_card(to_card)
        if dest is None:
            return {"status": "error", "message": f"Cartão de destino não encontrado: '{to_card}'"}
        dest_is_card = True
    else:
        if _norm(from_account) == _norm(to_account):
            return {"status": "error", "message": "Conta de origem e destino devem ser diferentes"}
        dest = _resolve_account(to_account)
        if dest is None:
            return {"status": "error", "message": f"Conta de destino não encontrada: '{to_account}'"}
        if dest["id"] == acc_from["id"]:
            return {"status": "error", "message": "Conta de origem e destino devem ser diferentes"}
        dest_is_card = False

    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                transfer_id = _insert_transfer_pair(
                    cur,
                    origin=acc_from, dest=dest, dest_is_card=dest_is_card,
                    valor=valor, data=data or _today(), notes=notes,
                    names=(f"Transferência para {dest['name']}", f"Transferência de {acc_from['name']}"),
                )
        _touch_calendar()
        return {
            "status": "ok", "transfer_id": transfer_id,
            "message": f"Transferência de R${valor:.2f} de {acc_from['name']} para {dest['name']}",
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def delete_transfer(transfer_id: str) -> dict:
    """Apaga uma transferência inteira (soft delete das DUAS pontas, atômico) — spec 071.

    Transferência e pagamento de fatura são sempre um par ligado por `transfer_id`. Apagar só
    uma das pontas deixaria o saldo da conta ou a dívida do cartão errados, então a exclusão é
    sempre do par.

    Args:
        transfer_id: ID do par (campo `transfer_id` das duas transações).

    Returns:
        {"status": "ok", "deleted": <linhas apagadas>} ou {"status": "error", "message": ...}.
    """
    try:
        affected = run_dml(
            "UPDATE transactions SET deleted = TRUE, updated_at = NOW() "
            "WHERE transfer_id = %(id)s AND deleted = FALSE",
            {"id": transfer_id},
        )
        if affected == 0:
            return {"status": "error", "message": f"Transferência não encontrada: {transfer_id}"}
        _touch_calendar()
        return {"status": "ok", "deleted": affected}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def restore_transfer(transfer_id: str) -> dict:
    """Trazer de volta uma transferência apagada, com todos os lados que ela tinha.

    É o Desfazer do que não dá para recriar: um ajuste de saldo ou um pagamento importado, que podem ter um lado só.

    Args:
        transfer_id: ID que liga os lados (campo `transfer_id`).

    Returns:
        {"status": "ok"} ou {"status": "error", "message": ...}. Repetir não muda nada.
    """
    try:
        # A última exclusão marcou todos os lados juntos, então todos voltam juntos.
        run_dml("UPDATE transactions SET deleted = FALSE, updated_at = NOW() WHERE transfer_id = %(id)s AND deleted = TRUE", {"id": transfer_id})
        if not run_select("SELECT 1 FROM transactions WHERE transfer_id = %(id)s AND deleted = FALSE LIMIT 1", {"id": transfer_id}):
            return {"status": "error", "message": f"Transferência não encontrada: {transfer_id}"}
        _touch_calendar()
        return {"status": "ok"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def get_spending_summary(period: str = "month", group_by: str = "categoria") -> dict:
    """Retorna um resumo dos gastos agrupados por categoria, conta ou tipo.

    Permite visualizar para onde o dinheiro está indo em um dado período.

    Parâmetros:
        period   — Período de análise: "month" (mês atual), "week" (semana atual),
                   "year" (ano atual) ou "YYYY-MM" (mês específico, ex.: "2025-03")
        group_by — Campo de agrupamento: "categoria", "conta" ou "tipo"

    Retorna um dicionário com o total por grupo e o total geral do período.
    """
    import calendar
    from datetime import timedelta

    # Mapa fechado de agrupamentos válidos — a coluna usada no SQL sai SEMPRE
    # deste dicionário, nunca do input do usuário (elimina injeção no GROUP BY)
    group_cols = {"categoria": "categoria", "conta": "conta", "tipo": "tipo"}
    group_col = group_cols.get(group_by)
    if group_col is None:
        return {"status": "error", "message": "group_by deve ser 'categoria', 'conta' ou 'tipo'"}

    today = _today_date()

    # Determina o intervalo de datas com base no período solicitado
    if period == "month":
        # Mês atual: do dia 1 até hoje
        start = today.replace(day=1).strftime("%Y-%m-%d")
        end = today.strftime("%Y-%m-%d")

    elif period == "week":
        # Semana atual: de segunda-feira (weekday=0) até hoje
        # timedelta(days=today.weekday()) calcula quantos dias se passaram desde segunda
        start = (today - timedelta(days=today.weekday())).strftime("%Y-%m-%d")
        end = today.strftime("%Y-%m-%d")

    elif period == "year":
        # Ano atual: de 1 de janeiro até hoje
        start = today.replace(month=1, day=1).strftime("%Y-%m-%d")
        end = today.strftime("%Y-%m-%d")

    elif len(period) == 7 and period[4] == "-":
        # Formato "YYYY-MM" — mês específico: do dia 1 ao último dia do mês
        year, month = int(period[:4]), int(period[5:])
        last_day = calendar.monthrange(year, month)[1]  # quantos dias tem o mês
        start = f"{period}-01"
        end = f"{period}-{last_day:02d}"  # :02d formata com zero à esquerda (ex.: 09)

    else:
        # Formato não reconhecido — retorna erro com as opções válidas
        return {"status": "error", "message": "period inválido. Use 'month', 'week', 'year' ou 'YYYY-MM'"}

    # Gasto = só Despesa. Receita e Transferencia (movimentação entre contas) não são gasto;
    # agrupando por tipo mantém Receita visível, mas Transferencia continua de fora.
    tipo_filter = "tipo <> 'Transferencia'" if group_by == "tipo" else "tipo = 'Despesa'"

    # Query que soma os valores agrupados pelo campo escolhido
    # group_col vem do dicionário group_cols acima — nunca do input direto
    sql = f"""
        SELECT {group_col}, SUM(valor) AS total
        FROM transactions
        WHERE data BETWEEN %(start)s AND %(end)s
          AND deleted = FALSE
          AND {tipo_filter}
        GROUP BY {group_col}
        ORDER BY total DESC
    """

    params = {"start": start, "end": end}

    try:
        rows = run_select(sql, params)

        # Converte a lista de linhas em um dicionário {grupo: total}
        # Ex.: {"Alimentacao": 450.0, "Transporte": 120.0}
        summary = {r[group_by]: r["total"] for r in rows}

        return {
            "status": "ok",
            "summary": summary,
            "total": sum(summary.values()),  # soma geral de todos os grupos
            "period": period,
            "group_by": group_by,
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def get_spending_trend(months: int = 3) -> dict:
    """Retorna o total gasto por mês nos últimos N meses e projeta o gasto do mês atual.

    Permite identificar tendências de aumento ou redução de gastos ao longo do tempo.

    Parâmetros:
        months — Quantos meses anteriores ao atual incluir na análise (padrão: 3)

    Retorna um dicionário com o total por mês e uma projeção para o mês atual
    baseada no ritmo de gastos até hoje.
    """
    import calendar
    from datetime import timedelta

    today = _today_date()

    # Calcula o primeiro dia do período: volta `months` meses antes do mês atual
    # A lógica: começa do dia 1 do mês atual e vai subtraindo meses um a um
    start = today.replace(day=1)
    for _ in range(months):
        # Subtrai 1 dia (vai para o último dia do mês anterior) e troca para dia 1
        start = (start - timedelta(days=1)).replace(day=1)

    # TO_CHAR formata a data como "YYYY-MM" — equivalente ao FORMAT_DATE('%Y-%m', ...) do BigQuery
    sql = """
        SELECT TO_CHAR(data, 'YYYY-MM') AS month, SUM(valor) AS total
        FROM transactions
        WHERE data BETWEEN %(start)s AND %(end)s
          AND deleted = FALSE
          AND tipo = 'Despesa'
        GROUP BY month
        ORDER BY month
    """

    params = {
        "start": start.strftime("%Y-%m-%d"),
        "end":   today.strftime("%Y-%m-%d"),
    }

    try:
        rows = run_select(sql, params)

        # Converte a lista de linhas em um dicionário {mês: total}
        # Ex.: {"2025-01": 1200.0, "2025-02": 980.0, "2025-03": 430.0}
        trend = {r["month"]: r["total"] for r in rows}

        # Calcula a projeção do mês atual baseada nos gastos até hoje
        current_month = today.strftime("%Y-%m")
        current_spend = trend.get(current_month, 0.0)  # gasto acumulado até hoje neste mês
        days_in_month = calendar.monthrange(today.year, today.month)[1]  # total de dias no mês

        # Projeção linear: (gasto até hoje / dias decorridos) × total de dias no mês
        # today.day > 0 evita divisão por zero (sempre True, mas é uma salvaguarda)
        projected = round(current_spend / today.day * days_in_month, 2) if today.day > 0 else 0.0

        return {"status": "ok", "trend": trend, "current_month_projected": projected}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def delete_subscription(id: str) -> dict:
    """Remove permanentemente uma assinatura do sistema (soft delete).

    Diferente de update_subscription(status="cancelada") que apenas muda o status,
    esta função marca a assinatura como deleted=TRUE, removendo-a de todas as listagens.

    Args:
        id: ID da assinatura a ser removida.

    Returns:
        Dicionário com "status": "ok" e nome/valor da assinatura removida,
        ou "status": "error" se não encontrada.
    """
    # Busca nome e valor antes de deletar para exibir na confirmação
    info_rows = run_select(
        "SELECT name, valor, ciclo FROM subscriptions WHERE id = %(id)s AND (deleted = FALSE OR deleted IS NULL)",
        {"id": id},
    )
    if not info_rows:
        return {"status": "error", "message": f"Assinatura não encontrada: {id}"}

    sub = info_rows[0]

    # Soft delete: marca deleted=TRUE e registra o momento
    sql = "UPDATE subscriptions SET deleted = TRUE, updated_at = NOW() WHERE id = %(id)s"
    try:
        run_dml(sql, {"id": id})
        return {
            "status": "ok",
            "message": f"Assinatura '{sub['name']}' (R${float(sub['valor']):.2f}/{sub['ciclo']}) removida.",
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def _no_dia_util(vencimento: str, n: int) -> str:
    """Trocar o dia de um vencimento (texto ISO) pelo n-ésimo dia útil do mesmo mês"""
    mes = date.fromisoformat(vencimento)
    return dia_util_do_mes(mes.year, mes.month, n).isoformat()


def create_subscription(
    name: str,
    valor: float,
    ciclo: str,
    next_billing: str,
    conta: str,
    categoria: str,
    notes: str = "",
    kind: str = "assinatura",
    auto_lancar: bool | None = None,
    dia_util: int | None = None,
) -> dict:
    """Cadastra uma nova recorrência: assinatura OU conta fixa (spec 044).

    Parâmetros:
        name         — Nome do serviço/conta (ex.: "Netflix", "Luz")
        valor        — Valor esperado da cobrança (ex.: 55.90) — em conta fixa é só uma
                       estimativa, o valor real é confirmado em mark_subscription_paid
        ciclo        — Frequência: "mensal" ou "anual"
        next_billing — Próxima data de cobrança no formato AAAA-MM-DD
        conta        — Conta ou cartão usado para pagamento (resolvido dinamicamente)
        categoria    — Categoria da assinatura (deve estar em CATEGORIES)
        notes        — Observações opcionais
        kind         — "assinatura" (padrão), "conta_fixa" ou "renda" — serviço digital de
                       valor fixo é assinatura; conta doméstica de valor variável (luz, água,
                       aluguel) é conta fixa; salário/entrada recorrente é renda (spec 071:
                       confirmar com mark_subscription_paid grava uma Receita, não Despesa).
        auto_lancar  — Se None, usa o padrão por kind (assinatura=True; conta_fixa e renda=False
                       — FR-002). Contas fixas e rendas exigem confirmação manual do valor real.
        dia_util     — Para o que cai num dia útil, e não num dia fixo: 5 = "quinto dia útil" (1 a 15).
                       A data de cada mês é calculada aqui: conta o sábado e pula domingo e feriado nacional.
                       Nesse caso, mande next_billing vazio ("").

    Retorna "status": "ok" com o ID criado, ou "status": "error" se algo for inválido.
    """
    # Valida o ciclo de cobrança — só aceita mensal ou anual
    if ciclo not in ("mensal", "anual"):
        return {"status": "error", "message": "ciclo deve ser 'mensal' ou 'anual'"}

    if kind not in RECURRING_KINDS:
        return {"status": "error", "message": "kind deve ser 'assinatura', 'conta_fixa' ou 'renda'"}

    # Padrão por kind (FR-002) quando o chamador não decidiu explicitamente
    if auto_lancar is None:
        auto_lancar = kind == "assinatura"

    # "Quinto dia útil": a data vem da regra. Se veio um vencimento, dele só vale o mês.
    if dia_util:
        if not 1 <= dia_util <= MAXIMO:
            return {"status": "error", "message": f"O dia útil precisa ser entre 1 e {MAXIMO}."}
        if not ensure_schema():
            return {"status": "error", "message": "Não consegui salvar agora. Tente de novo em um minuto."}
        try:
            next_billing = _no_dia_util(next_billing, dia_util) if next_billing else proximo_dia_util(dia_util, _today_date()).isoformat()
        except ValueError:
            return {"status": "error", "message": f"next_billing inválido: '{next_billing}'. Use o formato AAAA-MM-DD."}

    # Valida o formato da data antes de mandar ao banco — erro amigável em vez
    # de exceção do PostgreSQL (ex.: "2026-13-45" seria rejeitado só no INSERT)
    try:
        date.fromisoformat(next_billing)
    except (ValueError, TypeError):
        return {"status": "error", "message": f"next_billing inválido: '{next_billing}'. Use o formato AAAA-MM-DD."}

    # Resolve o pagador: primeiro tenta conta bancária, depois cartão de crédito.
    # Mesma regra de transactions: account_id e card_id são mutuamente exclusivos.
    account_id = None
    card_id = None
    acc = _resolve_account(conta)
    if acc is not None:
        conta_display = acc["name"]
        account_id = acc["id"]
    else:
        card = _resolve_credit_card(conta)
        if card is None:
            return {"status": "error", "message": f"Conta ou cartão não encontrado: '{conta}'. Cadastre com create_account ou register_credit_card."}
        conta_display = card["name"]
        card_id = card["id"]

    # Valida e normaliza a categoria informada
    cat = _match_category(categoria)
    if cat is None:
        return {"status": "error", "message": f"Categoria inválida: '{categoria}'"}

    # Gera um ID único para esta assinatura
    sub_id = str(uuid.uuid4())

    # Monta a query de inserção na tabela de assinaturas
    # status 'ativa' é o valor inicial — pode ser alterado depois via update_subscription
    sql = f"""
        INSERT INTO subscriptions (id, name, valor, ciclo, next_billing, conta, account_id, card_id, categoria, status, notes, kind, auto_lancar, created_at{", dia_util" if dia_util else ""})
        VALUES (%(id)s, %(name)s, %(valor)s, %(ciclo)s, %(next_billing)s, %(conta)s, %(account_id)s, %(card_id)s, %(categoria)s, 'ativa', %(notes)s, %(kind)s, %(auto_lancar)s, NOW(){", %(dia_util)s" if dia_util else ""})
    """

    params = {
        "id":           sub_id,
        "name":         name,
        "valor":        float(valor),
        "ciclo":        ciclo,
        "next_billing": next_billing,
        "conta":        conta_display,
        "account_id":   account_id,
        "card_id":      card_id,
        "categoria":    cat,
        "notes":        notes or None,  # None = NULL no banco
        "kind":         kind,
        "auto_lancar":  auto_lancar,
        "dia_util":     dia_util or None,
    }

    try:
        run_dml(sql, params)
        # Retorna confirmação com um resumo legível da assinatura criada
        label = {"conta_fixa": "Conta fixa", "renda": "Renda"}.get(kind, "Assinatura")
        _touch_calendar()
        return {"status": "ok", "id": sub_id, "next_billing": next_billing, "message": f"{label} criada: {name} R${float(valor):.2f}/{ciclo}"}
    except Exception as e:
        return {"status": "error", "message": str(e)}


def list_subscriptions(status: str = "ativa", kind: str = "") -> dict:
    """Lista todas as recorrências (assinaturas e/ou contas fixas) com o status informado.

    Também calcula o custo mensal total considerando as anuais
    (dividindo o valor anual por 12 para obter o equivalente mensal).

    Parâmetros:
        status — Filtro de status: "ativa" (padrão), "pausada", "cancelada" ou
                 "todas" (sem filtro de status — traz os três).
        kind   — Filtro opcional: "assinatura", "conta_fixa" ou "renda". Vazio = todos.

    Retorna lista de recorrências e o custo mensal equivalente total.
    """
    # Busca as assinaturas com o status solicitado, ordenando pela próxima cobrança
    # next_billing::text converte o campo date para string (equivalente ao CAST(... AS STRING) do BigQuery)
    # Filtra deleted=FALSE para excluir assinaturas removidas via delete_subscription
    # "todas" pula o filtro de status — antes disso, o router já documentava esse valor
    # (webapp/backend/routers/finances.py) mas ele nunca funcionava: comparado literalmente
    # com a coluna, "status = 'todas'" nunca casava nenhuma linha e retornava lista vazia.
    where = ["(deleted = FALSE OR deleted IS NULL)"]
    params: dict = {}
    if status and status != "todas":
        where.append("status = %(status)s")
        params["status"] = status
    if kind:
        where.append("kind = %(kind)s")
        params["kind"] = kind

    # Banco ainda sem a coluna nova: a lista continua abrindo, só sem a regra do dia útil.
    coluna_dia_util = "dia_util" if ensure_schema() else "NULL::integer AS dia_util"

    sql = f"""
        SELECT id, name, valor, ciclo, next_billing::text AS next_billing, {coluna_dia_util},
               conta, categoria, status, notes,
               COALESCE(kind, 'assinatura') AS kind,
               COALESCE(auto_lancar, TRUE)  AS auto_lancar
        FROM subscriptions
        WHERE {' AND '.join(where)}
        ORDER BY next_billing
    """

    try:
        rows = run_select(sql, params)

        # Calcula o total mensal equivalente:
        # - Assinaturas mensais: usa o valor diretamente
        # - Assinaturas anuais: divide por 12 para obter o custo mensal proporcional
        def _mensal(r: dict) -> float:
            return r["valor"] if r["ciclo"] == "mensal" else r["valor"] / 12

        # Renda não é custo: fica fora do total_mensal e tem o próprio total
        total_mensal = sum(_mensal(r) for r in rows if r["kind"] != "renda")
        renda_mensal = sum(_mensal(r) for r in rows if r["kind"] == "renda")

        return {
            "status": "ok", "subscriptions": rows,
            "total_mensal": round(total_mensal, 2), "renda_mensal": round(renda_mensal, 2),
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


def _vencimento_ao_mudar(antes: dict, dia_util: int, ciclo: str, pedido: str) -> str:
    """Dizer o próximo vencimento quando a regra do dia muda, sem trocar de ciclo

    Quem já recebeu o salário de janeiro tem o próximo em fevereiro, e ele continua em fevereiro: só o dia muda.

    Args:
        antes: `next_billing` (texto ISO ou None) da recorrência antes da mudança.
        dia_util: Regra nova; 0 = dia fixo.
        ciclo: "mensal" ou "anual".
        pedido: Vencimento informado por quem chamou, ou vazio. No dia útil, dele só vale o mês.

    Raises:
        ValueError: Quando `pedido` não é uma data.
    """
    if not dia_util:
        return date.fromisoformat(pedido).isoformat() if pedido else ""
    if pedido:
        return _no_dia_util(pedido, dia_util)
    hoje, gravado = _today_date(), antes["next_billing"]
    if not gravado:
        return proximo_dia_util(dia_util, hoje).isoformat()
    # Meses esquecidos não voltam: um vencimento mensal antigo passa para o mês de hoje.
    base = gravado if ciclo == "anual" else max(gravado, hoje.replace(day=1).isoformat())
    return _no_dia_util(base, dia_util)


def update_subscription(
    id: str,
    name: str = "",
    valor: float = None,
    ciclo: str = "",
    next_billing: str = "",
    conta: str = "",
    status: str = "",
    notes: str = "",
    kind: str = "",
    auto_lancar: bool | None = None,
    dia_util: int | None = None,
) -> dict:
    """Atualiza campos de uma assinatura ou conta fixa existente.

    Só altera os campos que forem informados (não-vazios / não-None).
    Permite pausar, cancelar ou reativar via o campo `status`.

    Parâmetros:
        id           — ID da recorrência a ser editada (obrigatório)
        Os demais parâmetros são opcionais — só os informados serão alterados.
        status       — Novo status: "ativa", "pausada" ou "cancelada"
        kind         — "assinatura", "conta_fixa" ou "renda" — permite reclassificar
        auto_lancar  — Liga/desliga o lançamento automático (spec 044/048)
        dia_util     — 5 = passa a cair no quinto dia útil (1 a 15); a data é calculada aqui, não mande next_billing.
                       0 = volta a ser dia fixo; mande junto next_billing com a próxima data.

    Retorna "status": "ok" se atualizado, "status": "error" se não encontrada ou inválida. Ao mudar o dia útil, traz
    `next_billing` (a próxima data) e `desfazer`: os argumentos para chamar esta mesma função e voltar ao que era.
    """
    # Lista de cláusulas SET — começa com updated_at para registrar quando foi alterado
    sets = ["updated_at = NOW()"]

    # Parâmetros começam com o ID que será usado no WHERE
    params = {"id": id}

    # Adiciona cada campo ao SET apenas se foi informado pelo usuário
    if name:
        sets.append("name = %(name)s")
        params["name"] = name

    if valor is not None:
        # Checa None explicitamente pois 0.0 seria um valor válido (mesmo que estranho)
        sets.append("valor = %(valor)s")
        params["valor"] = float(valor)

    if ciclo:
        # Valida o ciclo antes de aceitar
        if ciclo not in ("mensal", "anual"):
            return {"status": "error", "message": "ciclo deve ser 'mensal' ou 'anual'"}
        sets.append("ciclo = %(ciclo)s")
        params["ciclo"] = ciclo

    desfazer = None
    if dia_util is not None:
        if not 0 <= dia_util <= MAXIMO:
            return {"status": "error", "message": f"O dia útil precisa ser entre 1 e {MAXIMO} (0 volta ao dia fixo)."}
        if not ensure_schema():
            return {"status": "error", "message": "Não consegui salvar agora. Tente de novo em um minuto."}
        atual = run_select("SELECT next_billing::text AS next_billing, ciclo, dia_util FROM subscriptions WHERE id = %(id)s", {"id": id})
        if not atual:
            return {"status": "error", "message": f"Assinatura não encontrada: {id}"}
        antes = atual[0]
        try:
            next_billing = _vencimento_ao_mudar(antes, dia_util, ciclo or antes["ciclo"], next_billing)
        except ValueError:
            return {"status": "error", "message": f"next_billing inválido: '{next_billing}'. Use o formato AAAA-MM-DD."}
        desfazer = {"id": id, "dia_util": antes["dia_util"] or 0, "next_billing": antes["next_billing"] or ""}
        sets.append("dia_util = %(dia_util)s")
        params["dia_util"] = dia_util or None
        # O dia fixo guardado sai quando a regra passa a ser outra; na volta, vale o dia da data informada.
        if dia_util or next_billing:
            sets.append("next_billing_day = %(dia_fixo)s")
            params["dia_fixo"] = None if dia_util else date.fromisoformat(next_billing).day

    if next_billing:
        sets.append("next_billing = %(next_billing)s")
        params["next_billing"] = next_billing

    if conta:
        # Resolve o pagador: primeiro tenta conta bancária, depois cartão de crédito
        # (mesma regra de create_subscription — account_id e card_id são mutuamente
        # exclusivos). Antes desta correção, só o texto de exibição `conta` era
        # atualizado — account_id/card_id nunca mudavam, ficando presos na origem
        # antiga (mesmo bug já corrigido em update_transaction na spec 043).
        acc_obj = _resolve_account(conta)
        if acc_obj is not None:
            sets.append("conta = %(conta)s")
            params["conta"] = acc_obj["name"]
            sets.append("account_id = %(account_id)s")
            params["account_id"] = acc_obj["id"]
            sets.append("card_id = NULL")
        else:
            card_obj = _resolve_credit_card(conta)
            if card_obj is None:
                return {"status": "error", "message": f"Conta ou cartão não encontrado: '{conta}'"}
            sets.append("conta = %(conta)s")
            params["conta"] = card_obj["name"]
            sets.append("card_id = %(card_id)s")
            params["card_id"] = card_obj["id"]
            sets.append("account_id = NULL")

    if status:
        # Só aceita os três estados válidos do ciclo de vida de uma assinatura
        if status not in ("ativa", "pausada", "cancelada"):
            return {"status": "error", "message": "status deve ser 'ativa', 'pausada' ou 'cancelada'"}
        sets.append("status = %(status)s")
        params["status"] = status

    if notes:
        sets.append("notes = %(notes)s")
        params["notes"] = notes

    if kind:
        if kind not in RECURRING_KINDS:
            return {"status": "error", "message": "kind deve ser 'assinatura', 'conta_fixa' ou 'renda'"}
        sets.append("kind = %(kind)s")
        params["kind"] = kind

    if auto_lancar is not None:
        sets.append("auto_lancar = %(auto_lancar)s")
        params["auto_lancar"] = auto_lancar

    # Se só o updated_at foi adicionado, não há campos reais a mudar — aborta
    if len(sets) == 1:
        return {"status": "error", "message": "Nenhum campo para atualizar"}

    # Monta o UPDATE — sem filtro deleted porque assinaturas não usam soft delete
    sql = f"UPDATE subscriptions SET {', '.join(sets)} WHERE id = %(id)s"

    try:
        affected = run_dml(sql, params)

        # Se nenhuma linha foi afetada, o ID não existe na tabela
        if affected == 0:
            return {"status": "error", "message": f"Assinatura não encontrada: {id}"}

        _touch_calendar()
        resposta = {"status": "ok", "message": "Assinatura atualizada"}
        return {**resposta, "next_billing": next_billing, "desfazer": desfazer} if desfazer else resposta
    except Exception as e:
        return {"status": "error", "message": str(e)}


# ─── Contas Fixas (spec 044) ──────────────────────────────────────────────────
# Reaproveita a mesma tabela subscriptions (kind='conta_fixa') — a mecânica de
# recorrência é idêntica; o que muda é o comportamento de confirmação de valor.

def _cycle_status(sub: dict, today: date, since: date | None = None) -> str:
    """Deriva o status do ciclo corrente de uma recorrência — função pura, sem banco.

    IMPORTANTE: não usa `next_billing` como "vencimento deste ciclo" — esse campo é o
    PRÓXIMO vencimento e já foi rolado para a frente assim que a conta é paga (ver
    mark_subscription_paid). Em vez disso, usa `next_billing_day` (dia do mês, estável
    entre rolagens) para calcular o vencimento do ciclo corrente a partir de `today`.

    Args:
        sub: dict com ao menos "ciclo", "next_billing" (ISO ou None),
            "next_billing_day" (int ou None).
        today: data de referência (sempre `_today_date()`, nunca `date.today()`).
        since: data de início da contagem (`nami_settings.tracking_since`), ou None.
            Vencimento anterior a `since` não é cobrado neste mês (decisão 7 da spec 092).

    Returns:
        "agendada" — ciclo anual fora do mês de cobrança (spec 044) ou vencido antes
            de `since` (spec 092).
        "pendente" — dentro do ciclo, ainda não venceu.
        "atrasada" — dentro do ciclo, já venceu.

    Note:
        Não verifica se já foi paga — quem chama (get_recurring_status) decide "paga"
        checando a existência de uma transação vinculada no período; esta função só
        cobre o caso "ainda não paga".
    """
    due = _cycle_due_date(sub, today)
    if due is None:
        return "agendada"
    # Conta ou renda que venceu antes do começo/recomeço não é cobrada neste mês.
    if antes_do_recomeco(due, since):
        return "agendada"
    return "atrasada" if today > due else "pendente"


def _cycle_due_date(sub: dict, today: date) -> date | None:
    """Vencimento do ciclo corrente de uma recorrência, ou None se ela não vence este mês.

    Usa `next_billing_day` (dia do mês, estável entre rolagens); sem ele, cai no dia do
    `next_billing` (compat. com recorrências criadas antes do campo existir). Com `dia_util`, a
    data é o n-ésimo dia útil do mês e muda de um mês para o outro. Recorrência anual só vence no
    mês de cobrança. Função pura — `_cycle_status` e o plano do mês usam a mesma regra.
    """
    from calendar import monthrange

    ciclo = sub.get("ciclo") or "mensal"
    nb = sub.get("next_billing")
    day = sub.get("next_billing_day")
    if not day:
        day = date.fromisoformat(nb).day if nb else 1

    if ciclo == "anual":
        # Mês de cobrança fixo: persiste entre rolagens porque rolar soma 1 ano
        # (mês nunca muda). Fora desse mês, a conta não é urgente este mês.
        billing_month = date.fromisoformat(nb).month if nb else today.month
        if today.month != billing_month:
            return None

    if sub.get("dia_util"):
        return dia_util_do_mes(today.year, today.month, sub["dia_util"])
    return date(today.year, today.month, min(day, monthrange(today.year, today.month)[1]))


def _roll_billing_date(current: date, ciclo: str, anchor_day: int | None = None, dia_util: int | None = None) -> date:
    """Próximo vencimento de uma recorrência — função pura, sem banco.

    Mensal avança 1 mês e anual 1 ano. O dia vem de `anchor_day` (dia de cobrança original,
    estável entre rolagens) e é ajustado ao último dia do mês quando ele não existe
    (31 → 30 em abril, 28/29 em fevereiro). Como a âncora nunca é sobrescrita, a conta do
    dia 31 volta ao 31 nos meses que têm — antes ela derivava para o dia 28 para sempre.
    Com `dia_util` (5 = quinto dia útil), a data é calculada de novo em cada mês.
    """
    from calendar import monthrange

    day = anchor_day or current.day
    if ciclo == "anual":
        year, month = current.year + 1, current.month
    else:
        year = current.year + (1 if current.month == 12 else 0)
        month = 1 if current.month == 12 else current.month + 1
    if dia_util:
        return dia_util_do_mes(year, month, dia_util)
    return date(year, month, min(day, monthrange(year, month)[1]))


def _ciclo_seguinte(sub: dict, vence: date) -> date:
    """Vencimento seguinte a `vence`, pela regra da recorrência (dia fixo ou dia útil)"""
    return _roll_billing_date(vence, sub["ciclo"], sub.get("next_billing_day"), sub.get("dia_util"))


def valores_esperados(dia: date) -> dict[str, float]:
    """Buscar o valor que cada conta fixa tem só no mês de `dia` (a conta que chegou por e-mail ou boleto)

    Args:
        dia: Qualquer dia do mês.

    Returns:
        ``{id da recorrência: valor}``, só das que têm valor próprio nesse mês.
    """
    linhas = run_select("SELECT subscription_id, valor FROM nami_valores_esperados WHERE mes = %(mes)s", {"mes": dia.replace(day=1)})
    return {linha["subscription_id"]: float(linha["valor"]) for linha in linhas}


def get_recurring_status(kind: str = "", status: str = "ativa") -> dict:
    """Lista recorrências (assinaturas e/ou contas fixas) com o status do ciclo corrente.

    Para cada recorrência, verifica se já existe uma transação vinculada
    (`subscription_id`) que quita o ciclo corrente — se sim, "paga"; senão, aplica
    `_cycle_status` (pendente/atrasada/agendada). O ciclo é o do vencimento gravado no
    pagamento (`subscription_due`); lançamento antigo, sem ele, vale pela data.

    Args:
        kind: Filtro opcional "assinatura", "conta_fixa" ou "renda" — vazio retorna todos.
        status: Filtro de status da recorrência (padrão "ativa").

    Returns:
        Dict com "status": "ok", lista "items" (cada um com "cycle_status"),
        "custo_fixo_mensal" (soma das despesas, anuais proporcionalizadas — renda fica de fora),
        "pendentes_count" (despesas com status pendente/atrasada) e
        "renda_pendente" (soma das rendas ainda não recebidas neste ciclo).
    """
    result = list_subscriptions(status=status, kind=kind)
    if result.get("status") != "ok":
        return result

    today = _today_date()
    ano_mes_inicio = today.replace(day=1).isoformat()
    from calendar import monthrange
    ano_mes_fim = today.replace(day=monthrange(today.year, today.month)[1]).isoformat()

    # Sem a coluna nova (banco ainda não atualizado), vale só a data do lançamento.
    tem_schema = ensure_schema()
    dia_do_ciclo = "COALESCE(subscription_due, data)" if tem_schema else "data"

    # Vencimentos anteriores ao início da contagem (`tracking_since`) ficam como "agendada"
    # para não cobrar o que já passou antes do começo ou de "Recomeçar de hoje" (spec 092).
    since: date | None = None
    if tem_schema:
        try:
            since_rows = run_select("SELECT tracking_since FROM nami_settings WHERE id = 1")
            raw_since = since_rows[0].get("tracking_since") if since_rows else None
            since = date.fromisoformat(raw_since) if isinstance(raw_since, str) else raw_since
        except psycopg2.errors.UndefinedTable:
            since = None

    # A conta de luz deste mês já chegou? Então vale o valor dela, e não o cadastrado (spec 092, FR-019).
    esperados = valores_esperados(today) if tem_schema else {}

    items = []
    pendentes_count = 0
    custo_fixo_mensal = 0.0
    renda_pendente = 0.0

    for sub in result.get("subscriptions", []):
        if sub["id"] in esperados:
            sub = {**sub, "valor_cadastrado": float(sub["valor"]), "valor": esperados[sub["id"]]}
        valor = float(sub["valor"])
        is_renda = sub.get("kind") == "renda"
        if not is_renda:
            custo_fixo_mensal += valor if sub["ciclo"] == "mensal" else valor / 12

        # Verifica se já há transação vinculada a esta recorrência no mês corrente
        paid_rows = run_select(
            f"""
            SELECT 1 FROM transactions
             WHERE subscription_id = %(sub_id)s
               AND deleted = FALSE
               AND {dia_do_ciclo} BETWEEN %(start)s AND %(end)s
             LIMIT 1
            """,
            {"sub_id": sub["id"], "start": ano_mes_inicio, "end": ano_mes_fim},
        )
        if paid_rows:
            cycle_status = "paga"
        else:
            cycle_status = _cycle_status(sub, today, since)
            if cycle_status in ("pendente", "atrasada"):
                if is_renda:
                    renda_pendente += valor
                else:
                    pendentes_count += 1

        # O vencimento deste ciclo (`next_billing` pode ser de um mês esquecido): é ele que a tela manda ao pagar.
        vence = _cycle_due_date(sub, today)
        items.append({**sub, "cycle_status": cycle_status, "vence": vence.isoformat() if vence else None})

    return {
        "status": "ok",
        "items": items,
        "custo_fixo_mensal": round(custo_fixo_mensal, 2),
        "pendentes_count": pendentes_count,
        "renda_pendente": round(renda_pendente, 2),
    }


# Distância máxima, em dias, para um pagamento valer para o vencimento de um mês vizinho.
VENCIMENTO_DIAS = 5
# Folga maior quando o vencimento vizinho é justamente o próximo gravado: salário do dia 5 costuma cair antes do feriado.
PROXIMO_VENCIMENTO_DIAS = 7
# Até quantos dias depois de vencer um pagamento ainda quita a conta do mês anterior: um mês, nunca mais que isso.
ATRASO_MAXIMO_DIAS = 31


def vencimento_mais_perto(sub: dict, dia: date, pagos: set[tuple[str, date]]) -> date | None:
    """Achar, pelo calendário, o vencimento ainda não pago mais perto de um dia

    Vale o mês do próprio dia. O mês vizinho só vale se o vencimento cair a até 5 dias (pagar dia 30 o que vence dia 1),
    ou a até 7 dias quando ele é o próximo vencimento gravado na recorrência.

    Args:
        sub: Recorrência, com `ciclo`, `next_billing` (texto ISO ou None) e `next_billing_day`.
        dia: Dia do pagamento.
        pagos: Pares ``(id da recorrência, primeiro dia do mês)`` que já têm lançamento ligado.
    """
    primeiro = dia.replace(day=1)
    achados = []
    for mes in ((primeiro - timedelta(days=1)).replace(day=1), primeiro, (primeiro + timedelta(days=32)).replace(day=1)):
        vence = _cycle_due_date(sub, mes)
        if vence is None or (sub["id"], mes) in pagos:
            continue
        distancia = abs((vence - dia).days)
        limite = PROXIMO_VENCIMENTO_DIAS if vence.isoformat() == sub.get("next_billing") else VENCIMENTO_DIAS
        if mes == primeiro or distancia <= limite:
            achados.append((distancia, vence))
    return min(achados)[1] if achados else None


def vencimento_em_aberto(sub: dict, dia: date, pagos: set[tuple[str, date]]) -> date | None:
    """Dizer qual vencimento um pagamento feito neste dia quita

    - O deste mês já chegou e está em aberto: é ele.
    - Ainda não chegou, e o do mês anterior também está em aberto: o mais perto da data; no empate, o anterior.
    - Só um está em aberto: é esse; o anterior, só se venceu há até 31 dias.
    - O do mês seguinte só vale a até 7 dias, e se o deste mês não estiver em aberto.

    Nunca volta mais de um mês: os esquecidos continuam esquecidos. Se o vencimento gravado já passou do mês anterior (ele
    foi pulado, ou é de antes do cadastro), ele só vale a até 7 dias. Os argumentos são os de `vencimento_mais_perto`.

    Example:
        >>> aluguel = {"id": "r", "next_billing": "2026-10-01", "next_billing_day": 1, "ciclo": "mensal"}
        >>> vencimento_em_aberto(aluguel, date(2026, 12, 28), set()).isoformat()
        '2026-12-01'
        >>> luz = {"id": "r", "next_billing": "2026-12-20", "next_billing_day": 20, "ciclo": "mensal"}
        >>> vencimento_em_aberto(luz, date(2027, 1, 2), set()).isoformat()
        '2026-12-20'
    """
    gravado = date.fromisoformat(sub["next_billing"]) if sub.get("next_billing") else None
    primeiro = dia.replace(day=1)
    meses = [(primeiro - timedelta(days=1)).replace(day=1), primeiro, (primeiro + timedelta(days=32)).replace(day=1)]
    antes, deste, depois = (v if (v := _cycle_due_date(sub, mes)) and (sub["id"], mes) not in pagos else None for mes in meses)
    if deste and gravado and gravado <= dia:
        depois = None
    # O alcance maior é só para o mês anterior que a recorrência ainda espera receber.
    atraso = ATRASO_MAXIMO_DIAS if antes and gravado and gravado <= antes else PROXIMO_VENCIMENTO_DIAS
    limites = ((antes, atraso), (deste, ATRASO_MAXIMO_DIAS), (depois, PROXIMO_VENCIMENTO_DIAS))
    achados = [v for v, limite in limites if v and abs((v - dia).days) <= limite]
    if achados:
        # Um vencimento deste mês que já chegou é sempre o mais perto. No empate, `min` fica com o primeiro: o anterior.
        return min(achados, key=lambda v: abs((v - dia).days))
    # Conta anual paga com meses de atraso: vale o último vencimento que já passou.
    ultimo = _ultimo_vencido(sub, gravado, dia) if gravado and sub.get("ciclo") == "anual" else None
    return ultimo if ultimo and (sub["id"], ultimo.replace(day=1)) not in pagos else None


def _ultimo_vencido(sub: dict, vence: date, dia: date) -> date | None:
    """Andar do vencimento gravado até o último que já passou em `dia`; None se nem o gravado chegou"""
    if vence > dia:
        return None
    while (seguinte := _ciclo_seguinte(sub, vence)) <= dia:
        vence = seguinte
    return vence


def vencimento_a_lancar(sub: dict, hoje: date) -> date | None:
    """Dizer qual vencimento o job pode lançar hoje, ou None se não há

    Só o último que passou, e se for deste mês ou de até 7 dias atrás. Meses esquecidos não são cobrados.

    Args:
        sub: Recorrência com `next_billing` (texto ISO), `next_billing_day`, `ciclo` e `quitados` (meses já pagos).
        hoje: Dia em que o job roda.
    """
    vence = _ultimo_vencido(sub, date.fromisoformat(sub["next_billing"]), hoje)
    if vence is None or vence.replace(day=1) in (sub.get("quitados") or []):
        return None
    recente = vence.replace(day=1) == hoje.replace(day=1) or (hoje - vence).days <= PROXIMO_VENCIMENTO_DIAS
    return vence if recente else None


def _pula_quitados(sub: dict, vence: date, quitados: set[date]) -> date:
    """Andar a partir de um vencimento até o primeiro ciclo cujo mês não está em `quitados`"""
    while vence.replace(day=1) in quitados:
        vence = _ciclo_seguinte(sub, vence)
    return vence


def ciclo_e_proximo(sub: dict, dia: date, pagos: set[tuple[str, date]], quitados: set[date],
                    vencimento: date | None = None) -> tuple[date | None, date]:
    """Decidir o que um pagamento quita e qual fica sendo o próximo vencimento — a regra única do sistema, sem banco.

    Vale para "Paguei", "É esse", "Pular" e o lançamento automático. O próximo é sempre um ciclo ainda não quitado, para
    nenhum mês ser cobrado duas vezes. Ele fica parado quando já está depois do ciclo pago; avançar pularia um mês.

    Args:
        sub: Recorrência com `id`, `next_billing` (date ou None), `next_billing_day` e `ciclo`.
        dia: Dia do pagamento.
        pagos: Ver `vencimento_mais_perto`; sem contar o pagamento que está sendo feito.
        quitados: Meses com vencimento gravado no lançamento (sem os antigos, que só têm a data).
        vencimento: O vencimento que a tela ou o aviso mostrou. Quando informado, é ele, e não o mais perto da data.

    Example:
        >>> luz = {"id": "r", "next_billing": date(2027, 1, 20), "next_billing_day": 20, "ciclo": "mensal"}
        >>> [str(d) for d in ciclo_e_proximo(luz, date(2026, 12, 23), set(), set())]
        ['2026-12-20', '2027-01-20']
    """
    gravado = sub.get("next_billing")
    pago = vencimento or vencimento_em_aberto({**sub, "next_billing": gravado.isoformat() if gravado else None}, dia, pagos)
    if pago is None and gravado:
        # Tudo em dia: este pagamento adianta o próximo, sem voltar a meses esquecidos.
        pago = _pula_quitados(sub, _ultimo_vencido(sub, gravado, dia) or gravado, quitados)
    ocupados = quitados | ({pago.replace(day=1)} if pago else set())
    proximo = gravado or _today_date()
    # Vencimento que já chegou sempre anda; sem isso, o job lançaria a mesma conta todo dia.
    if gravado is None or gravado <= dia or gravado.replace(day=1) in ocupados:
        proximo = _ciclo_seguinte(sub, proximo)
    while pago and proximo <= pago:
        proximo = _ciclo_seguinte(sub, proximo)
    return pago, _pula_quitados(sub, proximo, ocupados)


def _meses_pagos(cur, id: str, menos: str = "") -> tuple[set[tuple[str, date]], set[date]]:
    """Buscar os meses pagos de uma recorrência (`pagos` e `quitados` de `ciclo_e_proximo`), sem contar o lançamento `menos`"""
    # Cursor comum à parte: quem chama pode estar usando um que devolve dicionários.
    with cur.connection.cursor() as comum:
        comum.execute("SELECT DISTINCT DATE_TRUNC('month', COALESCE(subscription_due, data))::date, subscription_due IS NOT NULL "
                      "FROM transactions WHERE subscription_id = %s AND deleted = FALSE AND id <> %s", (id, menos))
        linhas = comum.fetchall()
    return {(id, mes) for mes, _ in linhas}, {mes for mes, gravado in linhas if gravado}


def advance_billing_on_cursor(cur, sub: dict, transaction_id: str, dia: date, guarda_desfazer: bool = True,
                              vencimento: date | None = None) -> None:
    """Gravar qual vencimento foi pago e avançar o próximo, num cursor já aberto (sem commit).

    Mensal anda 1 mês e anual 1 ano, sempre a partir do vencimento atual (não de hoje), para não perder o dia em
    pagamento adiantado. É a mesma regra do "Paguei" e do "É esse" da caixa "Pra conferir".

    Args:
        cur: Cursor da transação de quem chama, com a recorrência já travada.
        sub: Recorrência com `id`, `next_billing` (date ou None), `ciclo` e `next_billing_day`.
        transaction_id: Lançamento do pagamento; é também o token do Desfazer.
        dia: Dia do pagamento. Com ele, `ciclo_e_proximo` decide o que foi quitado e se o vencimento anda.
        guarda_desfazer: False quando a tabela `nami_undo` ainda não existe; aí o vencimento sempre anda.
        vencimento: Ver `ciclo_e_proximo`.
    """
    antes = sub.get("next_billing")
    if guarda_desfazer:
        quitado, depois = ciclo_e_proximo(sub, dia, *_meses_pagos(cur, sub["id"], menos=transaction_id), vencimento)
        cur.execute("UPDATE transactions SET subscription_due = %s WHERE id = %s", (quitado, transaction_id))
        if depois == antes:
            # O vencimento fica onde está. O registro avisa o Desfazer que não há data para devolver.
            cur.execute("INSERT INTO nami_undo (token, action, payload) VALUES (%(token)s, 'pay', %(payload)s)",
                        {"token": transaction_id, "payload": json.dumps({"subscription_id": sub["id"], "parado": True})})
            return
    else:
        depois = _ciclo_seguinte(sub, antes or _today_date())
    cur.execute(
        "UPDATE subscriptions SET next_billing = %(next_billing)s, updated_at = NOW() WHERE id = %(id)s",
        {"next_billing": depois.isoformat(), "id": sub["id"]},
    )
    if guarda_desfazer:
        # Guardar o vencimento anterior é o que permite desfazer com exatidão (spec 092).
        cur.execute(
            "INSERT INTO nami_undo (token, action, payload) VALUES (%(token)s, 'pay', %(payload)s)",
            {"token": transaction_id, "payload": json.dumps(
                {"subscription_id": sub["id"], "antes": antes.isoformat() if antes else None, "depois": depois.isoformat()})},
        )


@sem_erro_cru
def mark_subscription_paid(
    id: str,
    valor: float,
    data: str = "",
    conta: str = "",
    vencimento: str = "",
) -> dict:
    """Confirma o pagamento de uma recorrência (spec 044, User Story 2) — atômico.

    Cria a despesa vinculada (`subscription_id`) com o valor REAL informado (pode ser
    diferente do valor esperado cadastrado — é o ponto central de "conta fixa") e rola
    `next_billing` para o próximo ciclo. Tudo numa única transação via `get_conn()`:
    ou os dois lados são gravados, ou nenhum (FR-005/SC-003).

    Args:
        id: ID da recorrência (subscriptions.id).
        valor: Valor real pago em reais.
        data: Data do pagamento AAAA-MM-DD (padrão: hoje).
        conta: Conta/cartão de pagamento — vazio usa o pagador já cadastrado na recorrência.
        vencimento: Vencimento AAAA-MM-DD que "A pagar" mostrou. Com ele, um mês já pago não é lançado de novo.

    Returns:
        {"status": "ok", "transaction_id": ...}, com "already": true se já estava pago, ou {"status": "error", "message": ...}.
    """
    try:
        due = date.fromisoformat(vencimento) if vencimento else None
    except ValueError:
        return {"status": "error", "message": f"Vencimento inválido: '{vencimento}'"}
    if due and abs((due - _today_date()).days) > 366:
        return {"status": "error", "message": "Esse vencimento está longe demais. Confira a data."}
    return pay_subscription(id, valor, data, conta, vencimento=due)


def pay_subscription(id: str, valor: float, data: str = "", conta: str = "", *, vencimento: date | None = None,
                     source: str = "webapp", so_com_vencimento: bool = False) -> dict:
    """Pagar uma recorrência; é o motor de `mark_subscription_paid` e do botão "Paguei" do aviso.

    Args:
        id: ID da recorrência.
        valor: Valor pago em reais.
        data: Data do pagamento AAAA-MM-DD (vazio = hoje).
        conta: Conta de pagamento (vazio = a cadastrada na recorrência).
        vencimento: Quando informado, paga SÓ esse vencimento: se ele já foi pago, não lança de novo.
        source: Origem gravada no lançamento.
        so_com_vencimento: Na pergunta "já foi pago?", contar só pagamentos que dizem qual mês quitaram. É a regra do
            lançamento automático: um pagamento antigo, sem essa anotação, pode ser do mês anterior.

    Returns:
        O mesmo de `mark_subscription_paid`. Com `vencimento` já pago, traz ``"already": True`` e o pagamento que existe.
    """
    if valor <= 0:
        return {"status": "error", "message": "Valor pago deve ser positivo"}

    rows = run_select(
        "SELECT * FROM subscriptions WHERE id = %(id)s AND (deleted = FALSE OR deleted IS NULL)",
        {"id": id},
    )
    if not rows:
        return {"status": "error", "message": f"Recorrência não encontrada: {id}"}
    sub = rows[0]

    if data:
        try:
            date.fromisoformat(data)
        except ValueError:
            return {"status": "error", "message": f"Data inválida: '{data}'"}
    tx_date = data or _today()

    guarda_desfazer = ensure_schema()

    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                if guarda_desfazer:
                    # Trava e relê a recorrência: dois "Paguei" juntos andam um ciclo cada, e um "Desfazer" do
                    # começo ao mesmo tempo não deixa um lançamento sem dono.
                    cur.execute("SELECT next_billing FROM subscriptions WHERE id = %(id)s FOR UPDATE", {"id": id})
                    travada = cur.fetchone()
                    if travada is None:
                        raise ValueError(f"Recorrência não encontrada: {id}")
                    sub["next_billing"] = travada[0]
                    if vencimento:
                        # A pergunta "já foi pago?" é feita com a recorrência travada: dois toques juntos, ou o aviso
                        # e o app ao mesmo tempo, enxergam o pagamento um do outro.
                        cur.execute(
                            "SELECT id, source FROM transactions WHERE subscription_id = %s AND deleted = FALSE AND "
                            "DATE_TRUNC('month', CASE WHEN %s THEN subscription_due ELSE COALESCE(subscription_due, data) END) "
                            "= DATE_TRUNC('month', %s::date) ORDER BY created_at DESC LIMIT 1", (id, so_com_vencimento, vencimento))
                        if pago := cur.fetchone():
                            return {"status": "ok", "already": True, "message": "Já estava pago", "transaction_id": pago[0], "source": pago[1]}
                # Pagador: usa o `conta` explícito se informado (resolve como conta
                # bancária); senão, reaproveita o pagador já cadastrado na recorrência —
                # que pode ser conta OU cartão (account_id/card_id mutuamente exclusivos,
                # mesma regra de transactions).
                if conta:
                    card_id = ""
                    payer = conta
                else:
                    card_id = sub.get("card_id") or ""
                    payer = sub.get("conta") or ""

                is_renda = (sub.get("kind") or "assinatura") == "renda"
                tx = create_transaction_on_cursor(
                    cur,
                    name=f"{sub['name']} ({'recebido' if is_renda else 'pago'})",
                    valor=float(valor),
                    tipo="Receita" if is_renda else "Despesa",
                    categoria=sub.get("categoria") or "Inbox",
                    conta=payer,
                    card_id=card_id,
                    data=tx_date,
                    subscription_id=id,
                    source=source,
                )
                if tx.get("status") != "ok":
                    raise ValueError(tx.get("message", "Erro ao lançar despesa"))

                advance_billing_on_cursor(cur, sub, tx["id"], date.fromisoformat(tx_date), guarda_desfazer, vencimento)
                if vencimento:
                    cur.execute("SELECT subscription_due FROM transactions WHERE id = %s", (tx["id"],))
                    quitado = cur.fetchone()[0]
                    if quitado is None or quitado.replace(day=1) != vencimento.replace(day=1):
                        raise ValueError("Essa conta mudou. Confira no app.")      # sai do bloco sem gravar nada
        _touch_calendar()
        return {
            "status": "ok", "transaction_id": tx["id"],
            "message": (
                f"Recebimento de R${valor:.2f} confirmado para {sub['name']}" if is_renda
                else f"Pagamento de R${valor:.2f} confirmado para {sub['name']}"
            ),
        }
    except psycopg2.Error:
        raise      # `sem_erro_cru` troca por uma mensagem amigável
    except Exception as e:
        return {"status": "error", "message": str(e)}


def _sem_nulo(texto: str) -> str:
    """Tirar o caractere nulo, que o Postgres recusa"""
    return str(texto or "").replace("\x00", "")


def undo_payment_on_cursor(cur, id: str, transaction_id: str, guarda_desfazer: bool = True) -> bool:
    """Apagar o lançamento de um pagamento e devolver o vencimento, num cursor já aberto (sem commit).

    Args:
        cur: Cursor comum (linhas em tupla) da transação de quem chama.
        id: ID da recorrência.
        transaction_id: Lançamento criado pelo pagamento.
        guarda_desfazer: False quando a tabela `nami_undo` ainda não existe.

    Returns:
        False se o pagamento não existe; True se foi desfeito agora ou já estava.
    """
    # Trava a recorrência: dois "Desfazer" ao mesmo tempo entram um de cada vez.
    cur.execute("SELECT next_billing, ciclo, next_billing_day{} FROM subscriptions WHERE id = %s FOR UPDATE".format(
        ", dia_util" if guarda_desfazer else ", NULL"), (id,))
    sub = cur.fetchone()
    cur.execute("SELECT deleted, subscription_due FROM transactions WHERE id = %s AND subscription_id = %s", (transaction_id, id))
    tx = cur.fetchone()
    if sub is None or tx is None:
        return False
    vence, ciclo, dia_fixo, dia_util = sub
    cur.execute("UPDATE transactions SET deleted = TRUE, updated_at = NOW() WHERE id = %s AND deleted = FALSE",
                (transaction_id,))
    registros = []
    if guarda_desfazer:
        # Este pagamento e os que vieram depois dele, em ordem. Os que não avançaram o vencimento ("parado") ficam
        # fora da corrente: desfazê-los não muda data nenhuma.
        cur.execute(
            "SELECT token, payload FROM nami_undo WHERE action = 'pay' AND undone_at IS NULL "
            "AND payload->>'subscription_id' = %s AND (token = %s OR NOT payload ? 'parado') "
            "AND seq >= (SELECT seq FROM nami_undo WHERE token = %s) ORDER BY seq", (id, transaction_id, transaction_id))
        registros = cur.fetchall()
    if registros and registros[0][1].get("parado"):
        cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (transaction_id,))
    elif registros and registros[0][0] == transaction_id:
        ultimo, volta = registros[-1][1]["depois"], registros[0][1]["antes"]
        proximo = volta
        if volta and len(registros) > 1:
            # Há pagamentos depois deste, e eles continuam valendo: o próximo é o primeiro ciclo que ficou aberto.
            _, quitados = _meses_pagos(cur, id)
            conta, inicio = {"ciclo": ciclo, "next_billing_day": dia_fixo, "dia_util": dia_util}, date.fromisoformat(volta)
            # Meses esquecidos antes de um pagamento que continua valendo não voltam.
            while tx[1] and any(inicio.replace(day=1) <= mes < tx[1].replace(day=1) for mes in quitados):
                inicio = _ciclo_seguinte(conta, inicio)
            proximo = _pula_quitados(conta, inicio, quitados).isoformat()
        for token, dados in registros[1:]:
            cur.execute("UPDATE nami_undo SET payload = %s WHERE token = %s",
                        (json.dumps({**dados, "antes": volta, "depois": proximo}), token))
        # Vencimento mudado à mão depois do pagamento: a mudança do dono fica.
        if vence and vence.isoformat() == ultimo:
            cur.execute("UPDATE subscriptions SET next_billing = %s, updated_at = NOW() WHERE id = %s", (proximo, id))
        cur.execute("UPDATE nami_undo SET undone_at = clock_timestamp() WHERE token = %s", (transaction_id,))
    elif not registros and not tx[0] and vence:
        # Pagamento de antes desta função existir: sem registro, volta um ciclo pelo calendário.
        cur.execute(
            "UPDATE subscriptions SET next_billing = (next_billing - %s::interval)::date, updated_at = NOW() WHERE id = %s",
            ("1 year" if ciclo == "anual" else "1 month", id))
    return True


@sem_erro_cru
def undo_subscription_payment(id: str, transaction_id: str) -> dict:
    """Desfaz um "Paguei"/"Recebi": apaga o lançamento criado e devolve o vencimento anterior.

    Funciona em qualquer ordem quando houve mais de um pagamento da mesma conta: cada pagamento desfeito volta um
    ciclo. Se o vencimento foi mudado à mão depois, a mudança do dono fica.

    Args:
        id: ID da recorrência.
        transaction_id: O `transaction_id` devolvido por mark_subscription_paid.

    Returns:
        {"status": "ok"}, também se já estava desfeito, ou {"status": "error", "code", "message"}.
    """
    guarda_desfazer = ensure_schema()
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                if not undo_payment_on_cursor(cur, _sem_nulo(id), _sem_nulo(transaction_id), guarda_desfazer):
                    return {"status": "error", "code": "not_found", "message": "Não achei esse pagamento."}
        _touch_calendar()
        return {"status": "ok", "message": "Pagamento desfeito"}
    except psycopg2.Error:
        raise      # `sem_erro_cru` troca por uma mensagem amigável
    except Exception as e:
        return {"status": "error", "message": str(e)}


@sem_erro_cru
def skip_subscription_cycle(id: str) -> dict:
    """Pula o ciclo corrente sem lançar despesa (edge case da spec 044).

    Usado quando uma conta fixa não teve fatura no mês (ex.: isenção). Rola
    `next_billing` do mesmo jeito que um pagamento, mas sem criar transação. Se o vencimento
    já está depois do ciclo corrente, ele fica onde está, para não pular um mês a mais.

    Args:
        id: ID da recorrência.

    Returns:
        {"status": "ok"} ou {"status": "error", "message": ...}.
    """
    with get_conn() as conn:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            # Trava a linha: dois toques ao mesmo tempo entram um de cada vez.
            # SELECT * porque next_billing_day só existe em bancos que rodaram a migração do webapp
            cur.execute("SELECT * FROM subscriptions WHERE id = %s AND COALESCE(deleted, FALSE) = FALSE FOR UPDATE", (_sem_nulo(id),))
            sub = cur.fetchone()
            if sub is None:
                return {"status": "error", "message": f"Recorrência não encontrada: {id}"}
            _, novo = ciclo_e_proximo(sub, _today_date(), *_meses_pagos(cur, sub["id"]))
            if novo == sub["next_billing"]:
                return {"status": "ok", "message": f"O próximo vencimento já é {sub['next_billing']:%d/%m/%Y}"}
            cur.execute("UPDATE subscriptions SET next_billing = %s, updated_at = NOW() WHERE id = %s", (novo, sub["id"]))
    _touch_calendar()
    return {"status": "ok", "message": "Ciclo pulado, próximo vencimento atualizado"}
