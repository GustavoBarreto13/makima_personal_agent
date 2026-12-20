"""Testes unitários da lógica pura da Maomao (spec 084) — sem banco e sem rede.

Cobre: fase do intestino, contagem de blocos nutridos, anti-fobia alimentar,
volume por garrafa e as guardas de tom (sem culpa, sem streaks).

Como rodar:
    pytest tests/agents/test_maomao_pure.py -v
"""

import pytest

from agents.maomao import models_pure as M


def test_qualquer_porcao_conta_como_bloco_nutrido():
    # Poucas garfadas e resgate contam como sucesso (princípio central da spec).
    assert M.is_nourished("consumido", "poucas_garfadas")
    assert M.is_nourished("resgate", "metade")
    assert M.is_nourished("consumido", None)


def test_pulado_ou_nao_consegui_nao_conta_mas_tambem_nao_gera_alerta():
    assert not M.is_nourished("pulado", None)
    assert not M.is_nourished("consumido", "nao_consegui")
    assert not M.is_nourished("planejado", None)


def test_contagem_nao_repete_bloco_mas_conta_pequenas_doses():
    meals = [
        {"block": "almoco", "status": "consumido", "portion_eaten": "tudo"},
        {"block": "almoco", "status": "consumido", "portion_eaten": "metade"},
        {"block": "pequena_dose", "status": "consumido", "portion_eaten": "poucas_garfadas"},
        {"block": "pequena_dose", "status": "resgate", "portion_eaten": "tudo"},
        {"block": "janta", "status": "pulado", "portion_eaten": None},
    ]
    assert M.count_nourished_blocks(meals) == 3


def test_filtro_por_fase_esconde_pesado_em_dia_sensivel_e_crise():
    assert M.suggestion_filter("estavel")["hide_heavy"] is False
    sensivel = M.suggestion_filter("sensivel")
    assert sensivel["hide_heavy"] and sensivel["highlight_rescue"]
    crise = M.suggestion_filter("crise")
    assert crise["digestibility_any"] == ["segura_crise", "macia"]


def test_estado_invalido_devolve_mensagem_em_portugues():
    with pytest.raises(M.ValidationError) as exc:
        M.validate_gut_state("pessimo")
    assert "Estado do dia" in str(exc.value)


@pytest.mark.parametrize(
    "estado,sono,estresse,cansaco,esperado",
    [
        ("estavel", 3, 1, 1, False),
        ("crise", None, None, None, True),
        ("sensivel", None, None, None, True),
        ("estavel", 1, None, None, True),   # sono ruim
        ("estavel", None, 3, None, True),   # estresse alto
        ("estavel", None, None, 3, True),   # cansaço alto
    ],
)
def test_dia_com_fatores_nao_culpa_comida(estado, sono, estresse, cansaco, esperado):
    assert M.is_confounded_day(estado, sono, estresse, cansaco) is esperado


def test_volume_por_garrafa_e_fracao():
    assert M.bottle_volume(1000, 1, None) == 1000
    assert M.bottle_volume(600, 0.5, None) == 300
    assert M.bottle_volume(None, None, 250) == 250
    assert M.bottle_volume(1000, None, None) == 1000  # quantidade vazia vale 1


def test_volume_invalido():
    with pytest.raises(M.ValidationError):
        M.bottle_volume(None, 1, None)  # sem garrafa nem volume
    with pytest.raises(M.ValidationError):
        M.bottle_volume(1000, 9, None)  # mais de 5 garrafas de uma vez


def test_total_do_dia_e_neutro_sem_meta():
    assert M.format_liters(1600) == "1,6 L"
    assert M.format_liters(450) == "450 ml"
    # O texto do total nunca traz meta, percentual ou comparação.
    assert not M.has_forbidden_copy(M.format_liters(1600))


@pytest.mark.parametrize("texto", [
    "Você adiou 3 vezes", "Sequência de dias perfeita", "Meta não atingida", "Alimento proibido", "streak de 5",
])
def test_guarda_de_tom_pega_culpa_e_sequencias(texto):
    assert M.has_forbidden_copy(texto)


