# O que foi feito direto, sem plano (17/dez/2026)

> Registro da sessão que originou a spec 088. Estas mudanças saíram da conversa, **sem spec própria**. Ficam aqui para ter rastro: o quê, onde, em que estado está e como desfazer.
> Nada abaixo foi commitado. "Em produção" = copiado para o servidor; "só no código" = está no working tree, sem deploy.

## Resumo do estado

| # | Mudança | Estado |
|---|---|---|
| 1 | Vertex AI RAG removido da Kurisu | só no código |
| 2 | Digest da Lucy só do Hermes | só no código (skill `digest-lucy` não copiada) |
| 3 | Retrato e favicon da Lucy | só no código |
| 4 | Acessibilidade cognitiva (TDAH + depressão) como requisito global | docs no código; memória do Hermes **em produção** |
| 5 | Skills do Hermes (GTD/esforço, experimentos, RAG, tom, digest) | **em produção** (cópia idêntica ao repositório) |
| 6 | Seção do `SOUL.md` sobre desenvolvimento pessoal | só no código (precisa commit + deploy) |
| 7 | `TOM_VIOLET` e conselho mais gentis | só no código |
| 8 | Tarefas #984 e #985 na Kaguya | no banco de produção |

## 1. Vertex AI RAG removido da Kurisu
- `buscar_na_base`/`buscar_na_wiki` respondem só pelo RAG local (Postgres + pgvector, spec 085).
- Apagados: `scripts/setup_kurisu_rag.py`, `scripts/sync_kurisu_memory.py`, `scripts/sync_kurisu_wiki.py`, `agents/kurisu/memory/store.py` e `sync.py`; ajustes em `agents/kurisu/*`, `rag_local/*`, `requirements.txt`, `docker-compose.yml`, `scheduler/*`, testes e docs.
- **Falta (do usuário):** tirar `VERTEX_RAG_CORPUS`, `VERTEX_RAG_CORPUS_OPERACIONAL`, `RAG_BACKEND` e `MOTOR_LUCY_DIGEST` do Dokploy; opcionalmente apagar o corpus Vertex `6199890982331219968` e a pasta `kurisu-memoria/` do bucket (não apaguei nada na nuvem).
- **Verificação:** 256 testes que dependem de banco ainda precisam rodar num Postgres de teste antes do deploy.
- **Desfazer:** `git checkout` dos arquivos e `git restore --staged` dos apagados.

## 2. Digest de e-mail da Lucy só do Hermes
- Depois de 8 dias em sombra, o cron `digest-lucy` (8h15) virou o oficial. `agents/motor.py` passa a ter `JOBS_SO_HERMES`; o envio em Python (`build_telegram_digest`, `scripts/send_lucy_digest.py`) saiu; `tests/agents/test_lucy_digest.py` foi removido. O job `lucy_digest` (8h00) continua só na parte mecânica (classificar, etiquetar, newsletters).
- **Falta:** copiar a skill `digest-lucy` para `/opt/data/skills/` e rodar `scripts/hermes_crons.sh` (não fiz de propósito); a remoção do "(beta)" ainda não vale em produção.

## 3. Retrato e favicon da Lucy
- `webapp/frontend/public/lucy.png` e `favicon-lucy.png` (768×768, convertidos de um WebP 2000×2000); `src/design/agents.json` aponta para eles (status segue `soon`).
- Vitest em `node:22`: 412 passam, 1 falha (`src/design/audit.test.ts`, "tokens.css… em dia") que **já falhava sem a minha mudança** (conferido com `git stash`). Não vi no navegador.

