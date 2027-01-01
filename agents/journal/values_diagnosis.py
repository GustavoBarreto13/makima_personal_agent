"""Avaliação dos Valores — o roteiro e o diagnóstico (spec 076). Motor PURO, sem banco.

A avaliação tem três fases:
    I.  descrição qualitativa das 12 áreas da vida (o "você ideal" em cada uma);
    II. seis notas de 1 a 10 por área (possibilidade, importância atual e geral, ação na semana
        passada, satisfação com essa ação e preocupação);
    III. narrativa (uma frase de direção por área) e ações compromissadas nas áreas críticas.

Aqui vivem o roteiro (textos que o front e o Hermes mostram — uma fonte só) e as contas do
diagnóstico: as "áreas de alerta" (importa muito, a ação satisfaz pouco e preocupa) e o gap.
"""

from __future__ import annotations

from statistics import mean

# Nomes das 6 notas (1 a 10) dadas a cada área; a ordem é a do formulário.
SCORE_FIELDS = ("possibility", "importance_now", "importance_general", "action", "satisfaction", "concern")

# Roteiro das 6 notas: rótulo, pergunta de ajuda e o que significam as pontas 1 e 10 (fonte única para front e Hermes).
SCORES: tuple[dict, ...] = (
    {"key": "possibility", "label": "Possibilidade",
     "help": "Algo muito importante pode acontecer nessa área, seja bom ou ruim?",
     "low": "nada possível", "high": "muito possível"},
    {"key": "importance_now", "label": "Importância atual",
     "help": "Quanto essa área importa para você agora?",
     "low": "não importa", "high": "importa muito"},
    {"key": "importance_general", "label": "Importância geral",
     "help": "E na sua vida como um todo? Pode ser bem diferente de agora.",
     "low": "não importa", "high": "importa muito"},
    {"key": "action", "label": "Ação na semana passada",
     "help": "Quanto você agiu nessa direção na semana passada? Só nela, sem contar antes.",
     "low": "nada", "high": "muito"},
    {"key": "satisfaction", "label": "Satisfação com a ação",
     "help": "Você está satisfeito com o que fez na semana passada? Dá para ter feito pouco e estar satisfeito, se era o que cabia.",
     "low": "nem um pouco", "high": "totalmente"},
    {"key": "concern", "label": "Preocupação",
     "help": "Quanto te preocupa essa área não andar como você quer? É a única nota em que 10 é o lado desconfortável.",
     "low": "nada", "high": "muito"},
)