@pytest.mark.parametrize("texto", [
    "Anotado. Cada pedacinho conta como cuidado.",
    "Anotado, obrigada por avisar. Isso entra no quadro do dia, sem culpar nenhuma comida.",
    "Peso anotado para levar à consulta.",
])
def test_mensagens_das_tools_passam_na_guarda_de_tom(texto):
    # Copia as mensagens fixas de tools.py: se alguém piorar o tom, este teste quebra.
    assert not M.has_forbidden_copy(texto)


def test_chips_desconhecidos_sao_ignorados_e_sem_repeticao():
    assert M.clean_chips(["Tranquilo", "tranquilo", "inventado", "enjoado"]) == ["tranquilo", "enjoado"]


def test_data_vazia_vira_hoje_e_invalida_da_erro():
    assert M.parse_day("") == M.today_local()
    with pytest.raises(M.ValidationError):
        M.parse_day("18/12/2026")


def test_lembrete_de_suplemento_so_dentro_da_janela_e_sem_repetir():
    from datetime import datetime, time

    sups = [{"id": 1, "reminder_time": time(9, 0)}, {"id": 2, "reminder_time": None},
            {"id": 3, "reminder_time": time(9, 0)}, {"id": 4, "reminder_time": time(12, 0)}]
    agora = datetime(2026, 12, 18, 9, 5, tzinfo=M.TZ)
    # 1: na janela; 2: sem horário; 3: já tomado; 4: ainda não chegou a hora.
    ids = [s["id"] for s in M.due_supplement_reminders(agora, sups, taken_ids={3}, reminded_ids=set())]
    assert ids == [1]
    # Já lembrado hoje: não repete.
    assert M.due_supplement_reminders(agora, sups, {3}, {1}) == []
    # Passou da janela de 15 min: não existe lembrete de "atraso".
    tarde = datetime(2026, 12, 18, 9, 40, tzinfo=M.TZ)
    assert M.due_supplement_reminders(tarde, sups, {3}, set()) == []


def test_texto_do_lembrete_e_acolhedor():
    assert not M.has_forbidden_copy(M.reminder_text("Vitamina D", "1 cápsula"))


def test_vision_normaliza_resposta_do_modelo():
    from agents.maomao import attachments, vision

    out = vision.normalize({"foods": ["Arroz", " "], "nutrient_groups": ["x", "proteina"], "confidence": "??"})
    assert out["foods"] == ["Arroz"] and out["nutrient_groups"] == ["proteina"] and out["confidence"] == "baixa"
    assert attachments.sniff(b"\xff\xd8\xff\xe0" + b"0" * 20) == "image/jpeg"
    assert attachments.sniff(b"GIF89a" + b"0" * 20) is None  # só fotos, sem GIF/PDF


def test_bloco_pelo_horario():
    assert [M.block_for_hour(h) for h in (8, 13, 16, 21)] == ["cafe_manha", "almoco", "cafe_tarde", "janta"]


# ─────────────────────────────────────────────────────────────────────────────
# FATIA 2: receitas, freezer, compras e importação
# ─────────────────────────────────────────────────────────────────────────────


def test_tags_de_digestibilidade_seguem_a_spec():
    assert M.DIGESTIBILITY_TAGS == ("segura_crise", "macia", "alta_densidade", "dias_estaveis")
    # Tags fora da lista (inclusive rótulos punitivos antigos) são descartadas; repetidas somem.
    assert M.clean_tags(["macia", "gordurosa", "dias_estaveis", "macia", "fibrosa"]) == ["macia", "dias_estaveis"]


def test_validate_scale_da_fatia_1_continua_intacta():
    # Regressão: a escala do Modo Cozinha tem outro nome e não pode sobrescrever esta.
    assert M.validate_scale(2, 1, 3, "Sono") == 2
    assert M.validate_cook_scale(None) == 1.0
    assert M.validate_cook_scale(0.5) == 0.5
    with pytest.raises(M.ValidationError):
        M.validate_cook_scale(3)


def test_validacoes_de_receita():
    assert M.validate_recipe_category("resgate") == "resgate"
    with pytest.raises(M.ValidationError):
        M.validate_recipe_category("sobremesa")
    assert M.validate_prep_energy("") == "rapida"
    assert M.validate_thaw(None) == "nao_testado"
    with pytest.raises(M.ValidationError):
        M.validate_prep_energy("heroica")


