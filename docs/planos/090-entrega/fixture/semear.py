"""Semear o Caderno de teste com as 23 notas do protótipo da spec 090.

Usa só a API HTTP do webapp (a mesma que a tela usa), então serve para qualquer servidor de TESTE.
Nunca aponte para produção: o script recusa qualquer endereço que não seja local.

Uso:
    SESSION_SECRET=teste-090 ALLOWED_EMAIL=teste@example.com \
        .venv/bin/python docs/planos/090-entrega/fixture/semear.py http://127.0.0.1:8097
"""

# json: transforma dicionários em texto para mandar à API; os: lê variáveis de ambiente.
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

# itsdangerous é a biblioteca que o backend usa para assinar o cookie de login.
import itsdangerous

# Raiz do repositório, calculada a partir da posição deste arquivo.
RAIZ = Path(__file__).resolve().parents[4]
BASE = "70 Documentação/Makima"
VISAO = f"{BASE}/01 - Visão Geral"


def cookie_de_sessao() -> str:
    """Gerar o cookie de login do servidor de teste.

    Returns:
        O par "nome=valor" pronto para o cabeçalho Cookie.

    Raises:
        KeyError: se SESSION_SECRET ou ALLOWED_EMAIL não estiverem definidos.
    """
    assinador = itsdangerous.URLSafeTimedSerializer(os.environ["SESSION_SECRET"], salt="makima-session")
    return "makima_session=" + assinador.dumps({"email": os.environ["ALLOWED_EMAIL"], "name": "Teste"})


def chamar(url_base: str, metodo: str, caminho: str, corpo: dict | None = None) -> dict:
    """Fazer uma chamada à API do Caderno e devolver a resposta já decodificada."""
    pedido = urllib.request.Request(
        url_base + "/api/kurisu" + caminho,
        method=metodo,
        data=None if corpo is None else json.dumps(corpo).encode(),
        headers={"Content-Type": "application/json", "Cookie": cookie_de_sessao()},
    )
    with urllib.request.urlopen(pedido, timeout=30) as resposta:
        return json.loads(resposta.read() or b"{}")


def nota(titulo: str, tipo: str, corpo: str) -> str:
    """Montar o Markdown de uma nota curta: propriedade `tipo`, título e texto."""
    return f"---\ntipo: {tipo}\n---\n# {titulo}\n\n{corpo}\n"


def nota_principal() -> str:
    """Ler a nota "Primeiros Passos" direto do guia visual, para não duplicar o texto."""
    guia = (RAIZ / "docs/planos/090-kurisu-caderno/visual.md").read_text(encoding="utf-8")
    return re.search(r"```markdown\n(.*?)\n```", guia, re.S).group(1) + "\n"


def desenho() -> str:
    """Montar a nota de desenho no formato do plugin Excalidraw (duas caixas e uma seta)."""
    # Campos que todo elemento do Excalidraw tem; o resto a biblioteca completa ao abrir.
    comum = {"angle": 0, "strokeColor": "#1e1e1e", "backgroundColor": "transparent", "fillStyle": "solid",
             "strokeWidth": 2, "strokeStyle": "solid", "roughness": 1, "opacity": 100, "groupIds": [],
             "frameId": None, "roundness": None, "seed": 1, "version": 1, "versionNonce": 1,
             "isDeleted": False, "boundElements": None, "updated": 1, "link": None, "locked": False}
    texto = {"fontSize": 20, "fontFamily": 5, "textAlign": "left", "verticalAlign": "top",
             "containerId": None, "lineHeight": 1.25, "autoResize": True}
    elementos = [
        {**comum, "id": "cxNotas", "type": "rectangle", "x": 0, "y": 0, "width": 180, "height": 80},
        {**comum, **texto, "id": "txNotas", "type": "text", "x": 50, "y": 28, "width": 80, "height": 25,
         "text": "Notas", "originalText": "Notas"},
        {**comum, "id": "cxCards", "type": "rectangle", "x": 320, "y": 0, "width": 180, "height": 80},
        {**comum, **texto, "id": "txCards", "type": "text", "x": 370, "y": 28, "width": 80, "height": 25,
         "text": "Cartões", "originalText": "Cartões"},
        {**comum, "id": "seta", "type": "arrow", "x": 185, "y": 40, "width": 130, "height": 0,
         "points": [[0, 0], [130, 0]], "startArrowhead": None, "endArrowhead": "arrow",
         "startBinding": None, "endBinding": None, "lastCommittedPoint": None},
    ]
    cena = {"type": "excalidraw", "version": 2, "source": "makima", "elements": elementos,
            "appState": {"viewBackgroundColor": "transparent", "gridSize": None}, "files": {}}
    return ("---\nexcalidraw-plugin: parsed\ntags: [excalidraw]\ntipo: desenho\n---\n# Excalidraw\n\n"
            "# Excalidraw Data\n\n## Text Elements\nNotas ^txNotas\nCartões ^txCards\n\n%%\n## Drawing\n"
            f"```json\n{json.dumps(cena, ensure_ascii=False)}\n```\n%%\n")


