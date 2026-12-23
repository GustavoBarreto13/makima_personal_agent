# Ajustes da revisão final (Prisma): reviews/090-frontend.md
Corrija TODOS os P1, P2 e P3 (1–16), com o protótipo/PNGs como verdade visual e sem perder função. Notas:
- P1.2: edição de propriedade (e outras que mostram toast Desfazer) precisa continuar desfazível após F5 e aparecer em "Desfazer ações recentes" (contrato desfazer.md; se precisar de backend mínimo, faça-o com teste, ou use as versões). 
- P1.5: desenho com nome visível/editável, propriedades e Aa/contagem acessíveis, canvas real intacto (desenho.png é a referência).
- P2.8: ações da Kurisu respondem DENTRO do painel (kurisu.png), mantendo aprovação e Desfazer; erro sem texto técnico/nome de variável.
- P2.14: clicar no Sumário não deve deixar ### cru nem abrir teclado; destaque temporário da seção.
- Guardrails: os 4 candidatos do fim do relatório viram testes.
Contexto limitado: trabalhe por grupos e commite cada grupo. Há o commit a6b8264e (integridade) já na branch: não regrida. Gate: vitest --changed, tsc, guardrails, audit:design, impeccable, build. Portais claro/escuro/mobile; atualize as capturas em depois/ e comparativo/ dos estados afetados; registre em refinamentos.md e paridade.md. Avise maestri ask "Claude" antes do contexto estourar.
