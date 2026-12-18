"""Testes do motor de agenda do digest organizador (spec 088, Fase 1) — puro, sem banco.

Cobrem: janelas de trabalho e de tempo livre (dia útil, fim de semana, almoço, compromissos) e o
planejamento do dia (máx. 3 prioridades, começar leve, baixa energia, vencidas só como proposta,
tarefas de IA à parte e nenhum texto de cobrança).

Como rodar:
    pytest tests/agents/test_kaguya_agenda_engine.py -v
"""

from datetime import date

from agents.kaguya import agenda_engine as E

# Dia útil: trabalho 10h–19h, almoço 12h–14h (não livre), acordado 7h–23h.
DIA_UTIL = {"work": (600, 1140), "lunch": (720, 840), "lunch_is_free": False, "awake": (420, 1380)}
# Fim de semana: sem expediente.
FIM_DE_SEMANA = {"work": None, "lunch": None, "lunch_is_free": False, "awake": (420, 1380)}
HOJE = date(2026, 12, 17)


def _t(i, **kw):
    """Montar uma tarefa de teste com valores padrão."""
    base = {"id": i, "title": f"t{i}", "priority": 0, "due_date": None, "deadline": None, "effort": 2,
            "executor": "me", "espaco": "personal", "gtd_status": None, "my_day_date": None}
    base.update(kw)
    return base


# ── janelas ────────────────────────────────────────────────────────────────
def test_dia_util_separa_trabalho_e_livre_sem_o_almoco():
    """No dia útil o trabalho é o expediente sem o almoço, e o livre é antes e depois do expediente."""
    j = E.janelas_do_dia(DIA_UTIL)
    assert j["work"] == [(600, 720), (840, 1140)]
    assert j["livre"] == [(420, 600), (1140, 1380)]


def test_almoco_livre_volta_para_o_tempo_livre():
    """Se o almoço é livre, ele aparece nas janelas livres e o trabalho continua inteiro."""
    j = E.janelas_do_dia({**DIA_UTIL, "lunch_is_free": True})
    assert (720, 840) in j["livre"]
    assert j["work"] == [(600, 1140)]


def test_fim_de_semana_nao_tem_janela_de_trabalho():
    """Sem expediente, tudo é tempo livre."""
    j = E.janelas_do_dia(FIM_DE_SEMANA)
    assert j["work"] == [] and j["livre"] == [(420, 1380)]


def test_compromisso_tira_tempo_e_bloco_pequeno_some():
    """Um compromisso desconta da janela onde cai; sobras menores que 15 min são descartadas."""
    j = E.janelas_do_dia(DIA_UTIL, eventos=[(900, 1140)])
    assert j["work"] == [(600, 720), (840, 900)]
    j2 = E.janelas_do_dia(DIA_UTIL, eventos=[(1140, 1370)])
    assert j2["livre"] == [(420, 600)]          # sobraram só 10 min à noite


def test_formatar_janelas():
    """As janelas viram texto curto para o Hermes."""
    assert E.formatar_janelas({"work": [(600, 720)], "livre": []}) == {"work": ["10:00-12:00"], "livre": []}


# ── planejamento ───────────────────────────────────────────────────────────
def test_no_maximo_tres_prioridades_no_dia_todo():
    """Mesmo com muitas tarefas para hoje, só 3 entram, e o resto conta como de fora."""
    tarefas = [_t(i, due_date="2026-12-17", effort=1) for i in range(1, 8)]
    p = E.planejar_dia(tarefas, E.janelas_do_dia(FIM_DE_SEMANA), HOJE)
    assert len(p["prioridades"]) == 3
    assert p["ficou_de_fora"]["total"] == 4


def test_comeca_pelo_mais_leve():
    """A ordem final começa pela tarefa de menor esforço (nada de comer o sapo primeiro)."""
    tarefas = [_t(1, due_date="2026-12-17", effort=3, priority=3), _t(2, due_date="2026-12-17", effort=1)]
    p = E.planejar_dia(tarefas, E.janelas_do_dia(FIM_DE_SEMANA), HOJE)
    assert [x["id"] for x in p["prioridades"]] == [2, 1]


def test_trabalho_so_em_janela_de_trabalho():
    """Tarefa de trabalho num fim de semana fica de fora, com o motivo certo; a pessoal entra."""
    tarefas = [_t(1, espaco="work", due_date="2026-12-17"), _t(2, due_date="2026-12-17")]
    p = E.planejar_dia(tarefas, E.janelas_do_dia(FIM_DE_SEMANA), HOJE)
    assert [x["id"] for x in p["prioridades"]] == [2]
    assert p["ficou_de_fora"]["motivos"] == {"trabalho só em dia útil": 1}


