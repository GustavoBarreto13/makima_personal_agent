# Plano técnico: Nami sem esforço, primeira entrega

**Branch**: `092-nami-sem-esforco` · **Data**: 2026-12-23 · **Spec**: [`spec.md`](spec.md) · **Pesquisa**: [`research.md`](research.md) · **Contrato**: [`contracts/api.md`](contracts/api.md)

## Escopo

Entra: **US 1 só com o Nubank** (pendências, push com botões, Início) e **US 3** (começo em 3 passos e "Recomeçar de hoje").
FRs: 001 a 014 (Nubank), 021 a 023, 075 a 077, 087 a 091.

Fica para depois: Itaú, e-mail (US 2), "Livre esta semana" e menu novo (US 4), dívidas, metas, instruções, leitura da RAG, leitor nativo de notificações.

## Decisões técnicas

1. **A Nami lê a notificação do Nubank sozinha.** `POST /api/hooks/banco` chama um leitor puro (`bank_parse.py`) e grava a pendência. A rota `banco` deixa de repassar ao Hermes, senão o dono receberia dois avisos.
2. **Sem IA nesta entrega.** A FR-012 diz MAY. O que o leitor não entender vira "não entendi bem", com o texto original e campos para completar. Nada se perde, o webhook do Hermes continua sem escrita na Nami e o texto do banco não sai da Makima. A IA entra se os 7 dias mostrarem muitos "não entendi".
3. **Aceitar é atômico e idempotente.** `SELECT ... FOR UPDATE` na pendência; lançamento, regra da loja e situação mudam na mesma transação. Tocar duas vezes não lança duas vezes.
4. **Desfazer é do servidor.** `restore` devolve a pendência ao estado anterior, apaga (exclusão lógica) o que ela criou e restaura a regra da loja como era.
5. **Repetição.** Mesma notificação (app + título + texto, normalizados) em até 2 minutos, ou com o mesmo `quando`, é a mesma. Fora disso são dois gastos, e o segundo recebe `maybe_duplicate_of` se valor e origem forem iguais em até 2 dias. Dois cafés iguais continuam sendo dois.
6. **"Livre" com pendências.** Gasto pendente do mês desconta; possível duplicado, entrada, estorno e "não entendi" sem valor não mudam a conta. Compra parcelada pendente desconta só a parcela do mês.
7. **Mês de começo ou recomeço.** Com `tracking_since` no meio do mês corrente não dá para saber o que já foi gasto. O Início usa uma estimativa:
   `livre = (renda mensal − contas fixas mensais) × dias restantes desde tracking_since ÷ dias do mês + entradas avulsas − gastos avulsos desde então − pendentes`.
   Lançamento ligado a recorrência não entra de novo, pois já está nas parcelas mensais. Contas vencidas antes de `tracking_since` saem de "a pagar". A tela diz "estimativa até o fim do mês". No mês seguinte vale a conta normal. O saldo opcional aparece como saldo da conta e não entra no "livre".
8. **Começo gravado de uma vez.** O assistente só grava no fim, numa transação, e devolve um `undo_token`. Sem conta cadastrada, cria "Conta principal". Fechamento do cartão = vencimento − 7 dias, corrigível depois.
9. **Push com botões.** O token passa a carregar `{kind, id}`; tokens antigos de tarefa continuam valendo. O Android ganha "Tá certo" e "Ignorar", e depois do toque mostra "Desfazer".

## Limites conhecidos

- Boleto pago que também é conta fixa pendente pode pesar duas vezes até o dono confirmar. A ligação automática é da US 2 (FR-063).
- Os botões do push só aparecem depois de instalar uma versão nova do app. O Início funciona sem isso.

## Arquivos

| Parte | Arquivos |
|---|---|
| Leitor | `agents/nami/bank_parse.py` (novo, puro) |
| Pendências | `agents/nami/tools_inbox.py`, `agents/nami/schema.py` (novos), `schema_pg.sql`, `toolset.py` |
| Começo e plano | `agents/nami/tools_setup.py` (novo), `tools_plan.py`, `tools_installments.py` (variante `_on_cursor`) |
| Web | `webapp/backend/routers/{hooks,finances,push_actions}.py`, `webapp/backend/push_actions.py` |
| Avisos | `notifications/kinds.py`, `scripts/hermes_webhooks.sh`, `hermes/skills/{compra-detectada,nami-financas}`, `claude_ai/skills/nami` |
| Tela | `webapp/frontend/src/pages/nami/{screens/Home.tsx,components/*,namiApi.ts,types.ts,nami.css}` |
| Android | `MakimaMessagingService.java`, `PushActionReceiver.java` |
| Guia | `docs/referencia/NAMI_GUIA_DE_USO.md` |

## Verificação

`./scripts/makima-check affected --since origin/master`, testes do leitor com textos do Nubank, teste em Postgres descartável para aceitar em paralelo e desfazer, e a tela nos portais `Desktop` e `Mobile` (claro e escuro). Nada é testado contra o banco de produção.
