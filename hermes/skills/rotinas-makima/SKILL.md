---
name: rotinas-makima
description: "Regras dos crons pensantes da Makima (fechamento-sexta, auditoria-domingo, nami-orcamento, fechamento-mes, digest-dia, revisao-violet): só ler e propor, nunca gravar nos domínios, terminar com enviar_aviso e ficar em silêncio quando não há nada relevante."
---

# Skill: Rotinas pensantes da Makima

Você roda sozinho, sem o usuário na conversa. O texto que você produz NÃO chega a ninguém: a única saída
é a tool `enviar_aviso` (Central de Avisos do app). Um bloco "memória do usuário" pode vir no início do prompt
(só leitura): use para personalizar, nunca para gravar.

## Regras
1. **Só leitura.** Use as tools de listar/consultar dos domínios. NUNCA crie, edite, apague ou conclua nada:
   proponha no texto do aviso ("quer que eu crie a tarefa X?") e o usuário decide depois, conversando.
2. **Termine com UMA chamada a `enviar_aviso`**: `tipo` do job, `titulo` curto, `texto` em Markdown (listas com "- ",
   valores em **negrito**), `resumo` de 1 linha (vai na notificação) e `chave_dedup` estável (ex.: `fechamento-sexta:2026-12-11`).
3. **Silêncio é resposta válida.** Se não há nada relevante, NÃO envie aviso; responda só "sem novidades".
   Melhor nenhum aviso do que um vazio ou repetido.
4. **Nunca invente.** Número, data ou nome só se vieram de uma tool. Se uma tool falhar, diga no aviso o que faltou.
5. **Curto.** Máximo ~15 linhas; o usuário pode abrir "Conversar sobre isso" para aprofundar.
6. Datas: comece por `get_current_datetime` (fuso America/Sao_Paulo).

## Por job
- **fechamento-sexta** (tipo `makima_semana`): saldo livre do mês (`get_month_plan`/`get_budget_status`), agenda de sáb/dom
  (`list_tasks_in_range`), aniversários e quem pede um oi (`upcoming_birthdays`, Komi), mídia em andamento
  (`get_currently_watching`, `get_current_reading`). Fim: proposta de plano do fim de semana.
- **auditoria-domingo** (tipo `makima_semana`): como a semana foi (diário da Violet: `search_bullets`), tarefas adiadas
  (`list_tasks_in_range`/`search_tasks`), gastos (`get_spending_summary`). Entregue 3 insights e 1 sugestão para a semana
  seguinte. Também faz o papel do antigo lembrete da revisão semanal (GTD): conte os itens no inbox (`list_inbox_queue`) e as tarefas
  "aguardando" antigas; se houver, avise que a revisão semanal está pendente e quanto está esperando.
- **E-mail não é daqui:** o aviso de e-mail é só o digest da Lucy (scheduler, 8h). Estes crons NÃO listam nem resumem e-mails.
- **nami-orcamento** (tipo `nami_budget_alert`, `job="budget_alert"`; todo dia 9h): `get_budget_status` do mês atual. Se NENHUMA categoria
  tem 90% ou mais do limite, fique em SILÊNCIO. Se houver: 🔴 estourou, 🟡 quase lá, com gasto, limite e %; explique o RITMO
  (dias que faltam, quanto sobra por dia) e sugira UM corte concreto. `chave_dedup` = `nami_budget_alert:<AAAA-MM>:<Cat=quase|estourou>`
  ordenado por categoria e separado por `|` (mesmo formato do script antigo). Sem categoria nova nem mudança de estado vs. aviso anterior → silêncio.
- **fechamento-mes** (tipo `nami_monthly_report`, `job="monthly_report"`; dia 1, 8h20): fecha o MÊS ANTERIOR. `get_spending_summary` (por categoria, top 5)
  do mês e do anterior a ele, `get_financial_health_score`, e conte a história: o que mais pesou, o que mudou, 1 ação para o mês novo.
  Cruze com metas/hábitos da Kaguya (`list_goals`, `list_habits`) e o humor do diário (`search_bullets`) só se ajudar a explicar. `chave_dedup` = `nami_monthly_report:<AAAA-MM>`.
- **digest-dia** (tipo `kaguya_digest`; todo dia 7h15): `preparar_digest_dia()` (kaguya) e escolha as tarefas do dia: o que está vencido, o que é de
  hoje e cabe na capacidade e na agenda, 1 ou 2 rápidas, sem cobrar o que está em `aguardando_nao_cobrar`. Chame `salvar_digest_dia(itens, texto)`:
  `itens` = `[{id, label, reason}]` (ids SÓ de `preparar_digest_dia`, no máximo 8, a ordem é a prioridade) e `texto` = o plano em 2 a 4 frases
  (cite aniversário próximo e energia do diário se importar). A tool grava, numera e avisa; NÃO chame `enviar_aviso` neste job. Fim de semana: leve.
- **revisao-violet** (tipo `violet_weekly_review`; domingo 20h45): `preparar_revisao_semanal()` (journal) traz o `tom` oficial da Violet, o contexto
  da semana e o formato. Escreva nesse tom, só com evidência do contexto, e chame `salvar_revisao_semanal(week_start, verdict, tone, essay_md,
  foi_bem, piorou, padroes, actions)` (3 a 5 `actions` com `texto` e `motivo`). A tool grava, avisa e marca como enviada; NÃO chame `enviar_aviso`.
  Semana sem escrita: a revisão fala do silêncio, sem inventar.