def test_recipe_matches_gut_state():
    resgate = {"category": "resgate", "digestibility_tags": []}
    macia = {"category": "proteina", "digestibility_tags": ["macia"]}
    densa = {"category": "proteina", "digestibility_tags": ["alta_densidade"]}
    estavel_only = {"category": "legume_complemento", "digestibility_tags": ["dias_estaveis"], "is_safe_food": True}
    comum = {"category": "prato_completo", "digestibility_tags": []}
    safe = {"category": "carboidrato", "digestibility_tags": [], "is_safe_food": True}
    # Estável aceita tudo.
    assert all(M.recipe_matches_gut_state(r, "estavel") for r in (resgate, macia, densa, estavel_only, comum))
    # Sensível: resgate, tags suaves ou Comida Segura sem dias_estaveis.
    assert [M.recipe_matches_gut_state(r, "sensivel") for r in (resgate, macia, densa, estavel_only, comum, safe)] == \
        [True, True, True, False, False, True]
    # Crise: só resgate ou segura_crise/macia.
    assert [M.recipe_matches_gut_state(r, "crise") for r in (resgate, macia, densa, safe)] == [True, True, False, False]
    with pytest.raises(M.ValidationError):
        M.recipe_matches_gut_state(macia, "pessimo")


def test_ingredientes_e_escala():
    items = M.clean_ingredients([{"name": " Arroz, branco ", "qty": "2", "unit": "xíc"}, {"name": ""}, {"name": "Sal", "qty": 0}])
    assert items == [{"name": "Arroz  branco", "qty": 2.0, "unit": "xíc"}, {"name": "Sal", "qty": None, "unit": ""}]
    assert M.scale_ingredients(items, 2)[0]["qty"] == 4.0
    assert M.scale_ingredients(items, 0.5)[1]["qty"] is None


def test_consolidacao_soma_sem_duplicar_e_respeita_ja_tenho():
    arroz = [{"name": "Arroz", "qty": 1, "unit": "kg"}, {"name": "Sal", "qty": None, "unit": ""}]
    batches = [(arroz, 2, "A"), (arroz, 1, "B"), ([{"name": "arroz", "qty": 100, "unit": "g"}], 1, "C")]
    out = M.consolidate_shopping(batches, have_at_home=["  SAL "])
    # Mesmo nome e unidade somam; unidade diferente fica em linha própria; "Sal" saiu.
    assert sorted((i["name"].lower(), i["qty"], i["unit"]) for i in out) == [("arroz", 3.0, "kg"), ("arroz", 100.0, "g")]
    assert all("sal" not in i["name"].lower() for i in out)
    assert next(i for i in out if i["unit"] == "kg")["source_recipes"] == ["A", "B"]


def test_linha_da_nami_nao_tem_virgula():
    assert M.shopping_line({"name": "Arroz, integral", "qty": 2, "unit": "kg"}) == "Arroz  integral 2kg"
    assert M.shopping_line({"name": "Cenoura", "qty": 3, "unit": "unidade"}) == "Cenoura 3 unidade"
    assert "," not in M.shopping_line({"name": "a,b", "qty": None})


def test_alerta_de_comida_segura_soma_lotes_e_tem_tom_gentil():
    stock = [
        {"recipe_id": 1, "name": "Caldo", "is_safe_food": True, "portions_available": 1, "low_threshold": 2},
        {"recipe_id": 1, "name": "Caldo", "is_safe_food": True, "portions_available": 1, "low_threshold": 2},
        {"recipe_id": 2, "name": "Purê", "is_safe_food": True, "portions_available": 0, "low_threshold": 2},
        {"recipe_id": 3, "name": "Farofa", "is_safe_food": False, "portions_available": 0, "low_threshold": 2},
        {"recipe_id": 4, "name": "Arroz", "is_safe_food": True, "portions_available": 9, "low_threshold": 2},
    ]
    alerts = M.low_safe_alerts(stock)
    assert [(a["recipe_id"], a["portions"]) for a in alerts] == [(2, 0), (1, 2)]  # só seguras no limite
    assert all(not M.has_forbidden_copy(a["message"]) for a in alerts)
    assert "acabou" in alerts[0]["message"]
    one = M.low_safe_alerts([{"recipe_id": 5, "name": "X", "is_safe_food": True, "portions_available": 1, "low_threshold": 2}])
    assert "só uma porção" in one[0]["message"]


