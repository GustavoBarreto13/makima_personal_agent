"""Roteamento de canais de scheduler/notify_channels.py: textos longos vs. avisos curtos.

- avisos curtos (padrão): push;
- textos longos (`long=True`: digests, relatórios, revisões): Discord, em blocos de até 1900 caracteres.
"""

import json

import pytest

from scheduler import notify_channels as nc


@pytest.fixture
def hermes(monkeypatch):
    """Hermes configurado e `requests.post` simulado; devolve a lista de chamadas feitas."""
    monkeypatch.setenv("HERMES_WEBHOOK_BASE_URL", "http://hermes")
    monkeypatch.setenv("WEBHOOK_SECRET", "segredo")
    monkeypatch.delenv("NOTIFY_DEFAULT_CHANNELS", raising=False)
    monkeypatch.delenv("NOTIFY_LONG_CHANNELS", raising=False)
    chamadas: list[tuple[str, str]] = []

    class _Resp:
        def raise_for_status(self):
            return None

    def _post(url, data=None, headers=None, timeout=None):
        chamadas.append((url, json.loads(data)["message"]))
        return _Resp()

    monkeypatch.setattr(nc.requests, "post", _post)
    return chamadas


def test_texto_longo_vai_para_o_discord_por_padrao(hermes):
    assert nc.send_notification("<b>Digest</b>", long=True) is True
    assert [u for u, _ in hermes] == ["http://hermes/webhooks/notify-discord"]


def test_aviso_curto_vai_para_push_e_nao_para_o_discord(hermes, monkeypatch):
    chamado = []
    monkeypatch.setattr(nc, "_send_push", lambda *a, **k: chamado.append(a) or True)
    assert nc.send_notification("oi") is True
    assert len(chamado) == 1
    assert hermes == []  # nada saiu pelas rotas do Hermes


def test_variaveis_de_ambiente_mudam_o_roteamento(hermes, monkeypatch):
    monkeypatch.setenv("NOTIFY_LONG_CHANNELS", "telegram,discord")
    nc.send_notification("x", long=True)
    assert [u.rsplit("-", 1)[1] for u, _ in hermes] == ["telegram", "discord"]


def test_channels_explicito_vence_o_long(hermes):
    nc.send_notification("x", channels=["whatsapp"], long=True)
    assert [u for u, _ in hermes] == ["http://hermes/webhooks/notify-whatsapp"]


def test_discord_recebe_negrito_em_dois_asteriscos(hermes):
    nc.send_notification("<b>Bom dia</b> <i>Gustavo</i>", channels=["discord"])
    assert hermes[0][1] == "**Bom dia** *Gustavo*"


def test_digest_grande_sai_em_blocos_ordenados_dentro_do_limite_do_discord(hermes):
    linhas = [f"linha {i:03d} " + "x" * 80 for i in range(60)]
    assert nc.send_notification("\n".join(linhas), channels=["discord"]) is True
    assert len(hermes) > 1
    assert all(len(texto) <= 1900 for _, texto in hermes)
    assert "\n".join(t for _, t in hermes) == "\n".join(linhas)  # nada perdido nem fora de ordem


def test_falha_num_bloco_interrompe_os_seguintes(hermes, monkeypatch):
    enviados = []

    # Sem espera real entre tentativas e sem alerta de verdade no Telegram.
    monkeypatch.setattr(nc.time, "sleep", lambda _s: None)
    monkeypatch.setattr(nc, "_alert_failed_channels", lambda *a, **k: None)

    def _falha_no_segundo(url, data=None, headers=None, timeout=None):
        enviados.append(1)
        if len(enviados) >= 2:  # do 2º bloco em diante o canal está fora
            raise nc.requests.ConnectionError("caiu")

        class _R:
            def raise_for_status(self):
                return None

        return _R()

    monkeypatch.setattr(nc.requests, "post", _falha_no_segundo)
    linhas = ["y" * 90 for _ in range(60)]
    assert nc.send_notification("\n".join(linhas), channels=["discord"]) is True  # o 1º bloco saiu
    # 1º bloco + as tentativas do 2º; parou nele, sem mandar o resto fora de ordem.
    assert len(enviados) == 1 + nc._ATTEMPTS


def test_texto_sem_quebra_gigante_e_cortado_no_limite():
    blocos = nc._split_for_discord("z" * 4000)
    assert [len(b) for b in blocos] == [1900, 1900, 200]


def test_segunda_tentativa_recupera_uma_falha_passageira(hermes, monkeypatch):
    monkeypatch.setattr(nc.time, "sleep", lambda _s: None)
    alertas: list = []
    monkeypatch.setattr(nc, "_alert_failed_channels", lambda falhos, kind: alertas.append(falhos))
    tentativas: list[int] = []

    class _R:
        def raise_for_status(self):
            return None

    def _cai_uma_vez(url, data=None, headers=None, timeout=None):
        tentativas.append(1)
        if len(tentativas) == 1:
            raise nc.requests.ConnectionError("restart do Hermes")
        return _R()

    monkeypatch.setattr(nc.requests, "post", _cai_uma_vez)
    assert nc.send_notification("oi", channels=["whatsapp"]) is True
    assert len(tentativas) == 2
    assert alertas == []  # recuperou: nada a alertar


def test_canal_que_falha_gera_alerta_mesmo_com_outro_canal_ok(hermes, monkeypatch):
    # Push entregou, WhatsApp caiu: antes isso voltava True em silêncio.
    monkeypatch.setattr(nc.time, "sleep", lambda _s: None)
    monkeypatch.setattr(nc, "_send_push", lambda *a, **k: True)
    alertas: list = []
    monkeypatch.setattr(nc, "_alert_failed_channels", lambda falhos, kind: alertas.append((falhos, kind)))

    def _sempre_cai(url, data=None, headers=None, timeout=None):
        raise nc.requests.ConnectionError("not connected")

    monkeypatch.setattr(nc.requests, "post", _sempre_cai)
    assert nc.send_notification("oi", channels=["push", "whatsapp"]) is True
    assert alertas == [(["whatsapp"], None)]


def test_alerta_de_canal_respeita_o_intervalo(monkeypatch):
    enviados: list = []
    monkeypatch.setattr("scheduler.notify.send_telegram_alert", lambda job, texto: enviados.append(job))
    monkeypatch.setattr(nc, "_last_channel_alert", {})

    nc._alert_failed_channels(["whatsapp"], "kaguya_digest")
    nc._alert_failed_channels(["whatsapp"], "kaguya_digest")  # dentro dos 30 min: não repete
    assert enviados == ["aviso kaguya_digest"]


def test_skip_if_sent_nao_reenvia_aviso_ja_gravado(hermes, monkeypatch):
    # Alerta de orçamento: mesma situação no mês → nenhum canal recebe de novo.
    monkeypatch.setattr(nc, "_already_sent", lambda chave: chave == "k:repetida")
    assert nc.send_notification("oi", channels=["discord"], dedup_key="k:repetida", skip_if_sent=True) is True
    assert hermes == []
    assert nc.send_notification("oi", channels=["discord"], dedup_key="k:nova", skip_if_sent=True) is True
    assert [u for u, _ in hermes] == ["http://hermes/webhooks/notify-discord"]


@pytest.mark.parametrize("converte", [nc._to_plain_text, nc._to_whatsapp_text, nc._to_discord_text])
def test_canais_de_texto_mostram_o_nome_da_loja_sem_codigo_html(converte):
    assert converte("C&amp;A &lt;b&gt;") == "C&A <b>"