def test_dia_util_encaixa_trabalho_e_pessoal_cada_um_na_sua_janela():
    """No dia útil o item de trabalho cai na janela work e o pessoal na janela livre."""
    tarefas = [_t(1, espaco="work", due_date="2026-12-17"), _t(2, due_date="2026-12-17")]
    p = E.planejar_dia(tarefas, E.janelas_do_dia(DIA_UTIL), HOJE)
    assert {x["id"]: x["janela"] for x in p["prioridades"]} == {1: "work", 2: "livre"}


def test_baixa_energia_so_rapidas_e_no_maximo_duas():
    """No dia de baixa energia: só esforço 1, e nunca mais de 2 itens."""
    tarefas = [_t(i, effort=1, due_date="2026-12-17") for i in (1, 2, 3)] + [_t(9, effort=3, due_date="2026-12-17")]
    p = E.planejar_dia(tarefas, E.janelas_do_dia(FIM_DE_SEMANA), HOJE, baixa_energia=True)
    assert p["modo"] == "baixa_energia"
    assert len(p["prioridades"]) == 2 and all(x["esforco"] == 1 for x in p["prioridades"])


def test_vencida_nunca_entra_sozinha_vira_proposta():
    """Tarefa vencida só aparece como proposta de reagendar, nunca nas prioridades."""
    tarefas = [_t(1, due_date="2026-12-01", priority=3), _t(2, due_date="2026-12-17")]
    p = E.planejar_dia(tarefas, E.janelas_do_dia(FIM_DE_SEMANA), HOJE)
    assert [x["id"] for x in p["prioridades"]] == [2]
    assert [x["id"] for x in p["reagendar_proposta"]] == [1]
    assert p["reagendar_total"] == 1


def test_prazo_vale_mais_que_a_data_planejada_para_atrasada():
    """Planejada no passado mas com prazo no futuro NÃO está atrasada."""
    t = _t(1, due_date="2026-12-10", deadline="2026-12-20")
    p = E.planejar_dia([t], E.janelas_do_dia(FIM_DE_SEMANA), HOJE)
    assert p["reagendar_proposta"] == [] and p["prioridades"]


def test_tarefa_de_ia_fica_a_parte():
    """Quem faz = IA não disputa as prioridades nem a capacidade: vai para 'a IA pode adiantar'."""
    tarefas = [_t(1, executor="ai", due_date="2026-12-17"), _t(2, executor="ai_me", due_date="2026-12-17")]
    p = E.planejar_dia(tarefas, E.janelas_do_dia(FIM_DE_SEMANA), HOJE)
    assert [x["id"] for x in p["ia_pode_adiantar"]] == [1]
    assert [x["id"] for x in p["prioridades"]] == [2]     # 'ai_me' continua sendo do usuário


def test_nao_cabe_na_janela():
    """Tarefa de alta energia que não cabe na janela livre fica de fora por esse motivo."""
    j = {"work": [], "livre": [(1140, 1170)]}      # 30 min livres
    p = E.planejar_dia([_t(1, effort=3, due_date="2026-12-17")], j, HOJE)
    assert p["prioridades"] == [] and p["ficou_de_fora"]["motivos"] == {"não coube na janela": 1}


def test_resultado_estavel_e_sem_texto_de_cobranca():
    """Mesmo input, mesmo resultado; e nenhum texto gerado cobra ou conta adiamentos."""
    tarefas = [_t(i, due_date="2026-12-17", effort=1) for i in range(1, 5)] + [_t(9, due_date="2026-12-01")]
    j = E.janelas_do_dia(DIA_UTIL)
    a, b = E.planejar_dia(tarefas, j, HOJE), E.planejar_dia(tarefas, j, HOJE)
    assert a == b
    texto = str(a).lower()
    for proibido in ("adiou", "atrasou", "você deveria", "streak", "sequência", "cobr"):
        assert proibido not in texto


def test_minutos_estimados_por_esforco_e_executor():
    """T018: duração manda; sem ela o esforço dá o valor de reserva; a IA sozinha não ocupa o usuário."""
    from agents.kaguya.capacity import estimativa_da_tarefa, minutos_estimados
    assert minutos_estimados(45, 1) == 45
    assert [minutos_estimados(None, e) for e in (1, 2, 3)] == [15, 30, 60]
    assert minutos_estimados(None, None) is None          # não inventa
    assert minutos_estimados(60, 3, "ai") is None          # IA sozinha
    assert minutos_estimados(None, 3, "ai_me") == 60       # IA e eu: ainda pede tempo do usuário
    assert estimativa_da_tarefa({"effort": 2}) == 30