def test_baixa_do_freezer_tem_piso_zero():
    assert M.apply_freezer_delta(1, -3) == 0
    assert M.apply_freezer_delta(2, 4) == 6


def test_ids_de_receita_sao_limpos():
    assert M.clean_recipe_ids([3, "4", 0, "x", -1, 3, None]) == [3, 4, 3]
    assert M.clean_recipe_ids(None) == []
    assert len(M.clean_recipe_ids(range(1, 50))) == 10


def test_base_da_nutricionista_e_valida_e_cobre_o_resgate():
    from agents.maomao.seed_data import NUTRITIONIST_BASE_RECIPES as BASE

    names = [r["name"].lower() for r in BASE]
    assert len(names) == len(set(names))  # sem nome repetido (seed idempotente depende disso)
    for r in BASE:
        M.validate_recipe_category(r["category"])
        M.validate_prep_energy(r["prep_energy"])
        M.validate_thaw(r["thaw_acceptance"])
        assert M.clean_tags(r["digestibility_tags"]) == r["digestibility_tags"], r["name"]
        assert M.clean_ingredients(r["ingredients"]), r["name"]
        assert not M.has_forbidden_copy(" ".join(r["steps"]) + r["sensitive_adaptation"])
    rescue = [r for r in BASE if r["category"] == "resgate"]
    assert 4 <= len(rescue) <= 5
    assert all(r["prep_energy"] == "zero_esforco" and r["is_safe_food"] and r["is_lifesaver_kit"] for r in rescue)
    assert {r["category"] for r in BASE} == set(M.RECIPE_CATEGORIES) - {"prato_completo"}


def test_importacao_rejeita_links_e_texto_vazio(monkeypatch):
    from agents.maomao import recipe_import as RI

    monkeypatch.setenv("GEMINI_API_KEY", "x")
    for texto in ("", "   ", "https://site.com/receita", "HTTP://x.com"):
        with pytest.raises(RI.RecipeImportError):
            RI.import_recipe_text(texto)


def test_rascunho_importado_deixa_campos_sensoriais_para_revisao():
    from agents.maomao import recipe_import as RI

    draft = RI.normalize_draft({
        "name": " Arroz ", "category": "inventada", "servings_base": -2,
        "ingredients": [{"name": "Arroz", "qty": 1, "unit": "xíc"}, {"name": ""}],
        "steps": ["Cozinhar", " "], "flavor_pref": "adoro", "digestibility_tags": ["macia"]})
    assert draft["name"] == "Arroz" and draft["category"] == "prato_completo" and draft["servings_base"] == 1.0
    assert draft["steps"] == ["Cozinhar"] and len(draft["ingredients"]) == 1
    # A IA nunca decide sabor, textura nem digestibilidade.
    assert draft["flavor_pref"] == "" and draft["digestibility_tags"] == [] and draft["thaw_acceptance"] == "nao_testado"


def test_ponte_da_nami_rejeita_lista_vazia():
    from agents.maomao import bridges

    res = bridges.send_shopping_to_nami([])
    assert res["status"] == "error" and "itens" in res["message"]


# ─────────────────────────────────────────────────────────────────────────────
# FATIA 3: apoio psicogastro, estatísticas gentis e relatório de consulta
# ─────────────────────────────────────────────────────────────────────────────

_RESGATES = [{"id": 1, "name": "Caldo"}, {"id": 2, "name": "Purê"}, {"id": 3, "name": "Banana"}]


@pytest.mark.parametrize("situacao", M.DIFFICULT_SITUATIONS)
def test_apoio_dificil_sempre_traz_respiracao_3_colheradas_e_ate_2_resgates(situacao):
    out = M.build_difficult_meal_support("crise", situacao, _RESGATES)
    assert out["breathing_steps"] and out["breathing_total_seconds"] == 60
    assert "3 colheradas" in out["three_bites_prompt"]
    assert len(out["rescue_options"]) == 2
    assert not M.has_forbidden_copy(str(out))


