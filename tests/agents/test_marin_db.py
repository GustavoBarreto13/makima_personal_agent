"""Remover, trazer de volta e desfazer na Marin, com PostgreSQL de verdade e sem rede.

Rodar com um banco descartável em ``DATABASE_URL`` (sem ele, o arquivo é pulado).
"""

import json
import os
from unittest.mock import patch

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida", allow_module_level=True)

from agents.marin import mal_sync, tools as marin  # noqa: E402
from agents.marin.undo import _ALLOWED, _photo, list_photo, restore_list, undo_change, with_undo  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _banco():
    with banco_temporario("marin_db_pytest", ["agents/marin/schema_pg.sql"]):
        yield


@pytest.fixture
def mal():
    """Troca os envios ao MyAnimeList e ao Caderno por dublês; devolve o dublê do envio de estado."""
    with patch.object(marin, "_push_mal_status") as envio, patch.object(marin, "_push_mal_delete"), \
         patch.object(marin, "_push_note"), patch.object(marin, "_touch_calendar"):
        yield envio


@pytest.fixture
def anime(mal) -> str:
    """Anime completo de 3 episódios, visto em 2024, com nota 8 e ligado ao MAL 111."""
    for t in ("anime_lists", "watch_logs", "anime"):
        marin.run_dml(f"DELETE FROM {t}")
    marin.run_dml(
        "INSERT INTO anime (id, mal_id, title, normalizado, status, episodes_total, score) "
        "VALUES ('a1', 111, 'Frieren', 'frieren', 'assistindo', 3, 8)")
    for n in (1, 2, 3):
        marin.run_dml("INSERT INTO episodes (id, anime_id, number) VALUES (%(i)s, 'a1', %(n)s)", {"i": f"e{n}", "n": n})
    marin.log_watch("a1", 1, 3, "2024-03-01")
    mal.reset_mock()
    return "a1"


def test_adicionar_de_novo_traz_o_anime_removido_com_o_historico(anime):
    antes = _photo(anime)
    marin.delete_anime(anime)
    # Ainda está na lista do MAL: o sync não pode trazer de volta sozinho, nem dar erro de mal_id repetido.
    assert mal_sync._upsert_mal_entry(111, "Frieren", "completed", 3, 8, "2026-10-08T12:00:00Z") == "skipped"
    assert _photo(anime) is None

    voltou = marin.add_anime(111)
    assert voltou["status"] == "ok" and voltou["restored"] is True and voltou["id"] == anime
    assert _photo(anime) == antes and len(marin.get_watch_history(anime)["logs"]) == 1
    assert marin.add_anime(111)["status"] == "error"  # já está no catálogo: continua recusando


def test_desfazer_registro_devolve_o_anime_ao_que_era(anime, mal):
    def vai_e_volta(ini: int, fim: int) -> None:
        antes = _photo(anime)
        feito = with_undo(anime, lambda: marin.log_watch(anime, ini, fim, "2026-10-08"))
        assert _photo(anime) != antes
        # Só o que o app já guardava na fila sem internet antes desta versão: esse formato precisa continuar valendo.
        antigo = {k: feito["previous"][k] for k in ("before", "after", "episodes")}
        assert undo_change(anime, antigo, feito["log_id"])["status"] == "ok"
        assert _photo(anime) == antes

    # Completo: registrar abre uma reassistida sozinho (1º caso) ou abre e já conclui (2º). Nada disso pode sobrar.
    vai_e_volta(1, 1)
    vai_e_volta(1, 3)
    assert mal.call_args.kwargs == {"status": "completo", "score": None, "num_watched_episodes": 3,
                                    "is_rewatching": False, "num_times_rewatched": 0}

    # Reassistida que a pessoa iniciou pelo botão: continua aberta, mesmo quando a sessão desfeita a tinha concluído.
    marin.start_rewatch(anime)
    vai_e_volta(1, 3)
    campos = _photo(anime)["fields"]
    assert campos["is_rewatching"] is True and campos["current_cycle"] == 2 and campos["episodes_watched"] == 0


def test_desfazer_recusa_se_o_anime_mudou_depois(anime):
    primeiro = with_undo(anime, lambda: marin.log_watch(anime, 1, 1, "2026-10-08"))
    marin.log_watch(anime, 2, 2, "2026-10-09")
    agora = _photo(anime)
    assert undo_change(anime, primeiro["previous"], primeiro["log_id"])["conflict"] is True
    assert _photo(anime) == agora

    # Sessão sem número de episódio não muda o progresso, mas também é mais nova que a troca de situação.
    pausa = with_undo(anime, lambda: marin.update_anime_status(anime, "pausado"))
    marin.log_watch(anime, watched_date="2026-10-10")
    assert undo_change(anime, pausa["previous"])["conflict"] is True
    assert len(marin.get_watch_history(anime)["logs"]) == 4


