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


def test_semana_aceita_days_de_1_a_30_e_mantem_o_padrao_de_7():
    # days=14 a partir de uma data: 14 dias seguidos, do primeiro ao último.
    longa = T.get_week_plan("2026-12-01", days=14)
    assert len(longa["days"]) == 14
    assert longa["days"][0]["day"] == "2026-12-01" and longa["days"][-1]["day"] == "2026-12-14"

    # Sem start, termina hoje e tem exatamente `days` dias.
    hoje = M.today_local().isoformat()
    recente = T.get_week_plan(days=3)
    assert [d["day"] for d in recente["days"]][-1] == hoje and len(recente["days"]) == 3
    assert len(T.get_week_plan()["days"]) == 7  # retrocompatível

    # Fora de 1..30 vira erro amigável (nunca exceção).
    assert T.get_week_plan(days=0)["status"] == "error"
    assert T.get_week_plan(days=31)["status"] == "error"


def test_hidratacao_do_dia_traz_logs_e_desfazer_remove_da_lista():
    dia = "2026-12-17"
    primeiro = T.log_hydration(volume_ml=200, kind="cha", day=dia)["log"]
    segundo = T.log_hydration(volume_ml=300, day=dia)["log"]

    hid = T.get_day_overview(dia)["hydration"]
    ids = [log["id"] for log in hid["logs"]]
    # Mais recente primeiro; cada registro traz os campos que a tela usa.
    assert ids == [segundo["id"], primeiro["id"]]
    assert set(hid["logs"][0]) == {"id", "bottle_id", "quantity", "volume_ml", "kind", "recorded_at"}
    assert hid["total_ml"] == 500

    # Desfazer (o mesmo que DELETE /hydration/{id}) tira da lista e recalcula o total.
    assert T.delete_hydration(segundo["id"])["day_total_ml"] == 200
    depois = T.get_day_overview(dia)["hydration"]
    assert [log["id"] for log in depois["logs"]] == [primeiro["id"]]
    assert T.get_day_overview("2026-12-18")["hydration"]["logs"] == []


def test_log_meal_aceita_photo_id_e_vision_json_validando_a_foto():
    foto = T._one(  # noqa: SLF001 — cria a linha da foto sem passar pelo GCS
        "INSERT INTO maomao_photos (id, sha256, gcs_path, mime_type, size_bytes) "
        "VALUES (gen_random_uuid(), %s, 'maomao/teste.png', 'image/png', 10) RETURNING id", ("a" * 64,))
    leitura = {"foods": ["arroz"], "confidence": "alta"}
    res = T.log_meal("almoco", title="Arroz", day="2026-12-19", photo_id=foto["id"], vision_json=leitura)
    assert res["status"] == "ok"
    assert res["meal"]["photo_id"] == foto["id"] and res["meal"]["vision_json"] == leitura

    # Sem foto: continua funcionando e a leitura fica vazia.
    simples = T.log_meal("janta", day="2026-12-19")
    assert simples["meal"]["photo_id"] is None and simples["meal"]["vision_json"] == {}

    # UUID mal formado e UUID inexistente viram erro amigável, sem criar refeição.
    assert T.log_meal("janta", photo_id="nao-e-uuid")["status"] == "error"
    assert T.log_meal("janta", photo_id="")["status"] == "error"
    assert T.log_meal("janta", vision_json={"x": "a\u0000b"})["status"] == "error"
    inexistente = T.log_meal("janta", photo_id="00000000-0000-4000-8000-000000000000")
    assert inexistente["status"] == "error" and "foto" in inexistente["message"].lower()

    # PATCH (update_meal) edita título, porção, chips, notas e status da refeição salva.
    plan = T.log_meal("cafe_tarde", status="planejado", day="2026-12-19")["meal"]
    upd = T.update_meal(plan["id"], status="consumido", portion_eaten="metade", title="Torrada",
                        notes="sem pressa", emotion_chips=["tenso"])["meal"]
    assert (upd["status"], upd["portion_eaten"], upd["title"], upd["notes"]) == ("consumido", "metade", "Torrada", "sem pressa")
    assert upd["emotion_chips"] == ["tenso"]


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


def test_api_http_semana_refeicao_com_foto_patch_e_hidratacao():
    from fastapi.testclient import TestClient

    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    cliente = TestClient(app)
    app.dependency_overrides[require_user] = lambda: {"user": "teste"}
    try:
        # Semana: days=14 devolve 14 dias; fora da faixa = 422; estouro de calendário = 400.
        semana = cliente.get("/api/maomao/week?start=2026-12-01&days=14")
        assert semana.status_code == 200 and len(semana.json()["days"]) == 14
        assert cliente.get("/api/maomao/week?days=31").status_code == 422
        assert cliente.get("/api/maomao/week?start=9999-12-31&days=2").status_code == 400

        # Foto: '' é inválida; \u0000 no JSON é 400; válidos => 200 e vínculo gravado.
        base = {"block": "almoco", "day": "2026-12-19"}
        assert cliente.post("/api/maomao/meals", json={**base, "photo_id": ""}).status_code == 400
        assert cliente.post("/api/maomao/meals", json={**base, "vision_json": {"a": "x\u0000y"}}).status_code == 400
        assert cliente.post("/api/maomao/meals", json={**base, "vision_json": {"k\u0000": 1}}).status_code == 400
        # Substituto Unicode isolado (valor e chave) = 400; emoji válido (par suplementar) = 200.
        assert cliente.post("/api/maomao/meals", content='{"block":"almoco","vision_json":{"a":"\\ud83d"}}',
                            headers={"content-type": "application/json"}).status_code == 400
        assert cliente.post("/api/maomao/meals", content='{"block":"almoco","vision_json":{"\\udc00":1}}',
                            headers={"content-type": "application/json"}).status_code == 400
        emoji = cliente.post("/api/maomao/meals", json={**base, "vision_json": {"summary": "prato 🍲 gostoso"}})
        assert emoji.status_code == 200 and emoji.json()["meal"]["vision_json"]["summary"] == "prato 🍲 gostoso"
        foto = T._one(  # noqa: SLF001 — cria a linha da foto sem passar pelo GCS
            "INSERT INTO maomao_photos (id, sha256, gcs_path, mime_type, size_bytes) "
            "VALUES (gen_random_uuid(), %s, 'maomao/http.png', 'image/png', 10) RETURNING id", ("b" * 64,))
        ok = cliente.post("/api/maomao/meals", json={
            **base, "title": "Prato", "notes": "nota", "emotion_chips": ["tranquilo"],
            "photo_id": foto["id"], "vision_json": {"foods": ["arroz"]}})
        assert ok.status_code == 200 and ok.json()["meal"]["photo_id"] == foto["id"]
        meal_id = ok.json()["meal"]["id"]

        # PATCH: '' limpa título e notas; o resto fica; omitido não mexe.
        limpo = cliente.patch(f"/api/maomao/meals/{meal_id}", json={"title": "", "notes": ""}).json()["meal"]
        assert limpo["title"] == "" and limpo["notes"] == ""
        assert limpo["emotion_chips"] == ["tranquilo"] and limpo["portion_eaten"] == "tudo" and limpo["photo_id"] == foto["id"]
        mantido = cliente.patch(f"/api/maomao/meals/{meal_id}", json={"status": "resgate"}).json()["meal"]
        assert mantido["status"] == "resgate" and mantido["title"] == ""
        assert cliente.patch(f"/api/maomao/meals/{meal_id}", json={}).status_code == 400  # nada para atualizar
    finally:
        app.dependency_overrides.pop(require_user, None)


