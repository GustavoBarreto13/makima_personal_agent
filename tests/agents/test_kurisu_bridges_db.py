"""Spec 080 · fatia 3b — nota ↔ Marin (anime), Mai (série) e Akane (filme) contra um PostgreSQL descartável.

As três pontes seguem o molde da Frieren; este arquivo roda os mesmos cenários em cada agente por meio de um
adaptador (como inserir o item/sessão e ler o estado) e acrescenta o que é só de cada um.

Como rodar:
    export DATABASE_URL="postgresql://postgres:test@127.0.0.1:55432/makima_test"
    pytest tests/agents/test_kurisu_bridges_db.py -v
"""

import os
import uuid
from dataclasses import dataclass
from typing import Callable

import pytest

from agents.db import get_conn
from agents.kurisu.notes import entities as E, schema, sections as S, tools as T
from tests.agents.db_testing import banco_temporario

pytestmark = pytest.mark.skipif(not os.environ.get("DATABASE_URL"), reason="DATABASE_URL não definida")


def _sql(sql, params=()):
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(sql, params)
        try:
            return cur.fetchall()
        except Exception:  # noqa: BLE001 — comando sem resultado
            return []


@dataclass
class Kit:
    """Como cada agente guarda o texto: onde ficam o item, a sessão e o que a nota espelha."""

    key: tuple[str, str]
    schema_file: str
    folder: str
    review_section: str            # seção do texto do item na nota ("resenha" ou "anotacoes")
    item: Callable[..., str]       # (titulo, texto) → id
    session: Callable[..., str]    # (item_id, dia, texto, **kw) → id
    state: Callable[[str], dict]   # item_id → {"item": texto, "logs": [(dia, texto)]}
    set_item_text: Callable[[str, str], None]
    noun: str                      # palavra do aviso ("sessão", "série"…)


def _anime_item(titulo="Frieren", texto=None):
    aid = str(uuid.uuid4())
    _sql("INSERT INTO anime (id, title, normalizado, status, notes) VALUES (%s, %s, %s, 'assistindo', %s)",
         (aid, titulo, titulo.lower(), texto))
    return aid


def _anime_session(aid, dia, texto=None, source="manual"):
    lid = str(uuid.uuid4())
    _sql("INSERT INTO watch_logs (id, anime_id, anime_title, watched_date, ep_start, ep_end, episodes_count, notes, source) "
         "VALUES (%s, %s, 'x', %s, 1, 1, 1, %s, %s)", (lid, aid, dia, texto, source))
    return lid


def _anime_state(aid):
    return {
        "item": _sql("SELECT notes FROM anime WHERE id = %s", (aid,))[0][0],
        "logs": _sql("SELECT watched_date::text, notes FROM watch_logs WHERE anime_id = %s ORDER BY watched_date, id", (aid,)),
    }


def _series_item(titulo="Dark", texto=None):
    sid = str(uuid.uuid4())
    _sql("INSERT INTO series (id, title, normalizado, status, notes) VALUES (%s, %s, %s, 'assistindo', %s)",
         (sid, titulo, titulo.lower(), texto))
    return sid


def _series_session(sid, dia, texto=None):
    lid = str(uuid.uuid4())
    _sql("INSERT INTO series_watch_logs (id, series_id, series_title, watched_date, season_number, ep_start, ep_end, episodes_count, review) "
         "VALUES (%s, %s, 'x', %s, 1, 1, 1, 1, %s)", (lid, sid, dia, texto))
    return lid


def _series_state(sid):
    return {
        "item": _sql("SELECT notes FROM series WHERE id = %s", (sid,))[0][0],
        "logs": _sql("SELECT watched_date::text, review FROM series_watch_logs WHERE series_id = %s ORDER BY watched_date, id", (sid,)),
    }


def _movie_item(titulo="Perfect Blue", texto=None):
    mid = str(uuid.uuid4())
    _sql("INSERT INTO movies (id, title, normalizado, status, notes) VALUES (%s, %s, %s, 'watched', %s)",
         (mid, titulo, titulo.lower(), texto))
    return mid


def _movie_session(mid, dia, texto=None, uri=None):
    did = str(uuid.uuid4())
    _sql("INSERT INTO diary_entries (id, movie_id, movie_title, watched_date, review, letterboxd_uri, source) "
         "VALUES (%s, %s, 'x', %s, %s, %s, 'manual')", (did, mid, dia, texto, uri))
    return did


