# Feature Map — Makima Webapp

> Vocabulário compartilhado das telas da Makima **do ponto de vista do usuário** (rotas, abas/hashes, fluxos críticos e invariantes).
> Usado por **Maestro**, **Forja**, **Prisma** (nos portals `Desktop` e `Mobile` do `Preview`) e rotinas de QA visual.
> Detalhes técnicos de implementação vivem em [`FRONTEND.md`](FRONTEND.md) e [`API.md`](API.md).

---

## Como usar este mapa

- **Antes de implementar ou revisar UI:** localize o domínio na tabela abaixo para saber rota, hashes, API e o que **não pode quebrar**.
- **Pre-flight do Preview:** rode `./scripts/makima-check preview` antes de abrir `Desktop` (`1900×1204`) e `Mobile` (`400×844`).
- **Critério mínimo de QA visual (`Prisma`):** zero erro em `maestri portal logs`, layout íntegro em `Desktop` e `Mobile` (`< 640px`), claro/escuro e todos os invariantes do domínio preservados.

---

## Mapa de domínios e rotas

> **Padrão:** rota limpa pelo nome do agente (`/nami`, `/kaguya`, `/frieren`, `/akane`, `/marin`, `/mai`, `/komi`, `/violet`, `/yato`, `/kurisu`, `/futaba`, `/maomao`, `/avisos`). A coluna "Abas / Hashes" lista as telas; hoje elas são subcaminhos (`#livro/12` → `/frieren/livro/12`). Rotas antigas (`/tasks`, `/books`, `/journal`…) e `#hash` antigos redirecionam sozinhos; `makima://` vira barra limpa. Invariante: **`#pessoa/<id>` da Komi vira `/komi/pessoa/<id>` e o link antigo continua abrindo**.

