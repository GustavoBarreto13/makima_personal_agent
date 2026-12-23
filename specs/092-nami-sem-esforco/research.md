# Research: Nami sem esforço (spec 092)

**Data:** 2026-12-12 · Insumo para o `speckit-plan`. A spec ([`spec.md`](spec.md)) diz O QUÊ; este arquivo guarda o
diagnóstico, a pesquisa de mercado e o desenho técnico proposto.

## 1. Diagnóstico (12/12/2026)

- **Dados em produção** (tools `nami_*` pelo MCP): 0 lançamentos em toda a história, 1 conta (Itaú, saldo 0), nenhuma
  renda, nenhuma conta fixa, nenhum cartão. `get_month_plan` devolve tudo zero.
- **O que existe** (spec 071): 67 tools em `agents/nami/` (`tools.py`, `tools_accounts.py`, `tools_credit_cards.py`,
  `tools_installments.py`, `tools_loans.py`, `tools_personal_loans.py`, `tools_budgets.py`, `tools_health.py`,
  `tools_shopping.py`, `tools_plan.py`, `tools_stats.py`, stub `tools_rag.py`); 70 rotas em
  `webapp/backend/routers/finances.py`; front em `webapp/frontend/src/pages/nami/` (Início, Lançamentos, Cartões,
  Recorrentes, Resumo + Mais: Contas, Parcelamentos, Empréstimos, Orçamentos, Lista de compras); linha rápida
  `EntryCapture` (`45 ifood @nubank`); jobs `recurring_charges`, `budget_alert`, `monthly_report`.
