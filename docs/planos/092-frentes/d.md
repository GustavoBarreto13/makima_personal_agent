# Frente D · Celular e ritual: aviso semanal, "Paguei" no aviso, widget e leitor de notificações (US 7 e parte da US 1)

Pasta: `/opt/makima_personal_agent/.claude/worktrees/092-d-celular` · branch `092-d-celular` · banco `nami092-d-testdb` em `127.0.0.1:55524` · API 8124 · tela 5124 · relatório `/tmp/claude-1001/s/725497043504/scratchpad/tarefas/rel/d.md`

**Você é dona de:** `scheduler/*`, `notifications/*`, `webapp/backend/push_actions.py`, `routers/{push_actions,hooks,widgets,devices}.py`, `scripts/process_recurring_charges.py`, `agents/nami/{tools_setup,inbox_push}.py`, `webapp/frontend/android/*`.

## Entregar
1. **Aviso semanal** (FR-039): padrão domingo 19h, dia e hora escolhidos na tela (em Mais). Um aviso só, "3 pra conferir · R$ X livre na semana", e nenhum quando não há nada a conferir nem vencendo. Reiniciar o agendador não repete nem perde o aviso. Nunca "você sumiu".
2. **Vencimento** (FR-040): "Pagou a luz? R$ 287" com **Paguei** e **Ainda não** no push. Paguei lança o valor esperado que `get_month_plan()['a_pagar']` mostra (a frente A pode atualizar esse valor; não recalcule por fora), uma vez só mesmo com toque duplo, aviso repetido ou já pago pelo app; depois oferece Desfazer e abrir para corrigir. "Ainda não" só fecha, sem insistir no mesmo dia. Vale para conta fixa; se sair simples, também parcela de empréstimo.
   Não pode vir um aviso extra: substitui o que já existe para a mesma conta. Token assinado por ação, no padrão `{kind, id}`, com validade; tokens antigos continuam valendo.
3. **Widget Android** (FR-041): livre da semana, número pra conferir e botão que abre o lançamento rápido, seguindo os widgets que já existem (`widgets/*.kt`, `/api/widgets`), com modo discreto, claro e escuro, sem sessão e sem internet.
4. **Leitor nativo** (Kaguya #932): `NotificationListenerService` que substitui o MacroDroid. Lista fechada de apps (Nubank e Itaú), só lê esses e descarta o resto sem guardar nem logar. Fila sem internet com id próprio por notificação: chega depois, uma vez só e em ordem. Usa a autenticação que o app já tem, sem segredo no APK. Tela que explica em poucas linhas o que lê e como desligar, com o estado real da permissão.
   MacroDroid e leitor ligados juntos não podem duplicar a compra.
5. **Sobra** (Kaguya #1156, item 2): no celular, o aviso de Desfazer cobre parte do botão "+".

Android: não há Java no servidor. Compile de verdade num container descartável com o SDK (veja `.github/workflows/android-apk.yml`; sem chave de release, use a variante debug) e rode os testes JVM que couberem. Diga claramente o que só dá para provar no celular real.
Prove também: horário no fuso de São Paulo, virada de dia, dois agendadores ao mesmo tempo, token vencido, trocado ou de outra ação.
