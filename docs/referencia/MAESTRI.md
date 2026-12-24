# Maestri: como remontar a equipe do zero

> **Histórico.** Desde 24/12/2026 a equipe roda no Orca: veja [`ORCA.md`](ORCA.md).

Guia para quando o Maestri fechar, for reinstalado ou mudar de máquina. Siga na ordem.
Os comandos foram conferidos com `maestri <comando> --help`. O que não deu para conferir está como **(a confirmar)**.

## Palavras usadas aqui

| Palavra | O que é |
|---|---|
| **Maestri** | Aplicativo que mostra vários agentes de IA trabalhando lado a lado |
| **Terminal** | Janela onde se digitam comandos |
| **CLI** | Programa usado pelo terminal (`claude`, `codex`, `agy`, `maestri`) |
| **Workspace** | A "mesa de trabalho" de um projeto, ligada a uma pasta |
| **Canvas** | A tela do workspace, onde ficam agentes, notas e portais |
| **Agente** | Um terminal com uma IA rodando |
| **Maestro** | O agente chefe, que pode criar e coordenar os outros |
| **Recrutar** | Criar um agente novo na equipe |
| **Role** | Instrução fixa que diz qual é o papel de um agente |
| **Preset** | Receita pronta de qual programa e modelo abrir |
| **Nota** | Bloco de texto no canvas |
| **Portal** | Navegador dentro do canvas, para ver telas |
| **Fichário** | Pilha que junta notas ou portais |
| **Corda** | Ligação entre dois itens; sem ela, um não enxerga o outro |
| **git worktree** | Segunda pasta do mesmo projeto, em outra ramificação (branch) |

---

## 1. O que é e onde fica cada coisa

A equipe é um Maestro (`Claude`) que distribui tarefas para agentes especialistas.

| Onde | O que fica |
|---|---|
| **No Maestri** | canvas, roles, notas, presets e cordas |
| **No repositório** | `AGENTS.md` (regras), `.claude/skills/` (habilidades), `scripts/makima-check` (verificação) e a cópia da equipe em [`maestri/`](maestri/) |
| **Fora dos dois** | memória do Claude em `~/.claude/projects/-opt-makima-personal-agent/memory/`, a memória `ai-memory`, a configuração do servidor em `/opt/vps_configs/11-maestri-box/` e backups antigos em `~/maestri-roles-backup/` |

A cópia em `docs/referencia/maestri/` tem `roles/*.md`, `notas/*.md`, `presets.txt` e `canvas.txt` (quem estava ligado a quem). Ela é gerada por `scripts/exportar_maestri.py`, que só lê o Maestri.

O que **não** está na cópia: conversas dos agentes, logins, memória e posição dos itens no canvas.

---

## 2. Só fechou, e agora? (caso mais comum)

1. Abra o Maestri e entre no workspace **Makima**.
2. No terminal do Maestro, rode:
   ```bash
   maestri debug
   maestri list
   ```
   **Deu certo se:** o `debug` diz que o aplicativo é alcançável e o `list` mostra a equipe.
3. Veja se algum agente ficou no meio de algo (troque o nome):
   ```bash
   maestri check "Forja Back"
   ```
4. Peça ao Maestro: *"Leia as notas Guia do Fluxo e Modelos e Reservas e diga o que estava em andamento."*

Se a equipe apareceu inteira, **pare aqui**.

---

## Caminho rápido: o Maestri abriu, mas a equipe sumiu

Num terminal com a opção **Maestro** ligada (se não houver, faça o passo 3d):

```bash
maestri partitura list
maestri partitura insert "Fluxo Dev Completo"
```

- Ela traz também um agente **"Claude" Maestro**, que pode ficar repetido com o que você já abriu. Confira em `maestri list` e mantenha só um.
- Se a partitura sumiu junto (aplicativo reinstalado, por exemplo), siga a seção 3.

**Deu certo se:** `maestri list` mostra a equipe da seção 4.

---

## 3. Remontar do zero