def _movie_state(mid):
    return {
        "item": _sql("SELECT notes FROM movies WHERE id = %s", (mid,))[0][0],
        "logs": _sql("SELECT watched_date::text, review FROM diary_entries WHERE movie_id = %s ORDER BY watched_date, id", (mid,)),
    }


def _game_item(titulo="Hades", texto=None):
    gid = str(uuid.uuid4())
    _sql("INSERT INTO games (id, title, normalizado, status, review) VALUES (%s, %s, %s, 'jogando', %s)",
         (gid, titulo, titulo.lower(), texto))
    return gid


def _game_session(gid, dia, texto=None, deleted=False):
    lid = str(uuid.uuid4())
    _sql("INSERT INTO play_logs (id, game_id, game_title, played_date, duration_minutes, notes, deleted) "
         "VALUES (%s, %s, 'x', %s, 30, %s, %s)", (lid, gid, dia, texto, deleted))
    return lid


def _game_state(gid):
    return {
        "item": _sql("SELECT review FROM games WHERE id = %s", (gid,))[0][0],
        "logs": _sql("SELECT played_date::text, notes FROM play_logs WHERE game_id = %s AND NOT deleted ORDER BY played_date, id", (gid,)),
    }


KITS = {
    "futaba": Kit(("futaba", "game"), "agents/futaba/schema_pg.sql", "Jogos", "resenha", _game_item, _game_session, _game_state,
                  lambda i, t: _sql("UPDATE games SET review = %s WHERE id = %s", (t, i)), "sessão"),
    "akane": Kit(("akane", "movie"), "agents/akane/schema_pg.sql", "Filmes", "anotacoes", _movie_item, _movie_session, _movie_state,
                 lambda i, t: _sql("UPDATE movies SET notes = %s WHERE id = %s", (t, i)), "sessão"),
    "mai": Kit(("mai", "series"), "agents/mai/schema_pg.sql", "Séries", "resenha", _series_item, _series_session, _series_state,
               lambda i, t: _sql("UPDATE series SET notes = %s WHERE id = %s", (t, i)), "sessão"),
    "marin": Kit(("marin", "anime"), "agents/marin/schema_pg.sql", "Animes", "resenha", _anime_item, _anime_session, _anime_state,
                 lambda i, t: _sql("UPDATE anime SET notes = %s WHERE id = %s", (t, i)), "sessão"),
}


