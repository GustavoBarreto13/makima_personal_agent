"""Testes da "carta para mim no futuro" da Violet (Kaguya #656) — contra um PostgreSQL real.

Cenários: a carta lacrada fica escondida até a data (em todas as leituras e na busca), abrir antes,
desfazer o lacre em até 10 minutos, apagar de forma reversível, as rotas do webapp e o aviso no dia da
entrega (o envio pelos canais é falso: nada sai de verdade).

Como rodar (banco descartável, com o schema da Komi já aplicado):
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55433/makima_test"
    ./scripts/makima-check backend tests/agents/test_violet_carta_futuro_db.py

Sem DATABASE_URL o módulo inteiro é pulado.
"""

import os
from datetime import date, timedelta

import pytest

# Sem banco de teste não há o que testar: pula o arquivo inteiro.
if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida — testes da carta para o futuro pulados.", allow_module_level=True)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from mcp.server.fastmcp.tools import Tool  # noqa: E402

from agents.db import get_conn, run_select  # noqa: E402
from agents.journal import komi_provider as komi_violet  # noqa: E402
from agents.journal import reflect  # noqa: E402
from agents.journal import tools as T  # noqa: E402
from agents.journal import tools_stats, toolset  # noqa: E402
from agents.komi import tools as K  # noqa: E402
from agents.kurisu import violet_context  # noqa: E402
from notifications import store  # noqa: E402
from notifications.kinds import get_kind  # noqa: E402
from notifications.schema import ensure_schema  # noqa: E402
from scheduler import notify_channels  # noqa: E402
from scheduler.registry import JOBS  # noqa: E402
from scripts import send_violet_letters  # noqa: E402
from webapp.backend.deps import require_user  # noqa: E402
from webapp.backend.routers import journal as router_diario  # noqa: E402

# Tabelas esvaziadas antes de cada teste, para um teste não enxergar o que o outro gravou.
_TABLES = (
    "journal_refs, journal_mentions, journal_bullets, journal_emotion_logs, journal_letters, "
    "journal_pages, person_links, person_aliases, people"
)
# Palavra que só existe no corpo da carta: se ela aparecer numa resposta, o texto vazou.
_SEGREDO = "abacaxi"


@pytest.fixture(autouse=True)
def limpar():
    """Criar as tabelas (se faltarem) e esvaziá-las antes de cada teste."""
    T._ensure_tables()
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"TRUNCATE {_TABLES} RESTART IDENTITY CASCADE")
    yield


def _dia(deslocamento: int) -> str:
    """Data (texto AAAA-MM-DD) a ``deslocamento`` dias de hoje, no fuso de São Paulo."""
    return (T._today_sp() + timedelta(days=deslocamento)).isoformat()


def _pagina(data: str = "2026-10-02") -> int:
    """Criar o dia do diário onde a carta fica presa e devolver o ID dele."""
    return T.ensure_page(data)["page"]["id"]


def _carta(status: str = "sealed", deliver_on: str | None = "amanha", **extra) -> dict:
    """Criar uma carta com o segredo no corpo; por padrão lacrada e para daqui a 30 dias."""
    if deliver_on == "amanha":
        deliver_on = _dia(30)
    r = T.create_letter(_pagina(), "Eu do futuro", f"meu segredo é {_SEGREDO}", title="Para depois",
                        status=status, deliver_on=deliver_on, **extra)
    assert r["status"] == "ok", r
    return r["letter"]


