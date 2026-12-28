# Pesquisa e decisões: Tudo sem internet

| # | Decisão | Por quê | Alternativa descartada |
|---|---|---|---|
| D1 | Guardar as respostas das rotas de leitura, por endereço, e devolvê-las em `lib/api.ts` quando não há rede | As telas não mudam | Copiar o banco e refazer as contas de cada agente no celular |
| D2 | O servidor publica um índice de endereços com a versão de cada um. O app pede em lotes só o que mudou | Traz também o que nunca foi aberto, gastando pouco | Guardar só o que a pessoa visitou |
| D3 | Lista fechada de rotas em `webapp/backend/offline_catalog.py`, que chama as mesmas funções das telas | Rota nova só entra por escolha, e a resposta é idêntica | Um formato próprio por agente |
| D4 | IndexedDB cifrado, com a chave no cofre do Android (`capacitor-secure-storage`) | O app já usa os dois | SQLite cifrado, com plugin novo |
| D5 | A chave só é lida depois da trava e sai da memória ao trancar | Trancado sem rede precisa valer igual | Chave sempre em memória |
| D6 | Só no app Android | No navegador não há cofre para a chave | Guardar sem cifra |
| D7 | Cartões seguem com o banco e a sincronização de `pages/kurisu/cards/offline/`, que passam a usar o mesmo cofre e a mesma saída | Já funciona e tem teste | Refazer |
| D8 | Fila continua em `core/offlineQueue.ts`, com estado, edição e versão de origem, dentro do cofre | Mesma fila testada, mais espaço e proteção | Fila nova em Kotlin |
| D9 | Conferir envio incerto por `GET /api/idempotency/{key}` | Pergunta sem risco de gravar | Reenviar às cegas |
| D10 | Versão de origem: `updated_at` onde existe, `base_hash` nas notas e texto anterior no diário | Não exige coluna nova para a maioria | Última gravação vence |
| D11 | Busca offline por palavra sobre os textos do cofre, decifrados na hora | Um índice pronto revelaria o conteúdo | Índice em texto comum |
| D12 | Sem trabalho em segundo plano. Atualiza ao abrir, ao voltar e quando a rede volta com o app aberto | O app nunca promete horário | WorkManager com acesso à sessão web |

**A conferir em T001**

- Tamanho real por agente e tempo da primeira cópia.
- Se o Android apaga o IndexedDB quando falta espaço. Se apagar, a fila vai para um arquivo do app antes de qualquer outra tarefa.
- Quais listas filtram no servidor: cada combinação de filtro é outro endereço. As comuns entram no índice, e o resto filtra no celular.
- Quais tabelas do diário e da Maomao não têm `updated_at`.

## O que foi medido e o que mudou (27/12/2026)

**Tamanho em produção** (só contagens): perto de 55 a 60 MB sem compressão, quase tudo notas do Caderno. São uns 5 mil endereços, em cerca de 50 lotes.

| Dado | Linhas | Tamanho |
|---|---|---|
| Notas do Caderno | 3.324 (2.440 ativas) | 43 MB de texto; a maior tem 283 KB |
| Versões de notas | 536 | 2,7 MB |
| Tarefas | 958 | 1,2 MB |
| Filmes · animes · jogos | 1.406 · 378 · 617 | 1,6 · 0,7 · 1,1 MB |
| Avisos | 306 | 1,5 MB |
| Diário | 1.552 momentos em 378 páginas | 0,85 MB |
| Livros · séries · pessoas · refeições | 108 · 15 · 28 · 22 | pouco |

O tempo da primeira cópia, o pouco espaço e o reinício ainda precisam do celular.

- **Versão** vem de uma marca que o Postgres já põe em cada linha (`xmin`), então a falta de `updated_at` em algumas tabelas não atrapalha.
- **Conflito** compara o valor de antes de cada campo. A lista de resumos que não servem de "antes" fica em `src/offline/rules.ts` (`isDigest`): achada ao comparar as telas com o banco, evita uma pergunta falsa.
- **Limite conhecido**: rascunhos de formulário no app ficam na área privada do Android, sem a criptografia do cofre.