# As 12 áreas da vida avaliadas. Cada uma traz, para a tela (spec 076, ampliado com o que ajudou no uso real):
#   about          o que entra na área
#   not_about      o que ela NÃO pergunta (evita ler a área como "tenho problemas aqui?")
#   start          uma pergunta só, a partir de uma lembrança concreta: é mais fácil do que pensar no abstrato
#   stem           começo de frase para fechar o texto com um jeito de ser
#   examples       finais possíveis para essa frase, só para destravar
#   questions      perguntas-guia para ir mais fundo
#   care           um cuidado próprio da área (opcional)
#   action_hint    o que conta como ação na hora de dar a nota
#   small_action   exemplo de ação pequena para a etapa final, com a versão do dia difícil
# Os exemplos são genéricos de propósito: o repositório é público e a avaliação é pessoal.
DOMAINS: tuple[dict, ...] = (
    {"key": "familia", "label": "Relações familiares",
     "about": "O tipo de filho, irmão ou parente que você quer ser. Parceiro(a) e filhos têm áreas próprias.",
     "not_about": "Não é sobre como a sua família é, nem sobre ter problemas com ela.",
     "start": "Escolha uma pessoa da família. Como você gostaria de ser com ela?",
     "stem": "Com essa pessoa, quero ser alguém que…",
     "examples": ("escuta sem se irritar.", "aparece de vez em quando, mesmo que por mensagem.", "diz não sem culpa."),
     "questions": ("Que tipo de filho, irmão ou parente você gostaria de ser?",
                   "Como você trataria essas pessoas no seu melhor dia?",
                   "Que qualidades você quer que essas relações tenham?"),
     "care": "Se for um assunto difícil, algo como “quero ser respeitoso e manter meus limites” também é um valor.",
     "action_hint": "Uma conversa, uma ajuda ou resolver algo por alguém já contam.",
     "small_action": "Mandar uma mensagem a alguém da família perguntando de algo que a pessoa contou. Dia difícil: só um “lembrei de você”."},
    {"key": "intimidade", "label": "Casamento / relações íntimas",
     "about": "O tipo de parceiro(a) que você quer ser. Vale igual se você está com alguém, solteiro ou sem vontade de namorar agora.",
     "not_about": "Não é sobre como a outra pessoa deveria ser. Foque na sua parte.",
     "start": "Num dia comum, o que você gostaria que a pessoa sentisse por estar com você?",
     "stem": "No dia a dia, quero ser um(a) parceiro(a) que…",
     "examples": ("é sincero sobre o que sente, mesmo quando é desconfortável.", "ouve sem julgar.", "está junto sem deixar de ter o próprio espaço."),
     "questions": ("Que tipo de parceiro(a) você quer ser?",
                   "Como você quer tratar quem divide a vida com você?",
                   "Que relação você quer construir, e o que você traz para ela?"),
     "action_hint": "Conta mesmo sem estar com alguém: ser mais aberto, paciente ou confiável com quem está por perto.",
     "small_action": "Dizer a alguém próximo uma coisa boa que você pensa e costuma guardar. Dia difícil: escrever só para você."},
    {"key": "parentalidade", "label": "Parentalidade",
     "about": "O tipo de pai ou mãe que você é ou gostaria de ser, hoje ou no futuro.",
     "not_about": "Se não tem a ver com você, pular é uma resposta válida.",
     "start": "O que você quer que um filho sinta ao seu lado?",
     "stem": "Quero ser um pai ou uma mãe que…",
     "examples": ("escuta antes de corrigir.", "brinca com atenção inteira, mesmo que por pouco tempo.", "pede desculpa quando erra."),
     "questions": ("Que tipo de pai ou mãe você quer ser?",
                   "O que você levaria da sua criação, e o que faria diferente?"),
     "action_hint": "Alguns minutos de atenção de verdade já contam.",
     "small_action": "Passar 10 minutos fazendo o que a criança escolher. Dia difícil: um abraço sem pressa."},
    {"key": "amizades", "label": "Amizades / vida social",
     "about": "O que é, para você, ser um bom amigo, e como você quer agir nas amizades.",
     "not_about": "Não é sobre quantos amigos você tem nem com que frequência fala com eles.",
     "start": "Pense em um amigo e num momento em que você gostou de como agiu com ele. O que você fez?",
     "stem": "Quero ser um amigo que…",
     "examples": ("aparece quando a coisa aperta, mesmo sem falar todo dia.", "comemora as coisas boas dos outros.", "pode sumir um tempo e voltar sem climão."),
     "questions": ("Que tipo de amigo você gostaria de ser?",
                   "Como seria uma amizade ideal do seu lado da relação?"),
     "action_hint": "Responder, ouvir, chamar ou lembrar de alguém. Uma mensagem só já conta.",
     "small_action": "Retomar com um amigo algo que ele contou. Dia difícil: “lembrei de você, não precisa responder”."},
    {"key": "carreira", "label": "Carreira / emprego",
     "about": "O trabalho que você gostaria de fazer, por que ele te atrai e como você quer ser com as pessoas dele.",
     "not_about": "Não é sobre o que é realista hoje. Gostar da função e não gostar do ambiente são coisas diferentes.",
     "start": "Se tudo fosse possível, que trabalho você gostaria de fazer, e por quê?",
     "stem": "No trabalho, quero ser alguém que…",
     "examples": ("faz algo de que se orgulha.", "ajuda os outros a melhorar.", "é firme sem perder o respeito."),
     "questions": ("O que te atrai nesse trabalho ideal?",
                   "Que tipo de colega você quer ser?",
                   "Como você quer agir com quem está acima de você, principalmente quando discorda?"),
     "action_hint": "Conta o que você fez na direção que escreveu, não o quanto a empresa te agradou.",
     "small_action": "Separar 15 minutos para algo do trabalho de que você se orgulhe. Dia difícil: anotar uma coisa que deu certo."},
    {"key": "educacao", "label": "Educação / desenvolvimento pessoal",
     "about": "O que você quer aprender e que tipo de aprendiz quer ser. Vale curso, livro, idioma, prática ou conversa.",
     "not_about": "Não é sobre diploma nem sobre quanto você estuda hoje.",
     "start": "Lembre de algo que você aprendeu porque quis, sem ninguém mandar. O que tinha de bom naquilo?",
     "stem": "Quero ser alguém que aprende…",
     "examples": ("por curiosidade, sem precisar que tudo vire resultado.", "fazendo, errando e ajustando.", "um pouco de cada vez, sem se cobrar por pausar."),
     "questions": ("Se nada te cobrasse resultado, o que você iria querer aprender?",
                   "Como você quer usar ou dividir o que aprende?"),
     "care": "Querer aprender muitas coisas não obriga a fazer todas ao mesmo tempo.",
     "action_hint": "Dez minutos ou um vídeo por vontade própria já contam.",
     "small_action": "Ver um vídeo curto sobre um assunto que te deixa curioso. Dia difícil: só anotar a curiosidade."},
    {"key": "lazer", "label": "Recreação / diversão",
     "about": "Como você quer se divertir e descansar: hobbies, jogos, passeios, esporte ou não fazer nada.",
     "not_about": "O descanso não precisa ser merecido nem servir para alguma coisa.",
     "neighbor": "Se é para aprender ou melhorar, vai em Educação. Aqui é só pelo prazer.",
     "start": "Lembre da última vez em que você se divertiu e esqueceu do celular ou da hora. O que estava fazendo?",
     "stem": "Quero ser alguém que se diverte…",
     "examples": ("sem culpa por não estar produzindo.", "com coisas simples.", "sozinho quando precisa, e junto quando dá vontade."),
     "questions": ("Num dia livre de verdade, o que você faria?",
                   "Como você queria se sentir no fim desse dia?"),
     "care": "Se vier “não quero mais…”, pergunte também: no lugar disso, o que eu quero?",
     "action_hint": "Conta o quanto foi porque você quis, não a quantidade.",
     "small_action": "Fazer uma coisa só por prazer, sem precisar render nada. Dia difícil: uma música inteira, sem fazer mais nada."},
    {"key": "espiritualidade", "label": "Espiritualidade",
     "about": "O que essa palavra significar para você: religião, natureza, arte, silêncio ou fazer parte de algo maior.",
     "not_about": "Não precisa acreditar em nada específico. “Isso não é para mim” também é uma resposta.",
     "start": "Lembre de um momento em que você se sentiu pequeno de um jeito bom. Onde estava?",
     "stem": "Para mim, espiritualidade é… Quero viver isso…",
     "examples": ("parando para prestar atenção.", "do meu jeito, sem precisar de regra.", "como uma pergunta aberta, com curiosidade."),
     "questions": ("O que te faz sentir que a vida é maior do que o dia a dia?",
                   "Como você gostaria de viver isso no cotidiano?"),
     "action_hint": "Um momento de silêncio, de natureza ou de fé já conta.",
     "small_action": "5 minutos sem tela num lugar que te acalma. Dia difícil: três respirações com calma."},
    {"key": "comunidade", "label": "Vida em comunidade",
     "about": "Como você quer contribuir com pessoas além da família, dos amigos e do trabalho: causas, voluntariado, bairro, grupos.",
     "not_about": "Não é uma prova de bondade. Se só vier “eu deveria”, pode deixar curto ou pular.",
     "start": "O que te incomoda de verdade no mundo? E o que você quer defender no lugar?",
     "stem": "Quero ser alguém que contribui…",
     "examples": ("ensinando o que sabe a quem não teve acesso.", "em coisas pequenas e pontuais, sem ir além do que consegue.", "cuidando do lugar onde vive."),
     "questions": ("Que contribuição você quer dar?",
                   "Se pudesse melhorar uma coisa na vida de quem nem conhece, o que seria?"),
     "action_hint": "Um gesto de apoio ou ir a um encontro só para ouvir já conta.",
     "small_action": "Dizer a alguém que faz algo bom o que isso significou para você. Dia difícil: salvar o contato para depois."},
    {"key": "saude", "label": "Autocuidado físico / saúde",
     "about": "Como você quer cuidar de si: sono, comida, movimento, consultas, descanso e cabeça também.",
     "not_about": "Não é sobre ter saúde perfeita, nem sobre peso ou aparência. Pense no corpo que você tem.",
     "start": "Como você cuidaria de alguém que ama e que tivesse o seu corpo e a sua rotina?",
     "stem": "Quero cuidar de mim…",
     "examples": ("com a mesma paciência que tenho com os outros.", "fazendo o mínimo nos dias difíceis, sem achar que falhei.", "pedindo ajuda quando preciso."),
     "questions": ("Num dia em que você se sentiu bem cuidado, o que tinha acontecido?",
                   "O que você quer entender melhor sobre o seu corpo?"),
     "care": "Se vier muito “tenho que”, troque por “quero me cuidar assim”. O plano fica para a etapa das ações, com uma frente por vez.",
     "action_hint": "Planejar uma refeição, marcar uma consulta ou descansar quando precisou também é cuidado.",
     "small_action": "Escolher uma frente só e dar um passo, como preparar uma refeição simples. Dia difícil: só escolher qual."},
    {"key": "ambiente", "label": "Ambiente / sustentabilidade",
     "about": "Sua relação com a natureza e com os lugares por onde passa, e o que você consome e descarta.",
     "not_about": "Não é uma prova de quem recicla mais. Uma ou duas linhas bastam.",
     "neighbor": "O que você quer fazer pelas pessoas vai em Comunidade. Aqui é pela natureza.",
     "start": "Que lugar ao ar livre te faz bem, e como você quer tratar lugares assim?",
     "stem": "Quero ser alguém que…",
     "examples": ("usa bem o que já tem, antes de comprar outro.", "passa mais tempo perto da natureza.", "faz a sua parte no que dá, sem culpa pelo resto."),
     "questions": ("Que impacto você quer ter no ambiente?",
                   "Que atitudes mostrariam esse cuidado?"),
     "action_hint": "Consertar, reaproveitar ou passar um tempo ao ar livre já conta.",
     "small_action": "Passar 15 minutos ao ar livre. Dia difícil: abrir a janela e olhar para fora."},
    {"key": "arte", "label": "Arte / estética",
     "about": "O lugar da arte e da beleza na sua vida, no que você aprecia e no que você cria.",
     "not_about": "Não precisa ser bom em nada.",
     "neighbor": "Se você já falou de arte em Carreira, Educação ou Recreação, não repita. Escreva aqui o que une tudo isso.",
     "start": "Lembre de uma obra que mudou alguma coisa em você. O que ela fez?",
     "stem": "Quero ser alguém que…",
     "examples": ("se deixa tocar pela arte, mesmo quando dói.", "cria sem precisar ser bom, só para pôr algo no mundo.", "repara na beleza das coisas comuns."),
     "questions": ("Você quer criar, apreciar, ou os dois?",
                   "Se ninguém nunca fosse ver, o que você criaria mesmo assim?"),
     "action_hint": "Ver algo com atenção, escrever uma linha sobre isso ou criar qualquer coisa já conta.",
     "small_action": "Rabiscar, fotografar ou cantar algo por 10 minutos. Dia difícil: olhar com calma uma imagem de que você gosta."},
)
# Só as chaves, para validar entradas ("familia", "saude"...).
DOMAIN_KEYS = tuple(d["key"] for d in DOMAINS)

