"""Central de Avisos (spec 078): sanitização, canais por tipo, gravação no envio e API.

Sem banco e sem rede: `agents.db` e o Hermes/FCM são substituídos por dublês.

Execute com:
    pytest tests/test_notifications_center.py -v
"""

from datetime import datetime, timezone
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from notifications import newsletter, prefs, store
from notifications.kinds import KINDS, VALID_CHANNELS, get_kind
from notifications.sanitize import sanitize, to_summary
from scheduler import notify_channels as nc
from webapp.backend.deps import require_user
from webapp.backend.main import app


# ─── sanitize ────────────────────────────────────────────────────────────────

def test_sanitize_telegram_mantem_formatacao_simples_e_remove_script():
    out = sanitize('<b>Oi</b> <script>x()</script><a href="javascript:alert(1)">x</a>')
    assert "<b>Oi</b>" in out and "script" not in out and "javascript" not in out


def test_sanitize_html_de_newsletter_limpa_atributos_perigosos():
    out = sanitize(
        '<p onclick="x()" style="color:red">Oi</p><iframe src="https://x"></iframe>'
        '<a href="https://a.com/x">link</a>', "html",
    )
    assert "onclick" not in out and "style" not in out and "iframe" not in out
    assert 'target="_blank"' in out and "noopener" in out


def test_sanitize_html_imagens_vao_para_data_src_e_pixel_de_rastreio_some():
    out = sanitize(
        '<img src="https://t.com/p.gif" width="1" height="1"><img src="https://t.com/a.jpg" alt="a">', "html"
    )
    assert "p.gif" not in out
    assert 'data-src="https://t.com/a.jpg"' in out and ' src=' not in out


def test_to_summary_pula_enfeite_resolve_entidades_e_corta_em_palavra():
    texto = "📋 <b>KAGUYA</b>\n━━━━━━\n3 vencidas &amp; 2 hoje\n" + "palavra " * 80
    resumo = to_summary(texto)
    assert resumo.startswith("📋 KAGUYA 3 vencidas & 2 hoje")
    assert "━" not in resumo and len(resumo) <= 281 and resumo.endswith("…")


# ─── canais por tipo ─────────────────────────────────────────────────────────

@pytest.fixture
def envs(monkeypatch):
    monkeypatch.delenv("NOTIFY_DEFAULT_CHANNELS", raising=False)
    monkeypatch.delenv("NOTIFY_LONG_CHANNELS", raising=False)
    monkeypatch.delenv("NOTIFY_INBOX", raising=False)


def test_sem_preferencia_o_tipo_segue_as_envs_como_hoje(envs):
    with patch.object(prefs, "_saved", return_value={}):
        assert prefs.channels_for("kaguya_digest") == ["discord"]       # longo
        assert prefs.channels_for("nami_budget_alert") == ["push"]      # curto


def test_catalogo_fixa_canais_de_newsletter_e_lembrete(envs):
    with patch.object(prefs, "_saved", return_value={}):
        assert prefs.channels_for("newsletter") == []        # nasce só na central
        assert prefs.channels_for("reminder") == ["push"]


def test_preferencia_salva_vence_tudo_inclusive_lista_vazia(envs):
    with patch.object(prefs, "_saved", return_value={"kaguya_digest": ["whatsapp", "push"], "lucy_digest": []}):
        assert prefs.channels_for("kaguya_digest") == ["whatsapp", "push"]
        assert prefs.channels_for("lucy_digest") == []        # "só a central" é uma escolha válida


def test_banco_fora_do_ar_cai_nas_envs(envs):
    with patch.object(prefs, "_saved", side_effect=RuntimeError("db")):
        assert prefs.channels_for("kaguya_digest") == ["discord"]


def test_set_channels_valida_tipo_e_canal():
    with pytest.raises(ValueError):
        prefs.set_channels("nao_existe", ["push"])
    with pytest.raises(ValueError):
        prefs.set_channels("kaguya_digest", ["sms"])


def test_set_channels_ordem_estavel_sem_repeticao():
    conn = MagicMock()
    with patch.object(prefs, "ensure_schema"), patch.object(prefs, "get_conn") as get_conn:
        get_conn.return_value.__enter__.return_value = conn
        out = prefs.set_channels("kaguya_digest", ["telegram", "push", "push"])
    assert out == [c for c in VALID_CHANNELS if c in ("telegram", "push")]


def test_catalogo_todo_tipo_tem_agente_e_rotulo():
    for kind, info in KINDS.items():
        assert info["agent"] and info["label"] and info["description"], kind
    assert get_kind("desconhecido")["agent"] == "makima"


