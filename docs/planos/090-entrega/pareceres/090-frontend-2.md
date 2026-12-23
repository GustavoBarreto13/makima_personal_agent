# Spec 090: re-revisão final de frontend (Prisma), 2026-12-23

## Veredito: AJUSTES

Os achados visuais e de uso da primeira revisão estão resolvidos. Sobra **um bloqueio: o build do frontend quebra**.
Commit revisado: `28a8ac79`. API e banco reais e descartáveis (fixture reiniciada e semeada). IA sem chave (só o caminho de erro).

## P1
**`npm run build` falha no commit.** `webapp/frontend/src/lib/api.test.ts:106-107`: `TS18046: 'err' is of type 'unknown'`.
Entrou em `bee16886`. Reproduzido numa cópia limpa do HEAD (`git archive`), sem as mudanças soltas. O deploy não passa assim.
Conserto provável (uma linha, linha 104): `.catch((e) => e as Error & { status: number })`.

## Achados 1-16
| # | Situação |
|---|---|
| 1 abas cortadas | ok (390 e 992) |
| 2 Desfazer de propriedade após F5 | ok |
| 3 "+" cobrindo rodapé no celular | ok |
| 4 `/kurisu/notas` no celular | ok, ocupa a tela e sem dica de teclado |
| 5 desenho com nome, propriedades, Aa e contagem | ok |
| 6 barra em 390/358 | ok (estrela, Desfazer e tema; somem só em 320) |
| 7 caminho sem reticências | ok |
| 8 Kurisu no painel, erro sem texto técnico | ok (computador e celular) |
| 9 bloco de código e rodapé "Python" | ok |
| 10 modo foco | ok |
| 11 YAML monoespaçado | ok |
| 12 alvos de toque | ok nos três itens citados (ver P3) |
| 13 ordem dos Favoritos | mantida de propósito |
| 14 `###` cru ao clicar no Sumário | ok, com destaque da seção |
| 15 valores de Aa em ciano | ok |
| 16 "Sobre a nota" | aceito |

## P3 (não bloqueia)
No celular, o botão "Trocar a linguagem" do bloco de código mede 59×36 (os vizinhos, 44×44).

## Teste como usuário final
Caminho: início → Primeiros Passos → Kurisu (resumir) → tema claro → desenho: retângulo, F5, Versões → Restaurar → F5 → código ampliado e Esc → Sumário → YAML → celular (nota, barra em 390/358/320, Kurisu, código ampliado, desenho, `/kurisu/notas`).
Onde: portais Desktop e Mobile (nota, Kurisu no Desktop, claro/escuro) e Chromium/Playwright (desenho real, código, celular).
Desenho: o retângulo ficou salvo após F5; a versão restaurada o tirou; a restauração aparece em "Desfazer ações recentes" depois de recarregar.
Sensação: calmo, legível, nada trava nem pula no que percorri.

## Estática
`audit:design` passou. Testes de `pages/kurisu` no HEAD limpo: 71 arquivos, 936 testes, todos passam. Build falha (P1).

## Atenção: havia código sem commit mudando durante a revisão
Desde ~06:19 UTC há edições em `webapp/` (12 arquivos + `lib/drawingKeep.ts`, imagem de desenho pendente), não feitas por mim.
O Vite da fixture as serve ao vivo, então parte da passada no navegador pode tê-las incluído.
No estado em andamento, `makima-check frontend` deu 7 falhas em `KurisuDrawings.test.tsx` ("imagem que não subiu"); no HEAD não falham.
**Essas mudanças não foram revisadas.** Este parecer vale só para `28a8ac79`.

## Não testado
Suíte Vitest completa no HEAD limpo (só Kurisu). 409, offline, conflito, resposta perdida. Volume (2.500+ notas). Redução de movimento, leitor de tela. Resposta real da IA. Aparelho físico.
`conferir.cjs` estourou o tempo uma vez no passo da Kurisu (rodando 3 telas em paralelo); o mesmo caminho, sozinho, funcionou.

## Candidatos a guardrail
- `makima-check affected` rodar `tsc -b` quando mudar `.ts/.tsx` (teste com erro de tipo passa no Vitest e quebra o build).
- Check de alvo de 44 px incluir o cabeçalho do bloco de código (`conferir.cjs` exclui `.cm-editor`).

## Ambiente
Fixture de pé (http://127.0.0.1:5197), portais Desktop e Mobile logados em "Primeiros Passos".
Derrubar: `docs/planos/090-entrega/fixture/servidor.sh derrubar`.
