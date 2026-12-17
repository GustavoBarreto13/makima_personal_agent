# Quickstart: Validar Futaba (Spec 083)

Referências: [spec.md](spec.md) · [plan.md](plan.md) · [data-model.md](data-model.md) · [contracts/api.md](contracts/api.md) · [contracts/mcp-tools.md](contracts/mcp-tools.md).

---

## Pré-requisitos

- Postgres de teste (`DATABASE_URL`) e ambiente `.venv` com dependências instaladas.
- Variáveis opcionais para validação online (testes automatizados funcionam com mocks sem depender de rede):
  - `TWITCH_CLIENT_ID` e `TWITCH_CLIENT_SECRET` (IGDB)
  - `STEAM_API_KEY` e `STEAM_ID64` (Steam)
  - `XBOX_CLIENT_ID` e `XBOX_CLIENT_SECRET` (Xbox OAuth2)

---

## Fatia 1 — Núcleo, Catálogo, Sessões/Runs, Cofre e Webapp `/games`

```bash
# Testes Python (motores puros, tools, router /api/games, MCP /mcp/futaba)
.venv/bin/python -m pytest tests/agents/test_futaba*.py tests/routers/test_games_router.py -q
.venv/bin/python -m pytest tests/test_mcp_makima_robustez.py -q

# Frontend & Design System
cd webapp/frontend
npm run tokens
npm run audit:design
npm test
```

Validação manual (claro/escuro, `1440px` e `390px`):
1. Abrir `/design` e conferir as 3 variantes Persona 5 no Laboratório ao lado do retrato `/futaba.png`.
2. Abrir `/games`, usar a linha rápida `Elden Ring 2h30 ontem @steam ★5 zerado 100% R$ 199,90` e confirmar toast + Desfazer.
3. Abrir `#jogo/<id>`: conferir horas vs. HLTB, `R$/h`, adicionar link no Cofre (`build`), iniciar **Run 2 (NG+)** mantendo `date_finished` original.
4. Na aba **Backlog**, filtrar `< 10h` e acionar **Sortear missão**.
5. Registrar sessão após 21h00 (`America/Sao_Paulo`) e confirmar que a data gravada é o dia local correto.

---

## Fatia 2 — Sync Steam + Xbox Network

```bash
# Bootstrap único da conta Xbox (local ou container interativo)
.venv/bin/python -m scripts.authorize_xbox

# Testes de convergência, fusão multi-loja e idempotência
.venv/bin/python -m pytest tests/agents/test_futaba_sync.py -q
```

Validação manual:
1. Nas Preferências de `/games`, clicar **Sincronizar Steam** e **Sincronizar Xbox** duas vezes seguidas:
   - Jogos Steam com `0 min` ficam apenas em `biblioteca` (nunca em `backlog`).
   - Aplicativos de mídia do Xbox não aparecem.
   - Um mesmo jogo jogado na Steam e no Xbox/Game Pass resulta em **1 único registro** com `steam_minutes` + `xbox_minutes` somados.
   - 2ª execução não duplica jogos nem `play_logs`.
   - Jogo marcado como excluído (`deleted=TRUE`) não ressuscita.

---

## Fatia 3 — Estatísticas & Pontes Cross-Agent

```bash
.venv/bin/python -m pytest tests/agents/test_futaba_stats.py tests/agents/test_futaba_bridges.py -q
```

Validação manual:
1. Abrir Estatísticas (`#estatisticas`): conferir KPIs com delta do ano anterior, mapa de calor 12 meses, rankings distintos, *Relíquia do Backlog* e *Melhor Custo-Benefício*.
2. Escrever anotações no detalhe do jogo → conferir criação/espelhamento em `Jogos/<Título>.md` no `/kurisu`.
3. Logar sessão co-op com `+Pessoa` → conferir na Memória da pessoa em `/people`.
4. Abrir Calendário da Kaguya → conferir sessões, marcos e datas de lançamento da wishlist.
5. Abrir Hub da Makima (`/`) e paleta `Ctrl+K` → confirmar card da Futaba e salto direto para `/games#jogo/<id>`.

---

## Fatia 4 — Import CSV, Refino Visual e Fechamento

```bash
# Dry-run obrigatório antes de aplicar CSV real
.venv/bin/python -m scripts.import_games_csv caminho/para/export.csv
.venv/bin/python -m scripts.import_games_csv caminho/para/export.csv --apply

# Auditoria final
cd webapp/frontend && npm run audit:design -- --report && npm test
```
Rodar `impeccable detect --json` nos arquivos de `webapp/frontend/src/pages/futaba/` e `src/design/art/phantom.css`, confirmar contraste claro/escuro e mobile `< 640px`.