# ─── store ───────────────────────────────────────────────────────────────────

def _linha(i, **extra):
    base = {
        "id": i, "kind": "kaguya_digest", "agent": "kaguya", "title": "t", "summary": "s",
        "body_format": "telegram_html", "link": None, "sender_id": None,
        "created_at": datetime(2026, 12, 1, tzinfo=timezone.utc), "read_at": None, "archived_at": None,
    }
    return {**base, **extra}


def test_list_pagina_por_cursor_e_nao_devolve_corpo():
    with patch.object(store, "ensure_schema"), \
         patch.object(store, "run_select", return_value=[_linha(9), _linha(8), _linha(7)]) as sel:
        out = store.list_("unread", limit=2)
    assert [i["id"] for i in out["items"]] == [9, 8]
    assert out["next_cursor"] == 8 and "body" not in out["items"][0]
    assert sel.call_args.args[1]["lim"] == 3  # pede um a mais para saber se há próxima página


def test_list_notificacoes_exclui_newsletter_e_filtra_por_leitura():
    with patch.object(store, "ensure_schema"), patch.object(store, "run_select", return_value=[]) as sel:
        store.list_("notifications", read=True)
        store.list_("newsletters", read=False)
    sql_notif, sql_news = sel.call_args_list[0].args[0], sel.call_args_list[1].args[0]
    assert "kind <> 'newsletter'" in sql_notif and "read_at IS NOT NULL" in sql_notif
    assert "kind = 'newsletter'" in sql_news and "read_at IS NULL" in sql_news


def test_unread_count_separa_newsletters_do_sino():
    rows = [
        {"agent": "kaguya", "is_news": False, "n": 2},
        {"agent": "lucy", "is_news": False, "n": 1},
        {"agent": "lucy", "is_news": True, "n": 5},
    ]
    with patch.object(store, "ensure_schema"), patch.object(store, "run_select", return_value=rows):
        out = store.unread_count()
    assert out == {"total": 3, "by_agent": {"kaguya": 2, "lucy": 1}, "newsletters": 5}


def test_bulk_archive_read_respeita_a_visao():
    cur = MagicMock()
    cur.fetchall.return_value = []
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    with patch.object(store, "ensure_schema"), patch.object(store, "get_conn") as get_conn:
        get_conn.return_value.__enter__.return_value = conn
        store.bulk("archive_read", view="newsletters")
        store.bulk("archive_read")
    com_view, sem_view = cur.execute.call_args_list[0].args[0], cur.execute.call_args_list[1].args[0]
    assert "kind = 'newsletter'" in com_view
    assert "newsletter" not in sem_view


def test_list_sem_mais_paginas_nao_tem_cursor():
    with patch.object(store, "ensure_schema"), patch.object(store, "run_select", return_value=[_linha(1)]):
        assert store.list_("all", limit=5)["next_cursor"] is None


def test_bulk_rejeita_acao_desconhecida():
    with pytest.raises(ValueError):
        store.bulk("apagar_tudo")


def test_bulk_devolve_os_ids_afetados():
    cur = MagicMock()
    cur.fetchall.return_value = [(3,), (5,)]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    with patch.object(store, "ensure_schema"), patch.object(store, "get_conn") as get_conn:
        get_conn.return_value.__enter__.return_value = conn
        assert store.bulk("read", ids=[3, 5, 6]) == [3, 5]


# ─── envio: grava na central e segue a tela de Canais ────────────────────────

@pytest.fixture
def canais(monkeypatch, envs):
    """Registra o que sairia por push e pelo Hermes, sem rede."""
    saidas = {"push": [], "hermes": []}
    monkeypatch.setenv("HERMES_WEBHOOK_BASE_URL", "http://hermes")
    monkeypatch.setenv("WEBHOOK_SECRET", "segredo")
    monkeypatch.setattr(nc, "_send_push", lambda *a, **k: saidas["push"].append(a) or True)

    class _Resp:
        def raise_for_status(self):
            return None

    monkeypatch.setattr(nc.requests, "post", lambda url, **k: saidas["hermes"].append(url) or _Resp())
    return saidas


def test_sem_kind_nao_grava_na_central(canais):
    with patch("notifications.store.record") as rec:
        assert nc.send_notification("oi") is True
    rec.assert_not_called()


