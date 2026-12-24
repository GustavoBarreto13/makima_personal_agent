# Equipe de agentes no Orca

Desde 24/12/2026 o trabalho é coordenado pelo Orca. O Maestri foi aposentado ([`MAESTRI.md`](MAESTRI.md) fica como histórico).

Papéis, modelos, cotas e fluxo vivem na skill global `equipe-orca` (`~/.claude/skills/equipe-orca/SKILL.md`), que serve para qualquer projeto. Aqui fica só o que é da Makima.

| Assunto | Na Makima |
|---|---|
| Gate do fim da construção | `./scripts/makima-check affected --since origin/master` (Node 22). A suíte completa roda no CI do PR |
| Tarefas e melhorias adiadas | Kaguya, `Makima Project` (id 11), atualizada pelo Coordenador a cada entrega |
| Banco de teste | Postgres descartável em container próprio. Nunca o banco de produção |
| Login em teste | API de teste com `SESSION_SECRET` próprio e cookie `makima_session` gerado por ela |
| Produção | containers `makima-*` e o banco `personal-agent-makimadb-*`. Workers não mexem neles |
| Publicação | push na `master` publica. Só com ok do Gustavo para aquela entrega |

## Fluxo e agentes

Resumo para consulta rápida. Se divergir da skill `equipe-orca`, vale a skill.

```text
VOCÊ
 └─ COORDENAÇÃO · Claude Sonnet (planeja, confere, faz commits)
     1. Plano ............ espera o ok do Gustavo
     2. Construção ....... numa worktree
          Backend ........ Gemini Neon (agy)
          Frontend ....... Claude Opus 5.6 (Claude Code)
                           sem cota: Opus 5.5 (agy)
     3. Gate ............. testes do projeto, uma vez
     4. Revisão cruzada
          do backend ..... Claude Opus 5.5 (agy)
          do frontend .... Gemini Neon (agy)
          até 2 rodadas; 3ª só por falha grave
     5. Documentar ....... Coordenação
     6. Entrega .......... push só com o ok do Gustavo
```

## Fichas por papel

O Coordenador copia a ficha do papel para dentro de cada tarefa, junto com a pasta, a spec, os arquivos permitidos e onde gravar o relatório. O que vale para todo worker (sem push, deploy, merge ou dados reais) está na skill `equipe-orca`.

### Construtor backend

- Ler o `AGENTS.md` da raiz, o `webapp/AGENTS.md` e o do domínio afetado.
- Toda rota `/api/*` com `Depends(require_user)`, corpo em Pydantic e `_check_result` (dado inválido dá 400 ou 422, nunca 500). SQL fica nas tools de `agents/<domínio>/`, não no router.
- Datas no fuso de São Paulo; dado de saúde não sai da Makima; vínculo com pessoa só pela ponte da Komi.
- Desfazer testado: em outra ordem, repetindo o pedido sem duplicar e com pedidos ao mesmo tempo.
- Devolver o contrato de API que mudou (rota, campos e tipos).

### Construtor frontend

- Seguir a skill `makima-design-system` e o fluxo `impeccable`; o Design System vence qualquer conflito.
- Máximo de 3 prioridades à vista, registro em até 2 passos, sem cobrança.
- Desfazer sobrevive a erro, 409 e recarga, e nada apaga o que foi digitado.
- Antes de entregar: ver a tela em desktop e celular, claro e escuro, sem erro no console.

### Revisor (os dois)

- Não edita o repositório. Recebe só a spec, o diff e o resultado do gate.
- Não lê nada da construção: relatório do construtor, conversa dele ou memória recente.
- Falta de Desfazer é `AJUSTES`. Teste que só repete o código não conta como prova.
- Repete só o que parecer suspeito, sem rodar o gate inteiro de novo.
- **No máximo 2 rodadas.** Na segunda, confere os achados anteriores e o que mudou.
- Terceira rodada só para falha grave: dinheiro errado, perda de dados, falha de segurança ou tela quebrada. O resto vira tarefa na Kaguya para depois.
- Relatório curto: veredito (`APROVADO`, `AJUSTES`, `BLOQUEADO` ou `SEM VEREDITO`), achados por gravidade com arquivo e linha, o que não foi testado, se a API era real ou simulada e o que deveria virar verificação automática.
- `SEM VEREDITO` (faltou cota, ambiente ou tempo) não vale como aprovação.

**Só no backend:** conferir login nas rotas, erros 500, fuso, privacidade, concorrência e o pin `mcp==1.29.0`.

**Só no frontend:** usar a tela de verdade no ambiente de teste, não apenas olhar fotos. Depois das correções, fazer uma última passada como o Gustavo faria, da entrada do app até o fim da tarefa, em desktop e celular. Se algo confunde, trava ou pede escolhas demais, é `AJUSTES`, mesmo com testes verdes. O relatório diz o caminho percorrido e o que incomodou.

## Documentar (o Coordenador faz)

Depois da revisão aprovada e antes de dizer que a entrega acabou:

1. **Mapear:** `./scripts/makima-check docs --since origin/master`.
2. **Docs do repositório:** só os afetados, curtos e sem duplicar (checklist em "Operação e gotchas" no `AGENTS.md`). `CHANGELOG.md` em `[Unreleased]`.
3. **Manual no Obsidian (`70 Documentação/Makima`):** conferir em toda entrega, seguindo a skill `manual-makima`. Atualizar o que mudou para quem usa e, se mudou o jeito de construir, os bastidores (pasta `09`). Commit e push do cofre só com ok do Gustavo.
4. **Kaguya:** buscar antes de criar. O que ainda espera teste, decisão ou publicação vai para **Homolog**; só concluir o que não depende de mais nada. Pendências novas em passos pequenos e sem data.
5. **Contar ao Gustavo:** docs, manual, tarefas e verificações, uma linha cada.
