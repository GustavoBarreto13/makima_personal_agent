"""Testes de integração das tools da Maomao (spec 084) — contra um PostgreSQL de verdade.

Cobre a Fatia 1: estado do dia, refeições (porção sem culpa), sintomas independentes,
suplementos sem streaks, hidratação por garrafa e peso, e o contrato da API web.

Como rodar (o banco temporário é criado e apagado pelo próprio teste):
    export DATABASE_URL="postgresql://postgres:t@127.0.0.1:55432/t"
    pytest tests/agents/test_maomao_tools.py -v

Sem DATABASE_URL o módulo inteiro é pulado.
"""

import os

import pytest

if not os.environ.get("DATABASE_URL"):
    pytest.skip("DATABASE_URL não definida — testes de integração da Maomao pulados.", allow_module_level=True)

from agents.maomao import models_pure as M  # noqa: E402
from agents.maomao import schema as S  # noqa: E402
from agents.maomao import tools as T  # noqa: E402
from tests.agents.db_testing import banco_temporario  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def banco():
    """Banco descartável com o schema da Maomao; ``DATABASE_URL`` aponta para ele durante o módulo."""
    with banco_temporario("maomao_pytest", ["agents/maomao/schema_pg.sql"]):
        S.reset_for_tests()
        yield


def test_estado_do_dia_e_filtro_de_sugestoes():
    res = T.set_daily_state("sensivel", sleep_quality=1, day="2026-12-18")
    assert res["status"] == "ok"
    assert res["suggestions"]["hide_heavy"] is True
    # Atualizar o estado sem repetir o sono mantém o valor anterior.
    T.set_daily_state("crise", day="2026-12-18")
    overview = T.get_day_overview("2026-12-18")
    assert overview["daily_state"]["gut_state"] == "crise"
    assert overview["daily_state"]["sleep_quality"] == 1


def test_estado_invalido_devolve_erro_em_portugues():
    res = T.set_daily_state("pessimo")
    assert res["status"] == "error" and "Estado do dia" in res["message"]


def test_poucas_garfadas_contam_como_bloco_nutrido_sem_alerta():
    T.log_meal("almoco", "Caldo", portion_eaten="poucas_garfadas", day="2026-12-10")
    T.log_meal("janta", "Nada hoje", portion_eaten="", status="pulado", day="2026-12-10")
    overview = T.get_day_overview("2026-12-10")
    assert overview["blocks_nourished"] == 1
    assert not M.has_forbidden_copy(T.log_meal("cafe_manha", "Pão", day="2026-12-10")["message"])


def test_retorno_digestivo_e_soft_delete():
    meal = T.log_meal("janta", "Arroz", day="2026-12-11")["meal"]
    assert T.set_meal_digestive_feedback(meal["id"], "caiu_bem")["meal"]["digestive_feedback"] == "caiu_bem"
    assert T.set_meal_digestive_feedback(meal["id"], "proibido")["status"] == "error"
    assert T.delete_meal(meal["id"])["status"] == "ok"
    assert T.get_day_overview("2026-12-11")["meals"] == []


def test_sintoma_avulso_nao_exige_refeicao():
    res = T.log_symptom(gases=1, distensao=2, day="2026-12-12", source="webapp")
    assert res["status"] == "ok" and not M.has_forbidden_copy(res["message"])
    assert T.log_symptom()["status"] == "error"  # precisa de pelo menos uma informação
    assert T.log_symptom(dor=9)["status"] == "error"
    assert len(T.get_day_overview("2026-12-12")["symptoms"]) == 1


def test_contexto_da_violet_ausente_nao_quebra_o_dia():
    # O banco temporário não tem as tabelas da Violet: a ponte deve virar "sem dados".
    ctx = T.get_day_overview("2026-12-12")["violet_context"]
    assert ctx == {"available": False, "emotions": []}


def test_suplemento_toggle_idempotente_sem_streak():
    sup = T.create_supplement("Vitamina D", dose_note="1 cápsula", reminder_time="09:00")["supplement"]
    assert T.toggle_supplement(sup["id"], "2026-12-13")["taken"] is True
    assert T.toggle_supplement(sup["id"], "2026-12-13")["taken"] is False  # desmarcar não registra falha
    assert T.log_supplement_by_name("vit d", "2026-12-13")["taken"] is True
    assert T.log_supplement_by_name("vit d", "2026-12-13")["taken"] is True  # marcar duas vezes não duplica
    assert T.list_supplements("2026-12-13")["supplements"][0]["taken"] is True
    assert T.unlog_supplement_by_name("vitamina", "2026-12-13")["taken"] is False
    assert T.log_supplement_by_name("inexistente")["status"] == "error"
    assert T.create_supplement("X", reminder_time="25:99")["status"] == "error"


def test_hidratacao_por_garrafa_sem_meta():
    grande = T.create_bottle(1000, "Grande")["bottle"]
    T.create_bottle(600, "Pequena")
    assert T.create_bottle(10)["status"] == "error"

    T.log_hydration(bottle_id=grande["id"], quantity=1, day="2026-12-14")
    T.log_hydration(bottle="600", quantity=0.5, day="2026-12-14")  # meia garrafa de 600 ml
    res = T.log_hydration(volume_ml=250, kind="caldo", day="2026-12-14")  # volume livre
    assert res["day_total_ml"] == 1550
    assert "meta" not in res["day_label"].lower()

    # Editar a garrafa depois não muda o histórico (o volume fica gravado no registro).
    T.update_bottle(grande["id"], volume_ml=900)
    assert T.get_day_overview("2026-12-14")["hydration_total_ml"] == 1550

    # Desfazer um registro recalcula o total.
    assert T.delete_hydration(res["log"]["id"])["day_total_ml"] == 1300
    assert T.log_hydration(bottle="zzz")["status"] == "error"
    assert T.log_hydration()["status"] == "error"  # sem garrafa nem volume


