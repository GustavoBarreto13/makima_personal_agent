# Quickstart & Validation Guide — Maomao (Spec 084)

Este guia valida ponta a ponta os cenários da **Maomao** após a implementação de cada fatia. Referências: [`spec.md`](spec.md), [`data-model.md`](data-model.md) e [`contracts/api-maomao.md`](contracts/api-maomao.md).

---

## 1. Pré-requisitos e Setup

```bash
# 1. Aplicar schema PostgreSQL (idempotente) + seed opcional da base da nutri
docker exec makima-web sh -c "cd /app && python -m scripts.migrate_maomao"

# 2. Rodar suíte de testes unitários e de contrato
pytest tests/test_maomao_pure.py tests/test_maomao_tools.py -v

# 3. Verificar build do frontend
cd webapp/frontend && npm run build
```

Variáveis de ambiente esperadas (já presentes na stack atual):
- `DATABASE_URL` (PostgreSQL)
- `GEMINI_API_KEY` (`gemini-2.5-flash` Vision)
- `MAOMAO_ATTACHMENTS_BUCKET` (ou fallback `KURISU_ATTACHMENTS_BUCKET` para GCS privado)

---

## 2. Cenários de Validação — Fatia 1 (MVP Núcleo Diário)

### Cenário 1.1 — Estado do Dia + 4 Blocos sem culpa
1. Abrir `/maomao` no Webapp autenticado.
2. Selecionar `Intestino Sensível` no topo do dia (`PUT /api/maomao/day/state`).
3. Confirmar que o bloco `Almoço` oculta opções pesadas e oferece opções leves/resgate.
4. Registrar um almoço marcando `Só umas garfadas` (`POST /api/maomao/meals`).
5. **Resultado esperado**: o bloco aparece como nutrido (sem barra vermelha `--ds-danger` nem mensagem de meta perdida).

### Cenário 1.2 — Foto da Comida (Webapp e Hermes) + GCS Privado
1. Enviar uma foto de prato pelo Webapp (`POST /api/maomao/meals/analyze-photo`) e outra via Hermes (`maomao_log_meal_from_photo`).
2. **Resultado esperado**:
   - Gemini Flash Vision retorna alimentos, textura/preparo visível e grupos nutritivos.
   - A foto é salva no GCS em `maomao/fotos/...` e servida autenticada em `GET /api/maomao/photos/{photo_id}` (retorna `401` sem sessão).
   - Ambas aparecem na linha do tempo do Diário Visual.

### Cenário 1.3 — Sintoma Intestinal Independente + Contexto Violet
1. Acionar `Registrar sintoma` no Webapp ou mandar mensagem no Hermes ("tô com gases leves e distensão moderada").
2. **Resultado esperado**:
   - Registro salvo em `maomao_symptoms` sem exigir vínculo com nenhuma refeição.
   - `GET /api/maomao/day` retorna `violet_context` preenchido automaticamente se houver entrada do dia na Violet (ou permite fallback rápido local caso contrário).

### Cenário 1.4 — Suplementação sem Streaks
1. Cadastrar 2 suplementos (`POST /api/maomao/supplements`), um com `reminder_time`.
2. Executar o job `maomao_supplement_reminders` em modo dry-run/teste e marcar 1 suplemento como tomado em 1 toque (`POST /api/maomao/supplements/{id}/toggle`).
3. **Resultado esperado**: lembrete gentil enviado pelo Hermes; nenhum streak ou alerta de falha para o suplemento não marcado.

### Cenário 1.5 — Hidratação e peso sem meta
1. Cadastrar 2 garrafas (`POST /api/maomao/bottles`: 1000 ml e 600 ml), marcar 1 garrafa grande e ½ pequena (`POST /api/maomao/hydration`), registrar um peso (`POST /api/maomao/weight`) e desfazer um registro de água.
2. **Resultado esperado**: total neutro ("1,3 L"), sem meta, barra ou cor de alerta; o peso só aparece como linha neutra em `/stats` e no relatório; nenhum lembrete diário de peso é criado.

---

## 3. Cenários de Validação — Fatia 2 (Marmitas, Receitas e Nami)

### Cenário 2.1 — Marmitas Modulares & Estoque do Freezer
1. Cadastrar porções congeladas (`4x Carne de panela com cenoura`, `6x Arroz com brócolis`) em `POST /api/maomao/freezer`.
2. Montar o almoço do dia em 2 cliques combinando ambos e marcar como `consumido`.
3. **Resultado esperado**: estoque reduz automaticamente para `3x` e `5x`; ao baixar abaixo de `low_threshold` em uma Comida Segura, exibe aviso suave com atalho para a Nami.

### Cenário 2.2 — Lista de Compras Consolidada na Nami
1. Acionar `POST /api/maomao/shopping/preview` para a semana planejada + `include_lifesaver_kit: true`.
2. Desmarcar itens que já tem em casa e confirmar `POST /api/maomao/shopping/send-nami`.
3. **Resultado esperado**: itens aparecem na lista ativa `"Mercado"` da Nami sem duplicação.

---

## 4. Cenários de Validação — Fatia 3 (Experimentos, Psicogastro e Padrões)

### Cenário 3.1 — Experimento Semanal na Kaguya
1. Criar experimento semanal pela Maomao (`POST /api/maomao/experiments`).
2. **Resultado esperado**: o experimento aparece listado tanto na Maomao quanto na Kaguya (`list_experiments`) vinculado ao projeto Kaguya "Nutrição".

### Cenário 3.2 — Padrões Multifatoriais (Anti-Fobia) e Relatório 30 dias
1. Abrir a aba `Padrões & Consulta` (`GET /api/maomao/stats?days=30`).
2. Verificar que sintomas ocorridos em dias de `estresse = 3` ou `crise` são exibidos com contexto multifatorial e **nunca** rotulam alimentos como proibidos.
3. Exportar `GET /api/maomao/report?days=30&format=markdown` e validar presença de fases, sintomas independentes, contexto de sono/estresse, *Top Safe Foods*, suplementação e experimentos.