- **O que já existe para a notificação do banco** (spec 082 + tarefa #729 na Kaguya): `POST /api/hooks/banco`
  (`webapp/backend/routers/hooks.py`, token por rota, 32 KB, 30/min) → Hermes, rota `banco` → filtro
  `hermes/scripts/banco_filtro.py` → skill `hermes/skills/compra-detectada` → aviso `nami_compra_detectada`.
  Não grava; confirmar exige abrir "Conversar sobre isso" e responder "sim". Ainda sem `HOOK_TOKENS` em produção e
  sem celular configurado.
- **Por que não é usada:** tudo depende de digitar; começar exige muitas telas; o tom da Nami
  (`agents/nami/agent.py`, AGENTS.md: "fique furiosa e reclame") culpa; jargão (PRICE/SAC, score 0–100) na frente.

## 2. Mercado: o que copiar de cada um

| App | Bom | Entra na 092 como |
|---|---|---|
| Copilot Money (EUA) | Caixa "To Review" com as compras importadas; IA por usuário que aprende após ~30 revisões; regras por nome | Caixa "Pra conferir" + regras por loja |
| Quicken Simplifi | "Spending plan" que se ajusta à realidade; reviews o chamam de melhor para iniciantes; mais fácil de manter que o YNAB | "Livre esta semana" |
| YNAB | Método forte (cada real com um destino) e metas com data; exige atenção constante, curva de 1–2 meses | Metas com data e recálculo; **não** o orçamento base zero |
| Monzo | Salary Sorter e "pots" para contas; blog sobre cuidar do dinheiro sem pensar nele; round-ups | "Reservado para contas" e "Separei" das metas |
| Mobills / Organizze | Open Finance (via Belvo) importando transações; categorias brasileiras. Reclamação pública de sincronização no Mobills (jul/2026) | Open Finance só como fase opcional; nunca a única fonte |
| Money Adjust; projeto IFTTT → Google Sheets | Leitura da notificação do banco no Android vira transação | Parser de notificação |
| Message487 (F-Droid) | Encaminha notificações selecionadas para um webhook HTTPS | Alternativa ao MacroDroid |
| Monarch | Casal e metas compartilhadas | Fora de escopo |
| Cleo | Conversa com personalidade, modo "roast" | Personalidade sim; roast não |

**TDAH, depressão e dinheiro** (fontes de prática clínica e divulgação, sem estudo controlado sobre design de app):
vergonha leva a evitar olhar (efeito avestruz) e evitar aumenta o problema; desconto temporal forte (o futuro pesa
pouco); recomendações recorrentes: pagar fixo no automático, ver o que vem por aí, poucas decisões, nada de culpa.
Daí os princípios da spec: um número só, um toque, padrões bons, recomeçar sem pôr em dia, tom sem bronca.

**Observações sobre bancos:** o Nubank avisa toda compra por notificação (valor, final do cartão, loja). Há relatos de
que o Itaú não avisa compra no cartão por push (só SMS pago); a primeira etapa confirma no celular real. Meu Pluggy é
gratuito para pessoa física e expõe os dados por API para projetos pessoais (conector limitado); cobertura do Itaú
não confirmada.

### Fontes

- [Engadget, best budgeting apps 2026](https://www.engadget.com/best-budgeting-apps-120036303.html) · [NerdWallet, best budget apps 2026](https://www.nerdwallet.com/blog/finance/budgeting-saving-tools/) · [Saner.ai, budgeting apps for ADHD](https://blog.saner.ai/best-budgeting-apps-for-adhd/) · [NeuroLaunch, ADHD budgeting apps](https://neurolaunch.com/adhd-budgeting-apps-ynab-sunsama-motion/)
- [Copilot quick start (To Review)](https://help.copilot.money/en/articles/11157550-quick-start-guide) · [Copilot Intelligence](https://intercom.help/copilotmoney/en/articles/8182433-copilot-intelligence-for-spending) · [Copilot, transaction rules](https://www.copilot.money/dispatch/transaction-category-rules)
- [Penny Hoarder, Simplifi review](https://www.thepennyhoarder.com/budgeting/simplifi-app/) · [FinanceBuzz, Simplifi vs YNAB](https://financebuzz.com/simplifi-vs-ynab) · [InvestorMint, Simplifi vs Monarch vs YNAB](https://investormint.com/software-tools/simplifi-vs-monarch-vs-ynab-2026) · [Ramsey, Simplifi vs EveryDollar](https://www.ramseysolutions.com/budgeting/simplifi-vs-everydollar)
- [Monzo Salary Sorter](https://monzo.com/i/salary-sorter/) · [Monzo, manage money with minimal effort](https://monzo.com/blog/2023/02/23/manage-your-money-minimal-effort) · [Monzo, Salary Sorter e Bills Pots](https://monzo.com/blog/2019/09/26/introducing-salary-sorter-and-bills-pots/)
- [Belvo, caso Mobills](https://belvo.com/customer-stories/mobills/) · [Mobills, Open Finance](https://www.mobills.com.br/blog/open-finance/) · [Reclame Aqui, Mobills Open Finance](https://www.reclameaqui.com.br/mobills-educacao-financeira/problemas-de-sincronizacao-e-funcionalidades-apos-ativacao-do-open-finance-na-conta-premium-mobills_ZUZD-DDnkifO6ofj/) · [Gazeta SP, agregadores](https://www.gazetasp.com.br/cotidiano/aplicativos-agregadores-podem-ajudar-a-organizar-sua-vida-financeira/)
- [Meu Pluggy (GitHub)](https://github.com/pluggyai/meu-pluggy) · [Pluggy, cobertura Open Finance](https://docs.pluggy.ai/docs/open-finance-institutions-coverage) · [TabNews, Open Finance barato](https://tabnews.com.br/GuilhermeVieira/resolvi-o-problema-do-open-finance-caro-que-postei-aqui-achei-uma-alternativa-e-ja-esta-em-producao)
- [TabNews, gastos do Nubank para um app](https://www.tabnews.com.br/TobiasPrandini/como-extrair-informacoes-do-meu-gasto-com-cartao-de-credito-da-nubank-para-um-app) · [TabNews, capturar notificação de outros apps](https://www.tabnews.com.br/LeoAzevedo/duvida-como-capturar-notificacao-de-outros-apps) · [TabNews, app que lê notificação do banco](https://www.tabnews.com.br/lessabruno/pitch-fiz-um-app-de-gastos-do-cartao-de-cretido-que-le-a-notificacao-do-banco-em-vez-de-usar-open-finance-e-nao-tem-servidor-teto) · [GitHub topic itaucard](https://github.com/topics/itaucard) · [Money Adjust](https://www.producthunt.com/products/money-adjust) · [Message487 (F-Droid)](https://f-droid.org/hr/packages/life.andre.message487/)
- [CHADD, ADHD and financial therapy](https://chadd.org/attention-article/adhd-and-financial-therapy/) · [YNAB, managing money with ADHD](https://www.ynab.com/blog/managing-money-with-adhd) · [Get Out of Debt, ADHD and debt](https://getoutofdebt.org/246691/adhd-debt-spending-impulse-control)

## 3. Desenho técnico proposto (para o `speckit-plan` validar)

**Fatia 1a — Caixa "Pra conferir" (US 1)**
- Tabela `nami_inbox` (`source banco|email|foto|chat|import`, `app_package`, `raw_title`, `raw_text`, `valor`,
  `merchant`, `merchant_norm`, `forma credito|debito|pix_out|pix_in|boleto|estorno`, `installments`, `card_last4`,
  `occurred_at`, `suggested_categoria`, `suggested_account_id`/`suggested_card_id`, `status pending|accepted|ignored`,
  `maybe_duplicate_of`, `evidence jsonb`, `transaction_id`, `dedup_key UNIQUE`, `created_at`). Schema idempotente sob
  demanda (padrão `agents/komi/schema.py`), `agents/nami/schema_pg.sql`, `docs/referencia/POSTGRES.md`.
- `agents/nami/bank_parse.py` (motor PURO): regras por pacote (`com.nu.production`, `com.itau`…), reaproveitando a
  ideia de `hermes/scripts/banco_filtro.py` e `_to_float` de `webapp/backend/universal_capture.py`. Testes com ~30 textos reais.
- `nami_merchant_rules (merchant_norm PK, categoria, account_id, card_id, confirmations)`; sugestão: regra →
  `suggest_entry` (`agents/nami/tools.py`) → mapa fixo de lojas → `Inbox`. `credit_cards.last4` (coluna nova).
- `agents/nami/tools_inbox.py`: `list_inbox`, `accept_inbox(ids, categoria?)`, `ignore_inbox(ids)`; aceitar chama
  `create_transaction` / `create_installment` na mesma transação (`get_conn()`), `account_id`/`card_id` exclusivos.
  Exposto em `toolset.py`, `mcp_servers/makima/registry.py`, skills `hermes/skills/nami-financas` e `claude_ai/skills/nami`.
- Rotas em `finances.py`: `GET /inbox`, `POST /inbox/accept`, `POST /inbox/ignore`.
- `hooks.py`, rota `banco`: chama o parser e grava na `nami_inbox`; só o não entendido segue para o Hermes (rota atual),
  cuja skill `compra-detectada` passa a criar pendência "não entendi" em vez de aviso com "responda sim".
- Push com ações: generalizar `webapp/backend/push_actions.py` (hoje assina só `task_id`) para `{kind, id}`;
  `PushActionReceiver.java` com ações `nami_accept`/`nami_ignore`.
- UI: `components/InboxCard.tsx` no Início; chips de categoria (6 mais usadas); "Tudo certo".

**Fatia 1b — MacroDroid**: ligar `HOOK_TOKENS`/`HOOK_SECRET_BANCO`, testar com `curl`, macro "notificação de
com.nu.production / app Itaú → HTTP POST {app, titulo, texto}", 3 dias de compras reais; anotar formatos no teste do parser.

**Fatia 1c — Leitor nativo**: `BankNotificationListener.java` (`NotificationListenerService`), allowlist de pacotes,
fila offline com idempotência, tela de permissão explicada.

**Fatia 1d — E-mail (US 2)**: `agents/lucy/tools.py::classify_emails` ganha campos opcionais `valor, loja, forma,
data, card_last4` no schema da resposta para `Finance`; `bank_parse` antes quando o remetente é banco conhecido;
`agents/nami/reconcile.py` (PURO, usado por todas as fontes): mesmo valor em centavos, |Δdata| ≤ 2 dias, mesma
origem se conhecida, loja normalizada só desempata → `match` (anexa `lucy_email_uid` em `evidence`), `maybe`
(pendência com `maybe_duplicate_of`), `new`. Boleto/conta ↔ `subscriptions` (nome/remetente, vencimento ±7 dias)
atualiza o valor esperado do ciclo. Passo novo em `scripts/send_lucy_digest.py`, idempotente pelo `uid`; linha de
resumo no digest (Python e skill `digest-lucy` do Hermes).

**Fatia 2 — Começo (US 3)**: `components/Onboarding.tsx` usando `create_subscription(kind='renda'|'conta_fixa')` e
`register_credit_card` (fechamento estimado = vencimento − 7); `nami_settings (tracking_since, weekly_review_dow,
weekly_review_time, tour_seen)`; `tools_plan.py` respeita `tracking_since`.

**Fatia 3 — Início (US 4)**: `get_month_plan` ganha `livre_semana`, `livre_semana_por_dia`, `reservado_contas`,
`reservado_metas`; `screens/Home.tsx` reorganizado; `NamiShell.tsx`/`lib/routes.ts` com menu Início · Lançamentos ·
Cartões · Metas · Mais; `webapp/backend/routers/hub.py` troca o score pelo livre da semana. Fluxo Impeccable + Design
System (skill `makima-design-system`, arte "Carta náutica").

**Fatia 4 — Metas (US 5)**: `nami_goals`, `nami_goal_entries`; `agents/nami/goal_math.py` (PURO: por semana/mês,
data estimada, cabe/não cabe, recálculo, comparação à vista × parcelado); dívida reusa `simulate_debt_payoff`,
`simulate_accelerated_payment`, `compare_payoff_priority`, `get_loan_balance`; `agents/nami/tools_goals.py`
(`create_goal`, `list_goals`, `add_to_goal`, `simulate_goal`, `update_goal`, `archive_goal`); rotas `/goals*`;
`screens/Goals.tsx` e `screens/GoalDetail.tsx`; Yato via `get_trip_budget` (`agents/yato/tools.py`); Kaguya opcional
via `link_external_item` (`agents/kaguya/tools_goals.py`) com um provedor da Nami.

**Fatia 5 — Tom (US 6)**: `agents/nami/agent.py`, `agents/nami/AGENTS.md`, `hermes/skills/nami-financas/SKILL.md`,
`claude_ai/skills/nami/SKILL.md`, textos de `scripts/process_recurring_charges.py`/`send_budget_alert.py`/`send_monthly_report.py` e skills `nami-orcamento`/`fechamento-mes` do Hermes.

**Fatia 6 — Ritual (US 7)**: job `nami_weekly_review` em `scheduler/registry.py`, tipo novo em
`notifications/kinds.py`; botões "Paguei"/"Ainda não" no `recurring_charges`; widget Nami seguindo
`webapp/frontend/android/app/src/main/java/br/com/gustavo/makima/widgets/`.

**Fatia 7 — Guia de uso (US 8)**:
- No app: tour pós-assistente; "Como funciona" no Início e em Mais (painel com uma seção por parte); dicas de termo
  (componente de ajuda do Design System, ou um novo em `src/design/` se faltar); estados vazios explicativos.
  Conteúdo num só lugar (`pages/nami/lib/guide.ts`) para o tour, o painel e as dicas usarem o mesmo texto.
- Nas docs: `docs/referencia/NAMI_GUIA_DE_USO.md` (linguagem leiga: primeiros passos, Pra conferir, celular com
  MacroDroid e depois o app, e-mails no digest, linha rápida, metas, avisos e widget, recomeçar, FAQ), linha em
  `docs/README.md`, link no `README.md` e em `agents/nami/AGENTS.md`. Escrito junto com cada fatia (só o que já funciona).

**Fatia 8 — Importação e Open Finance (US 9)**: import CSV/OFX → pendências (`source='import'`) + `reconcile`; spike
Meu Pluggy (cobertura Itaú/Nubank, limites do plano grátis, onde ficam os dados).

**Fatia 9 — Minhas dívidas (US 10)**
- **Buraco atual (achado em 12/12/2026):** `agents/nami/tools_plan.py::get_month_plan` soma recorrências pendentes e
  faturas fechadas/atrasadas, mas **não lê `loans`**: parcelas de empréstimo ficam fora do "livre" e de `a_pagar`.
  `personal_loans` não tem vencimento. `get_card_invoices` (`tools_credit_cards.py`) marca `atrasada`, mas não estima
  custo; parcelamento de fatura não existe; `compare_payoff_priority` (`tools_loans.py`) só ordena por taxa (avalanche).
- **Parcelas no plano:** vencimento da parcela k = `primeiro_vencimento` + k meses (já guardado em `loans`); parcela do
  mês não paga entra em `agendado`/`a_pagar` com `kind='emprestimo'`; `desconto_folha=TRUE` reduz `renda_total` em vez
  de virar "a pagar". "Paguei" chama `register_loan_payment` (já existe). `PayModal.tsx`/`PayRow` ganham o tipo.
- **Débito automático:** o `reconcile.py` (fatia 1d) ganha o candidato "parcela de empréstimo" (valor ±2% e data ±3 dias
  do vencimento); aceitar chama `register_loan_payment` em vez de `create_transaction`.
- **Custo do atraso** (motor puro `agents/nami/debt_math.py`): dias de atraso × (`taxa_juros_mensal` do cartão, ou taxa
  média configurável, ex. rotativo ~ 14%/mês) + multa de 2% sobre o restante; sempre rotulado "estimativa".
- **Parcelamento de fatura:** tabela `card_invoice_plans (card_id, invoice_id, parcelas, valor_parcela, taxa,
  created_at)`; ao registrar, grava uma transferência de quitação da fatura e um `create_installment` no cartão com as
  parcelas (juros embutidos), mantendo as regras de sinal da spec 071.
- **Pessoas:** `personal_loans` ganha `due_date`/`monthly_amount` opcionais; com eles entra em `get_month_plan`.
- **Visão única:** `get_debts_overview()` em `agents/nami/tools_debts.py` (junta `get_card_debt_summary`, `list_loans`
  + `get_loan_balance`, `list_personal_loans`); `get_payoff_plan(strategy='snowball'|'avalanche', extra_mensal)` reusa
  `_simulate_loan_months` e `simulate_debt_payoff`, e `compare_payoff_priority` ganha `strategy`; `what_to_pay_first()`
  para mês apertado (ordem: atrasada com juros > rotativo > empréstimo > pessoa sem juros). Rotas `/debts`,
  `/debts/plan`, `/cards/{id}/invoices/{inv}/installment-plan`. Tela `screens/Debts.tsx` em Mais + card no Início quando
  há atraso ou parcela no mês. Liga com as metas de dívida da fatia 4 (a meta usa o mesmo plano). Skills e `toolset.py`.
- **Verificação:** `pytest` — parcela do mês descontada do livre; desconto em folha reduz a renda; débito automático
  vira pagamento da parcela uma vez só; estimativa do atraso; bola de neve × avalanche com totais coerentes; parcelamento
  de fatura tira o "atrasada" e joga as parcelas nos meses seguintes.

**Ordem sugerida:** 1a → 1b (dados reais cedo) → 5 (barata) → 2 → 3 + 9 (parcelas no livre junto com o Início) → 1d → 9 (resto) → 4 → 6 → 1c → 8; a fatia 7 acompanha cada uma.

### Boletos do e-mail (US 11, adicionada em 23/12/2026)

- **Anexo:** hoje `agents/lucy/gmail_imap.py` ignora anexos; falta extrair o PDF (continua só leitura da caixa).
- **Envio ao Drive:** em aberto para o `speckit-plan`. Preferência: API do Google Drive direto, com acesso concedido pelo dono.
  Conta de serviço não tem espaço próprio num Drive pessoal. O Composio (testado em 23/12/2026 no terminal do servidor, não
  nos containers) é a alternativa, ao custo de os dados financeiros passarem por um terceiro.
- **Lembrete:** reaproveitar `create_expense_reminder` da Kaguya.
- **Ordem:** depois da fatia 1d, que já passa os e-mails financeiros pela conciliação.

### Atualização de 23/12/2026 (US 10, 12, 13 e 14)

**Ordem combinada:** 1a (só Nubank) + 1b + 2 → 7 dias de uso → parcelas no "livre" → motor de dívidas → instruções e plano salvos →
tela "Minhas dívidas" → Hermes → leitura da RAG → fatura parcelada. As demais fatias seguem a ordem acima, depois do experimento.

- **Pendentes no "livre":** `get_month_plan` passa a somar as pendências de gasto; `maybe_duplicate_of` não soma de novo.
- **Motor (`debt_math.py`, puro):** o que cabe, três ritmos, ordem, juros, mínimo que faz cair e comparação de propostas.
- **Diferença entre pagamentos (código atual):** `register_card_payment` grava transferência; `register_loan_payment` grava Despesa.
  Por isso a reserva do cartão continua depois de paga e a do empréstimo é solta.
- **Instruções:** tabela própria com histórico. As regras entram em `tools_plan.py` e `debt_math.py`; as de conversa vão no retorno das tools.
- **Dicas:** tabela com fonte e versão da nota, para saber o que é novo. Rotina no `hermes cron`, com `kurisu_caderno` e `nami`.
- **Webhook:** continua sem escrita na Nami.
- **A corrigir antes da US 13:** em 23/12 uma busca na RAG respondeu só por palavras (`motor: fts`, sem cosseno); causa não investigada.
  Além disso, a documentação da própria Makima aparece antes das aulas e precisa de peso menor.
- **Fontes na Kurisu:** "Como evitar e resolver dívidas" (juros mais altos primeiro, negociar cedo), "Quando a falta de dinheiro encurta o
  horizonte de decisão" (folga, próximo avanço, ambiente) e "Reserva: fundação dos seus investimentos". Ficou de fora o tom de "cortar sem piedade".

## 4. Verificação prevista

- `pytest`: `bank_parse` (textos reais, promoções ignoradas, PIX in/out, parcelado, estorno); inbox (aceitar cria
  lançamento certo, duplicata, aprendizado); `reconcile` (notificação + e-mail = 1; dois cafés iguais = 2; "talvez";
  conta de luz atualiza valor; digest 2× não duplica); `goal_math` (semana/mês, data estimada, cabe?, recálculo,
  dívida igual a `simulate_debt_payoff`, "Separei" fora dos gastos e dentro do livre).
- `curl -X POST https://<app>/api/hooks/banco -H "X-Hook-Token: …" -H "Content-Type: application/json" -d '{"app":"com.nu.production","titulo":"Compra aprovada","texto":"Compra de R$ 40,00 em IFOOD"}'`
  → pendência + push com botões.
- Front: `npm test`, `npm run audit:design`, `impeccable detect --json`, claro/escuro, < 640px.
- Celular: 3 dias com compras reais medindo SC-003/SC-004.
