# Flashcards: tela de cards no modelo do navegador do Anki

## Contexto
A tela "Cards" do baralho (`DeckCardsScreen.tsx`) não serve para organizar. No "Japanese - Kana" (244 cards) cada linha mostra só o `id` (10, 12, 16…), nada diz se é Hiragana ou Katakana, e não dá para ordenar nem filtrar. Mover e etiquetar ficam em outra tela ("Buscar cards", no menu Mais).

**Pedido do Gustavo:** tabela + painel, para ligar/desligar blocos, separar em grupos e editar. E **usar tudo o que o deck importado traz, como no Anki**. Reordenar a fila de estudo fica de fora.

## Como fica
Uma tela só, no lugar de "Cards do baralho" e "Buscar cards":

```
[Filtros] [Buscar…]                     [Cards|Notas] [Colunas]   244 cards
▸ Hoje          │ ☐ Frente Verso  Tipo     Próxima  Ativo │ Prévia do card
▸ Bandeiras     │ ☐ あ     a · ア Hiragana Novo #1  ●     │   ア
▸ Estado        │ ☑ ア     a · あ Katakana Novo #72 ●     │ todos os campos
▾ Tipos de card │                                         │ etiquetas
   Hiragana 122 │                                         │ Informações
▸ Baralhos      │ [1 selecionado] Desativar · Reativar    │ [Salvar]
▸ Etiquetas     │                 Mover · Etiquetas · Mais│
```

**Filtros** (árvore como a do Anki; abre e fecha, seções recolhidas, só aparece o que tem cards, com contagem):
- Hoje: adicionados, estudados, errados, para hoje
- Bandeiras · Estado (novo, aprendendo, revisão, suspenso, enterrado)
- Baralhos e subbaralhos · Tipos de nota e tipos de card
- Etiquetas em árvore (`JLPT::N5`) e "Sem etiqueta"

Um filtro por seção; seções se combinam. Também vale a busca escrita do Anki.

**Colunas** (escolhidas no botão "Colunas", lembradas, ordenáveis pelo cabeçalho como no Anki): campo de ordenação, frente, verso, tipo de card, tipo de nota, baralho, etiquetas, próxima revisão ("Novo #N" para novos), intervalo, estabilidade, dificuldade, chance de lembrar, revisões, esquecimentos, criado, modificado. Frente, verso e etiquetas não ordenam. De início: frente, verso, tipo, próxima revisão, mais etiquetas quando o baralho tiver.

**Uso**
- Desligar um bloco: clicar em "Katakana" → marcar todos → Desativar. Um Desfazer volta o lote.
- Separar: marcar → Mover → **Novo subbaralho**, sem sair da tela.
- Editar: clicar na linha abre o painel; salvar o mantém aberto; ↑/↓ troca de card.
- Tela estreita: lista com a frente em destaque e "Tipo · Estado"; filtros em gaveta; tocar abre o editor; segurar seleciona.

## Mudanças

### Servidor (`agents/kurisu/cards/`)
- `templates.py`: `field_names(template)` sobre o `_parse` existente.
- `browser.py`:
  - linhas trazem `front` (campos do `qfmt`), `back` (os do `afmt` fora da frente), `card_type`, e os dados das colunas acima (chance de lembrar usa o `_RETRIEVABILITY` existente). Frente só com mídia vira "(imagem)"/"(áudio)";
  - ordem numérica no campo de ordenação (1, 2, 10) e ordenação por tipo de card e de nota;
  - termos `card:` e `note:` (subconsulta própria, para valer nos baralhos filtrados);
  - `facets(query)`: contagens da árvore para o escopo inteiro, não só as 100 linhas carregadas;
  - `move_deck` aceita `new_deck_name` + `parent_id`: cria e move na mesma transação, copiando preset, idioma e `rag_indexed` do pai; `undo_bulk` devolve os cards e apaga o subbaralho criado, se vazio.
- `importer.py`: guardar a criação original (id da nota e do card no Anki) em `created_at`, na importação nova e na reimportação com "Atualizar". Baralhos já importados mostram a data da importação até serem reimportados.
- `webapp/backend/routers/kurisu_cards.py`: `GET /browser/facets` e os parâmetros novos.

