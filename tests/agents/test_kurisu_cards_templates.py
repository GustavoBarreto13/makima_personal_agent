"""Valida o motor de templates (``agents/kurisu/cards/templates.py``) contra os vetores golden compartilhados.

A mesma fixture (``tests/fixtures/templates_golden.json``) será executada pelo Vitest no espelho TypeScript.
Não precisa de banco: o motor é puro.
"""

import json
from pathlib import Path
from urllib.parse import quote

import pytest

from agents.kurisu.cards import templates

GOLDEN = json.loads((Path(__file__).resolve().parents[1] / "fixtures" / "templates_golden.json").read_text("utf-8"))


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=lambda c: c["id"])
def test_casos_golden(case):
    """Cada vetor renderiza exatamente o esperado (HTML, áudios, imagens, idioma e @font-face)."""
    result = templates.render_card(case["qfmt"], case["afmt"], case["fields"], **case["options"])
    assert result == case["expected"]


@pytest.mark.parametrize("case", GOLDEN["error_cases"], ids=lambda c: c["id"])
def test_templates_invalidos_levantam_erro(case):
    """Seção sem par levanta ``TemplateError`` (subclasse de ``ValueError``)."""
    with pytest.raises(templates.TemplateError):
        templates.render_card(case["qfmt"], case["afmt"], case["fields"])


def test_fixture_tem_cobertura_minima():
    """A fixture cobre todos os filtros e recursos exigidos pela T019."""
    ids = {c["id"] for c in GOLDEN["cases"]}
    for needed in ("secao_aninhada", "frontside_so_no_verso", "text_remove_html", "type_exato", "type_parcial",
                   "type_faltante", "cloze_frente_verso_sem_dica", "cloze_com_dica_ord2", "cloze_only_sem_e_com_dica",
                   "hint_revelavel", "furigana_colchetes", "kana_e_kanji", "sons_frente_e_verso", "katex_intacto",
                   "lang_detecta_japones", "lang_nao_japones", "fontface_declarado_no_css"):
        assert needed in ids


def test_funcoes_existentes_continuam_iguais():
    """O importador e as tools MCP seguem usando as mesmas funções, com o mesmo comportamento."""
    assert templates.clean_text("<ruby>食<rt>た</rt></ruby>べる") == "食(た)べる"
    assert templates.list_media("[sound:a.mp3] <img src='b.png'>") == {"audio": ["a.mp3"], "images": ["b.png"]}
    assert templates.cloze_parts("{{c1::犬::いぬ}} と {{c2::猫}}")[0] == {"n": 1, "answer": "犬", "hint": "いぬ"}


# ── parecer do Lupa: type literal, KaTeX com chaves, [sound:] seguro e @font-face sem recursos externos ──────────

def test_type_compara_o_digitado_como_texto_literal():
    """Campo ``&lt;x&gt;`` (guardado com entidades) e digitado ``<x>`` literal: 100% ``typeGood``, saída escapada."""
    r = templates.render_card("{{type:A}}", "{{type:A}}", {"A": "&lt;x&gt;"}, typed_answer="<x>")
    assert r["back_html"] == '<code class="typeans"><span class="typeGood">&lt;x&gt;</span></code>'
    # O digitado NÃO é limpo de HTML: "<b>x</b>" literal difere de "x".
    errado = templates.render_card("{{type:A}}", "{{type:A}}", {"A": "x"}, typed_answer="<b>x</b>")["back_html"]
    assert "typeBad" in errado and "&lt;b&gt;" in errado


def test_chaves_do_tex_dentro_de_formula_ficam_literais():
    """``\\(x^{{2}} + {{Var}}\\)``: ``{{2}}`` é TeX; ``{{Var}}`` (campo) interpola; fora de fórmula ``{{2}}`` segue Mustache."""
    r = templates.render_card(r"\(x^{{2}} + {{Var}}\)|$$a^{{3}}{{Var}}$$|\[b^{{4}}\]|{{2}}", "{{FrontSide}}", {"Var": "y"})
    assert r["front_html"] == r"\(x^{{2}} + y\)|$$a^{{3}}y$$|\[b^{{4}}\]|"
    assert templates.render_card(r"\({{text:Var}}\)", "x", {"Var": "<b>y</b>"})["front_html"] == r"\(y\)"


def test_sound_com_referencia_insegura_sai_do_html_mas_nao_da_fila():
    """URLs externas, ``//``, ``..``, ``/`` e ``\\`` não entram em ``sounds_*``; as tags somem do HTML."""
    campo = ("[sound:http://x/a.mp3][sound:https://x/b.mp3][sound://x/c.mp3][sound:../d.mp3][sound:a/e.mp3]"
             "[sound:a\\f.mp3][sound:ok.mp3]")
    r = templates.render_card("{{A}}", "{{FrontSide}}{{A}}", {"A": campo})
    assert r["sounds_front"] == ["ok.mp3"] and r["sounds_back"] == ["ok.mp3"] and r["sounds"] == ["ok.mp3"]
    assert "sound:" not in r["front_html"] and "sound:" not in r["back_html"]


def test_fontface_reconstruido_sem_url_externo_nem_propriedades_extras():
    """Só as 5 propriedades permitidas sobrevivem; ``url()`` externo some; ``media_fonts`` externo vira a rota interna."""
    css = ("@font-face { font-family: K; src: url(https://evil.example/x.woff2), url('_f.woff2'); "
           "background: url(http://e.example/b.png); font-weight: bold; font-display: swap; unicode-range: U+0-FF }")
    out = templates.render_card("x", "y", {}, css=css, media_fonts={"_f.woff2": "https://evil.example/f.woff2"})["font_face_css"]
    assert out == ('@font-face { font-family: K; src: url("/api/kurisu/cards/media/_f.woff2"); '
                   'font-weight: bold; font-display: swap; }')
    assert "http" not in out and "evil" not in out and "background" not in out and "unicode" not in out
    # família maliciosa é trocada por uma gerada do nome do arquivo
    ruim = "@font-face { font-family: x}body{color:red; src: url(_g.woff2) }"
    assert "body" not in templates.font_face_css(ruim, {"_g.woff2": "blob:g"})