# Textos de abertura que explicam como responder (não é teste; valor ≠ objetivo; mundo ideal; uma área já vale).
INTRO: tuple[dict, ...] = (
    {"title": "Não existe certo ou errado",
     "body": "Isto não é um teste moral nem psicológico. É o seu mapa de vida. Responda como se ninguém jamais fosse ler."},
    {"title": "Objetivo não é valor",
     "body": ("Um objetivo tem início, meio e fim — casar, se formar. Um valor é uma direção contínua, sem linha de "
              "chegada — ser um parceiro carinhoso, um estudante dedicado. Você sempre pode ser mais carinhoso, "
              "não importa o quanto já seja. E dá para agir num valor mesmo sem o objetivo: quem não está num "
              "relacionamento pode se preparar para ser um parceiro carinhoso.")},
    {"title": "O mundo ideal",
     "body": ("Responda pensando no que realmente importa num cenário sem obstáculos. Não o que é 'realista', nem o "
              "que os outros acham que você merece: imagine uma varinha mágica e tudo possível. Se uma área não "
              "tem valor para você, pule sem culpa.")},
    {"title": "Uma área já vale",
     "body": ("Você pode descrever só uma área, pular as outras e concluir. Depois, Refazer traz tudo o que você "
              "escreveu. Para deixar uma área de fora, use “Pular esta área”: se ela só ficar em branco, as notas "
              "dela ainda aparecem. Pode parar quando quiser, porque tudo salva sozinho.")},
)

