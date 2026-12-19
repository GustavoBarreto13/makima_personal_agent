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
