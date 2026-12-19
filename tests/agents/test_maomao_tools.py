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