def test_apoio_dificil_plano_de_24h_so_nas_situacoes_de_mal_estar():
    assert "recovery_24h" not in M.build_difficult_meal_support("estavel", "bloqueio", [])
    for situacao in ("comi_algo_que_fez_mal", "nao_consegui_comer"):
        out = M.build_difficult_meal_support("sensivel", situacao, [])
        assert out["welcome_message"] and out["recovery_24h"]


def test_apoio_dificil_catalogo_vazio_usa_reservas_acolhedoras():
    out = M.build_difficult_meal_support("", "bloqueio", [])
    assert len(out["rescue_options"]) == 2 and all(o["name"] for o in out["rescue_options"])


def test_apoio_dificil_situacao_invalida_da_erro_em_portugues():
    with pytest.raises(M.ValidationError):
        M.build_difficult_meal_support("estavel", "xyz", [])


def test_top_safe_foods_conta_caiu_bem_e_ignora_dor():
    meals = [
        {"title": "Arroz", "status": "consumido", "portion_eaten": "tudo", "digestive_feedback": "caiu_bem"},
        {"title": "arroz", "status": "consumido", "portion_eaten": "metade"},
        {"title": "Sopa", "status": "consumido", "portion_eaten": "tudo", "digestive_feedback": "dor"},
        {"title": "Caldo", "status": "pulado"},
    ]
    top = M.compute_top_safe_foods(meals)
    assert [t["title"] for t in top] == ["Arroz"] and top[0]["times"] == 2
    assert top[0]["confirmed_count"] == 1 and top[0]["consumed_count"] == 1


def test_termometro_gentil_sem_percentual_nem_sequencia():
    out = M.compute_gentle_thermometer([{"blocks_nourished": 3}, {"blocks_nourished": 0}, {"blocks_nourished": 1}])
    assert out["days_with_care"] == 2 and out["blocks_nourished"] == 4
    assert "%" not in out["message"] and not M.has_forbidden_copy(out["message"])
    assert "Ainda não" in M.compute_gentle_thermometer([])["message"]


def test_janelas_de_apetite_usam_hora_local_de_sao_paulo():
    meals = [
        # 11:30 UTC = 08:30 em São Paulo -> Manhã
        {"status": "consumido", "portion_eaten": "tudo", "eaten_at": "2026-12-18T11:30:00+00:00"},
        {"status": "consumido", "portion_eaten": "tudo", "block": "almoco"},          # sem hora: pelo bloco
        {"status": "resgate", "portion_eaten": "poucas_garfadas", "eaten_at": "2026-12-18T23:30:00+00:00"},  # 20:30
        {"status": "pulado", "block": "janta"},
    ]
    counts = {w["window"]: w["count"] for w in M.compute_appetite_windows(meals)}
    assert counts == {"Manhã": 1, "Almoço": 1, "Tarde": 0, "Noite": 1}


def test_linha_do_tempo_marca_dia_confuso_e_nunca_culpa_alimento():
    days = ["2026-12-17", "2026-12-18"]
    states = {"2026-12-17": {"gut_state": "crise", "stress_level": 3}, "2026-12-18": {"gut_state": "estavel"}}
    meals = {"2026-12-17": [{"block": "almoco", "status": "consumido", "portion_eaten": "metade", "title": "Feijão"}]}
    symptoms = {d: [{"gases": 2, "distensao": 1, "dor": 0}] for d in days}
    violet = {"2026-12-17": [{"name": "Ansiedade", "intensity": 8}]}
    t17, t18 = M.build_multifactor_timeline(days, states, meals, symptoms, violet)
    assert t17["confounded"] is True and t18["confounded"] is False
    assert t17["blocks_nourished"] == 1 and t17["violet_emotions"] == ["Ansiedade"]
    for t in (t17, t18):
        assert "Feijão" not in t["note"] and not M.has_forbidden_copy(t["note"])
    assert "outros fatores" in t17["note"]