def test_hidratacao_desempata_por_id_quando_recorded_at_e_igual():
    dia = "2026-12-16"
    a = T.log_hydration(volume_ml=100, day=dia)["log"]["id"]
    b = T.log_hydration(volume_ml=100, day=dia)["log"]["id"]
    # Força o mesmo instante nos dois registros: só o id decide a ordem (maior primeiro).
    T._one("UPDATE maomao_hydration_logs SET recorded_at = '2026-12-16T12:00:00Z' WHERE id IN (%s, %s) RETURNING id", (a, b))  # noqa: SLF001
    assert [log["id"] for log in T.get_day_overview(dia)["hydration"]["logs"]] == [b, a]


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


# ─────────────────────────────────────────────────────────────────────────────
# FATIA 2 — receitas, freezer, baixa automática, compras e Nami (T032b, T035b)
# ─────────────────────────────────────────────────────────────────────────────


def _nova_receita(nome, categoria="proteina", segura=False, **extra):
    """Criar uma receita simples para os testes e devolver o dicionário salvo."""
    res = T.create_recipe(name=nome, category=categoria, is_safe_food=segura, **extra)
    assert res["status"] == "ok", res
    return res["recipe"]


def _porcoes(recipe_id):
    """Somar as porções de uma receita no freezer."""
    itens = T.list_freezer()["items"]
    return sum(i["portions_available"] for i in itens if i["recipe_id"] == recipe_id)


def test_crud_de_receitas_valida_e_arquiva():
    r = _nova_receita("Frango teste crud", digestibility_tags=["macia", "gordurosa", "macia"],
                      ingredients=[{"name": "Frango", "qty": 1, "unit": "kg"}, {"name": ""}], steps=["Cozinhar", " "])
    assert r["digestibility_tags"] == ["macia"] and len(r["ingredients"]) == 1 and r["steps"] == ["Cozinhar"]
    assert T.create_recipe(name="x", category="sobremesa")["status"] == "error"
    assert T.create_recipe(name="  ", category="proteina")["status"] == "error"

    up = T.update_recipe(r["id"], flavor_pref="gosto de ervas", thaw_acceptance="otima")
    assert up["recipe"]["flavor_pref"] == "gosto de ervas" and up["recipe"]["thaw_acceptance"] == "otima"
    assert up["recipe"]["name"] == "Frango teste crud"  # o que não veio não muda
    assert T.update_recipe(r["id"])["status"] == "error"
    assert T.update_recipe(r["id"], prep_energy="heroica")["status"] == "error"

    assert any(x["id"] == r["id"] for x in T.list_recipes(category="proteina")["recipes"])
    assert T.delete_recipe(r["id"])["status"] == "ok"
    assert all(x["id"] != r["id"] for x in T.list_recipes()["recipes"])
    assert T.delete_recipe(r["id"])["status"] == "error"


def test_filtros_da_lista_de_receitas():
    seg = _nova_receita("Caldo filtro", "resgate", segura=True, digestibility_tags=["segura_crise"])
    dur = _nova_receita("Feijoada filtro", "prato_completo", digestibility_tags=["dias_estaveis"])
    ids = lambda **kw: {r["id"] for r in T.list_recipes(**kw)["recipes"]}  # noqa: E731
    assert seg["id"] in ids(safe_only=True) and dur["id"] not in ids(safe_only=True)
    assert seg["id"] in ids(digestibility="segura_crise") and dur["id"] not in ids(digestibility="segura_crise")
    assert seg["id"] in ids(gut_state="crise") and dur["id"] not in ids(gut_state="crise")
    assert dur["id"] in ids(gut_state="estavel")
    assert T.list_recipes(category="xyz")["status"] == "error"
    assert T.list_recipes(digestibility="gordurosa")["status"] == "error"


def test_seed_da_nutricionista_e_idempotente():
    from agents.maomao.seed_data import NUTRITIONIST_BASE_RECIPES as BASE

    antes = len(T.list_recipes()["recipes"])
    primeira = T.seed_nutritionist_recipes()
    assert primeira["status"] == "ok" and primeira["inserted"] + primeira["skipped"] == len(BASE)
    depois = len(T.list_recipes()["recipes"])
    assert depois - antes == primeira["inserted"]
    segunda = T.seed_nutritionist_recipes()
    assert segunda["inserted"] == 0 and len(T.list_recipes()["recipes"]) == depois
    resgate = [r for r in T.list_recipes(category="resgate")["recipes"] if r["is_lifesaver_kit"]]
    assert len(resgate) >= 4


