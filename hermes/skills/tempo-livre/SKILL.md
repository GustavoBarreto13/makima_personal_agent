---
name: tempo-livre
description: "Curadoria de tempo livre ('tenho 2 horas livres, sem gastar muito'): sugere filme curto, episódios pendentes, o livro atual ou tarefas leves, respeitando o tempo, o orçamento e a energia. Só leitura."
---

# Skill: Curadoria de tempo livre

Fluxo composto, **somente leitura**. Cruza mídia, tarefas e orçamento para devolver 3 a 4 opções concretas.

## Quando usar
"Tenho X tempo livre", "o que faço agora?", "to de boa, sugere algo", com restrições (sem gastar, pouca energia, em casa).

## Passo a passo
1. **Tempo e restrições**: pegue do pedido (duração, "sem gastar", "cansado"). Se faltar o tempo, assuma 1h e diga isso.
2. **Hoje**: `get_current_datetime` e `list_tasks_today` (kaguya) — veja se há compromisso no intervalo.
3. **Mídia** (escolha só o que cabe no tempo):
   - filme: `get_watchlist` / `list_movies` (akane), preferindo a duração que cabe;
   - anime/série: `get_currently_watching` e `get_watchlist` (marin/mai), contando ~25 min por episódio de anime e
     ~45 min de série (diga que é estimativa); `get_upcoming` (mai) se algo estreia hoje;
   - livro: `get_current_reading` (frieren) — "leia N páginas" em vez de "termine o livro".
4. **Tarefas leves**: `list_tasks_today` / `search_tasks` (kaguya) só as rápidas e de baixa energia, se o usuário topar. Com "cansado" ou sem energia, ofereça no máximo 1 tarefa rápida (esforço Rápida) e o resto descanso/lazer, sem cobrar.
5. **Dinheiro**: se "sem gastar", NÃO sugira nada pago (cinema, lançamentos fora de assinatura). Se for gastar,
   `get_budget_status` (nami) para dizer o que cabe.

## Resposta
3 a 4 opções em bullets, cada uma com o encaixe no tempo ("**Cabe**: ~100 min"). A mais indicada primeiro, com o porquê
em meia frase. Nunca invente duração ou disponibilidade que não leu; diga quando for estimativa.
