# claude_ai/ — skills para o claude.ai e o Claude Duet

Skills para **subir na conta Claude** (claude.ai → Customize → Skills). O Claude Duet, o app do
celular e o Desktop usam as skills e os conectores dessa mesma conta, então um upload vale para
todos.

Elas ensinam ao Claude as convenções de um agente da Makima. As tools vêm do conector
personalizado que aponta para o `makima-mcp`. Como conectar:
`docs/referencia/AUTENTICACAO_MCP_LLMS.md`, seção "claude.ai e Claude Duet".

| Skill | Conector que ela usa | Adaptada de |
|---|---|---|
| `skills/kaguya-tarefas/` | `kaguya` (`/mcp/kaguya/`) | `hermes/skills/kaguya-tarefas/SKILL.md` |

## Por que não é um symlink para a skill do Hermes

O contexto é outro. No claude.ai só o domínio liberado em `MAKIMA_MCP_EXTERNAL_DOMAINS` está
conectado: sem o Google Calendar do `makima-mcp` e sem a Nami. Além disso, o resumo matinal não
chega na conversa. A skill tira essas partes e mantém as regras de tarefas.

**Regra:** ao mudar uma skill em `hermes/skills/`, revisar a correspondente aqui.

## Como subir (ou atualizar) uma skill

```bash
cd claude_ai/skills && zip -r kaguya-tarefas.zip kaguya-tarefas
# sem o comando zip (ex.: VPS): mesmo resultado com Python
cd claude_ai/skills && python3 -c "import shutil; shutil.make_archive('kaguya-tarefas','zip','.','kaguya-tarefas')"
```

Depois, no claude.ai: Customize → Skills → enviar o `.zip`. Para atualizar, envie de novo: a
cópia da conta **não** sincroniza com o repo. O `.zip` é gerado e fica fora do Git.