def test_freezer_cadastro_delta_com_piso_zero_e_alerta_gentil():
    r = _nova_receita("Caldo freezer", "resgate", segura=True)
    res = T.add_freezer_stock(r["id"], 3, low_threshold=2)
    assert res["status"] == "ok" and res["item"]["name"] == "Caldo freezer"
    stock_id = res["item"]["id"]
    assert T.list_freezer()["low_safe_alerts"] == [a for a in T.list_freezer()["low_safe_alerts"] if a["recipe_id"] != r["id"]]

    # -1: chega ao limite -> aviso suave (sem cobrança).
    assert T.update_freezer_stock_by_id(stock_id, delta=-1)["item"]["portions_available"] == 2
    alerts = [a for a in T.list_freezer()["low_safe_alerts"] if a["recipe_id"] == r["id"]]
    assert len(alerts) == 1 and not M.has_forbidden_copy(alerts[0]["message"])
    # Piso 0: nunca fica negativo.
    assert T.update_freezer_stock_by_id(stock_id, delta=-50)["item"]["portions_available"] == 0
    assert T.update_freezer_stock_by_id(stock_id, delta=2)["item"]["portions_available"] == 2
    assert T.update_freezer_stock_by_id(stock_id, portions_available=7, low_threshold=1)["item"]["low_threshold"] == 1
    assert T.update_freezer_stock_by_id(stock_id)["status"] == "error"
    assert T.update_freezer_stock_by_id(999999, delta=1)["status"] == "error"
    assert T.add_freezer_stock(999999, 1)["status"] == "error"
    assert T.add_freezer_stock(r["id"], -1)["status"] == "error"


def test_baixa_automatica_fifo_ao_consumir_e_ao_confirmar_planejado():
    r = _nova_receita("Arroz baixa", "carboidrato")
    velho = T.add_freezer_stock(r["id"], 1, prepared_at="2026-11-01")["item"]["id"]
    novo = T.add_freezer_stock(r["id"], 5, prepared_at="2026-12-01")["item"]["id"]

    # Criou já consumido: baixa 1 porção do lote MAIS ANTIGO.
    res = T.log_meal("almoco", "Arroz", day="2026-12-20", recipe_ids=[r["id"]])
    assert res["status"] == "ok" and res["meal"]["recipe_ids"] == [r["id"]]
    assert res["freezer_updates"][0]["id"] == velho and _porcoes(r["id"]) == 5
    # O lote antigo zerou; o próximo vem do lote novo.
    T.log_meal("janta", "Arroz", day="2026-12-20", status="resgate", recipe_ids=[r["id"]])
    assert [i["portions_available"] for i in T.list_freezer()["items"] if i["id"] == novo] == [4]

    # Planejado não baixa; ao confirmar baixa uma vez só.
    plan = T.log_meal("cafe_manha", "Arroz", status="planejado", day="2026-12-21", recipe_ids=[r["id"]])
    assert plan["freezer_updates"] == [] and _porcoes(r["id"]) == 4
    meal_id = plan["meal"]["id"]
    ok = T.update_meal(meal_id, status="consumido")
    assert ok["meal"]["status"] == "consumido" and len(ok["freezer_updates"]) == 1 and _porcoes(r["id"]) == 3
    # Editar de novo, ou mudar consumido -> resgate, não baixa outra vez.
    assert T.update_meal(meal_id, status="consumido", portion_eaten="metade")["freezer_updates"] == []
    assert T.update_meal(meal_id, status="resgate")["freezer_updates"] == [] and _porcoes(r["id"]) == 3
    # Planejado -> pulado nunca baixa.
    pulado = T.log_meal("janta", "x", status="planejado", day="2026-12-21", recipe_ids=[r["id"]])["meal"]["id"]
    assert T.update_meal(pulado, status="pulado")["freezer_updates"] == [] and _porcoes(r["id"]) == 3


def test_baixa_sem_estoque_nunca_bloqueia_a_refeicao():
    r = _nova_receita("Sem estoque", "proteina")
    res = T.log_meal("almoco", "Prato", day="2026-12-22", recipe_ids=[r["id"], 999999])
    assert res["status"] == "ok" and res["freezer_updates"] == []
    assert res["meal"]["recipe_ids"] == [r["id"]]  # receita inexistente é descartada
    zero = T.add_freezer_stock(r["id"], 0)["item"]["id"]
    assert T.log_meal("janta", "Prato", day="2026-12-22", recipe_ids=[r["id"]])["status"] == "ok"
    assert [i["portions_available"] for i in T.list_freezer()["items"] if i["id"] == zero] == [0]
    assert T.decrement_freezer_for_recipes([r["id"], r["id"]]) == []
    assert T.decrement_freezer_for_recipes([]) == []


def test_update_freezer_stock_pelo_nome_para_o_hermes():
    r = _nova_receita("Carne de panela hermes", "proteina")
    res = T.update_freezer_stock("carne panela herm", 4)  # abreviação, sem lote ainda: cria
    assert res["status"] == "ok" and res["portions"] == 4
    assert T.update_freezer_stock("carne de panela hermes", -1)["portions"] == 3
    assert T.update_freezer_stock("carne de panela hermes", -10)["portions"] == 0  # piso 0
    assert T.update_freezer_stock("inexistente zzz", 1)["status"] == "error"
    assert T.update_freezer_stock("carne de panela hermes", 0)["status"] == "error"
    assert _porcoes(r["id"]) == 0


def test_sugestao_segura_respeita_a_fase_e_o_freezer():
    ok_ = _nova_receita("Arroz sug", "carboidrato", segura=True, digestibility_tags=["macia"])
    nope = _nova_receita("Salada sug", "legume_complemento", digestibility_tags=["dias_estaveis"])
    resg = _nova_receita("Banana sug", "resgate", segura=True)
    T.add_freezer_stock(ok_["id"], 2)

    crise = T.suggest_safe_meal("crise")
    assert crise["status"] == "ok" and crise["gut_state"] == "crise"
    nomes = {o["name"] for o in crise["options"]} | {r["name"] for r in crise["rescue"]}
    assert "Arroz sug" in nomes and "Banana sug" in {r["name"] for r in crise["rescue"]} and "Salada sug" not in nomes
    assert crise["combo"]["carboidrato"]["name"] == "Arroz sug"  # o do freezer vem primeiro
    assert not M.has_forbidden_copy(crise["message"])

    so_freezer = T.suggest_safe_meal("estavel", from_freezer_only=True)
    # (outros testes do módulo também deixam porções no freezer; só importa quem está sem porção.)
    soltos = {o["name"] for o in so_freezer["options"]} | {r["name"] for r in so_freezer["rescue"]}
    assert "Arroz sug" in soltos and not soltos & {"Salada sug", "Banana sug"}
    assert all(o["freezer_portions"] > 0 for o in so_freezer["options"])
    estavel = T.suggest_safe_meal("estavel")
    assert 0 < len(estavel["options"]) <= 8  # lista curta: poucas escolhas por vez
    assert T.suggest_safe_meal("pessimo")["status"] == "error"
    # Sem gut_state usa a fase de hoje (estável por padrão).
    assert T.suggest_safe_meal()["gut_state"] in M.GUT_STATES
    assert nope["id"] != resg["id"]


