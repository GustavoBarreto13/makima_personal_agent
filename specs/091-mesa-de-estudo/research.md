# Pesquisa e decisões técnicas (spec 091)

Levantamento de 2026-12-23, feito lendo o código e o container do Hermes. O que ainda não foi testado está marcado como **a provar**.

## D1. Motor de IA: Hermes com perfil `estudo`

- **Decisão:** os botões e a conversa da Mesa usam um perfil próprio do Hermes, sem ferramentas e sem modelo reserva, com o Claude por login da assinatura.
- **Por quê:** o perfil `default` tem acesso a todos os domínios e cai para Codex e Gemini quando o Claude falha (`hermes/config.yaml`, `fallback_providers` e `fallback_model`). Isso violaria FR-044 e FR-048.
- **O que já se sabe:** o servidor aceita `/p/<perfil>/v1/...`, mas só com `multiplex_profiles` ligado (padrão `False`). Com ele ligado, a leitura de segredos fica mais rígida em todo o gateway.
- **A provar no piloto (#1118):** se ligar o multiplex não afeta WhatsApp, Telegram e crons; se o login da Anthropic vale no perfil novo; se o perfil fica mesmo sem ferramentas e sem reserva.
- **Decisão do Gustavo (2026-12-23):** por enquanto, tudo no Hermes atual. Se o perfil não servir, parar e apresentar as opções: segundo container Hermes ou `claude -p`. A interface `StudyEngine` isola a escolha (FR-047).
- **Descartado:** pedir "não use ferramentas" ao perfil `default`. É só um pedido, não uma trava.

## D2. Fila de pedidos no Postgres

- **Decisão:** tabela `hermes_jobs`, compartilhada com a #1117, e um trabalhador dentro do `makima-web` que pega pedidos com `FOR UPDATE SKIP LOCKED` e prazo de posse (*lease*).
- **Por quê:** o Hermes guarda o estado de `/v1/runs` só em memória e por 1 hora. Se ele reiniciar, o pedido some; o banco é a fonte da verdade.
- **Estados:** `pending`, `running`, `waiting_limit`, `done`, `error`, `cancelled`.
- **Duplicidade:** `dedupe_key` única entre pedidos ativos; o resultado é gravado na mesma transação que marca `done`.
- **Concorrência inicial:** 1 pedido por vez, mais a conversa. Aumenta só com os números do piloto.
- **Alternativas:** APScheduler (granularidade de 1 minuto, ruim para clique) e Redis/Celery (infra nova sem necessidade).

## D3. Conversa

- **Decisão:** o backend busca os trechos, numera, monta o pedido e chama o Hermes com resposta em partes. Uma *thread* do servidor lê até o fim e grava, mesmo que o navegador feche.
- **Citações:** o modelo cita `[n]`; o backend remove números que não existem e guarda a nota, o trecho e o hash. Resposta sem nenhuma citação aparece como "fora das notas".
- **Histórico enviado:** ficha, últimas 8 mensagens e os trechos da pergunta atual. Nunca a conversa inteira.
- **Reuso:** o formato de eventos (`delta`, `error`, `done`) é o de `webapp/backend/routers/chat.py`, para o front usar o mesmo leitor.

## D4. Busca restrita ao assunto

- **Decisão:** `rag_local.search.buscar` ganha o filtro opcional `note_ids`. As fontes do assunto viram uma lista de notas a cada pergunta.
- **Fato conferido:** 9.886 dos 10.891 trechos do Caderno já têm `tema`, incluindo as 891 notas da biblioteca. As 675 notas de `wiki` não têm. Portanto não há migração de tema como pré-requisito.
- **Temas são largos** (neurociência tem 418 notas), então criar assunto usa busca com até 30 sugestões, e não só o tema.
- **Privacidade:** sugestões saem só de `40 Biblioteca` e `30 Temas`. Trabalho e documentação entram à mão; `10 Diário`, tarefas e domínio de saúde não entram.
- **Aulas em dobro (conferido):** `00 Inbox/Fontes tratadas/lectures` tem 770 transcrições, e `40 Biblioteca/Aulas/Reservatório de Dopamina`, 765 versões tratadas. Só 55 títulos são iguais, então o par vem do campo `fonte_bruta`, presente em toda a Biblioteca (891 notas): 886 apontam para uma nota existente e 5 não. Sem par, vale a nota da Biblioteca e não há transcrição para abrir. Contagens por título feitas antes estavam infladas.

## D5. Memória de estudo no banco da Kurisu

- **Decisão:** histórico de eventos + ficha com versões. "Para rever" é calculado por regra.
- **Regra:** um conceito entra em "para rever" quando há erro em 2 das últimas 3 respostas ou um evento de dificuldade. Sai com 2 acertos seguidos ou com "já sei".
- **Frase de onde paramos:** montada por regra ao encerrar; o Claude melhora depois, se houver limite. Assim ela nunca falta (FR-008).
- **Do ai-memory, copiamos só:** retomada, ficha antes do detalhe e correção com versões.
- **Alternativas:** fatos do Hermes (`fact_store`, soltos e sem histórico) e o próprio ai-memory (feito para agentes de código).

## D6. WhatsApp

- **Decisão:** a Makima do perfil `default` usa ferramentas MCP novas do domínio `kurisu`. Ela mesma formula perguntas quando não há prontas, a partir dos trechos que a ferramenta entrega.
- **Trava:** o limite de 3 perguntas é imposto pela ferramenta, não só pela instrução.
- **Segurança:** as ferramentas de escrita entram em `kurisu`, e não em `kurisu_caderno`, que é o servidor usado por crons e webhooks e recebe conteúdo de fora.

## D7. Front

- **Decisão:** nova visão `study` no `KurisuShell`, usando `immersive` do `AppShell`, que já existe.
- **Peças do chat:** hoje vivem em `pages/makima/screens/Chat.tsx`. Com o segundo uso, `ChatLog` e `ChatComposer` sobem para `design/ui`, sem chamar a rede.
- **Spec 090:** já está na `master`. Confirmar a publicação (#1113) antes de mexer no `KurisuShell`.

## D8. Livros

- **Tamanho:** o limite de anexo é 20 MB. Livros usam rota própria, com até 200 MB, gravação em disco temporário e envio ao mesmo bucket, em `books/`. **A provar:** limite do proxy na frente do app.
- **Texto embutido:** `pypdfium2` ou equivalente, com conferência por página. **Imagem:** NDLOCR-Lite como rascunho e o Claude vendo a página.
- **A provar antes de liberar (SC-010):** 5 páginas com só OCR, só Claude e os dois; medir acerto, tempo e gasto. Também falta provar o envio de imagem do app ao Hermes: em `/v1/runs` a entrada com imagem precisa ser testada; em `/v1/chat/completions` o código aceita `image_url`.
- **Onde roda:** o OCR vai para um serviço próprio só se o teste mostrar que pesa no `makima-web` (4 CPUs, cerca de 7 GB livres).
- **Destino:** `40 Biblioteca/Livros/<título>/`. O repositório do cofre é privado; se um dia virar público, os livros precisam sair antes.

## D9. Áudio e slides

- **Decisão:** `edge-tts`, já instalado para os flashcards, com duas vozes em pt-BR (ou ja-JP nas frases). As falas são geradas em partes e tocadas em sequência, o que dispensa `ffmpeg`.
- **Slides:** o Claude devolve um conteúdo estruturado, e a tela desenha com o Design System. Exportar fica fora.
- **Atenção:** o `edge-tts` envia o texto falado à Microsoft. Dados pessoais de saúde não entram em podcast.

## D10. Importar link e YouTube

- **Decisão:** link é baixado pelo servidor com bloqueio de endereços internos (SSRF), limite de tamanho e extração do texto principal. YouTube usa a legenda existente; sem legenda, avisa.
- **A provar:** se o YouTube libera legendas para o IP do servidor.
- **Regra:** a dependência é escolhida e verificada (`scan_dependencies`) na fase dela.