# Dicas que valem para a etapa inteira, mostradas junto de cada tela (uma lista curta por etapa).
TIPS: dict[str, tuple[str, ...]] = {
    "describe": (
        "Uma ou duas frases bastam, e desabafar antes também vale.",
        "Pense no mundo ideal: com tempo, dinheiro e energia.",
        "Foque na sua parte, não no que depende dos outros.",
        "Já está bom? Se tem uma frase dizendo como você quer ser, está.",
    ),
    "score": (
        "Vá no primeiro número que vier à cabeça. Na dúvida entre dois, qualquer um serve.",
        "Nota baixa descreve a semana, não você.",
        "Se a semana foi fora do comum, responda como ela foi: o check-in semanal atualiza depois.",
    ),
    "diagnosis": (
        "É um mapa, não um boletim. Distância grande quer dizer “isso importa e está precisando de espaço”.",
        "Veja também o que está bem: números próximos mostram o que já funciona.",
        "O alerta só aparece quando a preocupação também é alta. Por isso, olhe a lista inteira.",
        "Não precisa resolver tudo: no fim você escolhe de 1 a 3 áreas, e uma só já está ótimo.",
    ),
    "narrative": (
        "Dá para praticar num dia ruim, nem que seja um pouquinho? Então é uma boa direção.",
        "Se a mesma ideia aparece em mais de uma área, ela costuma ser um valor central.",
        "Pode deixar em branco: a Violet usa o texto que você já escreveu.",
    ),
    "commit": (
        "Escolha a que der mais vontade, não a mais importante.",
        "Pense em algo para fazer uma vez na semana, não todo dia.",
        "Já deixe pronta a versão do dia difícil. Ela vale tanto quanto a outra.",
        "Se a semana passar sem acontecer, é só diminuir o passo.",
    ),
}