Os comandos com `role`, `preset`, `recruit`, `connect` e `workspace` só funcionam no terminal do Maestro. Rode tudo a partir da pasta do projeto:

```bash
cd /opt/makima_personal_agent
```

### a) Instalar ou subir o Maestri

- No computador pessoal: instale o aplicativo Maestri pelo site oficial.
- No servidor (Maestri Box, o Maestri sem tela que fica sempre ligado): siga `/opt/vps_configs/11-maestri-box/tecnico.md`, que tem a instalação, o pareamento e a verificação. Endereços e códigos ficam só lá.

**Deu certo se:** o aplicativo abre (ou `sudo maestri-box status` termina sem erro).

### b) Entrar nas contas

```bash
claude auth login
codex login
agy login
```

Conferir:

```bash
claude auth status
codex login status
agy usage
```

**Deu certo se:** os três mostram sua conta ou cota, sem pedir login.

### c) Presets

Veja o que já existe:

```bash
maestri preset list
```

Crie os que faltarem. Se o nome já existir e estiver diferente, troque `create` por `set`.

```bash
maestri preset create "Claude Sonnet" --command "claude --model sonnet" --quick-start on
maestri preset create "Claude Opus" --command "claude --model opus" --quick-start off
maestri preset create "Claude Haiku" --command "claude --model haiku" --quick-start on
maestri preset create "Claude Sonnet Low" --command "claude --model sonnet --effort low" --quick-start on
maestri preset create "Codex Sol 6.2" --command 'bash -lc "codex --no-daemon -m gpt-6.2-sol -s danger-full-access -a never"' --quick-start on
maestri preset create "Codex Astra 6.3" --command 'bash -lc "codex --no-daemon -m gpt-6.3-astra -s danger-full-access -a never"' --quick-start off
maestri preset create "Codex Astra 6.3 Low" --command 'bash -lc "codex --no-daemon -m gpt-6.3-astra -c model_reasoning_effort=low -s danger-full-access -a never"' --quick-start on
```

Os presets `Claude Code` (`claude`), `Codex`, `Antigravity` (`agy`), `OpenCode` e `Shell` estão em [`maestri/presets.txt`](maestri/presets.txt). O `Codex` de lá usa acesso total:

```bash
maestri preset set "Codex" --command 'bash -lc "codex --no-daemon -s danger-full-access -a never"'
```

**Deu certo se:** `maestri preset show "Claude Sonnet Low"` mostra o mesmo comando do arquivo.

### d) Workspace e Maestro

Ainda não existe Maestro, então este passo é pelo aplicativo:

1. Crie o workspace **Makima** apontando para `/opt/makima_personal_agent`.
2. Crie um terminal chamado **Claude** com o preset `Claude Code`.
3. Ligue a opção **Maestro** desse terminal.
4. Dentro do Claude, digite `/model opusplan` (Opus planeja, Sonnet coordena).

**Deu certo se:** `maestri list` mostra `name: "Claude", maestro: true`.

(Com um Maestro já aberto, `maestri workspace create "Makima" --dir /opt/makima_personal_agent` também cria o workspace.)

### e) Roles

Veja o que existe (`maestri role list`). Roles são globais: valem para todos os workspaces.

Para cada role que **não** existe:

```bash
for nome in "Implementador Backend" "Implementador Frontend" "Revisor Backend" \
            "Revisor Frontend" "Organizador de Git" "Documentador"; do
  maestri role create "$nome" "$(cat "docs/referencia/maestri/roles/$nome.md")" --scope global
done
```

Se a role já existe e está desatualizada (leia o aviso da seção 8 antes):

```bash
maestri role write "Documentador" "$(cat docs/referencia/maestri/roles/Documentador.md)"
```

**Deu certo se:** `maestri role show "Documentador"` mostra o texto do arquivo.

### f) Cópia do repositório e recrutamento

O Forja Front 2 trabalha em pasta própria. Crie a pasta antes (seção 5). Depois recrute:

```bash
maestri recruit "Forja Back"    --preset "Claude Sonnet"     --role "Implementador Backend"
maestri recruit "Forja Front"   --preset "Claude Opus"       --role "Implementador Frontend"
maestri recruit "Lupa"          --preset "Claude Sonnet"     --role "Revisor Backend"
maestri recruit "Prisma"        --preset "Claude Sonnet"     --role "Revisor Frontend"
maestri recruit "Pena"          --preset "Claude Sonnet Low" --role "Documentador"
maestri recruit "Trilho"        --preset "Claude Haiku"      --role "Organizador de Git"
maestri recruit "Forja Front 2" --preset "Codex Sol 6.2"     --role "Implementador Frontend" --dir "$HOME/makima-front2"
maestri recruit "Forja Back 2"  --preset "Antigravity"       --role "Implementador Backend"
```

Os nomes precisam ser exatamente esses: os comandos e as notas usam esses nomes. Quando trocar de modelo, veja [Modelos e Reservas](<maestri/notas/Modelos e Reservas.md>).

**Deu certo se:** `maestri list` mostra os oito, cada um com sua role.

### g) Notas

```bash
maestri note create "$(cat "docs/referencia/maestri/notas/Guia do Fluxo.md")" --name "Guia do Fluxo"
maestri note create "$(cat "docs/referencia/maestri/notas/Modelos e Reservas.md")" --name "Modelos e Reservas"
```

Rode só se a nota não existir, para não criar duplicata.

**Deu certo se:** `maestri note read "Guia do Fluxo"` mostra o texto.

### h) Portais (telas)

```bash
maestri portal create http://localhost:5173 "Mobile"  --size 400x844   --stack "Preview"
maestri portal create http://localhost:5173 "Desktop" --size 1900x1204 --stack "Preview"
```

Os portais só carregam com o servidor de tela ligado, em outro terminal:

```bash
cd /opt/makima_personal_agent/webapp/frontend && npm run dev
```

Opcional (sobra da spec 089): `maestri portal create http://localhost:5174 "089 Offline Mobile"`. O tamanho da tela dele não está na cópia **(a confirmar)**.

**Deu certo se:** `maestri portal check "Mobile"` devolve o caminho de uma foto da tela e `./scripts/makima-check preview` diz `[OK]`.

### i) Cordas

Quem é recrutado já vem ligado ao Maestro, e o que o Maestro cria também. Faltam estas:

```bash
maestri connect "Pena" "Guia do Fluxo"
maestri connect "Guia do Fluxo" "Modelos e Reservas"
maestri connect "Prisma" "Preview" --fichario
maestri connect "Forja Front" "Preview" --fichario
maestri connect "Forja Front 2" "089 Offline Mobile"   # só se criou o portal opcional
```

**Deu certo se:** `maestri list` fica parecido com [`maestri/canvas.txt`](maestri/canvas.txt).

### j) Memória do Maestro

Confira se o arquivo existe:

```bash
ls ~/.claude/projects/-opt-makima-personal-agent/memory/feedback_maestro_usa_equipe.md
```

Se sumiu, peça ao Maestro para recriar a memória dizendo:

> Na sessão principal deste projeto você é o Maestro do Maestri. Antes de orquestrar, leia `maestri note read "Guia do Fluxo"` (seção "Regras do Maestro") e `maestri note read "Modelos e Reservas"`. Use a equipe do canvas, não subagentes internos. Git e push são do Trilho. Se eu disser "Claude acabando", siga os fallbacks da nota. Não copie as regras para a memória: as notas são a fonte.

**Deu certo se:** numa conversa nova, o Maestro começa lendo as duas notas.

---

## Tela em teste aparece nos portais

Quem implementa ou revisa uma tela mostra o teste nos portais **Desktop** e **Mobile**, porque o Gustavo acompanha por eles. Um navegador escondido em container não basta.

Use só um servidor de teste (banco descartável, nunca sessão de produção). Como entrar nele: regra `_rules/preview-nos-portais.md` da `ai-memory`.

---

## 4. A equipe