| Domínio | Rota base | Abas / Hashes principais | API | Status DS | Invariantes críticos |
|---|---|---|---|---|---|
| **Makima (Hub)** | `/` | `#hoje`, `#conversar`, `#agentes` | `/api/hub/*`, `/api/chat/*` | migrating | Sempre HTTP 200 com blocos isolados; captura universal no topo sem perder texto; recarga automática não apaga tela com erro; **zero dado clínico de saúde no `/api/hub/summary`** |
| **Nami (Finanças)** | `/nami` | `#inicio`, `#lancamentos`, `#cartoes`, `#recorrentes`, `#resumo`, `#contas`, `#parcelamentos`, `#emprestimos`, `#orcamentos`, `#lista-compras` | `/api/finances/*` | conformant | Modo privacidade oculta valores; transferência tratada como par; lançar/excluir com Desfazer; datas em UTC-3 |
| **Kaguya (Tarefas & Agenda)** | `/kaguya` | `#hoje`, `#lista/<id>`, `#kanban/<id>`, `#matriz/<id>`, `#calendario`, `#eisenhower`, `#habitos`, `#metas`, `#experimentos`, `#foco`, `#organizar`, `#ajustes` | `/api/tasks/*`, `/api/kaguya/*` | conformant | Espaço global (`Tudo · Trabalho · Pessoal`) filtra todas as telas; zero streaks/culpa/cobrança; máx. 3 prioridades em destaque no Meu Dia; sem espelhar dados de saúde no Google Calendar |
| **Maomao (Nutrição)** | `/maomao` | `#hoje`, `#diario`, `#receitas` (sub-abas Freezer / Receitas), `#padroes` | `/api/maomao/*` | migrating | **Hoje** tem faixa da semana (seg a dom, dias futuros abrem só o planejamento por bloco, com atalho para o freezer) e 4 blocos em 3 estados (aberto / planejado / cuidado); **Diário** cobre 14 dias incluindo hoje, com resumo por dia; foto com IA em 2 passos (lê sem salvar, edita e só então salva); água tem "Outro volume" e "Desfazer último" sem meta. **Zero `--ds-danger`**, zero culpa/meta/streak/porcentagem; troca de período (14/30/60d) com erro mostra "Tentar de novo" e **nunca** mantém dados antigos silenciosamente; registro manual nunca escondido por erro do freezer; fotos servidas só com sessão; sem atribuição causal a alimentos |
| **Violet (Diário)** | `/violet` | `#hoje`, `#dia/<data>`, `#arquivo`, `#refletir`, `#insights`, `#cartas`, `#naodito`, `#emocoes`, `#valores`, `#pessoas`, `#tags` | `/api/journal/*` | conformant | Ler o dia não cria página vazia; texto de "Não ditos" borrado até tocar; privado (nunca vaza na semana do Hub); datas locais UTC-3 |
| **Frieren (Livros)** | `/frieren` | `#inicio`, `#biblioteca`, `#quero-ler`, `#wishlist`, `#diario`, `#estantes`, `#resenhas`, `#estatisticas`, `#livro/<id>` | `/api/books/*` | conformant | Respeita unidade do livro (páginas, capítulos, volumes) com faixa inicial/final; tolera `null` na borda |
| **Akane (Filmes)** | `/akane` | `#inicio`, `#diario`, `#filmes`, `#quero-ver`, `#listas`, `#etiquetas`, `#estatisticas`, `#filme/<id>` | `/api/movies/*` | conformant | Capas em pôster 2:3; tolera `tags: null` na borda; exclusão de sessão com Desfazer |
| **Marin (Animes)** | `/marin` | `#inicio`, `#catalogo`, `#quero-ver`, `#diario`, `#lancamentos`, `#estatisticas`, `#listas`, `#etiquetas`, `#anime/<id>` | `/api/animes/*` | conformant | Normalização MAL 0–10 ↔ 0–5 estrelas só na borda; horários JST/BRT coerentes |
| **Mai (Séries)** | `/mai` | `/mai/catalogo[/<status>]`, `/mai/diario`, `/mai/watchlist`, `/mai/proximos`, `/mai/estatisticas`, `/mai/serie/<id>` | `/api/series/*` | legacy | Datas de conclusão e próximos episódios em UTC-3 (`America/Sao_Paulo`) |
| **Futaba (Jogos)** | `/futaba` | `#catalogo`, `#backlog`, `#diario`, `#listas`, `#jogo/<id>`, `#lancamentos`, `#estatisticas`, `#sessao` | `/api/games/*` | conformant | Captura rápida `Jogo 2h30 ontem @steam` só salva direto com match único |
| **Komi (Pessoas)** | `/komi` | `#inicio`, `#pessoas`, `#datas`, `#estatisticas`, `#pessoa/<id>` | `/api/people/*` | conformant | **Nunca alterar o hash `#pessoa/<id>`** (usado por Violet e Kaguya); aviso explícito que Mesclar não desfaz; agente fora do ar mostra aviso sem quebrar Memória |
| **Kurisu (Caderno)** | `/kurisu` | Caderno de notas Markdown + RAG | `/api/kurisu/*`, `/api/rag/*` | migrating | Lazy-loaded; sem perda de texto em edição |
| **Kurisu (Flashcards)** | `/kurisu/cards`, `/kurisu/cards/leve`, `/kurisu/cards/revisar[/<deckId>]`, `/kurisu/cards/novo`, `/kurisu/cards/nota/<id>`, `/kurisu/cards/propostas`, `/kurisu/cards/modelos[/<id>]`, `/kurisu/cards/navegar` | Baralhos e opções de estudo, importação, revisão, editor de notas, modelos de card, busca com ações em massa (**Buscar cards**, em Baralhos ou por Ctrl+K) e propostas de melhoria da Kurisu (chega-se por **Propostas da Kurisu** em Baralhos ou por Ctrl+K). Ao editor se chega por **Novo card** (Baralhos ou Ctrl+K) e por **Editar** (tecla E ou Ações) na revisão | `/api/kurisu/cards/*` | migrating | Retomada com confirmação, revisão isolada em iframe e desfazer. Editor: escrever e salvar são os 2 passos (tipo e baralho lembrados; campos extras e etiquetas recolhidos); cada campo tem um botão Mídia (escolher arquivo, gravar até 3 min, gerar voz) e aceita imagem colada com Ctrl+V; a mídia aparece como item de ouvir e remover, toca um áudio por vez, e a gravação pode ser cancelada; um envio que falhou guarda o arquivo para tentar de novo (também ao sair e voltar), e salvar espera a pessoa enviar ou dispensar esse arquivo; avisos do servidor ao salvar aparecem na própria confirmação; criar, editar, apagar, fixar, descartar, adicionar e remover mídia, dispensar arquivo e cancelar gravação têm Desfazer no mesmo histórico das respostas da revisão (sempre a ação mais recente, com o nome dela no botão), que continua valendo depois de recarregar a página; nota mudada em outro lugar avisa, mantém o texto e oferece recarregar; duplicata avisa sem bloquear; erro, saída da tela ou recarga não perdem o texto; editar durante a revisão não perde o bloco nem o Desfazer. Oclusão de imagem (em Tipo de nota): escolher ou colar a imagem, arrastar para cobrir e salvar; agrupar máscaras em um card, cobrir todas ou só a perguntada; toda mudança no desenho tem Desfazer, e nota mudada em outro lugar junta as duas versões sem perder o desenho. Propostas: até 3 para decidir à vista, o resto e as já decididas recolhidos; o antes e o depois aparecem como texto, com o que mudou marcado, e os avisos do servidor à vista; Aprovar, Rejeitar, Desfazer lote e Reabrir têm Desfazer no mesmo histórico; nada muda nos cards sem aprovação. Modelos (por **Modelos de card** em Baralhos ou Ctrl+K): frente, verso e estilo com prévia ao vivo, campos e cards recolhidos; avisa antes de salvar o que muda nas notas; rascunho sobrevive a sair e recarregar; modelo com notas não é apagado. Opções do baralho: o essencial à vista e o resto em Avançado; diz para quais baralhos também valem. Tudo com Desfazer no mesmo histórico |
| **Yato (Viagens)** | `/yato` | `/yato/viagens`, `/yato/viagem/<id>`, `/yato/roteiro`, `/yato/mobilidade`, `/yato/orcamento`, `/yato/checklist` | `/api/travel/*` | legacy | Protocolo de 7 passos sempre um passo por vez; datas usam `isoDateOnly()` (nunca `slice(0,10)`) |
| **Avisos (Central)** | `/avisos` | Digests, lembretes, newsletters | `/api/notifications/*` | migrating | HTML sanitizado (`nh3`); auto-refresh sem apagar conteúdo em erro |
| **Design System** | `/design` | Referência viva de tokens, componentes e estados | — | conformant | Toda linha clicável usa `ListRow` com `onOpen` obrigatório; linha estática usa `InfoRow` |

---

## Checklist padrão de exploração (`Preview` Desktop + Mobile)

Para cada tela tocada na tarefa (ou na rotina pós-release):
1. `maestri portal navigate` para a rota/hash correspondente em `Desktop` e `Mobile`.
2. `maestri portal reload` e `maestri portal logs` — confirmar **zero** erros de console/runtime.
3. `maestri portal screenshot` em `Desktop` (`1900×1204`) e `Mobile` (`400×844`) — checar overflow horizontal, cortes de texto, contraste claro/escuro e botões clicáveis reais.
4. Para telas com múltiplos estados (carregando, vazio, erro, troca de filtro), conferir o **State Chart** entregue pelo `Forja` contra os estados reais na tela.