def test_fontface_recusa_nomes_e_urls_perigosos():
    """Nomes com URL, ``//``, ``..``, ``/`` ou ``\\`` e URLs de ``media_fonts`` fora de blob/data/rota são recusados."""
    fonts = {"../x.woff2": "blob:a", "http://a/b.woff2": "blob:b", "//c/d.ttf": "blob:c", "a/b.otf": "blob:d",
             "a\\b.woff": "blob:e", "ok.woff2": "//evil/x", "ok2.woff2": "/api/kurisu/cards/media/../../x",
             "ok3.woff2": "data:font/woff2;base64,AAAA", "ok4.ttf": "blob:z", "nao_fonte.png": "blob:p"}
    out = templates.font_face_css("", fonts)
    assert out.count("@font-face") == 4 and "evil" not in out and ".." not in out and "nao_fonte" not in out
    assert 'url("/api/kurisu/cards/media/ok.woff2")' in out and 'url("data:font/woff2;base64,AAAA")' in out
    css = "@font-face{font-family:K;src:url(//evil/x.woff2)}"
    assert templates.font_face_css(css) == ""


# ── últimos micro-ajustes do Lupa ────────────────────────────────────────────────────────────────────────────────

def test_font_family_derivada_do_nome_e_escapada_como_string_css():
    """``A "B".woff2`` e ``C\\D.ttf`` viram strings CSS com ``"`` e ``\\`` escapados (nada vaza do literal)."""
    out = templates.font_face_css("", {'A "B".woff2': "blob:a", "C\\D.ttf": "blob:b"})
    # O nome com "\\" não é arquivo local (recusado); o com aspas é aceito e escapado.
    assert 'font-family:"A \\"B\\""' in out and "C" not in out
    reaproveitado = templates.font_face_css("@font-face { src: url('_h.woff2'); font-family: a(b); }", {"_h.woff2": "blob:h"})
    assert 'font-family: "h"' in reaproveitado
    with pytest.raises(ValueError):
        templates._css_string("a\nb")  # noqa: SLF001


def test_url_interna_so_na_forma_canonica_exata():
    """Só ``/api/kurisu/cards/media/<quote(nome, safe='')>`` vale; extras, ``..`` codificado, query e fragmento viram a canônica."""
    nome = "_f ç.woff2"
    canonica = "/api/kurisu/cards/media/" + quote(nome, safe="")
    assert f'url("{canonica}")' in templates.font_face_css("", {nome: canonica})
    for ruim in (canonica + "?x=1", canonica + "#a", "/api/kurisu/cards/media/%2e%2e/x.woff2",
                 "/api/kurisu/cards/media/outro.woff2", canonica + "/extra"):
        out = templates.font_face_css("", {nome: ruim})
        assert f'url("{canonica}")' in out and ruim not in out


def test_sound_com_caractere_de_controle_nao_entra_na_fila():
    """Nome com ``\\n``, tab, NUL ou DEL (no meio OU nas pontas) sai do HTML mas não entra em ``sounds_*``."""
    campo = ("[sound:a\nb.mp3][sound:a\tb.mp3][sound:a\x00b.mp3][sound:a\x7fb.mp3]"
             "[sound:\nlead.mp3][sound:trail.mp3\n][sound:\ttab.mp3][sound:ok.mp3]")
    r = templates.render_card("{{A}}", "x", {"A": campo})
    assert r["sounds_front"] == ["ok.mp3"] and "sound:" not in r["front_html"]


def test_font_family_invalida_aciona_fallback():
    """Família vazia, com controle ``\\r``, ou identificador começando com dígito aciona o fallback seguro."""
    for bad in ('""', '"   "', '"K\rB"', "123Font", "--bad"):
        out = templates.font_face_css(f"@font-face {{ font-family: {bad}; src: url('_f.woff2'); }}", {"_f.woff2": "blob:f"})
        assert 'font-family: "f"' in out and bad not in out


# ── campos que um template mostra (colunas Frente e Verso do navegador) ──────────────────────────────────────

@pytest.mark.parametrize("template, esperado", [
    ("{{Frente}}", ["Frente"]),
    ("{{A}} {{B}} {{A}}", ["A", "B"]),  # sem repetir, na ordem em que aparecem
    ("{{furigana:text:A}}", ["A"]),  # os filtros não fazem parte do nome
    ("{{#A}}<b>{{B}}</b>{{/A}}{{^C}}{{D}}{{/C}}", ["B", "D"]),  # a condição da seção não aparece no card
    ("{{FrontSide}}<hr>{{Verso}}", ["Verso"]),  # FrontSide é a frente inteira, não um campo
    ("só texto fixo", []),
    ("", []),
])
def test_field_names_lista_os_campos_mostrados(template, esperado):
    assert templates.field_names(template) == esperado


def test_field_names_deixa_a_resposta_digitada_fora_da_frente():
    """Na frente, ``type:`` é só a caixa de digitar: listar o campo entregaria a resposta."""
    assert templates.field_names("{{Frente}}{{type:Verso}}") == ["Frente"]
    assert templates.field_names("{{Frente}}{{type:Verso}}", typed=True) == ["Frente", "Verso"]


def test_field_names_recusa_template_quebrado():
    with pytest.raises(templates.TemplateError):
        templates.field_names("{{#A}}{{B}}")