| Agente | Role | Preset |
|---|---|---|
| Claude (Maestro) | — | Claude Code + `/model opusplan` |
| Forja Back | Implementador Backend | Claude Sonnet |
| Forja Front | Implementador Frontend | Claude Opus |
| Lupa | Revisor Backend | Claude Sonnet |
| Prisma | Revisor Frontend | Claude Sonnet |
| Pena | Documentador | Claude Sonnet Low |
| Trilho | Organizador de Git | Claude Haiku |
| Forja Front 2 (reserva) | Implementador Frontend | Codex Sol 6.2 |
| Forja Back 2 (reserva) | Implementador Backend | Antigravity |

Quando trocar de modelo e o que fazer quando o limite acaba: [Modelos e Reservas](<maestri/notas/Modelos e Reservas.md>).

**Cordas:** Maestro com todos e com as duas notas; Pena com Guia do Fluxo; Guia do Fluxo com Modelos e Reservas; Prisma e Forja Front com o fichário Preview; Forja Front 2 com o portal "089 Offline Mobile" (opcional).

---

## 5. Cópias do repositório para as reservas

Com pastas separadas, a reserva não mexe nos arquivos que os outros estão editando.

**Forja Front 2** usa `~/makima-front2`. Hoje ela está na branch `feat/089-offline-ui`, que já foi integrada à `master`. Numa máquina nova:

```bash
git -C /opt/makima_personal_agent worktree add "$HOME/makima-front2" -b feat/front2 master
cd "$HOME/makima-front2/webapp/frontend" && npm ci   # instala as dependências
```

**Pendência:** o **Forja Back 2 ainda usa a pasta principal**. Não o use junto com o Forja Back. Quando for resolver:

```bash
git -C /opt/makima_personal_agent worktree add "$HOME/makima-back2" -b feat/back2 master
```

e recrute-o com `--dir "$HOME/makima-back2"`.

Conferir: `git -C /opt/makima_personal_agent worktree list`.

---

## 6. Teste final (não altera o projeto)

1. `maestri debug` alcança o aplicativo.
2. `maestri list` mostra a equipe, as notas e o fichário Preview.
3. `maestri role list` e `maestri preset list` mostram os nomes das seções acima.
4. Pergunte a cada agente:
   ```bash
   maestri ask "Forja Back" "Responda só com o nome do seu papel. Não rode nada nem mude arquivos."
   ```
5. `maestri ask "Pena" "Leia a nota Guia do Fluxo e responda só o primeiro título. Não mude nada."`
6. Com o servidor de tela ligado: `maestri portal check "Desktop"`.
7. `git status --short` mostra o mesmo de antes do teste.

---

## 7. Manter em dia

Depois de mudar uma role, nota ou preset, no terminal do Maestro:

```bash
cd /opt/makima_personal_agent && python3 scripts/exportar_maestri.py
git diff --stat docs/referencia/maestri
```

Se a equipe mudou, salve também a partitura, **só quando o Gustavo pedir**:

```bash
maestri partitura update "Fluxo Dev Completo" --commands on --note-text on --chat-history off
```

Depois peça ao Trilho para commitar. A lista de roles e notas exportadas está no começo do script: se criar uma nova, acrescente lá.

---

## 8. Avisos

- **Roles são globais:** mudar uma afeta outros workspaces.
- **Editar uma role ou usar `--replace` reinicia o agente e apaga a conversa dele.** Faça só com ele parado.
- **Não use `dismiss` para trocar de modelo:** ele remove o agente e as cordas. Use `recruit --replace`.
- **Os presets do Codex rodam com acesso total e sem pedir aprovação.** Ele pode mudar ou apagar qualquer coisa que seu usuário pode.
- **A partitura "Fluxo Dev Completo"** (partitura = equipe salva pronta) está em dia desde 22/12: 9 agentes com o Maestro, 2 notas e 3 portais, sem histórico de conversa. Salve de novo quando a equipe mudar (seção 7).
- **Não há Maestro reserva:** sem Claude, ninguém distribui tarefa nova.