def notas() -> list[tuple[str, str, str]]:
    """Listar as 23 notas do protótipo como (pasta, título, texto em Markdown)."""
    lista = [(VISAO, "Primeiros Passos", nota_principal())]
    for pasta, titulo, tipo, corpo in [
        ("00 Inbox", "Ideias para organizar", "ideia", "Separar as referências de leitura das anotações de trabalho."),
        ("10 Diário", "19 de dezembro", "diario", "Hoje organizei as primeiras notas do Caderno."),
        ("20 Notas", "Atalhos do Caderno", "nota", "Use a busca para encontrar um trecho ou abra uma pasta para navegar pelos arquivos."),
        ("30 Temas", "Aprendizagem", "estudo", "Uma pergunta curta pode virar um cartão de revisão."),
        ("40 Biblioteca", "Leituras em andamento", "leitura", "Reunir os trechos que quero revisitar."),
        ("50 Mídia", "Lista de filmes", "lista", "Filmes para o fim de semana."),
        (VISAO, "Canais de Acesso", "documentacao", "A Makima acompanha você no Telegram, WhatsApp, Discord e na web.\n\n## No computador\nUse `Ctrl+K` para navegar pelas telas."),
        (VISAO, "Como Funciona na Prática", "documentacao", "Você escreve em linguagem natural. A Makima identifica o assunto e chama o especialista responsável.\n\n## Uma conversa, vários assuntos\nUma compra vai para a Nami. Uma ideia pode virar uma nota na Kurisu."),
        (VISAO, "O que é a Makima", "documentacao", "A Makima é um ecossistema de assistentes pessoais que reúne tarefas, finanças, leituras e conhecimento.\n\n## Por onde começar\nEscolha algo que já faz parte do seu dia."),
    ]:
        lista.append((pasta, titulo, nota(titulo, tipo, corpo)))
    # Pastas 02 a 08 da documentação, uma nota em cada (mesma ordem do protótipo).
    for numero, (pasta, titulo, corpo) in enumerate([
        ("Por que a Makima Existe", "Uma entrada para o dia", "Reunir informações que ficavam espalhadas entre vários aplicativos."),
        ("Conceitos Fundamentais", "Especialistas", "Cada área é cuidada por um agente com suas próprias ferramentas."),
        ("Núcleo Diário", "Rotina", "Tarefas, despesas e diário ficam a um passo de distância."),
        ("Agentes", "Kurisu", "O Caderno guarda suas notas em Markdown e conecta ideias por links internos."),
        ("Automações", "Avisos", "Os avisos ficam reunidos na central da Makima."),
        ("Referência Rápida", "Atalhos", "Abra o seletor de notas com Ctrl+O."),
        ("Bastidores e Arquitetura", "Hermes", "O Hermes recebe as mensagens e conversa com os agentes via MCP."),
    ], start=2):
        lista.append((f"{BASE}/0{numero} - {pasta}", titulo, nota(titulo, "documentacao", corpo)))
    lista += [
        (BASE, "00 - Índice Geral", nota("00 - Índice Geral", "documentacao", "Visão geral · Núcleo diário · Agentes · Automações")),
        ("90 Sistema", "Convenções", nota("Convenções", "sistema", "Use títulos curtos e links entre notas.")),
        ("Modelos", "Nota de leitura", nota("Nota de leitura", "modelo", "## Ideia principal\n\n## Trechos")),
        ("", "Índice", nota("Índice", "nota", "Minhas notas, referências e leituras.")),
        ("20 Notas", "Código", '---\ntipo: codigo\nlinguagem: python\n---\n# Filtrar notas por tag\n\nEsta função devolve os títulos das notas que têm a tag escolhida.\n\n```python title="Filtrar notas por tag" {2}\ndef por_tag(notas, tag):\n    return [n["titulo"] for n in notas if tag in n["tags"]]\n```\n'),
        ("20 Notas", "Excalidraw", desenho()),
    ]
    return lista


def main() -> None:
    """Criar as notas no servidor indicado e fixar as duas favoritas do cenário."""
    url_base = sys.argv[1].rstrip("/")
    # Trava de segurança: só aceita servidor na própria máquina.
    if urllib.parse.urlparse(url_base).hostname not in {"127.0.0.1", "localhost", "::1"}:
        sys.exit("Recusado: a fixture só roda em servidor de teste local.")
    # Se já há notas, não duplica (rodar duas vezes não faz mal).
    if chamar(url_base, "GET", "/tree")["counts"]["all"]:
        sys.exit("O banco já tem notas: recrie o banco descartável antes de semear.")
    for pasta, titulo, texto in notas():
        criada = chamar(url_base, "POST", "/notes", {"folder": pasta, "title": titulo, "body": texto})
        if titulo in {"Canais de Acesso", "Atalhos do Caderno"}:
            chamar(url_base, "PATCH", f"/notes/{criada['note']['id']}", {"pinned": True})
    print(chamar(url_base, "GET", "/tree")["counts"])


if __name__ == "__main__":
    main()
