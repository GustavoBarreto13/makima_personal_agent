# CRLF preservado (spec YML-04) + revisão de 768e9567
1. Hoje uma nota CRLF vira LF ao editar (limite registrado em pendencias.md). Preserve o final de linha original em todos os caminhos de gravação do frontend (editor, propriedades, desenho, código ampliado, offline, Desfazer): abrir não grava; editar uma linha muda só ela, byte a byte. Atenção a hash/base_hash e conflito. Testes primeiro. Notas com finais mistos: não piorar.
2. Revise como leitor crítico as duas correções de 768e9567 (livePreview.ts, frontmatterEditor.ts).
Atualize RELATORIO.md seção 7. makima-check affected, audit:design, build, commit local sem push. Avise maestri ask "Claude".