# Pergunta final da avaliação, usada para extrair ações concretas nas áreas críticas.
KEY_QUESTION = "O que você pode fazer de concreto ao longo da próxima semana para começar a agir alinhado a este valor e aumentar sua satisfação?"

# Trechos que sugerem objetivo (com fim) em vez de valor (direção) — dica, nunca bloqueio. Só expressões
# inequívocas: palavras soltas como "conseguir", "virar", "perder" e "ter um" aparecem em qualquer texto
# ("conseguir ouvir melhor") e faziam a dica aparecer à toa.
_GOAL_HINTS = ("casar", "me formar", "comprar um", "comprar uma", "conseguir um", "conseguir uma", "passar em",
               "atingir", "ser promovido", "ser promovida", "emagrecer", "perder peso", "ganhar dinheiro")
# Na área de família, cônjuge e filhos têm áreas próprias.
_FAMILY_SPLIT_HINTS = ("esposa", "esposo", "marido", "mulher", "namorad", "noiv", "cônjuge", "conjuge",
                       "meu filho", "minha filha", "meus filhos", "minhas filhas")


def text_hints(domain_key: str, text: str) -> list[str]:
    """Dicas inline do roteiro (sem IA) para o texto da Fase I de uma área."""
    # Minúsculas para comparar sem se importar com maiúsculas; None vira texto vazio.
    t = (text or "").lower()
    hints = []
    if domain_key == "familia" and any(h in t for h in _FAMILY_SPLIT_HINTS):
        hints.append("Cônjuge e filhos têm áreas próprias (relações íntimas e parentalidade) — aqui é o resto da família.")
    # O espaço antes da palavra evita falso positivo no meio de outra (ex.: "ter um" dentro de "outer um").
    if any(f" {h}" in f" {t}" for h in _GOAL_HINTS):
        hints.append("Tem um objetivo aqui, com linha de chegada. Pode deixar: só acrescente o jeito de ser por trás dele.")
    return hints


def importance(area: dict) -> int | None:
    """Importância da área: a maior entre "agora" e "em geral" (``None`` se nenhuma foi respondida)."""
    vals = [area.get("importance_now"), area.get("importance_general")]
    # Descarta notas não respondidas; 0 é nota válida, por isso compara com None (não "if v").
    vals = [v for v in vals if v is not None]
    return max(vals) if vals else None


def is_alert(area: dict) -> bool:
    """Área de alerta: importância (atual ou geral) 8–10, satisfação com a ação 1–4 e preocupação alta (7+)."""
    imp, sat, worry = importance(area), area.get("satisfaction"), area.get("concern")
    # Área pulada ou com nota faltando nunca é alerta; os limiares (8 / 4 / 7) vêm do roteiro da avaliação.
    return (not area.get("skipped") and imp is not None and sat is not None and worry is not None
            and imp >= 8 and sat <= 4 and worry >= 7)