def test_importacao_de_receita_com_gemini_simulado(monkeypatch):
    from agents.maomao import recipe_import as RI

    monkeypatch.setenv("GEMINI_API_KEY", "x")

    class _Resp:
        text = '{"name": "Mingau", "category": "resgate", "servings_base": 2, "ingredients": [{"name": "Aveia", "qty": 3, "unit": "colher"}], "steps": ["Mexer"]}'

    class _Models:
        def generate_content(self, **kw):
            assert kw["model"] == "gemini-2.5-flash" and kw["config"]["response_schema"]
            return _Resp()

    class _Client:
        def __init__(self, api_key):
            self.models = _Models()

    import google.genai as genai
    monkeypatch.setattr(genai, "Client", _Client)

    res = T.import_recipe("Mingau: 3 colheres de aveia...")
    assert res["status"] == "ok" and res["draft_recipe"]["name"] == "Mingau"
    assert res["draft_recipe"]["flavor_pref"] == ""  # campos sensoriais ficam para a pessoa
    assert T.import_recipe("https://site.com/r")["status"] == "error"
    assert T.import_recipe("")["status"] == "error"
    assert RI  # módulo carregado


def test_compras_consolidadas_kit_ja_tenho_e_ponte_nami(monkeypatch):
    r1 = _nova_receita("Prato A compras", "prato_completo", servings_base=2,
                       ingredients=[{"name": "Arroz", "qty": 2, "unit": "xícara"}, {"name": "Sal", "qty": None, "unit": ""}])
    r2 = _nova_receita("Prato B compras", "prato_completo", servings_base=1,
                       ingredients=[{"name": "arroz", "qty": 1, "unit": "xícara"}, {"name": "Cenoura", "qty": 2, "unit": "unidade"}])
    kit = _nova_receita("Kit compras", "resgate", is_lifesaver_kit=True, servings_base=1,
                        ingredients=[{"name": "Banana", "qty": 3, "unit": "unidade"}])
    # Duas porções planejadas do A (base 2 -> 1x) e uma do B no período; uma fora do período.
    T.log_meal("almoco", "A", status="planejado", day="2027-03-02", recipe_ids=[r1["id"], r2["id"]])
    T.log_meal("janta", "A", status="planejado", day="2027-03-03", recipe_ids=[r1["id"]])
    T.log_meal("janta", "fora", status="planejado", day="2027-04-20", recipe_ids=[r1["id"]])
    T.log_meal("janta", "comido", status="consumido", day="2027-03-04", recipe_ids=[r1["id"]])  # não conta

    prev = T.preview_shopping_list("2027-03-01", "2027-03-07")
    arroz = [i for i in prev["items"] if i["name"].lower() == "arroz"]
    assert len(arroz) == 1  # sem duplicata
    assert arroz[0]["qty"] == 3.0 and sorted(arroz[0]["source_recipes"]) == ["Prato A compras", "Prato B compras"]
    assert arroz[0]["line"] == "Arroz 3 xícara"
    assert not any(i["name"] == "Banana" for i in prev["items"])  # kit só quando pedido

    com_kit = T.preview_shopping_list("2027-03-01", "2027-03-07", include_lifesaver_kit=True, have_at_home=[" sal "])
    nomes = {i["name"].lower() for i in com_kit["items"]}
    assert "banana" in nomes and "sal" not in nomes
    avulsa = T.preview_shopping_list("2030-01-01", "2030-01-02", recipe_ids=[r2["id"], r2["id"]])
    assert [i["qty"] for i in avulsa["items"] if i["name"] == "Cenoura"] == [2.0]  # receita inteira uma vez
    so_avulsa = T.preview_shopping_list("2027-03-01", "2027-03-07", recipe_ids=[r2["id"]], include_planned=False)
    assert {i["name"] for i in so_avulsa["items"]} == {"arroz", "Cenoura"}  # sem as refeições planejadas
    assert T.preview_shopping_list("2027-03-07", "2027-03-01")["status"] == "error"
    assert T.preview_shopping_list("2027-01-01", "2027-06-01")["status"] == "error"

    assert T.send_shopping_to_nami([])["status"] == "error"


def _nami_falsa(monkeypatch, listas):
    """Simula a Nami: devolve as listas ativas dadas e registra o que foi chamado."""
    from agents.nami import tools_shopping as nami

    chamadas = []
    monkeypatch.setattr(nami, "list_shopping_lists", lambda status="ativa": {"status": "ok", "lists": listas})
    monkeypatch.setattr(nami, "create_shopping_list", lambda name: chamadas.append(("criar", name)) or {"status": "ok", "id": "novo"})
    monkeypatch.setattr(nami, "add_shopping_items", lambda items, list_id="", list_name="": chamadas.append(("add", items, list_id)) or {
        "status": "ok", "list_name": "Mercado", "items": [{"name": "x"}], "message": "ok"})
    return chamadas


def test_ponte_nami_usa_igualdade_exata_e_une_unidades(monkeypatch):
    # "Mercado do mês" existe, mas "Mercado" não: não pode cair no prefixo; cria e usa o id novo.
    chamadas = _nami_falsa(monkeypatch, [{"id": "m2", "name": "Mercado do mês"}])
    sent = T.send_shopping_to_nami([
        {"name": "Arroz, integral", "qty": 2, "unit": "xícara"}, {"name": "arroz  integral", "qty": 500, "unit": "g"},
        "Cenoura", "cenoura", {"name": "Sal"}])
    assert sent["status"] == "ok"
    assert chamadas[0] == ("criar", "Mercado")
    assert chamadas[1] == ("add", "Arroz integral (2 xícara + 500g), Cenoura, Sal", "novo")

    # Com "Mercado" já ativa (acento/caixa ignorados), usa o id dela sem criar nada.
    chamadas = _nami_falsa(monkeypatch, [{"id": "m2", "name": "Mercado do mês"}, {"id": "m1", "name": "MERCADO"}])
    T.send_shopping_to_nami(["Leite"])
    assert chamadas == [("add", "Leite", "m1")]


