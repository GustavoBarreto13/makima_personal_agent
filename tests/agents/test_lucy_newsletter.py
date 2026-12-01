"""Sub-tag Newsletter da Lucy (spec 078): cabeçalhos de lista, critério de busca e classificação.

Sem rede e sem banco: o Gemini é simulado.
"""

from agents.lucy import gmail_imap, tools

_RAW = (
    b"From: Boletim Tech <news@boletim.example>\r\n"
    b"Subject: Edicao 42\r\n"
    b"Date: Mon, 30 Nov 2026 09:00:00 -0300\r\n"
    b"List-Id: <boletim.boletim.example>\r\n"
    b"List-Unsubscribe: <https://boletim.example/u/abc>, <mailto:unsub@boletim.example>\r\n"
    b"List-Unsubscribe-Post: List-Unsubscribe=One-Click\r\n"
    b"Content-Type: text/plain; charset=utf-8\r\n\r\n"
    b"Ola, esta e a edicao 42."
)


def test_parse_message_le_cabecalhos_de_lista():
    parsed = gmail_imap._parse_message(b"7", [(b"7 (X-GM-MSGID 123 RFC822 {1}", _RAW), b")"])
    assert parsed["list_id"] == "<boletim.boletim.example>"
    assert "https://boletim.example/u/abc" in parsed["list_unsubscribe"]
    assert "One-Click" in parsed["list_unsubscribe_post"]
    assert parsed["has_list_headers"] is True
    assert parsed["gmail_msgid"] == "123"


def test_parse_message_sem_cabecalhos_de_lista():
    raw = b"From: Ana <ana@x.com>\r\nSubject: oi\r\n\r\ncorpo"
    parsed = gmail_imap._parse_message(b"8", [(b"8 (X-GM-MSGID 9 RFC822 {1}", raw), b")"])
    assert parsed["has_list_headers"] is False
    assert parsed["list_unsubscribe"] == ""


def test_knowledge_last_days_criteria():
    assert gmail_imap.knowledge_last_days_criteria(7) == 'X-GM-RAW "label:knowledge newer_than:7d"'
    assert "newer_than:1d" in gmail_imap.knowledge_last_days_criteria(0)


def test_label_aninhada_mapeada():
    assert gmail_imap._LABEL_MAP["Knowledge/Newsletter"] == '"Knowledge/Newsletter"'


def test_classify_newsletters_filtra_uids_desconhecidos_e_zera_resumo(monkeypatch):
    def fake(prompt, system, schema):
        return (
            [
                {"uid": "1", "is_newsletter": True, "summary": " Resumo da edicao. "},
                {"uid": "2", "is_newsletter": False, "summary": "nao deveria ficar"},
                {"uid": "999", "is_newsletter": True, "summary": "inventado"},
            ],
            {"prompt_tokens": 10, "candidates_tokens": 5},
        )

    monkeypatch.setattr(tools, "_gemini_json", fake)
    emails = [
        {"imap_uid": "1", "subject": "A", "from_name": "X", "snippet": "s", "has_list_headers": True},
        {"imap_uid": "2", "subject": "B", "from_name": "Y", "snippet": "t", "has_list_headers": False},
    ]
    result = tools.classify_newsletters(emails)
    by_uid = {c["uid"]: c for c in result["classified"]}
    assert set(by_uid) == {"1", "2"}
    assert by_uid["1"] == {"uid": "1", "is_newsletter": True, "summary": "Resumo da edicao."}
    assert by_uid["2"]["summary"] == ""
    assert result["usage"]["prompt_tokens"] == 10


def test_classify_newsletters_lista_vazia_nao_chama_gemini(monkeypatch):
    monkeypatch.setattr(tools, "_gemini_json", lambda *a, **k: (_ for _ in ()).throw(AssertionError("chamou")))
    assert tools.classify_newsletters([])["classified"] == []
