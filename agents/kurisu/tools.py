"""Tools da Kurisu — assistente de base de conhecimento pessoal.

Expõe as funções de busca `buscar_na_base` e `buscar_na_wiki`, que consultam o índice
local da Kurisu (RAG local, spec 085): busca híbrida (vetor + texto) no próprio
PostgreSQL, com reordenação por recência. Nada aqui chama a nuvem.

Por que este arquivo é fino: a lógica de busca mora em `agents/kurisu/rag_local/`
(`facade.py` monta a resposta, `search.py` consulta o banco). Aqui ficam só as duas
assinaturas públicas, que o Hermes, o Conselho, o Digest e o "Perguntar" importam.

Usage:
    from agents.kurisu.tools import buscar_na_base
    resultado = buscar_na_base("o que anotei sobre foco?")
"""

# O import é feito dentro das funções (lazy) de propósito: carregar o motor local abre
# conexões e importa bibliotecas pesadas, e quem só lista as tools não precisa disso.


def buscar_na_wiki(query: str, top_n: int | None = None) -> dict:
    """Buscar trechos SOMENTE na wiki/biblioteca curada, sem mesclar a memória operacional.

    Usada quando o chamador precisa garantir que o resultado vem da curadoria pessoal do
    usuário, e não de uma reflexão do próprio diário (o Conselho do Dia da Violet,
    specs 061/076).

    Args:
        query: A pergunta do usuário em linguagem natural (PT/EN/JA).
        top_n: Quantos trechos devolver (padrão `KURISU_TOP_N_NARROW`, 5).

    Returns:
        `{status, trechos, mensagem}` — igual ao de `buscar_na_base`.
    """
    # Import lazy: só carrega o motor local quando a busca realmente acontece.
    from agents.kurisu.rag_local import facade  # noqa: PLC0415

    return facade.buscar(query, "wiki", top_n=top_n)


def buscar_na_base(query: str) -> dict:
    """Buscar na base de conhecimento (wiki/biblioteca) E na memória operacional, mesclando e reordenando.

    Consulta a curadoria (livros, aulas, artigos) e a memória dos agentes (diário,
    tarefas, filmes, finanças…). Em empate de relevância o conteúdo mais recente vem
    primeiro, e a wiki sempre tem um lugar garantido no resultado.

    Args:
        query: A pergunta do usuário em linguagem natural (PT/EN/JA).

    Returns:
        Um dict com:
        - "status": "ok" (há trechos), "vazio" (nada relevante), "indisponivel" (base fora do ar).
        - "trechos": lista de dicts com "texto", "fonte", "uri", "score", "domain" (None p/ wiki)
          e "doc_date" (None p/ wiki). Vazia se status != "ok".
        - "mensagem": explicação quando status != "ok", ou None quando "ok".
    """
    # Import lazy pelo mesmo motivo da função acima.
    from agents.kurisu.rag_local import facade  # noqa: PLC0415

    return facade.buscar(query, "base")