def test_com_kind_grava_antes_de_enviar_e_usa_os_canais_da_tela(canais):
    with patch("notifications.store.record", return_value=41) as rec, \
         patch("notifications.prefs.channels_for", return_value=["discord"]):
        assert nc.send_notification("<b>Digest</b>", kind="kaguya_digest", long=True, agent="kaguya") is True
    assert rec.call_args.args[0] == "kaguya_digest"
    assert canais["hermes"] == ["http://hermes/webhooks/notify-discord"]


def test_so_central_conta_como_entregue(canais):
    with patch("notifications.store.record", return_value=7), \
         patch("notifications.prefs.channels_for", return_value=[]):
        assert nc.send_notification("x", kind="lucy_digest", long=True) is True
    assert canais["hermes"] == [] and canais["push"] == []


def test_texto_longo_no_push_abre_o_aviso_na_central(canais):
    with patch("notifications.store.record", return_value=41), \
         patch("notifications.prefs.channels_for", return_value=["push"]):
        nc.send_notification("texto", kind="kaguya_digest", long=True, link="makima://kaguya")
    assert canais["push"][0][2] == "makima://avisos/41"  # (message, title, link, ...)


def test_falha_ao_gravar_nao_impede_os_canais(canais):
    with patch("notifications.store.record", side_effect=RuntimeError("db fora")), \
         patch("notifications.prefs.channels_for", return_value=["push"]):
        assert nc.send_notification("x", kind="reminder") is True
    assert len(canais["push"]) == 1


def test_canal_que_falha_continua_sendo_falha_mesmo_gravado(monkeypatch, envs):
    monkeypatch.setattr(nc, "_send_push", lambda *a, **k: False)
    with patch("notifications.store.record", return_value=3), \
         patch("notifications.prefs.channels_for", return_value=["push"]):
        assert nc.send_notification("x", kind="reminder") is False  # o job precisa poder tentar de novo


def test_notify_inbox_false_desliga_a_gravacao(canais, monkeypatch):
    monkeypatch.setenv("NOTIFY_INBOX", "false")
    with patch("notifications.store.record") as rec, patch("notifications.prefs.channels_for", return_value=["push"]):
        nc.send_notification("x", kind="reminder")
    rec.assert_not_called()


# ─── newsletter ──────────────────────────────────────────────────────────────

def test_parse_list_unsubscribe_separa_https_e_mailto():
    out = newsletter.parse_list_unsubscribe("<https://x.com/u?a=1>, <mailto:u@x.com?subject=unsub>, <http://inseguro>")
    assert out == {"https": ["https://x.com/u?a=1"], "mailto": ["mailto:u@x.com?subject=unsub"]}


@pytest.mark.parametrize("url", ["http://example.com", "https://127.0.0.1/x", "https://localhost/", "ftp://x", ""])
def test_url_insegura_e_barrada(url):
    assert newsletter.is_safe_https_url(url) is False


def _remetente(**kw):
    return [{"list_unsubscribe": "<https://news.example/u/1>", "list_unsubscribe_post": True, **kw}]


def test_unsubscribe_one_click_faz_post_sem_seguir_redirect(monkeypatch):
    chamadas = {}
    monkeypatch.setattr(newsletter, "ensure_schema", lambda: None)
    monkeypatch.setattr(newsletter, "run_select", lambda *a, **k: _remetente())
    monkeypatch.setattr(newsletter, "is_safe_https_url", lambda u: True)
    monkeypatch.setattr(newsletter, "get_conn", MagicMock())

    def _post(url, **kw):
        chamadas.update(url=url, **kw)
        return MagicMock(status_code=200)

    monkeypatch.setattr(newsletter.requests, "post", _post)
    out = newsletter.unsubscribe(1)
    assert out["action"] == "done"
    assert chamadas["allow_redirects"] is False and chamadas["data"] == {"List-Unsubscribe": "One-Click"}


def test_unsubscribe_cai_para_abrir_link_quando_o_remetente_recusa(monkeypatch):
    monkeypatch.setattr(newsletter, "ensure_schema", lambda: None)
    monkeypatch.setattr(newsletter, "run_select", lambda *a, **k: _remetente())
    monkeypatch.setattr(newsletter, "is_safe_https_url", lambda u: True)
    monkeypatch.setattr(newsletter, "get_conn", MagicMock())
    monkeypatch.setattr(newsletter.requests, "post", lambda *a, **k: MagicMock(status_code=500))
    out = newsletter.unsubscribe(1)
    assert out == {**out, "action": "open", "url": "https://news.example/u/1"}


