# Tarefas: Nami sem esforço, primeira entrega

Dono entre colchetes. Lotes 1 e 2 podem andar em paralelo, pois o contrato já está fechado em `contracts/api.md`.

## Lote 1: servidor [Forja Back → Lupa]
- [ ] T001 Schema idempotente: `nami_inbox`, `nami_merchant_rules`, `nami_settings`, com `ensure_schema`
- [ ] T002 `bank_parse.py` puro, com testes: crédito, débito, PIX enviado e recebido, boleto, parcelado, estorno, promoção, fatura, código, desconhecido
- [ ] T003 `tools_inbox.py`: criar, listar, editar, aceitar, ignorar, restaurar; sugestão, regra da loja, duplicado
- [ ] T004 Rota `banco` grava pendência e não repassa mais ao Hermes
- [ ] T005 `get_month_plan`: pendentes, `tracking_since`, campos novos
- [ ] T006 `tools_setup.py`: começo, pular, recomeçar, desfazer
- [ ] T007 Rotas de `finances.py`; desfazer de "Paguei"
- [ ] T008 Tools para o chat (listar, aceitar, ignorar, restaurar, recomeçar) em `toolset.py`

## Lote 2: tela [Forja Front → Prisma]
- [ ] T009 `namiApi.ts` e `types.ts` conforme o contrato
- [ ] T010 Assistente de 3 passos, com "Pular por agora" e "Voltar"
- [ ] T011 "Pra conferir": 3 por vez, "Tá certo", "Ignorar", categoria na linha, "Tudo certo", duplicado, "não entendi bem"
- [ ] T012 Início na ordem aprovada, com detalhes do mês recolhidos
- [ ] T013 "Recomeçar de hoje" e Desfazer no "Paguei"

## Lote 3: celular [Forja Back → Lupa]
- [ ] T014 Token `{kind, id}` e ações da Nami em `/api/push/action`
- [ ] T015 Push da pendência e botões no Android, com "Desfazer"

## Lote 4: fechamento
- [ ] T016 Integração tela + servidor com banco descartável, nos portais [Forja Front, Prisma]
- [ ] T017 Guia do MacroDroid, docs técnicas, skills, manual e Kaguya [Pena]
- [ ] T018 Publicação e versão do app [Trilho, só com ok do dono]
- [ ] T019 Teste de 7 dias: "ajudou ou pesou?" [dono]
