"""Lista de tools públicas da Komi, para exposição via MCP (mcp_servers/makima).

Reaproveitada por ``agents/komi/agent.py`` (o agente ADK legado) e por ``mcp_servers/makima/registry.py``
(Hermes). Spec 064 (E6) extraiu a lista; a spec 077 a ampliou com tudo o que antes só existia no
webapp: aniversário como campo, interações, anotações, Memória, briefing, relações, grupos,
relacionamentos configuráveis e mesclar pessoas.

Os grupos de pessoas têm nomes próprios (``create_people_group``...) para não se confundirem com os
grupos de listas da Kaguya, que o Hermes enxerga ao mesmo tempo.
"""

from agents.komi.briefing import get_person_briefing
from agents.komi.integration import get_person_memory, resolve_person
from agents.komi.tools import (
    add_alias,
    add_important_date,
    create_person,
    delete_important_date,
    delete_person,
    find_people,
    get_person,
    get_person_summary,
    list_people,
    remove_alias,
    restore_person,
    set_birthday,
    update_important_date,
    upcoming_birthdays,
)
from agents.komi.tools import update_person as _update_person
from agents.komi.tools_categories import create_category, list_categories
from agents.komi.tools_interactions import list_interactions, log_interaction
from agents.komi.tools_merge import find_duplicates, merge_people, preview_merge
from agents.komi.tools_notes import add_person_note, list_person_notes
from agents.komi.tools_relations import (
    add_to_group,
    create_group,
    list_groups,
    list_relation_kinds,
    list_relations,
    relate_people,
    remove_from_group,
)


def create_people_group(name: str) -> dict:
    """Criar um grupo de PESSOAS ("turma da faculdade") — não confundir com grupos de listas da Kaguya.

    Args:
        name: Nome do grupo (único ignorando caixa e acento).

    Returns:
        ``{"status": "ok", "id": int, "message": ...}`` ou ``{"status": "error", "message": ...}``.
    """
    # Wrapper fino: só renomeia a tool para o Hermes não confundir com os
    # grupos de listas da Kaguya (que tem um `create_group` próprio).
    return create_group(name)


def list_people_groups() -> dict:
    """Listar os grupos de PESSOAS com a quantidade de pessoas em cada um.

    Returns:
        ``{"status": "ok", "groups": [{id, name, member_count}, ...]}``.
    """
    return list_groups()


def add_person_to_group(group_id: int, person_id: str) -> dict:
    """Colocar uma pessoa num grupo de pessoas (idempotente).

    Args:
        group_id: ID do grupo (de ``list_people_groups``).
        person_id: UUID da pessoa (de ``resolve_person``).

    Returns:
        ``{"status": "ok", "message": ...}`` ou ``{"status": "error", "message": ...}``.
    """
    return add_to_group(group_id, person_id)


def remove_person_from_group(group_id: int, person_id: str) -> dict:
    """Tirar uma pessoa de um grupo de pessoas.

    Args:
        group_id: ID do grupo.
        person_id: UUID da pessoa.

    Returns:
        ``{"status": "ok", "message": ...}`` ou ``{"status": "error", "message": ...}``.
    """
    return remove_from_group(group_id, person_id)


def relate_person(person_id: str, other_id: str, kind: str) -> dict:
    """Registrar que ``other_id`` É ``kind`` de ``person_id`` (ex.: o João é 'filho' da Ana).

    Os tipos vêm de ``list_relation_kinds`` (irmao, pai_mae, filho, conjuge, amigo, colega, chefe...).
    A relação inversa já fica implícita.

    Args:
        person_id: UUID da pessoa de referência (a Ana).
        other_id: UUID da outra pessoa (o João).
        kind: Slug do tipo — o que a OUTRA pessoa é da de referência.

    Returns:
        ``{"status": "ok", "created": bool}`` ou ``{"status": "error", "message": ...}``.
    """
    # Atenção à ordem: `relate_people(a, b, kind)` lê "a É kind de b". Aqui a frase
    # do usuário é "other_id é kind de person_id", então os argumentos vão invertidos
    # de propósito em relação à assinatura desta função.
    return relate_people(other_id, person_id, kind)


