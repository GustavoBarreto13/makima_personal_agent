# Spec 090 • AJUSTES

Diff de cbd9492a a 28a8ac79 em webapp/frontend/src, webapp/backend e agents. Os quatro cenários de 090-integridade-front.md passaram na revalidação. A reabertura conserva o traço, o conflito com flush protege a versão remota, o upload bem-sucedido após reabrir conserva a edição nova e o YAML incompleto fica em rascunho.

Vitest com Node 22, 42 testes passaram em KurisuDrawings, KurisuIntegrity, KurisuProperties e lib/saver.test.ts. Reproduzi 1, 3 e 4 com NoteSaver real em Node e persistência simulada usando o próprio texto como identificador de conteúdo. O caso 2 vem da leitura do fluxo. Sem servidor de teste ou banco.

## 1. Crítica — upload antigo pode sobrescrever uma restauração

Em lib/saver.ts (98, 208–212), sendLate usa o hash antigo para tentar provocar conflito no original. Abrir A, guardar a versão do canvas, adotar R e depois restaurar A enquanto a imagem sobe. Entregar o desenho com imagem pela versão inicial. O hash de A voltou a coincidir. O servidor simulado aceitou o conteúdo antigo no original, o saver emitiu clean e reportou saved com textOf ainda em A. A condição em agents/kurisu/notes/tools.py (477) também aceita esse PATCH. Garantir que a escrita tardia só possa criar cópia, mesmo se o conteúdo voltar ao inicial.

## 2. Alta — fechar após falha de upload descarta a imagem visível

Em components/DrawingEditor.tsx (117–118, 138–148), a falha dispara aviso e tira a promessa de uploads, mantendo o ID em sent. Depois do aviso, fechar a aba encontra settled() verdadeiro sobre o conjunto vazio (KurisuShell.tsx, 326). O Markdown exclui a imagem sem arquivo (lib/excalidrawMd.ts, 92). Reabrir perde a imagem e o mesmo ID não tenta subir de novo. Manter falhas pendentes até reenvio bem-sucedido ou remoção explícita da imagem. Testar fechamento iniciado depois da falha.

## 3. Alta — duas propriedades compartilham o mesmo Desfazer

Com uma gravação do corpo pendente, editar dois campos em sequência. Só o último texto sai com properties=true e ambas as marcas recebem o mesmo undo_id (lib/saver.ts, 193, 221–223, 252–256, 285). O toast da segunda edição chama runUndo desse ID (components/NoteWorkspace.tsx, 215–220). O servidor guarda um único cabeçalho anterior com o corpo novo (_keep_header em tools.py). Desfazer o segundo campo também reverte o primeiro. Preservar uma etapa por edição de propriedade mesmo com rede lenta.

## 4. Alta — após cinco trocas de versão o envio tardio fica preso

lib/saver.ts (98, 188–190, 208) retém quatro versões. Após cinco adoções de textos diferentes, o envio da primeira usou base_hash vazio. webapp/backend/routers/kurisu.py (182–183) rejeita com 422 antes de criar cópia. A fila repete o mesmo hash a cada tentativa e só existe em memória. Cobrir com o mesmo caminho de cópia garantida do item 1.