def test_unsubscribe_so_mailto_devolve_link_para_abrir(monkeypatch):
    monkeypatch.setattr(newsletter, "ensure_schema", lambda: None)
    monkeypatch.setattr(newsletter, "run_select", lambda *a, **k: [
        {"list_unsubscribe": "<mailto:u@x.com>", "list_unsubscribe_post": False}])
    monkeypatch.setattr(newsletter, "get_conn", MagicMock())
    assert newsletter.unsubscribe(1)["url"] == "mailto:u@x.com"


def test_unsubscribe_sem_cabecalho_so_oculta(monkeypatch):
    monkeypatch.setattr(newsletter, "ensure_schema", lambda: None)
    monkeypatch.setattr(newsletter, "run_select", lambda *a, **k: [
        {"list_unsubscribe": "", "list_unsubscribe_post": False}])
    monkeypatch.setattr(newsletter, "get_conn", MagicMock())
    assert newsletter.unsubscribe(1)["action"] == "none"


def test_unsubscribe_remetente_inexistente(monkeypatch):
    monkeypatch.setattr(newsletter, "ensure_schema", lambda: None)
    monkeypatch.setattr(newsletter, "run_select", lambda *a, **k: [])
    assert newsletter.unsubscribe(99)["action"] == "missing"


# ─── API ─────────────────────────────────────────────────────────────────────

@pytest.fixture
def client():
    antes = dict(app.dependency_overrides)
    app.dependency_overrides[require_user] = lambda: {"email": "teste@example.com", "name": "Teste"}
    yield TestClient(app)
    app.dependency_overrides.clear()
    app.dependency_overrides.update(antes)


R = "webapp.backend.routers.notifications"


def test_api_lista_repassa_filtros(client):
    with patch(f"{R}.store.list_", return_value={"items": [], "next_cursor": None}) as lista:
        r = client.get("/api/notifications?view=all&agent=lucy&limit=10&cursor=50")
    assert r.status_code == 200
    lista.assert_called_once_with("all", agent="lucy", kind=None, read=None, subject=None, state=None, group=False, limit=10, cursor=50)


def test_api_lista_padrao_e_notificacoes_e_repassa_o_filtro_de_leitura(client):
    with patch(f"{R}.store.list_", return_value={"items": [], "next_cursor": None}) as lista:
        assert client.get("/api/notifications").status_code == 200
        assert client.get("/api/notifications?view=newsletters&read=true").status_code == 200
    assert lista.call_args_list[0].args[0] == "notifications" and lista.call_args_list[0].kwargs["read"] is None
    assert lista.call_args_list[1].args[0] == "newsletters" and lista.call_args_list[1].kwargs["read"] is True


def test_api_visao_invalida_e_422(client):
    assert client.get("/api/notifications?view=lixo").status_code == 422


def test_api_contador_nunca_quebra(client):
    with patch(f"{R}.store.unread_count", side_effect=RuntimeError("db")):
        r = client.get("/api/notifications/unread-count")
    assert r.status_code == 200 and r.json() == {"total": 0, "by_agent": {}, "newsletters": 0}


def test_api_patch_e_404_quando_nao_existe(client):
    with patch(f"{R}.store.set_state", return_value=None):
        assert client.patch("/api/notifications/9", json={"read": True}).status_code == 404


def test_api_bulk_devolve_ids_para_o_desfazer(client):
    with patch(f"{R}.store.bulk", return_value=[1, 2]) as bulk:
        r = client.post("/api/notifications/bulk", json={"action": "archive_read"})
    assert r.json() == {"ids": [1, 2], "count": 2}
    bulk.assert_called_once_with("archive_read", ids=None, view=None, agent=None)


def test_api_bulk_acao_invalida_e_422(client):
    assert client.post("/api/notifications/bulk", json={"action": "apagar"}).status_code == 422


def test_api_prefs_canal_invalido_e_400(client):
    r = client.put("/api/notifications/prefs/kaguya_digest", json={"channels": ["sms"]})
    assert r.status_code == 400


def test_api_rotas_estaticas_nao_viram_id(client):
    with patch(f"{R}.prefs.list_prefs", return_value=[]):
        assert client.get("/api/notifications/prefs").status_code == 200
    with patch(f"{R}.newsletter.list_senders", return_value=[]):
        assert client.get("/api/notifications/newsletters").status_code == 200


def test_api_unsubscribe_404_quando_remetente_nao_existe(client):
    with patch(f"{R}.newsletter.unsubscribe", return_value={"action": "missing", "message": "x"}):
        assert client.post("/api/notifications/newsletters/9/unsubscribe").status_code == 404
