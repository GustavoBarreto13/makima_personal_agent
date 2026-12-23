# Spec 090: revisão final de frontend (Prisma), 2026-12-23

## Veredito: AJUSTES

A base está muito fiel. Faltam acertos visíveis em abas, celular, desenho e Desfazer.
Commit revisado: `cbd9492a`. API e banco reais, descartáveis (fixture reiniciada e semeada). IA sem chave (só o caminho de erro).

## Geometria (dentro das tolerâncias do §5)
Painéis em 992 px: 258 / 218. Em 1408 px: 320 / 280. Em 736 px: 248. H1 em y=390 (referência 391).
Corpo em 17/25,5 px. Sem rolagem horizontal, inclusive em 320 px.
Capturas em `docs/planos/090-entrega/depois/`, comparativos em `.../comparativo/` (13 de cada).

## Achados

### P1
1. **Abas cortadas com espaço sobrando.** Em 992 px aparece "Primeiros ..." numa aba de ~122 px, com ~390 px livres. No celular, uma aba sozinha mostra "Canais ...". O §2 pede 124–205 px flexível (referência mostra o nome inteiro).
2. **Desfazer da propriedade some.** Editar `ordem` mostra o toast com Desfazer, e ele funciona (volta a 4, inclusive em modo YAML). Depois de recarregar, "Desfazer ações recentes" lista só criações e fixações, não a edição. Sobra apenas Versões. Reproduzir: editar ordem → F5 → botão Desfazer da barra.
3. **Celular, botão flutuante "+" cobre o rodapé e o texto** (estado de gravação e fim da linha). Ver `depois/celular.png`.
4. **Celular, `/kurisu/notas` sem nota:** o painel termina no meio da tela e sobra um bloco preto embaixo. Também mostra dica de teclado ("N nova nota · Ctrl+O") no toque.
5. **Desenho perde nome, propriedades, Aa e contagem** (`comparativo/desenho.png`). ESC-01 pede nome, propriedades e corpo rolando juntos. Se a tela cheia for decisão, registrar como divergência intencional, mas manter ao menos o nome editável visível.
6. **Celular em 358 px esconde estrela, Desfazer e tema** dentro de Mais. O §2 só permite isso em 320 px. Em 390 px aparecem estrela e Desfazer, mas não o tema.

### P2
7. Caminho em 992 e 736 px: "70 Documentação" some sem reticências (só "Makima / 01 - Visão Geral").
8. Kurisu abre um modal sobre a nota. A referência responde dentro do painel. O erro mostra texto técnico: "GEMINI_API_KEY não configurada".
9. Bloco de código: cabeçalho com ~85 px (referência ~40). O rodapé diz "Markdown" numa nota de código (referência: "Python"). O conteúdo diferente é da fixture.
10. Modo foco mantém o caminho e o rodapé. A referência esconde os dois.
11. Modo YAML usa a fonte do texto, sem cara de código.
12. Toque: aba com 38 px de altura, "Remover propriedade" 22×44 e alça de reordenar 16×44 (mínimo 44×44).
13. Favoritos em ordem invertida (Atalhos antes de Canais).
14. Clicar no Sumário rola e destaca o item certo, mas deixa o `###` cru no título (o cursor vai para a linha). Não confirmei o destaque temporário na seção.

### P3
15. Valores dos controles de Aa em cinza (referência em ciano).
16. "Sobre a nota" no Sumário é extra (aceitável pelo PAI-02).

## Divergências justificadas
Botões "Mais" e cápsula de formatação, tipografia esperta, barra inferior do app no celular, alvos maiores, ferramentas do Excalidraw, letra Inter (a referência usa a fonte de reserva, por isso quebra em 5 linhas contra 4).
Conexões sem "Apontam para esta nota" é limite da fixture, que não tem links. Criei um `[[Canais de Acesso]]` e a seção "Links desta nota" apareceu.

## Teste como usuário final
Caminho: árvore → Primeiros Passos → editar `ordem` → YAML → Desfazer → trocar de aba e voltar → Aa (1,5 → 1,8 → padrão) → Sumário → Conexões → Kurisu → código ampliado + Esc → desenho → modo zen + Esc → tema claro → celular (gaveta, abrir nota, Mais, Aa, 320 px).
Onde: Chromium/Playwright (1440, 1408, 992, 736, 390, 358, 320) e uma passada curta nos portais Desktop e Mobile.
Funcionou: seleção e rolagem voltam ao trocar de aba; Esc fecha a camada de cima; nenhuma escrita na leitura; troca de entrelinha ao vivo com Voltar ao padrão e Desfazer.
Sensação: no computador é calmo e bonito. No celular o "+" e a aba cortada incomodam.

## Qualidade estática
`audit:design` passou. `impeccable detect` nos arquivos do diff: 4 avisos em tokens/components/note-editor (fonte Inter, curva com salto, 2 bordas laterais), nenhum bloqueante.

## Não testado
Vitest e build. 409, offline e conflito. 2.500 e 10.000 notas. Movimento e redução de movimento (só capturas). Leitor de tela e contraste manual. Resposta real da IA. Aparelho físico. Desfazer com resposta perdida.

## Candidatos a guardrail
- Teste de layout: aba não pode truncar se houver espaço livre na faixa.
- Check de alvo mínimo de 44 px em `hasTouch`.
- Teste: toda operação com toast Desfazer também aparece em "Desfazer ações recentes".
- Check: mensagem de erro na tela não pode conter nome de variável de ambiente.

## Atenção: o código mudou durante a revisão
Há mudanças sem commit em `webapp/frontend/src/pages/kurisu` (salvas entre 05:37 e 05:43 UTC, não por mim). A tela de teste (Vite) serve essas mudanças ao vivo.
As 13 capturas saíram por volta das 05:30, antes delas. Os testes focados e a passada nos portais podem já incluí-las.
Reconferir os achados 2 e 5 sobre o código final.
A tela de teste (127.0.0.1:5197) continua no ar. Para derrubar: `docs/planos/090-entrega/fixture/servidor.sh derrubar`.
