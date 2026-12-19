"""Base modular da nutricionista (spec 084, US5/US6) para carregar de uma vez.

São preparos pensados para congelar em porções e montar o prato em dois cliques
(carboidrato + proteína + legume), mais as opções de **Resgate de Apetite Zero**
(5 minutos ou menos, quase nenhum esforço, para dias difíceis).

Os campos de sabor, textura e aceitação são deixados para a pessoa preencher com o
retorno da nutricionista; aqui só entra o que a spec já define.

Usage:
    >>> from agents.maomao.seed_data import NUTRITIONIST_BASE_RECIPES
    >>> len(NUTRITIONIST_BASE_RECIPES) >= 20
    True
"""

from __future__ import annotations


def _r(name: str, category: str, ingredients: list[tuple[str, float | None, str]], steps: list[str], *,
       tags: list[str] | None = None, energy: str = "rapida", thaw: str = "boa", safe: bool = False,
       kit: bool = False, servings: float = 4.0, sensitive: str = "") -> dict:
    """Montar um dicionário de receita no formato de ``maomao_recipes`` (atalho interno)."""
    return {
        "name": name, "category": category, "digestibility_tags": tags or [], "prep_energy": energy,
        "thaw_acceptance": thaw, "is_safe_food": safe, "is_lifesaver_kit": kit, "servings_base": servings,
        "sensitive_adaptation": sensitive, "steps": steps,
        "ingredients": [{"name": n, "qty": q, "unit": u} for n, q, u in ingredients],
    }


# Carboidratos: base do prato, quase todos congelam muito bem em porções.
_CARBOIDRATOS = [
    _r("Arroz branco", "carboidrato", [("Arroz", 2, "xícara"), ("Água", 4, "xícara"), ("Sal", None, "")],
       ["Refogue o arroz rapidamente.", "Junte a água quente e o sal.", "Cozinhe tampado até secar.", "Porcione e congele."],
       tags=["segura_crise", "macia"], thaw="otima", safe=True),
    _r("Arroz com brócolis", "carboidrato", [("Arroz", 2, "xícara"), ("Brócolis", 1, "maço"), ("Água", 4, "xícara")],
       ["Cozinhe o arroz.", "Cozinhe o brócolis até ficar macio e pique miúdo.", "Misture e porcione para congelar."],
       thaw="otima"),
    _r("Macarrão", "carboidrato", [("Macarrão", 500, "g"), ("Azeite", 1, "colher"), ("Sal", None, "")],
       ["Cozinhe até ficar macio.", "Escorra e misture o azeite.", "Porcione e congele."],
       tags=["macia"], thaw="boa"),
    _r("Purê de batata", "carboidrato", [("Batata", 1, "kg"), ("Azeite", 1, "colher"), ("Sal", None, "")],
       ["Cozinhe as batatas até desmancharem.", "Amasse com o azeite.", "Porcione em forminhas e congele."],
       tags=["segura_crise", "macia"], thaw="otima", safe=True),
    _r("Purê de batata com abóbora", "carboidrato", [("Batata", 600, "g"), ("Abóbora", 400, "g"), ("Azeite", 1, "colher")],
       ["Cozinhe batata e abóbora até desmancharem.", "Amasse com o azeite.", "Porcione e congele."],
       tags=["segura_crise", "macia"], thaw="otima", safe=True),
    _r("Batata-doce cozida", "carboidrato", [("Batata-doce", 1, "kg")],
       ["Cozinhe até ficar bem macia.", "Corte em pedaços e porcione.", "Congele."],
       tags=["macia"], thaw="boa"),
    _r("Mandioca cozida", "carboidrato", [("Mandioca", 1, "kg"), ("Sal", None, "")],
       ["Cozinhe até desmanchar.", "Porcione e congele."], tags=["macia"], thaw="boa"),
    _r("Polenta cremosa", "carboidrato", [("Fubá", 1, "xícara"), ("Água", 4, "xícara"), ("Sal", None, "")],
       ["Misture o fubá na água fria.", "Mexa em fogo baixo até engrossar.", "Porcione e congele."],
       tags=["segura_crise", "macia"], thaw="boa", safe=True),
    _r("Farofa", "carboidrato", [("Farinha de mandioca", 2, "xícara"), ("Manteiga", 2, "colher")],
       ["Derreta a manteiga.", "Junte a farinha e mexa até dourar de leve.", "Esfrie e guarde."],
       tags=["dias_estaveis"], thaw="melhor_fresco"),
]

