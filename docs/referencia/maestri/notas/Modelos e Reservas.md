# Modelos e Reservas

**Regra em uma linha:** Opus para planejar, tela nova e backend difícil. O resto em Sonnet ou Haiku. Se o limite apertar, descer um nível e avisar o Gustavo.

## 1. Dia a dia (Claude)
| Agente | Modelo | Quando muda |
|---|---|---|
| Maestro | `opusplan`: Opus planeja, Sonnet coordena | — |
| Forja Back | Sonnet | **Opus** em Desfazer, sincronização, pedidos simultâneos e mudança no banco |
| Forja Front | Opus em tela nova | **Sonnet** em ajuste pequeno |
| Lupa e Prisma | Sonnet | Segunda opinião do Astra 6.3 no que é arriscado |
| Pena | Sonnet Low | — |
| Trilho | Haiku | Conflito de código volta para a Forja |

## 2. Codex
- **Astra 6.3** (o mais forte), só em 3 casos:
  1. Segunda opinião em segurança, login, mudança no banco ou algo que apaga ou publica.
  2. Tarefa travada: `AJUSTES` duas vezes pela mesma causa.
  3. Claude sem limite e tarefa difícil que não pode esperar.
- **Sol 6.2:** tarefa comum, como reserva do Claude.
- **Astra 6.3 Low:** ajuste pequeno ou conferência rápida.
- Quem fez não revisa o próprio trabalho.

## 3. Fallbacks, nesta ordem
1. **Claude apertando:** descer um nível (Opus → Sonnet → Sonnet Low), começando pelos ajustes pequenos.
2. **Claude acabando:** o Gustavo diz "Claude acabando". Antes de parar, o Maestro passa uma tarefa fechada para cada reserva: o que fazer e como saber que ficou pronto.
3. **Claude acabou:** telas com o Forja Front 2 (Codex), backend com o Forja Back 2 (Antigravity). Só commit local, sem push.
4. **Codex também acabou:** só o Antigravity continua, com o que já recebeu.
5. **Claude voltou:** Lupa ou Prisma revisam; o Trilho publica com ok do Gustavo.

## 4. Comandos de troca (só com o agente parado; a conversa dele recomeça)
- `maestri recruit --preset "Claude Opus" --replace "Forja Back"`
- `maestri recruit --preset "Claude Sonnet" --replace "Forja Front"`
- `maestri recruit --preset "Claude Sonnet Low" --replace "Prisma"` (ou `"Lupa"`)
- `maestri recruit --preset "Codex Astra 6.3" --replace "Forja Front 2"` (voltar: `"Codex Sol 6.2"`)

**Ver o limite:** `/usage` no Claude, `/status` no Codex. `agy usage` no Antigravity.

## 5. Ainda falta
- [ ] Cópia própria do repositório para o Forja Back 2 (hoje usa a pasta principal; não usar junto com o Forja Back).
- [ ] Maestro reserva: sem Claude, ninguém distribui tarefa nova.

*Decidido com o Gustavo em 22/12/2026. "Astra é o mais forte" vem dele; ainda não comparamos os modelos em teste nosso.*