@pytest.fixture(params=sorted(KITS))
def kit(request):
    k = KITS[request.param]
    with banco_temporario(f"kurisu_bridges_{request.param}", [k.schema_file, "agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield k


def _nota(k, iid):
    n = E.get_item_note(*k.key, iid)["note"]
    assert n, "a nota do item deveria existir"
    return n


def _salvar(nota, corpo, **kw):
    r = T.update_note(nota["id"], corpo, nota["content_hash"], **kw)
    assert r["status"] == "ok", r
    return r["note"]


def _parsed(nota):
    return S.parse_item_note(nota["body_md"], 2026)


def _texto_item(k, parsed):
    return parsed.review if k.review_section == "resenha" else parsed.notes


# ── agente → nota ────────────────────────────────────────────────────────────────────────────────────────────

def test_push_cria_a_nota_na_pasta_do_agente(kit):
    iid = kit.item("Frieren", "Linda jornada.")
    kit.session(iid, "2026-12-02", "Ep. 1 no sofá.")
    assert E.push(*kit.key, iid)["created"] is True
    n = _nota(kit, iid)
    assert n["path"] == f"{kit.folder}/Frieren.md" and n["frontmatter"]["agente"] == kit.key[0]
    p = _parsed(n)
    assert _texto_item(kit, p) == "Linda jornada." and p.sessions[0].text == "Ep. 1 no sofá."


def test_drop_session_tira_so_a_data_antiga_da_nota(kit):
    # Sessão que mudou de dia no agente: a nota perde o texto da data antiga (o push põe o da nova),
    # sem mexer nas outras datas nem no que o agente guarda.
    iid = kit.item("Frieren", "Linda jornada.")
    kit.session(iid, "2026-12-02", "Dia novo.")
    kit.session(iid, "2026-11-05", "Dia velho.")
    E.push(*kit.key, iid)
    r = E.drop_session(*kit.key, iid, "2026-12-02")
    assert r["status"] == "ok", r
    p = _parsed(_nota(kit, iid))
    assert [(s.date, s.text) for s in p.sessions] == [("2026-11-05", "Dia velho.")]
    assert _texto_item(kit, p) == "Linda jornada."
    assert ("2026-12-02", "Dia novo.") in [tuple(r) for r in kit.state(iid)["logs"]]   # o agente nunca perde nada


def test_migracao_converte_secoes_antigas_em_cartoes(kit):
    from scripts import migrate_kurisu_blocks as M

    iid = kit.item("Frieren", "Linda jornada.")
    kit.session(iid, "2026-12-02", "Ep. 1 no sofá.")
    E.push(*kit.key, iid)
    nota = _nota(kit, iid)
    # Reescreve o cartão de sessões no formato antigo (`## Sessões`) para simular o que já está no banco.
    lines = nota["body_md"].split("\n")
    s, e = S.find_card(nota["body_md"], "sessoes")
    legado = "\n".join(lines[:s] + ["## Sessões", "", "### 2 de dez. de 2026", "", "Ep. 1 no sofá.", ""] + lines[e:])
    _salvar(nota, legado)
    assert "[!sessoes]" not in _nota(kit, iid)["body_md"]
    assert M.main(apply=False)["converteria"] == 1 and "[!sessoes]" not in _nota(kit, iid)["body_md"]   # prévia não grava
    assert M.main(apply=True)["convertidas"] == 1
    assert "[!sessoes]" in _nota(kit, iid)["body_md"]
    assert M.main(apply=True)["convertidas"] == 0                                                      # idempotente
    assert _texto_item(kit, _parsed(_nota(kit, iid))) == "Linda jornada."


def test_push_sem_texto_nao_cria_nota(kit):
    iid = kit.item("Vazio")
    kit.session(iid, "2026-12-02", None)
    assert E.push(*kit.key, iid).get("skipped")
    assert E.get_item_note(*kit.key, iid)["note"] is None


def test_push_reflete_mudanca_e_e_idempotente(kit):
    iid = kit.item("Frieren", "v1")
    E.push(*kit.key, iid)
    kit.set_item_text(iid, "v2")
    assert E.push(*kit.key, iid)["changed"] is True
    assert E.push(*kit.key, iid)["changed"] is False
    assert _texto_item(kit, _parsed(_nota(kit, iid))) == "v2"


# ── nota → agente ────────────────────────────────────────────────────────────────────────────────────────────

def test_editar_o_texto_do_item_na_nota_atualiza_o_agente(kit):
    iid = kit.item("Frieren", "antes")
    E.push(*kit.key, iid)
    n = _nota(kit, iid)
    _salvar(n, S.replace_section(n["body_md"], kit.review_section, "depois"))
    assert kit.state(iid)["item"] == "depois"


def test_sessao_so_atualiza_data_que_existe(kit):
    iid = kit.item("Frieren", "x")
    kit.session(iid, "2026-12-02", "velho")
    E.push(*kit.key, iid)
    n = _nota(kit, iid)
    corpo = S.set_session(n["body_md"], "2026-12-02", "novo")
    corpo = S.set_session(corpo, "2026-12-03", "dia sem sessão")
    r = _salvar(n, corpo)
    assert kit.state(iid)["logs"] == [("2026-12-02", "novo")]               # nada foi inventado no diário
    assert "dia sem sessão" in r["body_md"]                                   # e o texto continua na nota


def test_secao_removida_da_nota_nao_apaga_nada_no_agente(kit):
    iid = kit.item("Frieren", "texto")
    kit.session(iid, "2026-12-02", "sessão")
    E.push(*kit.key, iid)
    antes = kit.state(iid)
    n = _nota(kit, iid)
    _salvar(n, f"---\nagente: {kit.key[0]}\ntipo: {kit.key[1]}\nid: x\n---\n# Frieren\n\nsó uma introdução\n")
    assert kit.state(iid) == antes                                            # FR-022


def test_texto_vazio_so_limpa_no_pedido_explicito(kit):
    iid = kit.item("Frieren", "texto")
    E.push(*kit.key, iid)
    n = _nota(kit, iid)
    _salvar(n, S.replace_section(n["body_md"], kit.review_section, ""))
    assert kit.state(iid)["item"] == "texto"
    base = E.read_item_text(*kit.key, iid, kit.review_section)["hash"]
    r = E.write_section(*kit.key, iid, kit.review_section, "", base_hash=base)
    assert r["status"] == "ok" and kit.state(iid)["item"] is None


def test_duas_sessoes_com_texto_no_mesmo_dia_nao_sao_mexidas(kit):
    iid = kit.item("Frieren", "x")
    kit.session(iid, "2026-12-02", "a"); kit.session(iid, "2026-12-02", "b")
    E.push(*kit.key, iid)
    n = _nota(kit, iid)
    _salvar(n, S.set_session(n["body_md"], "2026-12-02", "editado"))
    assert sorted(t for _, t in kit.state(iid)["logs"]) == ["a", "b"]
    assert f"mais de uma {kit.noun}" in E.get_entity_of_note(n["id"])["entity"]["last_sync"]["message"]


def test_aplicar_o_mesmo_texto_varias_vezes_da_o_mesmo_estado(kit):
    iid = kit.item("Frieren", "r")
    kit.session(iid, "2026-12-02", "s")
    E.push(*kit.key, iid)
    n = _nota(kit, iid)
    corpo = S.set_session(S.replace_section(n["body_md"], kit.review_section, "novo"), "2026-12-02", "novo s")
    n = _salvar(n, corpo)
    estado = kit.state(iid)
    for _ in range(3):
        n = _salvar(n, n["body_md"] + "\n")
        assert kit.state(iid) == estado


def test_sem_nota_a_pagina_do_item_mostra_o_texto_do_agente(kit):
    iid = kit.item("Frieren", "texto antigo")
    got = E.read_item_text(*kit.key, iid, kit.review_section)
    assert got["note_id"] is None and got["text"] == "texto antigo"
    assert E.get_item_note(*kit.key, iid)["note"] is None


# ── só da Marin ──────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture()
def marin():
    with banco_temporario("kurisu_bridges_marin_extra", ["agents/marin/schema_pg.sql", "agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield KITS["marin"]


def test_marin_gravar_texto_pela_nota_nao_carimba_local_updated_at(marin):
    """Texto não é mudança de status/nota: carimbar faria o anime vencer o MyAnimeList num conflito."""
    iid = marin.item("Frieren", "r")
    marin.session(iid, "2026-12-02", "s")
    E.push(*marin.key, iid)
    n = _nota(marin, iid)
    corpo = S.set_session(S.replace_section(n["body_md"], "resenha", "novo"), "2026-12-02", "novo s")
    _salvar(n, corpo)
    assert marin.state(iid)["item"] == "novo"
    assert _sql("SELECT local_updated_at FROM anime WHERE id = %s", (iid,))[0][0] is None


def test_marin_sessao_do_mal_so_recebe_texto_se_for_a_unica(marin):
    iid = marin.item("Frieren", "r")
    mal = marin.session(iid, "2026-12-02", None, source="mal_sync")
    manual = marin.session(iid, "2026-12-02", None, source="manual")
    E.write_section(*marin.key, iid, "sessao", "comentário", date="2026-12-02", base_hash=E.read_item_text(*marin.key, iid, "sessao", "2026-12-02")["hash"])
    textos = dict(_sql("SELECT id, notes FROM watch_logs WHERE anime_id = %s", (iid,)))
    assert textos[manual] == "comentário" and textos[mal] is None


# ── só da Akane ──────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture()
def akane():
    with banco_temporario("kurisu_bridges_akane_extra", ["agents/akane/schema_pg.sql", "agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield KITS["akane"]


def test_akane_a_nota_do_filme_nasce_sem_resenha_e_com_anotacoes(akane):
    """O filme não tem resenha própria (a review é da sessão): `## Resenha` não aparece."""
    mid = akane.item("Perfect Blue", "Obra-prima.")
    E.push(*akane.key, mid)
    corpo = _nota(akane, mid)["body_md"]
    assert "## Anotações" in corpo and "## Resenha" not in corpo


def test_akane_letterboxd_repetido_nao_duplica_a_sessao_na_nota(akane):
    from datetime import date

    from agents.akane.tools import upsert_movie_from_letterboxd

    uri = "https://boxd.it/abc"
    for _ in range(3):
        upsert_movie_from_letterboxd("Perfect Blue", 1997, uri, 4.5, "Ainda me assombra.", date(2026, 12, 2),
                                     source="letterboxd_csv", enrich_tmdb=False)
    mid = _sql("SELECT id FROM movies WHERE letterboxd_uri = %s", (uri,))[0][0]
    corpo = _nota(akane, mid)["body_md"]
    assert corpo.count("### ") == 1 and "Ainda me assombra." in corpo
    assert len(akane.state(mid)["logs"]) == 1


def test_akane_importar_o_diario_sem_review_nao_cria_nota(akane):
    from datetime import date

    from agents.akane.tools import upsert_movie_from_letterboxd

    upsert_movie_from_letterboxd("Paprika", 2006, "https://boxd.it/xyz", 4.0, None, date(2026, 12, 2),
                                 source="letterboxd_csv", enrich_tmdb=False)
    mid = _sql("SELECT id FROM movies WHERE letterboxd_uri = 'https://boxd.it/xyz'")[0][0]
    assert E.get_item_note(*akane.key, mid)["note"] is None


# ── rótulo da sessão: local/acompanhantes (Akane), episódios (Marin), T/E (Mai) — fatia 7c ───────────────────

def _anime_log(aid, dia, ini, fim, texto):
    lid = str(uuid.uuid4())
    _sql("INSERT INTO watch_logs (id, anime_id, anime_title, watched_date, ep_start, ep_end, episodes_count, notes, source) "
         "VALUES (%s, %s, 'x', %s, %s, %s, %s, %s, 'manual')", (lid, aid, dia, ini, fim, fim - ini + 1, texto))
    return lid


def _notes_of(lid):
    return _sql("SELECT notes FROM watch_logs WHERE id = %s", (lid,))[0][0]


def test_marin_dois_registros_no_mesmo_dia_viram_dois_blocos_e_cada_um_volta_ao_seu(marin):
    iid = marin.item("Frieren", "r")
    a = _anime_log(iid, "2026-12-02", 1, 2, "Abertura boa.")
    b = _anime_log(iid, "2026-12-02", 3, 3, "Luta incrível.")
    E.push(*marin.key, iid)
    n = _nota(marin, iid)
    assert [(s.place, s.text) for s in _parsed(n).sessions] == [("ep. 1–2", "Abertura boa."), ("ep. 3", "Luta incrível.")]
    # editar cada bloco grava no registro certo, sem aviso de "mais de uma sessão"
    corpo = S.set_session(n["body_md"], "2026-12-02", "Abertura ótima.", "ep. 1–2")
    corpo = S.set_session(corpo, "2026-12-02", "Luta absurda.", "ep. 3")
    n = _salvar(n, corpo)
    assert (_notes_of(a), _notes_of(b)) == ("Abertura ótima.", "Luta absurda.")
    assert not (E.get_entity_of_note(n["id"])["entity"]["last_sync"].get("message") or "")
    # idempotente: reaplicar o mesmo corpo não muda nada
    _salvar(n, n["body_md"] + "\n")
    assert (_notes_of(a), _notes_of(b)) == ("Abertura ótima.", "Luta absurda.")


def test_marin_bloco_antigo_sem_rotulo_ganha_o_episodio_no_proximo_push(marin):
    iid = marin.item("Frieren", "r")
    a = _anime_log(iid, "2026-12-02", 5, 6, "Texto.")
    E.push(*marin.key, iid)
    n = _nota(marin, iid)
    sem = S.set_session(S.remove_session(n["body_md"], "2026-12-02"), "2026-12-02", "Texto.")           # como era antes da fatia 7c
    n = _salvar(n, sem)
    assert [s.place for s in _parsed(n).sessions] == [""]
    E.push(*marin.key, iid)
    assert [s.place for s in _parsed(_nota(marin, iid)).sessions] == ["ep. 5–6"]                          # adotou o rótulo, sem duplicar
    assert _notes_of(a) == "Texto."


def test_marin_titulo_que_o_usuario_trocou_nao_para_de_sincronizar(marin):
    iid = marin.item("Frieren", "r")
    a = _anime_log(iid, "2026-12-02", 5, 6, "Texto.")
    E.push(*marin.key, iid)
    n = _nota(marin, iid)
    n = _salvar(n, n["body_md"].replace("· ep. 5–6", "· maratona de sábado").replace("Texto.", "Texto novo."))
    assert _notes_of(a) == "Texto novo."                              # um registro só no dia: o título é do usuário


def test_marin_titulo_desconhecido_com_dois_registros_avisa_e_nao_mexe(marin):
    iid = marin.item("Frieren", "r")
    a = _anime_log(iid, "2026-12-02", 1, 2, "A.")
    b = _anime_log(iid, "2026-12-02", 3, 3, "B.")
    E.push(*marin.key, iid)
    n = _nota(marin, iid)
    n = _salvar(n, n["body_md"].replace("· ep. 3", "· outro nome").replace("B.", "B editado."))
    assert (_notes_of(a), _notes_of(b)) == ("A.", "B.")
    assert "Não achei a sessão" in E.get_entity_of_note(n["id"])["entity"]["last_sync"]["message"]


def test_mai_rotulo_tem_temporada_e_episodios(kit):
    if kit.key != ("mai", "series"):
        pytest.skip("só da Mai")
    sid = kit.item("Dark", "r")
    _sql("INSERT INTO series_watch_logs (id, series_id, series_title, watched_date, season_number, ep_start, ep_end, episodes_count, review) "
         "VALUES (%s, %s, 'x', '2026-12-02', 2, 3, 5, 3, 'Tensa.')", (str(uuid.uuid4()), sid))
    E.push(*kit.key, sid)
    assert [(s.place, s.text) for s in _parsed(_nota(kit, sid)).sessions] == [("T2 · ep. 3–5", "Tensa.")]


@pytest.fixture()
def akane_ctx():
    with banco_temporario("kurisu_bridges_akane_ctx", ["agents/akane/schema_pg.sql", "agents/komi/schema_pg.sql", "agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield KITS["akane"]


def test_akane_local_e_acompanhantes_entram_no_titulo_da_sessao(akane_ctx):
    k = akane_ctx
    mid = k.item("Perfect Blue", None)
    _sql("INSERT INTO movie_watch_locations (id, name, normalizado, kind) VALUES ('l1', 'Cinema', 'cinema', 'cinema')")
    _sql("INSERT INTO people (id, name, normalizado) VALUES ('p1', 'Ana', 'ana')")
    cinema = k.session(mid, "2026-12-02", "No cinema.")
    casa = k.session(mid, "2026-12-02", "Em casa.")
    _sql("UPDATE diary_entries SET watch_location_id = 'l1' WHERE id = %s", (cinema,))
    _sql("INSERT INTO person_links (person_id, entity_type, entity_id) VALUES ('p1', 'movie_diary_entry', %s)", (cinema,))
    E.push(*k.key, mid)
    n = _nota(k, mid)
    sess = _parsed(n).sessions
    assert sorted((s.place, s.text) for s in sess) == [("", "Em casa."), ("Cinema · com @[Ana](komi:p1)", "No cinema.")]
    # editar o bloco do cinema grava só na sessão do cinema
    corpo = S.set_session(n["body_md"], "2026-12-02", "Chorei.", "Cinema · com @[Ana](komi:p1)")
    _salvar(n, corpo)
    textos = dict(_sql("SELECT id, review FROM diary_entries WHERE movie_id = %s", (mid,)))
    assert textos[cinema] == "Chorei." and textos[casa] == "Em casa."


# ── só da Futaba ─────────────────────────────────────────────────────────────────────────────────────────────

@pytest.fixture()
def futaba():
    with banco_temporario("kurisu_bridges_futaba_extra", ["agents/futaba/schema_pg.sql", "agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        yield KITS["futaba"]


def test_futaba_sessao_excluida_nao_vai_para_a_nota_nem_recebe_texto(futaba):
    gid = futaba.item("Hades", "ótimo")
    viva = futaba.session(gid, "2026-12-02", "viva")
    morta = futaba.session(gid, "2026-12-03", "apagada", deleted=True)
    E.push(*futaba.key, gid)
    p = _parsed(_nota(futaba, gid))
    assert [(s.date, s.text) for s in p.sessions] == [("2026-12-02", "viva")]
    n = _nota(futaba, gid)
    _salvar(n, S.set_session(n["body_md"], "2026-12-03", "ressuscitou?"))
    textos = dict(_sql("SELECT id, notes FROM play_logs WHERE game_id = %s", (gid,)))
    assert textos[morta] == "apagada" and textos[viva] == "viva"


def test_futaba_resenha_e_anotacoes_voltam_para_colunas_separadas(futaba):
    gid = futaba.item("Hades", "resenha")
    _sql("UPDATE games SET notes = 'build' WHERE id = %s", (gid,))
    E.push(*futaba.key, gid)
    n = _nota(futaba, gid)
    corpo = S.replace_section(S.replace_section(n["body_md"], "resenha", "resenha 2"), "anotacoes", "build 2")
    _salvar(n, corpo)
    assert _sql("SELECT review, notes FROM games WHERE id = %s", (gid,))[0] == ("resenha 2", "build 2")


def test_futaba_jogo_apagado_nao_perde_o_texto_da_nota(futaba):
    gid = futaba.item("Hades", "texto")
    E.push(*futaba.key, gid)
    n = _nota(futaba, gid)
    _sql("UPDATE games SET deleted = TRUE WHERE id = %s", (gid,))
    r = _salvar(n, S.replace_section(n["body_md"], "resenha", "texto editado"))
    assert "texto editado" in r["body_md"]
    assert "não existe mais" in E.get_entity_of_note(n["id"])["entity"]["last_sync"]["message"]


def test_futaba_falha_da_ponte_nao_perde_o_texto_da_nota(futaba, monkeypatch):
    gid = futaba.item("Hades", "texto")
    E.push(*futaba.key, gid)
    n = _nota(futaba, gid)
    from agents.futaba import notes_bridge

    def quebra(*a, **k):
        raise RuntimeError("banco do jogo caiu")

    monkeypatch.setattr(notes_bridge, "apply", quebra)
    r = _salvar(n, S.replace_section(n["body_md"], "resenha", "texto novo"))
    assert "texto novo" in r["body_md"]                          # a nota guardou o que foi escrito
    assert futaba.state(gid)["item"] == "texto"                  # e o jogo ficou como estava
    assert "banco do jogo caiu" in E.get_entity_of_note(n["id"])["entity"]["last_sync"]["message"]


def test_futaba_varias_sessoes_no_mesmo_dia_sao_empurradas_sem_perder_nenhuma(futaba):
    gid = futaba.item("Hades", "x")
    futaba.session(gid, "2026-12-02", "manhã")
    futaba.session(gid, "2026-12-02", "noite")
    E.push(*futaba.key, gid)
    corpo = _nota(futaba, gid)["body_md"]
    assert "manhã" in corpo and "noite" in corpo


def test_futaba_migracao_v12_amplia_os_checks_de_um_banco_antigo():
    """Banco já na versão 11 (CHECK sem a Futaba) ganha a Futaba ao subir o schema, sem perder vínculos antigos."""
    with banco_temporario("kurisu_migra_v12", ["agents/kurisu/notes/schema_pg.sql"]):
        schema.reset_for_tests()
        assert schema.ensure_schema(force=True)
        _sql("ALTER TABLE kurisu_note_entities DROP CONSTRAINT kurisu_note_entities_agent_check")
        _sql("ALTER TABLE kurisu_note_entities ADD CONSTRAINT kurisu_note_entities_agent_check CHECK (agent IN ('frieren','akane','marin','mai','komi'))")
        _sql("ALTER TABLE kurisu_note_entities DROP CONSTRAINT kurisu_note_entities_entity_type_check")
        _sql("ALTER TABLE kurisu_note_entities ADD CONSTRAINT kurisu_note_entities_entity_type_check CHECK (entity_type IN ('book','movie','anime','series','person'))")
        _sql("UPDATE kurisu_meta SET value = '11' WHERE key = 'schema_version'")
        nota = T.create_note(title="Velha", folder="Livros", body="# Velha\n", source="web")["note"]["id"]
        _sql("INSERT INTO kurisu_note_entities (note_id, agent, entity_type, entity_id) VALUES (%s, 'frieren', 'book', 'b1')", (nota,))
        schema.reset_for_tests()
        assert schema.ensure_schema(force=True)
        nota2 = T.create_note(title="Jogo", folder="Jogos", body="# Jogo\n", source="web")["note"]["id"]
        _sql("INSERT INTO kurisu_note_entities (note_id, agent, entity_type, entity_id) VALUES (%s, 'futaba', 'game', 'g1')", (nota2,))
        assert _sql("SELECT count(*) FROM kurisu_note_entities")[0][0] == 2
        assert _sql("SELECT value FROM kurisu_meta WHERE key = 'schema_version'")[0][0] == str(schema.SCHEMA_VERSION)