# Proteínas: o que sustenta o prato.
_PROTEINAS = [
    _r("Frango desfiado", "proteina", [("Peito de frango", 1, "kg"), ("Sal", None, ""), ("Água", None, "")],
       ["Cozinhe o frango até desfiar.", "Desfie e guarde um pouco do caldo.", "Porcione com caldo e congele."],
       tags=["segura_crise", "macia"], thaw="otima", safe=True, servings=6),
    _r("Frango cozido com legumes", "proteina", [("Peito de frango", 600, "g"), ("Cenoura", 2, "unidade"), ("Abobrinha", 1, "unidade")],
       ["Cozinhe o frango com os legumes até ficar macio.", "Corte miúdo.", "Porcione e congele."],
       tags=["segura_crise", "macia"], thaw="otima", safe=True),
    _r("Carne de panela", "proteina", [("Acém", 1, "kg"), ("Cebola", 1, "unidade"), ("Alho", 2, "dente")],
       ["Doure a carne com cebola e alho.", "Cozinhe na panela de pressão até desmanchar.", "Porcione com o molho e congele."],
       tags=["alta_densidade"], energy="fim_de_semana", thaw="otima", servings=8),
    _r("Carne de panela com cenoura", "proteina", [("Acém", 1, "kg"), ("Cenoura", 3, "unidade"), ("Cebola", 1, "unidade")],
       ["Doure a carne com a cebola.", "Junte a cenoura e cozinhe na pressão até desmanchar.", "Porcione e congele."],
       tags=["alta_densidade", "macia"], energy="fim_de_semana", thaw="otima", servings=8),
    _r("Carne moída", "proteina", [("Carne moída", 500, "g"), ("Cebola", 1, "unidade"), ("Tomate", 2, "unidade")],
       ["Refogue a cebola.", "Junte a carne e o tomate e cozinhe até secar.", "Porcione e congele."],
       tags=["macia"], thaw="otima"),
    _r("Feijão carioca", "proteina", [("Feijão carioca", 500, "g"), ("Alho", 2, "dente"), ("Louro", 1, "folha")],
       ["Deixe o feijão de molho.", "Cozinhe na pressão com alho e louro.", "Porcione com caldo e congele."],
       tags=["alta_densidade"], energy="fim_de_semana", thaw="otima", servings=8),
]

# Legumes e complementos.
_LEGUMES = [
    _r("Legumes cozidos macios", "legume_complemento", [("Cenoura", 2, "unidade"), ("Abobrinha", 1, "unidade"), ("Chuchu", 1, "unidade")],
       ["Corte os legumes.", "Cozinhe até ficarem bem macios.", "Porcione e congele."],
       tags=["segura_crise", "macia"], thaw="boa", safe=True),
    _r("Salada simples", "legume_complemento", [("Alface", 1, "maço"), ("Tomate", 2, "unidade")],
       ["Lave e corte na hora de servir."], tags=["dias_estaveis"], energy="rapida", thaw="melhor_fresco", servings=2),
]

# Resgate de Apetite Zero: 5 minutos ou menos, esforço quase nulo, nunca cobra nada.
_RESGATE = [
    _r("Caldo de frango morno", "resgate", [("Caldo de frango congelado", 1, "porção")],
       ["Aqueça a porção do freezer.", "Beba em golinhos, no seu tempo."],
       tags=["segura_crise", "macia"], energy="zero_esforco", thaw="otima", safe=True, kit=True, servings=1,
       sensitive="Beba morno, devagar. Qualquer quantidade já cuida."),
    _r("Mingau macio de aveia", "resgate", [("Aveia em flocos", 3, "colher"), ("Leite", 1, "xícara")],
       ["Aqueça o leite com a aveia por 3 minutos, mexendo.", "Sirva morno."],
       tags=["segura_crise", "macia"], energy="zero_esforco", thaw="nao_testado", safe=True, kit=True, servings=1,
       sensitive="Pode ser feito com água se o leite não cair bem."),
    _r("Banana amassada", "resgate", [("Banana", 1, "unidade")],
       ["Amasse a banana com um garfo.", "Coma devagar."],
       tags=["segura_crise", "macia"], energy="zero_esforco", thaw="melhor_fresco", safe=True, kit=True, servings=1),
    _r("Purê rápido de batata", "resgate", [("Purê de batata congelado", 1, "porção")],
       ["Aqueça a porção no micro-ondas por 2 minutos.", "Misture e sirva."],
       tags=["segura_crise", "macia"], energy="zero_esforco", thaw="otima", safe=True, kit=True, servings=1),
    _r("Vitamina leve / suplemento", "resgate", [("Suplemento ou vitamina", 1, "porção")],
       ["Prepare a porção do jeito que já costuma tolerar.", "Tome em golinhos."],
       tags=["segura_crise", "macia", "alta_densidade"], energy="zero_esforco", thaw="nao_testado", safe=True, kit=True, servings=1),
]

# Lista final que o ``seed_nutritionist_recipes`` percorre (a ordem é a da prateleira).
NUTRITIONIST_BASE_RECIPES: list[dict] = _CARBOIDRATOS + _PROTEINAS + _LEGUMES + _RESGATE