def test_nao_consegui_nao_baixa_e_a_baixa_so_acontece_uma_vez():
    r = _nova_receita("Arroz atomico", "carboidrato")
    T.add_freezer_stock(r["id"], 3)
    # Não desceu nada: registra, mas o freezer fica como estava.
    nao = T.log_meal("almoco", "x", portion_eaten="nao_consegui", day="2027-05-01", recipe_ids=[r["id"]])
    assert nao["status"] == "ok" and nao["freezer_updates"] == [] and _porcoes(r["id"]) == 3
    assert nao["meal"]["freezer_decremented"] is False
    # Depois comeu um pouco: baixa agora, uma vez.
    ok = T.update_meal(nao["meal"]["id"], portion_eaten="metade")
    assert len(ok["freezer_updates"]) == 1 and _porcoes(r["id"]) == 2

    # planejado -> consumido (baixa) -> planejado -> consumido: continua 1 baixa só.
    plan = T.log_meal("janta", "y", status="planejado", day="2027-05-01", recipe_ids=[r["id"]])["meal"]["id"]
    assert len(T.update_meal(plan, status="consumido")["freezer_updates"]) == 1 and _porcoes(r["id"]) == 1
    assert T.update_meal(plan, status="planejado")["meal"]["freezer_decremented"] is True
    assert T.update_meal(plan, status="consumido")["freezer_updates"] == [] and _porcoes(r["id"]) == 1


def test_patch_do_freezer_rejeita_delta_e_quantidade_juntos():
    r = _nova_receita("Freezer dupla", "proteina")
    sid = T.add_freezer_stock(r["id"], 2)["item"]["id"]
    res = T.update_freezer_stock_by_id(sid, delta=1, portions_available=5)
    assert res["status"] == "error" and _porcoes(r["id"]) == 2