def gap(area: dict) -> int | None:
    """Importância − satisfação com a ação (quanto maior, maior o desalinhamento)."""
    imp, sat = importance(area), area.get("satisfaction")
    return imp - sat if imp is not None and sat is not None else None


def diagnose(areas: list[dict]) -> dict:
    """Diagnóstico das lacunas ("o ponto cego").

    Args:
        areas: Uma por domínio — ``{domain_key, skipped, possibility, importance_now,
            importance_general, action, satisfaction, concern}`` (notas podem faltar).

    Returns:
        ``{"alerts": [domain_key…] (pior primeiro), "ranked": [{domain_key, label, importance,
        satisfaction, action, concern, gap, alert}] por gap desc, "complete": bool,
        "avg_satisfaction", "avg_action"}``.
    """
    labels = {d["key"]: d["label"] for d in DOMAINS}
    # Áreas puladas ("não tem valor para mim") ficam fora de todas as contas.
    active = [a for a in areas if not a.get("skipped")]
    ranked = []
    for a in active:
        g = gap(a)
        ranked.append({
            "domain_key": a["domain_key"], "label": labels.get(a["domain_key"], a["domain_key"]),
            "importance": importance(a), "satisfaction": a.get("satisfaction"), "action": a.get("action"),
            "concern": a.get("concern"), "gap": g, "alert": is_alert(a),
        })
    # Ordem: alertas primeiro, depois maior lacuna (gap sem valor vai pro fim), desempata pela preocupação.
    ranked.sort(key=lambda r: (not r["alert"], -(r["gap"] if r["gap"] is not None else -99), -(r["concern"] or 0)))
    # "Completa" = há áreas ativas e todas têm as 6 notas respondidas.
    complete = bool(active) and all(all(a.get(f) is not None for f in SCORE_FIELDS) for a in active)
    sats = [a["satisfaction"] for a in active if a.get("satisfaction") is not None]
    acts = [a["action"] for a in active if a.get("action") is not None]
    return {
        "alerts": [r["domain_key"] for r in ranked if r["alert"]],
        "ranked": ranked,
        "complete": complete,
        "avg_satisfaction": round(mean(sats), 1) if sats else None,
        "avg_action": round(mean(acts), 1) if acts else None,
    }


def evolution(versions: list[dict]) -> dict:
    """Evolução por área entre versões da avaliação (mais antiga → mais nova).

    Args:
        versions: ``[{"completed_at", "areas": [...]}]``.

    Returns:
        ``{domain_key: [{"at", "gap", "satisfaction", "action"}]}``.
    """
    # Uma série (lista no tempo) por área, para o gráfico de evolução.
    out: dict[str, list] = {}
    for v in versions:
        for a in v.get("areas", []):
            if a.get("skipped"):
                continue
            out.setdefault(a["domain_key"], []).append({
                "at": v.get("completed_at"), "gap": gap(a), "satisfaction": a.get("satisfaction"), "action": a.get("action"),
            })
    return out


def checkin_trend(checkins: list[dict]) -> dict:
    """Tendência dos check-ins semanais por área (última semana vs. média das anteriores).

    Args:
        checkins: ``[{"week_start", "domain_key", "action", "satisfaction"}]``.

    Returns:
        ``{domain_key: {"last": {...}, "prev_avg_satisfaction": float|None, "trend": "up"|"down"|"flat"}}``.
    """
    # Agrupa por área, já em ordem cronológica (a data vem em texto ISO, que ordena certo).
    by: dict[str, list] = {}
    for c in sorted(checkins, key=lambda c: str(c["week_start"])):
        by.setdefault(c["domain_key"], []).append(c)
    out = {}
    for k, cs in by.items():
        # `last` = semana mais recente; `prev` = satisfação das semanas anteriores (para a média).
        last = cs[-1]
        prev = [c["satisfaction"] for c in cs[:-1] if c.get("satisfaction") is not None]
        prev_avg = round(mean(prev), 1) if prev else None
        trend = "flat"
        if prev_avg is not None and last.get("satisfaction") is not None:
            d = last["satisfaction"] - prev_avg
            # Variação de pelo menos 1 ponto conta como mudança; menos que isso é "estável".
            trend = "up" if d >= 1 else "down" if d <= -1 else "flat"
        out[k] = {"last": last, "prev_avg_satisfaction": prev_avg, "trend": trend}
    return out