def update_person(
    person_id: str,
    name: str | None = None,
    nickname: str | None = None,
    full_name: str | None = None,
    relationship: str | None = None,
    category: str | None = None,
    context: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    instagram: str | None = None,
    telegram: str | None = None,
    city: str | None = None,
    avatar_url: str | None = None,
    birth_day: int | None = None,
    birth_month: int | None = None,
    birth_year: int | None = None,
    birthday_remind_days: int | None = None,
    notes: str | None = None,
) -> dict:
    """Atualizar campos do perfil de uma pessoa (só os campos passados mudam).

    Versão para o MCP de ``agents.komi.tools.update_person``: lá os campos chegam por
    ``**campos``, que o FastMCP transformava num parâmetro de texto obrigatório chamado
    "campos" — e a tool nunca funcionava pelo Hermes. Aqui cada campo é um parâmetro
    opcional; ``None`` (não passado) não mexe, texto vazio limpa o campo.

    Args:
        person_id: UUID da pessoa (de ``resolve_person``/``find_people``).
        name: Nome (como o usuário chama a pessoa).
        nickname: Apelido.
        full_name: Nome completo.
        relationship: Texto livre do relacionamento.
        category: Slug do relacionamento (ver ``list_categories``).
        context: Espaço: ``personal``, ``work`` ou ``both``.
        phone: Telefone.
        email: E-mail.
        instagram: Usuário do Instagram.
        telegram: Usuário do Telegram.
        city: Cidade.
        avatar_url: URL da foto.
        birth_day: Dia do aniversário (1–31). Prefira ``set_birthday`` para aniversário.
        birth_month: Mês do aniversário (1–12).
        birth_year: Ano de nascimento (opcional).
        birthday_remind_days: Dias de antecedência do lembrete (0 = no dia).
        notes: ACRESCENTA uma anotação (não substitui nada).

    Returns:
        ``{"status": "ok", "message": ...}`` ou ``{"status": "error", "message": ...}``.
    """
    # Junta só o que veio preenchido: None = "não mexer" (atualização parcial).
    candidatos = {
        "name": name, "nickname": nickname, "full_name": full_name,
        "relationship": relationship, "category": category, "context": context,
        "phone": phone, "email": email, "instagram": instagram, "telegram": telegram,
        "city": city, "avatar_url": avatar_url, "birth_day": birth_day,
        "birth_month": birth_month, "birth_year": birth_year,
        "birthday_remind_days": birthday_remind_days, "notes": notes,
    }
    campos = {chave: valor for chave, valor in candidatos.items() if valor is not None}
    return _update_person(person_id, **campos)


# Lista final (34 tools) lida pelo host MCP e pelo agente ADK. A ordem só
# agrupa por assunto; não tem efeito funcional. Teste: tests/test_komi_toolset.py.
TOOLS = [
    # cadastro e busca
    create_person,
    update_person,
    delete_person,
    restore_person,
    add_alias,
    remove_alias,
    list_people,
    find_people,
    resolve_person,
    get_person,
    get_person_summary,
    # aniversário e datas
    set_birthday,
    upcoming_birthdays,
    add_important_date,
    update_important_date,
    delete_important_date,
    # interações, anotações, memória e briefing
    log_interaction,
    list_interactions,
    add_person_note,
    list_person_notes,
    get_person_memory,
    get_person_briefing,
    # relações, grupos e relacionamentos
    list_relation_kinds,
    relate_person,
    list_relations,
    create_people_group,
    list_people_groups,
    add_person_to_group,
    remove_person_from_group,
    list_categories,
    create_category,
    # duplicatas e mesclar
    find_duplicates,
    preview_merge,
    merge_people,
]