def _sql(comando: str, params: tuple = ()) -> None:
    """Mexer direto no banco, para simular o tempo passando."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(comando, params)


def _todas_as_leituras(carta: dict) -> list[dict]:
    """A mesma carta lida pelos três caminhos de leitura."""
    return [
        T.list_letters(carta["page_id"])[0],
        T.list_all_letters()[0],
        T.get_letter(carta["id"])["letter"],
    ]


# ─── carta escondida ────────────────────────────────────────────────────────────

def test_carta_lacrada_para_o_futuro_fica_escondida_em_toda_leitura():
    carta = _carta()
    for lida in [carta, *_todas_as_leituras(carta)]:
        assert lida["hidden"] is True and lida["body"] == ""
        # Título e datas continuam visíveis.
        assert lida["title"] == "Para depois" and lida["deliver_on"] == _dia(30) and lida["opened_at"] is None


def test_retorno_de_seal_letter_ja_vem_escondido():
    rascunho = _carta(status="draft")
    assert rascunho["hidden"] is False and _SEGREDO in rascunho["body"]
    lacrada = T.seal_letter(rascunho["id"])["letter"]
    assert lacrada["hidden"] is True and lacrada["body"] == ""


def test_busca_nao_acha_palavra_do_corpo_escondido_mas_acha_o_titulo():
    _carta()
    assert T.list_all_letters(q=_SEGREDO) == []
    assert len(T.list_all_letters(q="depois")) == 1


def test_no_dia_da_entrega_o_corpo_volta():
    carta = _carta()
    _sql("UPDATE journal_letters SET deliver_on = %s WHERE id = %s", (_dia(0), carta["id"]))
    for lida in _todas_as_leituras(carta):
        assert lida["hidden"] is False and _SEGREDO in lida["body"]
    assert len(T.list_all_letters(q=_SEGREDO)) == 1


def test_lacrada_sem_data_nao_fica_escondida():
    carta = _carta(deliver_on=None)
    assert carta["hidden"] is False and carta["deliver_on"] is None and _SEGREDO in carta["body"]


# ─── data de entrega ────────────────────────────────────────────────────────────

@pytest.mark.parametrize("ruim", ["ontem", "hoje", "não é data"])
def test_data_que_nao_e_futura_e_recusada(ruim):
    data = {"ontem": _dia(-1), "hoje": _dia(0)}.get(ruim, ruim)
    r = T.create_letter(_pagina(), "Eu", "corpo", deliver_on=data)
    assert r["status"] == "error"
    assert run_select("SELECT COUNT(*) AS n FROM journal_letters")[0]["n"] == 0
    carta = _carta(status="draft", deliver_on=None)
    assert T.update_letter(carta["id"], deliver_on=data)["status"] == "error"


def test_editar_rascunho_muda_preserva_ou_limpa_a_data():
    carta = _carta(status="draft")
    assert T.update_letter(carta["id"], title="Outro")["letter"]["deliver_on"] == _dia(30)
    assert T.update_letter(carta["id"], deliver_on=_dia(60))["letter"]["deliver_on"] == _dia(60)
    assert T.update_letter(carta["id"], deliver_on=None)["letter"]["deliver_on"] is None


# ─── abrir antes e desfazer o lacre ─────────────────────────────────────────────

def test_abrir_antes_revela_o_texto():
    carta = _carta()
    aberta = T.open_letter(carta["id"])["letter"]
    assert aberta["hidden"] is False and aberta["opened_at"] and _SEGREDO in aberta["body"]
    for lida in _todas_as_leituras(carta):
        assert lida["hidden"] is False and _SEGREDO in lida["body"]
    # Abrir de novo não troca o momento da primeira abertura.
    assert T.open_letter(carta["id"])["letter"]["opened_at"] == aberta["opened_at"]


def test_abrir_rascunho_e_recusado():
    carta = _carta(status="draft")
    assert T.open_letter(carta["id"])["status"] == "error"


def test_desfazer_lacre_na_hora_volta_a_rascunho():
    carta = _carta()
    T.open_letter(carta["id"])
    r = T.unseal_letter(carta["id"])["letter"]
    assert r["status"] == "draft" and r["sealed_at"] is None and r["hidden"] is False
    assert r["opened_at"] is None and _SEGREDO in r["body"] and r["deliver_on"] == _dia(30)
    # Lacrando de novo, esconde de novo.
    assert T.seal_letter(carta["id"])["letter"]["hidden"] is True


def test_desfazer_lacre_depois_de_10_minutos_e_recusado():
    carta = _carta()
    _sql("UPDATE journal_letters SET sealed_at = NOW() - INTERVAL '11 minutes' WHERE id = %s", (carta["id"],))
    assert T.unseal_letter(carta["id"])["status"] == "error"
    assert T.get_letter(carta["id"])["letter"]["hidden"] is True


def test_desfazer_lacre_so_vale_para_carta_com_data():
    carta = _carta(deliver_on=None)
    assert T.unseal_letter(carta["id"])["status"] == "error"
    assert T.get_letter(carta["id"])["letter"]["status"] == "sealed"


# ─── apagar e restaurar ─────────────────────────────────────────────────────────

def _ids_vinculados() -> list[str]:
    """IDs das cartas que ainda têm vínculo com alguma pessoa."""
    return [r["entity_id"] for r in run_select(
        "SELECT entity_id FROM person_links WHERE entity_type = 'journal_letter'")]


def test_carta_apagada_some_das_listas_e_das_contagens():
    ana = K.create_person("Ana Lima")["id"]
    carta = _carta(person_ids=[ana])
    assert T.delete_letter(carta["id"]) == {"status": "ok"}

    assert T.list_letters(carta["page_id"]) == []
    assert T.list_all_letters() == []
    assert T.list_all_letters(person_id=ana) == []
    assert T.get_letter(carta["id"])["status"] == "error"
    # O dia só tinha a carta: deixa de contar como dia escrito.
    assert T.list_entries() == []
    dia = T._today_sp().replace(year=2026, month=10, day=2)
    assert reflect._day_entry(dia) is None
    assert tools_stats._kpis_for(dia, dia)["letters"] == 0
    # A linha e o vínculo continuam no banco, para dar para desfazer.
    assert _ids_vinculados() == [str(carta["id"])]


def test_letter_count_ignora_carta_apagada():
    carta = _carta()
    outra = T.create_letter(carta["page_id"], "Pai", "oi", title="Fica")["letter"]
    T.delete_letter(carta["id"])
    entrada = T.list_entries()[0]
    assert entrada["letter_count"] == 1 and entrada["excerpt"] == outra["title"]


def test_carta_apagada_nao_aceita_outras_acoes():
    carta = _carta(status="draft")
    T.delete_letter(carta["id"])
    for r in (T.delete_letter(carta["id"]), T.update_letter(carta["id"], title="x"),
              T.seal_letter(carta["id"]), T.open_letter(carta["id"]), T.unseal_letter(carta["id"])):
        assert r["status"] == "error"


def test_restaurar_traz_a_carta_de_volta_com_as_pessoas():
    ana = K.create_person("Ana Lima")["id"]
    carta = _carta(person_ids=[ana])
    T.delete_letter(carta["id"])
    volta = T.restore_letter(carta["id"])["letter"]
    assert [p["id"] for p in volta["people"]] == [ana]
    # Restaurar não revela: continua escondida.
    assert volta["hidden"] is True and volta["body"] == ""
    assert [c["id"] for c in T.list_all_letters(person_id=ana)] == [carta["id"]]
    assert T.restore_letter(carta["id"])["status"] == "error"


# ─── rotas do webapp ────────────────────────────────────────────────────────────

@pytest.fixture
def api():
    """Cliente HTTP só com as rotas do diário e o login de mentirinha."""
    app = FastAPI()
    app.include_router(router_diario.router, prefix="/api/journal")
    app.dependency_overrides[require_user] = lambda: {"sub": "teste"}
    return TestClient(app)


def test_rotas_criam_abrem_desfazem_e_restauram(api):
    pagina = _pagina()
    corpo = {"page_id": pagina, "recipient": "Eu", "body": _SEGREDO, "status": "sealed", "deliver_on": _dia(30)}
    criada = api.post("/api/journal/letters", json=corpo)
    assert criada.status_code == 201, criada.text
    letra = criada.json()["letter"]
    assert letra["hidden"] is True and letra["body"] == ""
    base = f"/api/journal/letters/{letra['id']}"
    assert api.post(f"{base}/unseal").json()["letter"]["status"] == "draft"
    assert api.patch(base, json={"deliver_on": None}).json()["letter"]["deliver_on"] is None
    assert api.patch(base, json={"deliver_on": _dia(30)}).json()["letter"]["deliver_on"] == _dia(30)
    api.post(f"{base}/seal")
    assert api.post(f"{base}/open").json()["letter"]["body"] == _SEGREDO
    assert api.delete(base).status_code == 200
    assert api.get(base).status_code == 404
    assert api.post(f"{base}/restore").json()["letter"]["id"] == letra["id"]
    assert api.post(f"{base}/restore").status_code >= 400
    assert api.post("/api/journal/letters", json={**corpo, "deliver_on": _dia(-1)}).status_code >= 400


# ─── lacrar com data vencida ────────────────────────────────────────────────────

@pytest.mark.parametrize("dias", [-1, 0])
def test_lacrar_rascunho_com_data_vencida_e_recusado(dias):
    carta = _carta(status="draft")
    # Simula o rascunho que ficou parado até a data de entrega chegar ou passar.
    _sql("UPDATE journal_letters SET deliver_on = %s WHERE id = %s", (_dia(dias), carta["id"]))
    r = T.seal_letter(carta["id"])
    assert r == {"status": "error", "message": "a data de entrega já passou; escolha outra"}
    assert T.get_letter(carta["id"])["letter"]["status"] == "draft"


@pytest.mark.parametrize("dias", [-1, 0])
def test_criar_ja_lacrada_com_data_vencida_e_recusado(dias):
    r = T.create_letter(_pagina(), "Eu", "corpo", status="sealed", deliver_on=_dia(dias))
    assert r["status"] == "error"
    assert run_select("SELECT COUNT(*) AS n FROM journal_letters")[0]["n"] == 0


# ─── vazamentos cruzados: Memória da Komi ───────────────────────────────────────

def _na_komi(person_id: str) -> tuple[dict, list]:
    """Ler as cartas da pessoa pelos dois caminhos da Komi: item da Memória e bloco do resumo."""
    carta_ids = _ids_vinculados()
    return komi_violet._resolve_letters(carta_ids), komi_violet._summary_letters(person_id)["cartas"]


def test_komi_nao_recebe_trecho_de_carta_escondida():
    ana = K.create_person("Ana Lima")["id"]
    carta = _carta(person_ids=[ana])
    itens, resumo = _na_komi(ana)
    # A carta continua listada (título e link), mas sem uma palavra do corpo.
    assert itens[0]["snippet"] is None and itens[0]["title"] == "Para depois"
    assert resumo[0]["trecho"] == "" and resumo[0]["id"] == carta["id"]
    assert _SEGREDO not in str(itens) + str(resumo) + str(K.get_person_summary(ana))


def test_komi_mostra_o_trecho_depois_que_a_carta_e_aberta():
    ana = K.create_person("Ana Lima")["id"]
    carta = _carta(person_ids=[ana])
    T.open_letter(carta["id"])
    itens, resumo = _na_komi(ana)
    assert _SEGREDO in itens[0]["snippet"] and _SEGREDO in resumo[0]["trecho"]


def test_komi_omite_carta_apagada_e_a_traz_de_volta_ao_restaurar():
    ana = K.create_person("Ana Lima")["id"]
    carta = _carta(deliver_on=None, person_ids=[ana])
    T.delete_letter(carta["id"])
    assert _na_komi(ana) == ([], [])
    T.restore_letter(carta["id"])
    itens, resumo = _na_komi(ana)
    assert len(itens) == 1 and len(resumo) == 1


# ─── vazamentos cruzados: contexto do conselho e da revisão (Kurisu) ────────────

_DIA_DA_PAGINA = date(2026, 10, 2)


def test_contexto_da_violet_nao_traz_corpo_de_carta_escondida():
    _carta()
    dia = violet_context.dias(_DIA_DA_PAGINA, _DIA_DA_PAGINA)[0]
    assert dia["letters"][0]["body"] == ""
    texto = violet_context.resumir_dia(dia)
    assert _SEGREDO not in str(dia) + texto
    # A IA fica sabendo que a carta existe, sem inventar o conteúdo.
    assert "Carta para Eu do futuro: (lacrada para o futuro, texto ainda fechado)" in texto


def test_contexto_da_violet_omite_carta_apagada():
    carta = _carta(deliver_on=None)
    T.delete_letter(carta["id"])
    # O dia só tinha a carta apagada: nem o dia aparece.
    assert violet_context.dias(_DIA_DA_PAGINA, _DIA_DA_PAGINA) == []


def test_contexto_da_violet_mantem_o_corpo_de_carta_sem_data():
    _carta(deliver_on=None)
    dia = violet_context.dias(_DIA_DA_PAGINA, _DIA_DA_PAGINA)[0]
    assert _SEGREDO in violet_context.resumir_dia(dia)


# ─── MCP (o que o Hermes enxerga) ───────────────────────────────────────────────

def _parametros_mcp(nome: str) -> dict:
    """Parâmetros que o servidor MCP publica para a tool ``nome`` do domínio do diário."""
    funcao = next(f for f in toolset.TOOLS if f.__name__ == nome)
    return Tool.from_function(funcao).parameters["properties"]


def test_mcp_publica_desfazer_mas_nao_abrir_antes():
    nomes = [f.__name__ for f in toolset.TOOLS]
    assert "unseal_letter" in nomes and "restore_letter" in nomes
    # Abrir antes da data não tem volta: só na tela, com confirmação.
    assert "open_letter" not in nomes
    assert "deliver_on" in _parametros_mcp("create_letter")
    assert {"deliver_on", "clear_deliver_on"} <= set(_parametros_mcp("update_letter"))


def test_mcp_update_letter_define_mantem_e_limpa_a_data():
    carta = _carta(status="draft", deliver_on=None)
    assert toolset.update_letter(carta["id"], deliver_on=_dia(30))["letter"]["deliver_on"] == _dia(30)
    # Não passar nada sobre a data deixa a data como está.
    assert toolset.update_letter(carta["id"], title="Novo")["letter"]["deliver_on"] == _dia(30)
    assert toolset.update_letter(carta["id"], clear_deliver_on=True)["letter"]["deliver_on"] is None


def test_mcp_update_letter_recusa_definir_e_limpar_juntos():
    carta = _carta(status="draft")
    r = toolset.update_letter(carta["id"], deliver_on=_dia(60), clear_deliver_on=True)
    assert r["status"] == "error"
    assert T.get_letter(carta["id"])["letter"]["deliver_on"] == _dia(30)


# ─── entrega: o aviso do dia ────────────────────────────────────────────────────

@pytest.fixture
def envio(monkeypatch):
    """Central de Avisos real (no banco de teste) com o envio pelos canais trocado por um falso.

    Nenhuma mensagem sai de verdade. ``envio["ok"] = False`` simula o canal fora do ar e
    ``envio["mensagens"]`` guarda o que teria sido mandado.
    """
    ensure_schema()
    _sql("TRUNCATE notifications, notification_prefs RESTART IDENTITY")
    estado = {"ok": True, "mensagens": []}

    def push_falso(message, title, link, agent, extra=None, data_only=False):
        estado["mensagens"].append({"message": message, "title": title, "link": link, "agent": agent})
        return estado["ok"]

    monkeypatch.setattr(notify_channels, "_send_push", push_falso)
    monkeypatch.setenv("NOTIFY_DEFAULT_CHANNELS", "push")
    monkeypatch.setenv("NOTIFY_INBOX", "true")
    return estado


def _vencida(dias: int = 0, **extra) -> dict:
    """Carta lacrada cuja data de entrega é daqui a ``dias`` (0 = hoje, -1 = ontem)."""
    carta = _carta(**extra)
    _sql("UPDATE journal_letters SET deliver_on = %s WHERE id = %s", (_dia(dias), carta["id"]))
    return carta


def _avisos() -> list[dict]:
    """O que está gravado na Central de Avisos."""
    return run_select("SELECT kind, agent, title, summary, body, link, dedup_key FROM notifications ORDER BY id")


def _entregue(carta: dict) -> bool:
    """Dizer se a carta já foi marcada como entregue."""
    return run_select("SELECT delivered_at FROM journal_letters WHERE id = %(id)s",
                      {"id": carta["id"]})[0]["delivered_at"] is not None


@pytest.mark.parametrize("dias", [-1, 0])
def test_entrega_carta_vencida(envio, dias):
    carta = _vencida(dias)
    _sql("UPDATE journal_letters SET created_at = '2026-03-05 01:00+00' WHERE id = %s", (carta["id"],))
    assert T.deliver_due_letters() == [carta["id"]]
    assert _entregue(carta)
    (aviso,) = _avisos()
    assert aviso["kind"] == "violet_carta" and aviso["agent"] == "violet"
    assert aviso["title"] == "Chegou uma carta sua"
    # 01h UTC do dia 5 ainda é dia 4 em São Paulo.
    assert aviso["body"] == "Você escreveu em 04/03/2026."
    assert aviso["link"] == f"makima://violet/carta/{carta['id']}"
    assert aviso["dedup_key"] == f"violet_carta:{carta['id']}"
    assert envio["mensagens"][0]["link"] == aviso["link"]


def test_aviso_nao_leva_nada_do_texto_da_carta(envio):
    _vencida()
    T.deliver_due_letters()
    tudo = str(_avisos()) + str(envio["mensagens"])
    assert _SEGREDO not in tudo and "Para depois" not in tudo


def test_nao_entrega_amanha_rascunho_apagada_aberta_nem_sem_data(envio):
    _carta()  # só daqui a 30 dias
    _vencida(1)  # amanhã
    rascunho = _carta(status="draft")
    _sql("UPDATE journal_letters SET deliver_on = %s WHERE id = %s", (_dia(0), rascunho["id"]))
    T.delete_letter(_vencida()["id"])
    T.open_letter(_vencida()["id"])
    _carta(deliver_on=None)
    assert T.deliver_due_letters() == []
    assert _avisos() == [] and envio["mensagens"] == []


def test_segunda_rodada_nao_repete(envio):
    carta = _vencida()
    assert T.deliver_due_letters() == [carta["id"]]
    assert T.deliver_due_letters() == []
    assert len(_avisos()) == 1 and len(envio["mensagens"]) == 1


def test_falha_no_envio_tenta_de_novo_sem_duplicar_na_central(envio):
    carta = _vencida()
    envio["ok"] = False
    assert T.deliver_due_letters() == []
    assert not _entregue(carta)
    envio["ok"] = True
    assert T.deliver_due_letters() == [carta["id"]]
    assert len(_avisos()) == 1 and len(envio["mensagens"]) == 2


def test_so_central_ja_gravada_antes_conta_como_entregue(envio):
    # Canais desligados e o job caiu depois de gravar o aviso, antes de marcar a carta.
    carta = _vencida()
    _sql("INSERT INTO notification_prefs (kind, channels) VALUES ('violet_carta', '{}')")
    assert T.deliver_due_letters() == [carta["id"]]
    _sql("UPDATE journal_letters SET delivered_at = NULL WHERE id = %s", (carta["id"],))
    assert T.deliver_due_letters() == [carta["id"]]
    assert len(_avisos()) == 1 and envio["mensagens"] == []


def test_erro_numa_carta_nao_impede_as_outras(envio, monkeypatch):
    primeira, segunda = _vencida(-1), _vencida()
    original = notify_channels.send_notification

    def quebra_na_primeira(*args, **kwargs):
        if kwargs["dedup_key"] == f"violet_carta:{primeira['id']}":
            raise RuntimeError("falha simulada")
        return original(*args, **kwargs)

    monkeypatch.setattr(notify_channels, "send_notification", quebra_na_primeira)
    assert T.deliver_due_letters() == [segunda["id"]]
    assert not _entregue(primeira)


def test_script_sai_com_erro_so_quando_sobra_carta_sem_entregar(envio, monkeypatch):
    carta = _vencida()
    envio["ok"] = False
    gravar = store.record

    def central_fora(*args, **kwargs):
        raise RuntimeError("central fora do ar")

    # Nem push nem Central: o dono não tem como saber da carta, então o job falha.
    monkeypatch.setattr(store, "record", central_fora)
    assert send_violet_letters.main() == 1
    # Push falhou, mas o aviso está na Central: sem alerta diário, e a carta segue pendente.
    monkeypatch.setattr(store, "record", gravar)
    assert send_violet_letters.main() == 0
    assert send_violet_letters.main() == 0
    assert not _entregue(carta) and len(_avisos()) == 1
    envio["ok"] = True
    assert send_violet_letters.main() == 0
    assert _entregue(carta)


def test_job_registrado_todo_dia_as_8h():
    job = next(j for j in JOBS if j.name == "violet_future_letters")
    campos = {f.name: str(f) for f in job.trigger.fields}
    assert campos["hour"] == "8" and campos["minute"] == "0"
    assert get_kind("violet_carta")["agent"] == "violet" and get_kind("violet_carta")["long"] is False