def test_mensagem_da_importacao_nao_expoe_variavel_de_ambiente(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    res = T.import_recipe("Receita de arroz")
    assert res["status"] == "error" and "GEMINI" not in res["message"]


def test_api_da_fatia_2_exige_login_e_valida_contratos(monkeypatch):
    from fastapi.testclient import TestClient

    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    cliente = TestClient(app)
    rotas = [("get", "/api/maomao/recipes"), ("post", "/api/maomao/recipes"), ("post", "/api/maomao/recipes/import"),
             ("post", "/api/maomao/recipes/seed"), ("patch", "/api/maomao/recipes/1"), ("delete", "/api/maomao/recipes/1"),
             ("get", "/api/maomao/freezer"), ("post", "/api/maomao/freezer"), ("patch", "/api/maomao/freezer/1"),
             ("post", "/api/maomao/shopping/preview"), ("post", "/api/maomao/shopping/send-nami")]
    for metodo, caminho in rotas:
        assert cliente.request(metodo.upper(), caminho, json={}).status_code in (401, 403), (metodo, caminho)

    app.dependency_overrides[require_user] = lambda: {"user": "teste"}
    try:
        # Receita: cria, edita só um campo, valida erro e arquiva.
        criada = cliente.post("/api/maomao/recipes", json={
            "name": "API receita", "category": "proteina", "ingredients": [{"name": "Frango", "qty": 1, "unit": "kg"}]})
        assert criada.status_code == 200
        rid = criada.json()["recipe"]["id"]
        assert cliente.post("/api/maomao/recipes", json={"name": "x", "category": "nada"}).status_code == 400
        assert cliente.patch(f"/api/maomao/recipes/{rid}", json={"texture_note": "macia"}).json()["recipe"]["texture_note"] == "macia"
        assert cliente.get("/api/maomao/recipes?safe_only=true&category=proteina").status_code == 200

        # Importação recusa link; seed responde ok.
        assert cliente.post("/api/maomao/recipes/import", json={"text_or_url": "https://x.com"}).status_code == 400
        assert cliente.post("/api/maomao/recipes/seed").json()["status"] == "ok"

        # Freezer: lote, ajuste -1 e lista com alertas.
        lote = cliente.post("/api/maomao/freezer", json={"recipe_id": rid, "portions_available": 3})
        assert lote.status_code == 200
        sid = lote.json()["item"]["id"]
        assert cliente.patch(f"/api/maomao/freezer/{sid}", json={"delta": -1}).json()["item"]["portions_available"] == 2
        assert cliente.patch(f"/api/maomao/freezer/{sid}", json={"delta": 1, "portions_available": 9}).status_code == 400
        assert cliente.patch("/api/maomao/freezer/999999", json={"delta": 1}).status_code == 400
        frz = cliente.get("/api/maomao/freezer").json()
        assert "items" in frz and "low_safe_alerts" in frz

        # Refeição com recipe_ids dá baixa pela API.
        meal = cliente.post("/api/maomao/meals", json={"block": "almoco", "day": "2026-12-23", "recipe_ids": [rid]})
        assert meal.status_code == 200 and meal.json()["meal"]["recipe_ids"] == [rid]
        assert _porcoes(rid) == 1
        plan = cliente.post("/api/maomao/meals", json={"block": "janta", "day": "2026-12-23", "status": "planejado", "recipe_ids": [rid]}).json()["meal"]
        assert cliente.patch(f"/api/maomao/meals/{plan['id']}", json={"status": "consumido"}).status_code == 200
        assert _porcoes(rid) == 0

        # Compras: prévia e envio (Nami simulada).
        assert cliente.post("/api/maomao/shopping/preview", json={"recipe_ids": [rid]}).json()["items"][0]["name"] == "Frango"
        assert cliente.post("/api/maomao/shopping/preview", json={"start_date": "lixo"}).status_code == 400
        assert cliente.post("/api/maomao/shopping/send-nami", json={"items": []}).status_code == 400
        assert cliente.delete(f"/api/maomao/recipes/{rid}").json() == {"ok": True}
    finally:
        app.dependency_overrides.pop(require_user, None)


def test_ponte_nami_une_unidades_tambem_em_texto_solto_do_mcp(monkeypatch):
    chamadas = _nami_falsa(monkeypatch, [{"id": "m1", "name": "Mercado"}])
    T.send_shopping_to_nami(["Arroz 2 xícaras", "Arroz 500g", "Leite"])
    assert chamadas == [("add", "Arroz (2 xícaras + 500g), Leite", "m1")]


# ─────────────────────────────────────────────────────────────────────────────
# FATIA 3: apoio psicogastro, estatísticas, relatório e experimentos (ponte Kaguya)
# ─────────────────────────────────────────────────────────────────────────────

def _experimento_falso(exp_id, status="active", series="s1"):
    """Experimento no formato (já enxuto) que a ponte devolve."""
    return {"id": exp_id, "title": "Café leve", "status": status, "series_id": series, "verdict": None,
            "review": None, "periods_done": 0, "logged_current": False, "days_remaining": 6}


def test_apoio_psicogastro_das_tres_situacoes_via_tool():
    for situacao in M.DIFFICULT_SITUATIONS:
        res = T.difficult_meal_support(gut_state="crise", situacao=situacao)
        assert res["status"] == "ok" and len(res["rescue_options"]) == 2 and res["breathing_steps"]
        assert ("recovery_24h" in res) == (situacao != "bloqueio")
        assert not M.has_forbidden_copy(str(res))
    assert T.difficult_meal_support(situacao="xyz")["status"] == "error"


def test_stats_e_relatorio_do_periodo_sem_kaguya():
    # Dados de dias recentes (o período é relativo a hoje em São Paulo).
    hoje = M.today_local().isoformat()
    T.set_daily_state("crise", stress_level=3, day=hoje)
    T.log_meal("almoco", "Arroz com frango", portion_eaten="poucas_garfadas", day=hoje)
    T.log_symptom(gases=2, day=hoje)
    T.create_supplement("Vitamina D")
    T.log_supplement_by_name("vitamina d", day=hoje)

    stats = T.get_stats(days=30)
    assert stats["status"] == "ok" and stats["days"] == 30
    assert stats["gentle_thermometer"]["days_with_care"] >= 1
    assert stats["gut_phases"]["crise"] >= 1
    assert stats["supplement_summary"].startswith("Suplementos registrados em ")
    assert "%" not in stats["supplement_summary"]
    hoje_linha = stats["multifactor_timeline"][-1]
    assert hoje_linha["day"] == hoje and hoje_linha["confounded"] is True

    md = T.get_consultation_report(days=30)
    assert md["status"] == "ok" and md["format"] == "markdown"
    assert "Top Safe Foods" in md["markdown"] and not M.has_forbidden_copy(md["markdown"])
    js = T.get_consultation_report(days=7, fmt="json")
    assert js["format"] == "json" and js["data"]["days"] == 7 and js["data"]["experiments"] == []
    assert T.get_consultation_report(fmt="pdf")["status"] == "error"


def test_ponte_kaguya_lista_vazia_quando_as_tabelas_dela_nao_existem():
    from agents.maomao import bridges

    # Banco isolado só com o schema da Maomao: nada da Kaguya, e mesmo assim nada quebra.
    assert bridges.list_nutrition_experiments() == []
    assert bridges.get_violet_range_context(M.today_local(), M.today_local()) == {}


def _kaguya_falsa(monkeypatch, experimentos):
    """Troca a Kaguya por um dublê: devolve ``experimentos`` e anota as chamadas de escrita."""
    from agents.kaguya import tools_experiments as K
    from agents.kaguya import tools_projects as P
    from agents.maomao import bridges

    chamadas = []
    monkeypatch.setattr(bridges, "_find_project_id", lambda: 7)
    monkeypatch.setattr(bridges, "_series_titles", lambda pid, series: {})
    monkeypatch.setattr(P, "create_project", lambda name: {"status": "ok", "id": 7})
    monkeypatch.setattr(bridges, "_nutrition_series_ids", lambda pid: {"s1"})
    monkeypatch.setattr(K, "list_experiments", lambda include_completed=False: [
        {**e, "adherence_pct": 80, "periods_expected": 7, "is_overdue": False} for e in experimentos])

    def criar(**kw):
        chamadas.append(("create", kw))
        experimentos.append(_experimento_falso(99))
        return {"status": "ok", "id": 99}

    monkeypatch.setattr(K, "create_experiment", criar)
    monkeypatch.setattr(K, "log_experiment", lambda *a, **kw: chamadas.append(("log", a, kw)) or {"status": "ok"})
    monkeypatch.setattr(K, "review_experiment", lambda *a, **kw: chamadas.append(("review", a, kw)) or {"status": "ok"})
    return chamadas


def test_ponte_kaguya_cria_um_por_vez_e_so_mexe_nos_da_nutricao(monkeypatch):
    from agents.maomao import bridges

    experimentos = [_experimento_falso(1, "completed")]
    chamadas = _kaguya_falsa(monkeypatch, experimentos)

    # Sem ativo: cria vinculado à lista Nutrição, check-in diário e tarefa com a ação.
    ok = bridges.create_nutrition_experiment("Café leve", action="Comer algo ao acordar", days=7)
    assert ok["status"] == "ok" and ok["experiment"]["id"] == 99
    _, kw = chamadas[0]
    assert kw["cadence"] == "daily" and kw["create_task"] is True and kw["project_id"] == 7
    assert kw["task_title"] == "Comer algo ao acordar"
    # A visão da Maomao não traz percentual de adesão nem atraso.
    assert "adherence_pct" not in ok["experiment"] and "is_overdue" not in ok["experiment"]

    # Já existe um ativo: erro gentil, nada novo é criado.
    de_novo = bridges.create_nutrition_experiment("Outro")
    assert de_novo["status"] == "error" and len(chamadas) == 1 and not M.has_forbidden_copy(de_novo["message"])

    # Aliases de resposta e de veredicto; experimento de fora da Nutrição é recusado.
    assert bridges.log_nutrition_experiment(99, "fiz")["status"] == "ok"
    assert bridges.log_nutrition_experiment(99, "não fiz")["status"] == "ok"
    assert bridges.log_nutrition_experiment(99, "talvez")["status"] == "error"
    assert chamadas[1][1][2] is True and chamadas[2][1][2] is False
    assert bridges.log_nutrition_experiment(555, True)["status"] == "error"
    assert bridges.review_nutrition_experiment(99, "adaptar", "ok")["status"] == "ok"
    assert chamadas[-1][1][1] == "pivot"
    assert bridges.review_nutrition_experiment(99, "xyz", "")["status"] == "error"
    assert bridges.review_nutrition_experiment(555, "manter", "")["status"] == "error"


def test_api_da_fatia_3_exige_login_e_entrega_os_contratos(monkeypatch):
    from fastapi.testclient import TestClient

    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    cliente = TestClient(app)
    for rota in ("/experiments", "/support/difficult-meal", "/stats", "/report"):
        assert cliente.get(f"/api/maomao{rota}").status_code in (401, 403), rota
    assert cliente.post("/api/maomao/experiments", json={"title": "x"}).status_code in (401, 403)

    chamadas = _kaguya_falsa(monkeypatch, [_experimento_falso(1, "completed")])
    app.dependency_overrides[require_user] = lambda: {"user": "teste"}
    try:
        apoio = cliente.get("/api/maomao/support/difficult-meal", params={"situacao": "nao_consegui_comer"})
        assert apoio.status_code == 200 and apoio.json()["recovery_24h"]
        assert cliente.get("/api/maomao/support/difficult-meal", params={"situacao": "x"}).status_code == 400

        stats = cliente.get("/api/maomao/stats", params={"days": 14}).json()
        assert stats["days"] == 14 and "appetite_windows" in stats and "weight_series" in stats
        assert cliente.get("/api/maomao/stats", params={"days": 500}).status_code == 422

        rel = cliente.get("/api/maomao/report").json()
        assert rel["format"] == "markdown" and "Relatório para consulta" in rel["markdown"]
        assert cliente.get("/api/maomao/report", params={"format": "json"}).json()["data"]["days"] == 30
        assert cliente.get("/api/maomao/report", params={"format": "pdf"}).status_code == 400

        lista = cliente.get("/api/maomao/experiments").json()
        assert lista["active_experiment"] is None and len(lista["recent"]) == 1
        criado = cliente.post("/api/maomao/experiments", json={"title": "Café leve", "action": "Comer cedo"})
        assert criado.status_code == 200 and criado.json()["experiment"]["id"] == 99
        assert cliente.post("/api/maomao/experiments", json={"title": "Outro"}).status_code == 400
        assert cliente.post("/api/maomao/experiments/99/log", json={"outcome": "fiz"}).status_code == 200
        assert cliente.post("/api/maomao/experiments/1/log", json={"outcome": "xx"}).status_code == 400
        assert cliente.post("/api/maomao/experiments/99/review",
                            json={"verdict": "manter", "review": "bom"}).status_code == 200
        assert chamadas[0][0] == "create"
    finally:
        app.dependency_overrides.pop(require_user, None)


def test_hub_summary_inclui_a_maomao_de_forma_discreta():
    from fastapi.testclient import TestClient

    from webapp.backend.deps import require_user
    from webapp.backend.main import app

    cliente = TestClient(app)
    assert cliente.get("/api/hub/summary").status_code in (401, 403)
    app.dependency_overrides[require_user] = lambda: {"user": "teste"}
    try:
        corpo = cliente.get("/api/hub/summary").json()
        resumo = corpo["agents"] if "agents" in corpo else corpo
        maomao = resumo["maomao"]
        assert maomao["stat"]["k"] == "cuidados hoje"
        # Sem fase clínica no resumo geral: só contagens neutras.
        assert maomao["stat2"]["k"] == "nos últimos 7 dias" and maomao["stat2"]["v"].isdigit()
        assert not any(f in str(maomao) for f in ("Crise", "Sensível", "Estável"))
        assert not M.has_forbidden_copy(str(maomao))
    finally:
        app.dependency_overrides.pop(require_user, None)


def test_tools_mcp_da_fatia_3_sem_kwargs():
    from agents.maomao import toolset

    nomes = {f.__name__ for f in toolset.TOOLS}
    assert {"difficult_meal_support", "get_consultation_report"} <= nomes
    assert toolset.get_consultation_report(days=7)["format"] == "markdown"


# ── Ajustes da revisão: projeto exato, GCal privado, leitura pura e fidelidade do relatório ──

_KAGUYA_SQL = """
CREATE TABLE IF NOT EXISTS task_projects (id SERIAL PRIMARY KEY, name TEXT, archived_at TIMESTAMPTZ, deleted_at TIMESTAMPTZ);
CREATE TABLE IF NOT EXISTS tasks (id SERIAL PRIMARY KEY, project_id INT, title TEXT, type TEXT DEFAULT 'task', due_date DATE,
  due_time TIME, start_at TIMESTAMPTZ, end_at TIMESTAMPTZ, completed_at TIMESTAMPTZ, skipped BOOLEAN DEFAULT FALSE,
  google_event_id TEXT, deleted_at TIMESTAMPTZ, series_id UUID);
CREATE TABLE IF NOT EXISTS tiny_experiments (id SERIAL PRIMARY KEY, title TEXT, why TEXT, hypothesis TEXT, cadence TEXT DEFAULT 'daily',
  start_date DATE, end_date DATE, status TEXT DEFAULT 'active', verdict TEXT, review TEXT, series_id UUID);
CREATE TABLE IF NOT EXISTS tiny_experiment_logs (id SERIAL PRIMARY KEY, experiment_id INT, period_date DATE, done BOOLEAN);
CREATE TABLE IF NOT EXISTS journal_pages (id SERIAL PRIMARY KEY, date DATE);
CREATE TABLE IF NOT EXISTS journal_emotions (id SERIAL PRIMARY KEY, name TEXT);
CREATE TABLE IF NOT EXISTS journal_emotion_logs (id SERIAL PRIMARY KEY, page_id INT, emotion_id INT, intensity INT, created_at TIMESTAMPTZ DEFAULT now());
"""
_KAGUYA_TABLES = ("journal_emotion_logs", "journal_emotions", "journal_pages", "tiny_experiment_logs",
                  "tiny_experiments", "tasks", "task_projects")


@pytest.fixture()
def tabelas_vizinhas():
    """Tabelas mínimas da Kaguya e da Violet (só as colunas lidas), criadas e apagadas por teste."""
    from agents.db import get_conn

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(_KAGUYA_SQL)
    yield
    with get_conn() as conn, conn.cursor() as cur:
        cur.execute("DROP TABLE IF EXISTS " + ", ".join(_KAGUYA_TABLES))


def _sql(texto, params=()):
    from agents.db import get_conn

    with get_conn() as conn, conn.cursor() as cur:
        cur.execute(texto, params)
        return cur.fetchall() if cur.description else None


def test_projeto_nutricao_so_por_nome_exato(tabelas_vizinhas):
    from agents.maomao import bridges

    _sql("INSERT INTO task_projects (name) VALUES ('Nutrição esportiva')")
    assert bridges._find_project_id() is None
    _sql("INSERT INTO task_projects (name, archived_at) VALUES ('Nutrição', now())")
    assert bridges._find_project_id() is None  # arquivada não conta
    [(certo,)] = _sql("INSERT INTO task_projects (name) VALUES ('  nutrição ') RETURNING id")
    assert bridges._find_project_id() == certo


def test_gcal_ignora_tarefas_da_lista_nutricao(tabelas_vizinhas, monkeypatch):
    from agents.kaguya import gcal_sync

    [(nutri,)] = _sql("INSERT INTO task_projects (name) VALUES ('Nutrição') RETURNING id")
    [(outra,)] = _sql("INSERT INTO task_projects (name) VALUES ('Casa') RETURNING id")
    [(t_nutri,)] = _sql("INSERT INTO tasks (project_id, title, due_date) VALUES (%s, 'Caldo', '2026-12-18') RETURNING id", (nutri,))
    [(t_casa,)] = _sql("INSERT INTO tasks (project_id, title, due_date) VALUES (%s, 'Lixo', '2026-12-18') RETURNING id", (outra,))
    chamadas = []
    monkeypatch.setattr(gcal_sync.gcal, "ensure_kaguya_calendar", lambda: chamadas.append("cal") or (_ for _ in ()).throw(RuntimeError("fim")))
    gcal_sync._push_task_sync(t_nutri)
    assert chamadas == []  # nada saiu da Makima
    gcal_sync._push_task_sync(t_casa)
    assert chamadas == ["cal"]  # as outras listas seguem espelhando


def test_report_le_experimentos_sem_escrever_e_filtra_a_janela(tabelas_vizinhas, monkeypatch):
    from agents.kaguya import tools_experiments as K

    def proibido(*a, **kw):
        raise AssertionError("a leitura do relatório não pode chamar a Kaguya que escreve")

    monkeypatch.setattr(K, "list_experiments", proibido)
    monkeypatch.setattr(K, "close_missed_experiment_occurrences", proibido)
    [(pid,)] = _sql("INSERT INTO task_projects (name) VALUES ('Nutrição') RETURNING id")
    hoje = M.today_local()
    for titulo, ini, fim, serie, status in (
        ("Café leve", hoje, hoje, "00000000-0000-0000-0000-000000000001", "active"),
        ("Muito antigo", hoje.replace(year=hoje.year - 2), hoje.replace(year=hoje.year - 2), "00000000-0000-0000-0000-000000000002", "completed"),
    ):
        _sql("INSERT INTO tiny_experiments (title, start_date, end_date, series_id, status) VALUES (%s,%s,%s,%s,%s)",
             (titulo, ini, fim, serie, status))
        _sql("INSERT INTO tasks (project_id, title, series_id) VALUES (%s, %s, %s)",
             (pid, "Comer uma fruta" if titulo == "Café leve" else titulo, serie))
    rel = T.get_consultation_report(days=30, fmt="json")
    assert [e["title"] for e in rel["data"]["experiments"]] == ["Café leve"]
    assert rel["data"]["experiments"][0]["action"] == "Comer uma fruta"
    assert "Café leve" in T.get_consultation_report(days=30)["markdown"]
    # A listagem pura também alimenta o card de Hoje com a ação mínima.
    from agents.maomao import bridges

    assert bridges.list_nutrition_experiments(read_only=True)[0]["action"] == "Comer uma fruta"


def test_stats_preserva_fase_nao_registrada_frequencia_consistencia_e_violet(tabelas_vizinhas):
    dia = (M.today_local() - __import__("datetime").timedelta(days=5)).isoformat()
    T.log_symptom(gases=1, frequencia=3, consistencia="liquida", day=dia)
    [(pagina,)] = _sql("INSERT INTO journal_pages (date) VALUES (%s) RETURNING id", (dia,))
    [(emocao,)] = _sql("INSERT INTO journal_emotions (name) VALUES ('Ansiedade') RETURNING id")
    _sql("INSERT INTO journal_emotion_logs (page_id, emotion_id, intensity) VALUES (%s,%s,8)", (pagina, emocao))
    stats = T.get_stats(days=30)
    linha = next(t for t in stats["multifactor_timeline"] if t["day"] == dia)
    assert linha["gut_state"] is None and linha["frequencia_max"] == 3 and linha["consistencias"] == ["liquida"]
    assert linha["violet"] == [{"name": "Ansiedade", "intensity": 8}]
    md = T.get_consultation_report(days=30)["markdown"]
    assert "fase não registrada" in md and "3x ao banheiro" in md and "Ansiedade (8)" in md


def test_top_safe_foods_do_stats_exclui_desconforto_leve():
    hoje = M.today_local().isoformat()
    m = T.log_meal("janta", "Prato Teste Desconforto", day=hoje)["meal"]
    T.set_meal_digestive_feedback(m["id"], "desconforto_leve")
    assert "Prato Teste Desconforto" not in [f["title"] for f in T.get_stats(days=7)["top_safe_foods"]]


def test_habito_de_fechar_o_dia_pede_refeicao_e_resposta_de_fim_de_dia():
    from agents.maomao.habit_provider import get_activity

    # Dia fechado: tem refeição e respondeu o cansaço. "Não comi" conta como registro.
    T.log_meal("janta", "", portion_eaten="", status="pulado", day="2026-11-02")
    T.set_daily_state("crise", fatigue_level=3, day="2026-11-02")
    # Continuam abertos: só sono (manhã), só plano, só refeição apagada e só as respostas.
    T.log_meal("cafe_manha", "Pão", day="2026-11-03")
    T.set_daily_state("estavel", sleep_quality=3, day="2026-11-03")
    T.log_meal("almoco", "Caldo", status="planejado", day="2026-11-04")
    T.set_daily_state("estavel", stress_level=1, day="2026-11-04")
    T.delete_meal(T.log_meal("almoco", "Arroz", day="2026-11-05")["meal"]["id"])
    T.set_daily_state("estavel", stress_level=1, day="2026-11-05")
    T.set_daily_state("estavel", stress_level=1, day="2026-11-06")
    assert get_activity("2026-11-01", "2026-11-30") == {"2026-11-02": 1.0}