### Tela (`webapp/frontend/src/pages/kurisu/cards/`)
- `BrowserScreen.tsx` vira a tela única, com `deckId` opcional (rotas `baralho/:id` e `navegar` continuam). Aproveita de `DeckCardsScreen.tsx` a seleção (`useSelection`), toque longo, modo sem internet, volta ao mesmo lugar e `deckActions.ts`; depois ele é apagado.
- Novos: `CardTable.tsx` e `CardFilters.tsx` (substitui o `BrowserFilters` atual, na lateral e na gaveta). Modo Notas continua, com o alcance de hoje.
- Painel: `NoteEditorScreen.tsx` ganha modo `panel` (prévia no tipo do card, todos os campos e etiquetas abertos, recarrega a nota ao salvar); "Informações" reaproveita `CardInfoDrawer.tsx`.
- `useBrowser.ts` (altura da linha), `BulkModal.tsx` ("Novo subbaralho…"; "Mais": bandeira, esquecer progresso, apagar), `core/searchQuery.ts`, `api/cardsApi.ts`, `cards.css`, `KurisuShell.tsx`.

Visual: arte padrão da Kurisu e tokens `--ds-*`. Não abro o Laboratório do `/design`, porque os formatos já foram comparados aqui.

### Fora deste passo
Buscas salvas, definir data de revisão, trocar tipo de nota, localizar e substituir, achar duplicados (o servidor já faz os quatro últimos) e a descrição do baralho (hoje não é importada).

## Execução: tudo pela equipe do canvas
Eu sou o Maestro: distribuo e confiro, não implemento e não uso subagentes internos. Segue o "Guia do Fluxo" e "Modelos e Reservas".

| # | Quem | Faz | Só passa com |
|---|---|---|---|
| 0 | Trilho | branch `feat/kurisu-cards-tabela`; copia este plano para `docs/superpowers/specs/2026-12-22-kurisu-cards-tabela.md` | árvore limpa |
| 1 | Forja Back (**Opus**: tem Desfazer e grava no banco) | seção "Servidor", em TDD | `makima-check guardrails` + `backend`, contrato da API |
| 2 | Forja Front (**Opus**: tela nova) | seção "Tela": tabela e colunas → filtros → painel → novo subbaralho | `guardrails` + `frontend`, conferido no Preview, State Chart |
| 3 | Lupa e Prisma, zerados, só com diff e plano | parecer em `reviews/`; Prisma testa como usuário no Desktop e no Mobile | `APROVADO` |
| 4 | Pena | docs (`API`, `FRONTEND`, `FEATURE_MAP`, `AGENTS.md` dos cards, `CHANGELOG`, `conformance.json`), Kaguya e manual do cofre | `makima-check docs` |
| 5 | Trilho | commits atômicos | **merge, push e publicação só com seu ok** |

- Um de cada vez na implementação (mesma pasta). `AJUSTES` volta para a Forja; dois pela mesma causa, paro e repenso.
- O desfazer do subbaralho apaga um baralho: se a Lupa apontar dúvida nele, peço segunda opinião ao Astra 6.3.
- Entrega para você: gate verde, fotos Desktop e Mobile e, no máximo, 3 sugestões sobre a equipe.

## Verificação
- Pytest (`./scripts/makima-check backend tests/agents/test_kurisu_cards_{browser,templates,importer,router_mcp}.py`): frente/verso, `card:`/`note:`, ordem 1, 2, 10, facets, etiquetas e bandeiras de um `.apkg` de teste, data de criação, novo subbaralho e desfazer.
- Vitest em `node:22` (unir `browser.test.tsx` e `deckCards.test.tsx`): colunas, árvore, seleção em intervalo, desativar bloco + Desfazer, salvar duas vezes sem 409, tela estreita, offline.
- `npm run audit:design`, build, `impeccable detect`, `./scripts/makima-check guardrails`.
- Fotos antes e depois (1440 e 390px, claro e escuro), só leitura. Gravações só no baralho de teste, desfeitas em seguida.