## 4. Acessibilidade cognitiva como requisito global
- **Decisão do usuário** (17/dez/2026): TDAH e depressão entram no design de todo agente, aviso, digest, conselho e tela.
- `AGENTS.md` (raiz): nova seção "Acessibilidade cognitiva" (máx. 3 prioridades, energia em vez de relógio, passos mínimos, sem cobrança/sequência, fluxos de até 2 passos, experimentos antes de metas, dado de saúde só dentro da Makima). `agents/kaguya/AGENTS.md`: avaliação do que serve e do que não serve (foco fora de cena). `hermes/AGENTS.md`: nota sobre o `USER.md`.
- **Memória do Hermes em produção** (container `makima-hermes`): `/opt/data/memories/USER.md` reescrito (trabalho + regras de TDAH/depressão) e `MEMORY.md` ampliado (campos GTD e esforço, foco nunca mencionado, experimentos antes de metas, perguntar antes de buscar no RAG). Backups: `USER.md.bak-20261217`, `MEMORY.md.bak-20261217`, `.bak2-` e `.bak3-`.
- Memória do Claude: `user_tdah_depressao.md` e linha no índice.
- `ROADMAP.md` ganhou a linha da spec 088 e a pendência "revisar a spec 084 (nutrição) e o conselho da Violet".
- **Desfazer a memória:** copiar de volta os `.bak-*` para `USER.md`/`MEMORY.md`.

## 5. Skills do Hermes (em produção)
- `kaguya-tarefas`: seção "GTD, esforço e como organizamos o dia"; foco fora de cena; experimentos antes de metas; pergunta antes de buscar no RAG. O campo `effort` ainda **não existe**, então a skill manda usar as tags `#5min`/`#alta-energia` até a tarefa #984.
- `rotinas-makima`: regra de tom para todos os avisos; `digest-dia` com no máximo 3 itens, vencidas só propostas em lote, leitura do diário de ontem (baixa energia) e planejamento de trabalho × tempo livre com @.
- `violet-diario` ("honesto, mas não duro"), `despejo-do-dia`, `tempo-livre`, `nami-financas`, `frieren-livros`, `kurisu-conhecimento`.
- **Não copiados** (têm mudanças antigas não implantadas): `digest-lucy`, `kurisu-caderno`. Sem mudança: Akane, Marin, Mai, Yato, Komi, Lucy, `alertas-infra`, `briefing-encontro`, `compra-detectada`, `leitura-artigo`.
- **Não testado** numa conversa real. A pasta `claude_ai/skills/` não foi atualizada (precisa `build_skills.py` e novo upload).

## 6. `SOUL.md`
- Nova seção "Desenvolvimento pessoal — consulte o RAG da Kurisu antes de aconselhar" (pergunta antes, `buscar_na_base`, nunca em cron, método preferido: experimentos).
- Só vale depois de **commit + push + deploy**: o arquivo é montado somente leitura do checkout do Dokploy (a tentativa de sobrescrever falhou e eu limpei os arquivos que deixei).

## 7. Tom da Violet
- `agents/kurisu/violet_ai.py`: `TOM_VIOLET` honesto e gentil, sem cobrança, com passo de 5 min e acolhimento em sofrimento intenso. `counsel.py`: 250–450 palavras e 1–2 ações. `counsel_chat.py`: termina com pergunta ou passo mínimo.
- **Testes:** 68 passam (`test_kurisu_counsel`, `test_kurisu_counsel_chat`, `test_violet_076`). Ainda duros: `weekly_review.py` ("tapa na cara") e `emotion_analysis.py` ("confronto"), na tarefa #985.
- **O usuário deve ler o texto novo antes do deploy.**

## 8. Tarefas na Kaguya (projeto Makima Project)
- **#984** modal de tarefa: esforço no lugar da duração, campos GTD, "Delegar". **#985** conselho pelo Hermes com memória.

## O que foi só análise (nada mudou)
Listagem e avaliação dos crons, das sombras (`kaguya_digest`, `violet_weekly_review`, `budget_alert`, `monthly_report`), do status da spec 082 e das 245 tarefas abertas. Pendentes dessa análise: cortar `MOTOR_KAGUYA_DIGEST` (depois da Fase 3 da 088), `violet_weekly_review`/`revisao-violet`, `budget_alert`/`nami-orcamento`, `monthly_report`/`fechamento-mes`, fase 6 (#953), Kuma (#764), limpeza (#772).