def test_peso_avulso():
    res = T.log_weight(52.3, day="2026-12-15")
    assert res["status"] == "ok" and res["weight"]["weight_kg"] == 52.3
    assert T.log_weight(5)["status"] == "error"
    assert T.delete_weight(res["weight"]["id"])["status"] == "ok"


def test_semana_traz_sete_dias():
    week = T.get_week_plan("2026-12-10")
    assert len(week["days"]) == 7 and week["days"][0]["day"] == "2026-12-10"


def test_api_web_exige_login_e_traduz_erro_em_400():
    from fastapi.testclient import TestClient

    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    # Sem sessão, qualquer rota da Maomao responde 401/403 (dado de saúde nunca é público).
    cliente = TestClient(app)
    assert cliente.get("/api/maomao/day").status_code in (401, 403)

    # Com o login simulado, erro de validação vira 400 com mensagem em português.
    app.dependency_overrides[require_user] = lambda: {"user": "teste"}
    try:
        assert cliente.put("/api/maomao/day/state", json={"gut_state": "x"}).status_code == 400
        ok = cliente.post("/api/maomao/meals", json={"block": "almoco", "portion_eaten": "metade"})
        assert ok.status_code == 200 and ok.json()["meal"]["source"] == "webapp"
        assert cliente.get("/api/maomao/day").status_code == 200
    finally:
        app.dependency_overrides.pop(require_user, None)


def test_job_de_lembrete_envia_uma_vez_e_respeita_tomei(monkeypatch):
    from datetime import datetime

    from agents.maomao import reminders

    enviados = []
    # Troca o envio real de push por uma lista, só para contar o que sairia.
    import scheduler.notify_channels as nc
    monkeypatch.setattr(nc, "send_notification", lambda msg, **kw: enviados.append(msg) or True)

    ferro = T.create_supplement("Ferro", reminder_time="08:00")["supplement"]
    b12 = T.create_supplement("B12", reminder_time="08:00")["supplement"]
    T.toggle_supplement(b12["id"], "2026-12-20")  # B12 já tomado: não lembra
    agora = datetime(2026, 12, 20, 8, 3, tzinfo=M.TZ)

    assert reminders.run(agora)["enviados"] == 1
    assert reminders.run(agora)["enviados"] == 0  # segunda rodada no mesmo minuto não repete
    assert len(enviados) == 1 and "Ferro" in enviados[0] and ferro["id"]


_PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def test_foto_do_prato_guarda_le_e_registra(monkeypatch):
    from agents.maomao import attachments, vision

    enviados = {}

    class _Blob:
        def __init__(self, path):
            self.path = path

        def upload_from_string(self, data, content_type=None):
            enviados[self.path] = data

        def download_as_bytes(self):
            return enviados[self.path]

    class _Bucket:
        def blob(self, path):
            return _Blob(path)

    # Troca o GCS e o Gemini por versões falsas: o teste não encosta em rede nenhuma.
    monkeypatch.setattr(attachments, "_bucket", lambda: _Bucket())
    monkeypatch.setattr(vision, "analyze_photo", lambda data, mime: {
        "foods": ["arroz", "frango"], "texture_prep": "cozido e macio",
        "nutrient_groups": ["proteina", "carboidrato_energia"], "confidence": "alta", "summary": "Prato simples"})

    res = T.analyze_meal_photo(_PNG, day="2026-12-16", block="almoco", save_meal=True, portion_eaten="metade")
    assert res["status"] == "ok" and res["meal"]["title"] == "arroz, frango"
    assert res["meal"]["vision_json"]["texture_prep"] == "cozido e macio"
    assert not M.has_forbidden_copy(res["message"])

    # O mesmo arquivo de novo reaproveita a foto (dedup) e o objeto no bucket.
    again = T.analyze_meal_photo(_PNG)
    assert again["photo_id"] == res["photo_id"] and len(enviados) == 1
    assert attachments.read(res["photo_id"])["data"] == _PNG

    # Arquivo que não é imagem e bloco inválido viram erro em português.
    assert T.analyze_meal_photo(b"texto qualquer")["status"] == "error"
    assert T.analyze_meal_photo(_PNG, save_meal=True, block="brunch")["status"] == "error"


def test_se_a_ia_falha_a_foto_ainda_e_guardada(monkeypatch):
    from agents.maomao import attachments, vision

    monkeypatch.setattr(attachments, "_bucket", lambda: type("B", (), {"blob": lambda s, p: type(
        "X", (), {"upload_from_string": lambda *a, **k: None})()})())

    def _falha(data, mime):
        raise vision.VisionError("fora do ar")

    monkeypatch.setattr(vision, "analyze_photo", _falha)
    res = T.analyze_meal_photo(_PNG + b"1", day="2026-12-17", block="janta", save_meal=True)
    assert res["status"] == "ok" and res["vision_failed"] is True
    assert res["meal"]["title"] == ""  # a pessoa edita depois, sem travar o registro


def test_rota_da_foto_exige_login():
    from fastapi.testclient import TestClient

    from webapp.backend.main import app

    assert TestClient(app).get("/api/maomao/photos/00000000-0000-0000-0000-000000000000").status_code in (401, 403)