def test_resumo_de_suplementos_e_descritivo_sem_percentual_nem_sequencia():
    text = M.format_supplement_summary(12, 30, 2)
    assert text == "Suplementos registrados em 12 dos últimos 30 dias."
    assert "%" not in text and not M.has_forbidden_copy(text)
    assert M.format_supplement_summary(0, 30, 0) == "Nenhum suplemento ativo no momento."


def _dados_relatorio(com_peso=True):
    dias = ["2026-12-17", "2026-12-18"]
    linha = M.build_multifactor_timeline(
        dias, {"2026-12-17": {"gut_state": "crise", "sleep_quality": 1}}, {}, {"2026-12-17": [{"gases": 2}]}, {})
    return {
        "start": "2026-11-19", "end": "2026-12-18", "days": 30,
        "gut_phases": {"estavel": 20, "sensivel": 6, "crise": 2, "sem_registro": 2},
        "gentle_thermometer": M.compute_gentle_thermometer([{"blocks_nourished": 2}]),
        "appetite_windows": M.compute_appetite_windows([]),
        "symptom_summary": {"records": 3, "days_with_symptoms": 2, "confounded_days": 1,
                            "peaks": {"gases": 2, "distensao": 1, "dor": 0}},
        "multifactor_timeline": linha,
        "hydration_daily_ml": [{"day": "2026-12-17", "total_ml": 1500}],
        "weight_series": [{"day": "2026-12-10", "weight_kg": 70.5}] if com_peso else [],
        "top_safe_foods": [{"title": "Arroz", "times": 4, "confirmed_count": 2, "consumed_count": 2}],
        "supplement_summary": M.format_supplement_summary(12, 30, 2),
        "experiments": [{"title": "Café da manhã leve", "status": "completed", "verdict": "persist",
                         "review": "Ajudou no apetite"}],
    }


def test_relatorio_de_consulta_tem_todas_as_secoes_e_nenhuma_copy_proibida():
    md = M.render_consultation_report_markdown(_dados_relatorio())
    for secao in ("Fases do intestino", "Termômetro Gentil", "Janela de apetite", "Sintomas", "outros fatores",
                  "Hidratação", "## Peso", "Top Safe Foods", "Suplementação", "Experimentos semanais"):
        assert secao in md, secao
    assert not M.has_forbidden_copy(md)
    assert "%" not in md and "não atribui sintomas a alimentos isolados" in md


def test_relatorio_sem_peso_omite_a_secao():
    assert "## Peso" not in M.render_consultation_report_markdown(_dados_relatorio(com_peso=False))


def test_top_safe_foods_exclui_desconforto_e_separa_confirmado_de_sem_avaliacao():
    meals = [
        {"title": "Sopa", "status": "consumido", "portion_eaten": "tudo", "digestive_feedback": "desconforto_leve"},
        {"title": "Purê", "status": "consumido", "portion_eaten": "tudo"},
        {"title": "Caldo", "status": "consumido", "portion_eaten": "metade", "digestive_feedback": "caiu_bem"},
    ]
    top = M.compute_top_safe_foods(meals)
    assert [t["title"] for t in top] == ["Caldo", "Purê"]
    assert top[0]["confirmed_count"] == 1 and top[1]["confirmed_count"] == 0 and top[1]["consumed_count"] == 1


def test_linha_do_tempo_nao_presume_fase_e_guarda_frequencia_consistencia_e_violet():
    sintomas = {"2026-12-18": [{"gases": 1, "frequencia": 4, "consistencia": "liquida"}]}
    violet = {"2026-12-18": [{"name": "Ansiedade", "intensity": 8}]}
    [dia] = M.build_multifactor_timeline(["2026-12-18"], {}, {}, sintomas, violet)
    assert dia["gut_state"] is None and dia["frequencia_max"] == 4 and dia["consistencias"] == ["liquida"]
    assert dia["violet"] == [{"name": "Ansiedade", "intensity": 8}]
    md = M.render_consultation_report_markdown({"start": "2026-12-18", "end": "2026-12-18", "days": 1,
                                                "multifactor_timeline": [{**dia, "sleep_quality": 2, "stress_level": 2}]})
    for trecho in ("fase não registrada", "sono ok", "estresse médio", "4x ao banheiro", "consistência liquida", "Ansiedade (8)"):
        assert trecho in md, trecho
    assert not M.has_forbidden_copy(md)
