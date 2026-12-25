# Pesquisa e decisões: Mobile Rework, uso diário

Base lida: `master` em `d6181b6d` (v0.84.2), 2026-12-25. Cada decisão diz o que foi escolhido, por quê e o que ficou de fora.

## D1. Onde o painel de registro vive

- **Decisão**: pasta nova `webapp/frontend/src/quick/`, ligada em `App.tsx` por um `QuickProvider`. O `AppShell` ganha um ponto de encaixe para camadas globais, no mesmo contexto que já leva o sino de avisos (`ShellExtrasProvider`).
- **Por quê**: o painel precisa abrir em qualquer agente. `Sheet`, toasts e confirmações dependem de `.ds-frame` e de `OverlayRootContext`, que só existem dentro do `AppShell`. O `design/` não pode chamar a rede, então o painel não pode morar lá.
- **Descartado**: rota própria `/registrar` (perde a tela de origem) e uma cópia do painel em cada shell (12 cópias).

## D2. Como abrir o painel antes de a barra nova existir

- **Decisão**: botão "Registrar" ao lado do sino, pelo mesmo `ShellExtrasProvider`. Quando a barra nova chegar, ele some no celular e continua no computador.
- **Por quê**: entrega a história 1 sozinha, com uma linha em `App.tsx`. O Caderno, que não tem barra do topo nas notas, já recebe esses extras por `useShellSide().extras`.
- **Limite aceito**: Mai e Yato só ganham o painel com a barra (história 3).

## D3. Formulário único

- **Decisão**: extrair o formulário de `pages/makima/components/UniversalCapture.tsx` para `quick/CaptureForm.tsx`. O campo do Hoje e o painel usam o mesmo componente.
- **Por quê**: evita duas regras de prévia, erro e rascunho divergindo.

## D4. Histórico e Desfazer persistente

- **Decisão**: tabela nova `quick_captures`. O id é o mesmo `Idempotency-Key` que o aparelho já gera.
- **Por quê**: `idempotency_keys` guarda respostas para reenvio, não sabe o que foi desfeito e não pode ser listada por pessoa. Com id igual, uma resposta perdida é conferida por `GET /capture/{id}`.
- **Mudança concorrente**: comparar os campos salvos com os atuais do item, e não `updated_at`. Reordenar uma tarefa muda `updated_at` sem mudar o conteúdo e daria alarme falso.
- **Queda no meio da gravação**: a linha nasce `pending` antes de criar o item. Se o reenvio encontrar `pending` sem referência, o servidor procura um item igual criado desde então e o adota em vez de criar outro. As tools dos agentes abrem a própria transação, então não dá para gravar as duas coisas juntas sem mudar a assinatura delas.
- **Descartado**: guardar o histórico só no aparelho (some ao reinstalar e não vale no computador) e reaproveitar `kurisu_undo` (específico do Caderno).

## D5. Refazer despesa

- **Fato**: `agents/nami/tools.py` tem `delete_transaction` (lixeira), mas não tem o caminho de volta. Tarefas têm `restore_task` e notas têm `restore_note`.
- **Decisão**: criar `restore_transaction` na Nami, só para lançamentos simples. Lançamento ligado a empréstimo ou dívida é recusado, porque restaurar mexeria no saldo devido.

## D6. Entendimento do texto

- **Decisão**: evoluir `webapp/backend/universal_capture.py`, que continua puro (sem banco e sem IA). Entram: valor no começo como despesa, dias da semana, tipo `note`, dúvida entre tarefa e nota, pedido livre e assunto de saúde.
- **Conta e categoria**: resolvidas no router, com os nomes de contas e cartões e `suggest_entry` da Nami. `create_transaction` já aceita conta e cartão; hoje o `commit` não repassa.
- **Mídia** ("assisti", "li", "joguei"): o painel oferece abrir o registro do agente, com até três opções.
- **Descartado**: mandar o texto a um modelo de linguagem para classificar. É mais lento, não funciona sem rede e enviaria texto para fora sem pedido explícito.

## D7. Abrir o formulário certo de cada agente

- **Fato**: hoje vários atalhos (`/akane`, `/marin`, `/frieren`) só abrem a página do agente, porque o formulário é estado interno do shell.
- **Decisão**: o `AppShell` entende `?registrar=1`: executa a ação principal uma vez e limpa o endereço. Uma mudança só atende todos os agentes do Design System. `/kaguya/novo`, `/nami/novo-gasto` e `/futaba/sessao` continuam valendo.