def test_desfazer_devolve_tudo_o_que_cada_acao_mudou(anime, mal):
    sessoes = lambda: marin.run_select("SELECT * FROM watch_logs ORDER BY id")  # noqa: E731
    # Estado que recalcular não devolveria: datas e episódio sem sessão (vieram do MAL), meia nota e etiquetas fora de ordem.
    marin.run_dml("UPDATE anime SET score = 7.5, tags = '{z,a,m}', date_started = '2024-01-01', date_finished = '2024-02-02', "
                  "date_abandoned = '2024-05-05' WHERE id = 'a1'")
    marin.run_dml("UPDATE watch_logs SET rating = 7.5, source = 'mal_sync', ep_start = 2, episodes_count = 2")
    sessao = sessoes()[0]["id"]

    def vai_e_volta(acao, campos=_ALLOWED[:9], apaga=None) -> None:
        antes = (_photo(anime, _ALLOWED), sessoes())
        feito = with_undo(anime, acao, campos, apaga)
        assert (_photo(anime, _ALLOWED), sessoes()) != antes
        assert undo_change(anime, json.loads(json.dumps(feito["previous"])))["status"] == "ok"
        assert (_photo(anime, _ALLOWED), sessoes()) == antes

    vai_e_volta(lambda: marin.delete_watch_log(sessao), apaga=sessao)
    vai_e_volta(lambda: marin.update_anime_status(anime, "assistindo"))
    assert mal.call_args.kwargs["status"] == "completo"
    vai_e_volta(lambda: marin.rate_anime(anime, 0), ("score",))
    assert mal.call_args.kwargs["score"] == 7.5
    vai_e_volta(lambda: marin.add_tag(anime, "nova"), ("tags",))
    vai_e_volta(lambda: marin.start_rewatch(anime))
    marin.start_rewatch(anime)
    marin.log_watch(anime, 1, 1, "2026-10-08")
    vai_e_volta(lambda: marin.cancel_rewatch(anime))
    assert mal.call_args.kwargs["is_rewatching"] is True and mal.call_args.kwargs["num_watched_episodes"] == 1


def test_desfazer_remocao_devolve_as_listas_e_reenvia_ao_mal(anime, mal):
    lista = marin.create_list("Favoritos", ranked=True)["id"]
    marin.add_to_list(lista, anime, 4)
    versao = lambda: marin.run_select("SELECT xmin::text AS v FROM anime_list_items")[0]["v"]  # noqa: E731
    visto = versao()

    marin.delete_anime(anime)
    assert marin.get_list(lista)["animes"] == [] and marin.get_lists()[0]["count"] == 0
    assert versao() != visto  # é por aqui que a cópia sem internet percebe que a lista mudou

    # Pelo chat, um pedaço do título que serve a dois removidos não pode escolher sozinho; o título inteiro resolve.
    marin.run_dml("INSERT INTO anime (id, title, normalizado, deleted) VALUES ('a2', 'Frieren 2', 'frieren 2', TRUE)")
    assert marin.restore_anime("frier")["status"] == "error"
    assert marin.restore_anime("Frieren")["id"] == anime
    assert [(a["id"], a["position"]) for a in marin.get_list(lista)["animes"]] == [(anime, 4)]
    assert marin.get_lists()[0]["count"] == 1
    mal.assert_called_once_with(111, status="completo", score=8.0, num_watched_episodes=3,
                                is_rewatching=False, num_times_rewatched=0)

    # Adicionar de novo não perde a posição nem conta como novidade (o Desfazer não pode tirar quem já estava).
    assert marin.add_to_list(lista, anime)["created"] is False
    # Lista excluída volta igual, com o anime removido que ela ainda guardava.
    marin.add_to_list(lista, anime, 7)
    marin.delete_anime(anime)
    antes = list_photo(lista)
    marin.delete_list(lista)
    assert restore_list(antes)["status"] == "ok" and list_photo(lista) == antes
    assert restore_list(antes)["conflict"] is True  # segundo toque em Desfazer


def test_sync_interrompido_avisa_e_nao_pula_o_que_faltou(anime):
    def entrada(mal_id: int, nota: int) -> dict:
        return {"node": {"id": mal_id, "title": str(mal_id)}, "list_status": {
            "status": "completed", "num_episodes_watched": 3, "score": nota, "updated_at": "2099-01-01T00:00:00Z"}}

    marin.run_dml("INSERT INTO anime (id, mal_id, title, normalizado, status, episodes_watched) VALUES ('a2', 222, 'B', 'b', 'completo', 3)")
    marin.run_dml("UPDATE mal_sync_state SET last_sync_at = '2026-01-01'")
    pagina_1 = {"data": [entrada(111, 9)], "paging": {"next": "https://mal/pagina-2"}}
    pagina_2 = {"data": [entrada(222, 7)]}
    notas = lambda: [r["score"] for r in marin.run_select("SELECT score FROM anime ORDER BY id")]  # noqa: E731

    with patch.object(mal_sync, "MALAuth"), patch.object(mal_sync, "_mal_get", side_effect=[pagina_1, None] * 2):
        antes = mal_sync._get_last_sync_at()
        r = mal_sync.sync_mal()
        assert r["ok"] is False and len(r["errors"]) == 1 and notas() == [9, None]
        assert mal_sync._get_last_sync_at() == antes
        # O job agendado transforma o erro em falha, que vira alerta.
        from scheduler.jobs import run_marin_mal_sync
        with pytest.raises(RuntimeError):
            run_marin_mal_sync()

    # Quando o MAL volta, o que faltou entra e só então a data avança.
    with patch.object(mal_sync, "MALAuth"), patch.object(mal_sync, "_mal_get", side_effect=[pagina_1, pagina_2]):
        assert mal_sync.sync_mal()["ok"] is True
    assert notas() == [9, 7] and mal_sync._get_last_sync_at() > antes