## D8. Barra única e abas no topo

- **Decisão**: novo componente `MobileNav` no `design/ui`, com itens recebidos de fora. O `AppShell` deixa de desenhar a barra própria e o botão flutuante, e passa a desenhar a faixa `SectionTabs` abaixo do topo.
- **Ordem da faixa**: primeiro os `mobileTabs` do agente, depois o resto do menu. A escolha de abas da Kaguya vira a ordem da faixa, sem perder a preferência.
- **Gaveta**: continua no botão de menu do topo. É por ela que se chega a tema e preferências. O "Mais" some.
- **Ação principal**: o `AppShell` publica `primary` num registro simples e o painel a mostra em primeiro. Avisos usa `primary` para "Marcar tudo como lido", que não é registro: ganha `capture: false` e fica no topo da tela.
- **Teclado e tela cheia**: valem as regras de CSS que já escondem `.ds-bottomnav`. A classe é mantida para não quebrar sete arquivos de CSS que dependem dela. As regras de `.ds-fab` são removidas junto com o botão.

## D9. Mai e Yato

- **Decisão**: `LegacyMobileFrame` em `App.tsx` envolve os dois shells com `.ds-frame`, raiz de camadas, toasts e `MobileNav`. No celular, a navegação própria deles vira a faixa do topo só com CSS.
- **Por quê**: `StandaloneScreen` já usa essa mesma técnica, e o visual das telas não muda. A migração completa é a tarefa #1200 na Kaguya.

## D10. Voltar ao mesmo ponto

- **Decisão**: `lib/navMemory.ts` guarda, por agente e só nesta sessão, o último endereço e a rolagem de `.ds-content`. A barra e Apps reabrem esse endereço. Tocar de novo no agente já aberto leva ao início dele.
- **Notas**: o editor tem rolagem própria (CodeMirror), então a nota guarda a linha visível.
- **Descartado**: manter todos os agentes montados (memória e atualizações em segundo plano no celular).

## D11. Rascunhos

- **Decisão**: `lib/drafts.ts`, no armazenamento do aparelho, com chave por conta e tipo. Vale para o painel, `NewTaskModal` e `EntryForm`. Notas abertas no Caderno já se salvam sozinhas.
- **Limpeza**: apagados ao sair da conta. Sessão expirada não apaga, igual às respostas dos flashcards.

## D12. Busca

- **Decisão**: tela cheia por cima da atual, no celular. No computador continua a paleta `Ctrl+K`, agora com a busca global registrada em `App.tsx` e não só no Hub.
- **Fontes novas**: notas (`search_notes`, texto) e viagens. Busca por significado só nas notas, pelo motor local do RAG com filtro de domínio.
- **Fora**: diário e saúde nem são consultados. `buscar_na_base` não serve, porque mistura o diário nos resultados.
- **Filtros no servidor**: agente, tipo e período, antes de limitar a quantidade.

## D13. Fixados

- **Decisão**: tabela nova `hub_pins`, só com o tipo e o id do item. O nome é lido na hora, então nunca fica velho, e um item apagado volta como `missing`.
- **Descartado**: guardar no aparelho. A proposta pede que os fixados acompanhem a conta.

## D14. Primeiro passo do Hoje

- **Decisão**: regra pura em `webapp/backend/hub_focus.py`, sem IA. Devolve até três candidatos já ordenados, e "trocar" passa para o próximo sem nova consulta. Com foco ativo, ele é o destaque.
- **Ordem**: cabe no tempo até o próximo compromisso, depois prazo de hoje, depois menor esforço. "Dia leve" põe o menor esforço na frente e devolve só dois.
- **Três prioridades**: o corte é feito no servidor, contando o destaque.

## D15. Dados desatualizados

- **Fato**: o aplicativo Android remove o service worker, então lá não há cópia offline das respostas. No navegador, há.
- **Decisão**: "desatualizado" vale quando a tela já tem dados e a atualização falha. Ela mostra "Atualizado às HH:MM". Sem dados, mostra o erro. Consulta offline durável é a etapa 14.

## D16. Testes

- Regra do projeto: poucos e que valem, com teto de 40 por entrega. Só ganham teste: entendimento do texto, gravação única, Desfazer e conflito, privacidade da busca, rascunho por conta, limite de três prioridades e telas alcançáveis pela barra.
