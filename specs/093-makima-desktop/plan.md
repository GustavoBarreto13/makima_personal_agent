# Implementation Plan: Makima Desktop para Windows

**Branch**: `093-makima-desktop` | **Date**: 2026-12-25 | **Spec**: [spec.md](spec.md)

**Input**: `specs/093-makima-desktop/spec.md`

## Summary

Um programa Tauri 2 abre o site publicado da Makima numa janela do Windows. O Rust cuida só do que o site não alcança: login pelo navegador, cofre, janelas, bandeja, atalhos, avisos e atualização. O login reaproveita os aparelhos e tokens do app Android. O marco 1 (US1 a US4) está detalhado aqui. Os marcos 2 e 3 têm arquitetura e tarefas, e cada história ganha revisão técnica curta antes de começar.

## Technical Context

**Language/Version**: Rust estável (edição 2021) e TypeScript no programa; Python 3.12 e React 19 no que já existe

**Primary Dependencies**: Tauri 2, `keyring` (cofre do Windows), `reqwest`, plugins oficiais `single-instance`, `window-state` e `opener` no marco 1. `autostart`, `global-shortcut`, `notification` e `updater` entram com US5 a US8

**Storage**: PostgreSQL (uma tabela e uma coluna novas); Gerenciador de Credenciais do Windows; arquivo local de preferências sem segredos

**Testing**: `cargo test` nas regras puras, pytest no login, Vitest na detecção de recursos. Conferência manual no Windows por [quickstart.md](quickstart.md)

**Target Platform**: Windows 11 x64 com WebView2

**Project Type**: programa de computador sobre aplicação web existente

**Performance Goals**: medir abertura e memória no marco 1; limites só depois da comparação com a PWA (SC-007)

**Constraints**: o servidor é Linux e não gera nem executa o programa; compilação no GitHub Actions; nenhuma credencial ao alcance do site; navegador e Android sem regressão

**Scale/Scope**: 1 usuário, 14 histórias, MVP com 4

## Constitution Check

*Conferido antes da pesquisa e depois do desenho.*

| Princípio | Situação | Como é atendido |
|---|---|---|
| I. Um domínio por agente | Passa | O programa não tem regra de domínio. Tudo passa pelas rotas que já existem |
| II. Batch e conversa | Passa | Rotinas do servidor não mudam. Fechar o programa não as interrompe |
| III. Agentes independentes | Passa | Nenhum pacote em `agents/` muda no marco 1 |
| IV. Português primeiro | Passa | Telas locais e erros em português claro, sem detalhes internos |
| V. Mínimo necessário | Passa, com justificativa | Projeto novo `desktop/`. Ver Complexity Tracking |

Regras do projeto: Desfazer em toda ação, saúde só dentro da Makima, até três prioridades, fuso de São Paulo, poucos testes, Design System nas telas.

## Project Structure

### Documentation (this feature)

```text
specs/093-makima-desktop/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── quickstart.md
├── contracts/
│   ├── auth.md        # rotas do login do programa
│   ├── bridge.md      # o que o site pode pedir ao Windows
│   └── ui.md          # atalhos, Quick, importação, preferências, rotinas
├── checklists/requirements.md
└── tasks.md
```

### Source Code (repository root)

```text
desktop/                         # NOVO
├── AGENTS.md  README.md  package.json
├── src/                         # telas locais: conectando, sem conexão, bloqueado
└── src-tauri/
    ├── Cargo.toml  build.rs  tauri.conf.json
    ├── capabilities/            # local.json e site.json
    └── src/
        ├── main.rs  lib.rs
        ├── startup.rs           # conexão, sessão e destino inicial
        ├── auth.rs              # navegador, retorno local, cofre, renovação
        ├── windows.rs           # janelas, monitores, agentes destacados
        ├── lock.rs              # bloqueio local
        ├── bridge.rs            # comandos liberados ao site
        └── prefs.rs             # preferências deste computador

webapp/backend/
├── desktop_auth.py              # NOVO: código de uso único e PKCE
├── mobile_auth.py  deps.py  schema_pg.sql
└── routers/auth.py

webapp/frontend/src/
├── native/desktop.ts            # NOVO: detecção de recursos e ponte
├── pages/Login.tsx  App.tsx
└── pwa/

.github/workflows/desktop.yml    # NOVO
tests/test_auth_desktop.py       # NOVO
```

**Structure Decision**: `desktop/` fica na raiz, separado de `webapp/`. O React não é copiado para o programa: a janela abre o site por HTTPS. Módulos dos marcos 2 e 3 (`tray.rs`, `updates.rs`, `notices.rs`, `quick.rs`, `mini.rs`, `imports.rs`, `widgets.rs`, `routines.rs`) só nascem com a história correspondente.

## Desenho do marco 2

Código escrito em 26/12/2026. O que depende de um Windows real está em [quickstart.md](quickstart.md).

- **Bandeja (US5)**: `tray.rs` monta o menu só com o que vale agora. O primeiro fechamento abre `close.html` e pergunta. Início com o Windows vem desligado.
- **Atualização (US6)**: `updates.rs` lê `latest.json` e `anterior.json` do release `desktop-atual`. Só instala pacote assinado. O site mostra as novidades e confere texto não salvo e foco antes de reiniciar.
- **Avisos (US7)**: o programa consulta o servidor a cada minuto. O servidor decide o que entregar e marca por aparelho. Desligado por padrão, com texto genérico.
- **Quick (US8)**: uma janela escondida com `/janela/registrar`. O atalho global vem desligado e sai de uma lista curta.
- **Mini janelas (US9)**: `/janela/foco`, `/janela/nota` e `/janela/conversa`, com as peças que já existem no site. O estado fica no servidor.

## Desenho do marco 3

Cada história entra aqui quando começa.

- **Enviar (US10)**: `imports.rs` abre `/janela/enviar`, uma página do site. O conteúdo chega por arrastar, colar, escolher, "Enviar para" do Windows ou recorte da tela. A prévia é montada no computador e nada é transmitido antes da confirmação. O programa entrega cada arquivo uma vez, só a essa janela, depois de conferir extensão, conteúdo e tamanho (20 MB). Nenhuma cópia vai para o disco, então cancelar não deixa temporário.
- **Saúde (US10)**: a pessoa marca "É assunto de saúde", e a página já sugere quando o texto indica. A nota vai para a pasta `Privado` do Caderno, que fica fora do espelho do GitHub, do índice de conhecimento, da busca geral e das tools do chat. O anexo é marcado como privado e também não é espelhado.
- **Links (US10)**: `makima://` só abre destinos da lista em `imports.rs`. Nenhum link grava, executa ou carrega arquivo.

- **Widgets (US11)**: `widgets.rs` guarda cada widget em `widgets.json` e abre uma janela sem moldura, atrás dos outros programas, com `/janela/widget/<tipo>/<id>`. São quatro tipos (Meu dia, agenda, foco e hábitos) e no máximo oito janelas. Posição e tamanho ficam no plugin `window-state`; `keep_reachable` traz de volta o que ficou num monitor desligado. Esconder todos fecha as janelas, para não gastar memória. O servidor marca com `private` o que parece saúde, e o widget mostra "Item privado" até a pessoa revelar naquele widget. "Mostrar área de trabalho" (Windows + D) esconde os widgets junto: é um limite do Windows.

- **Continuar em outro aparelho (US12)**: fica todo no site e no servidor, sem comando novo no programa. A tela atual vira um envio em `device_handoffs`, válido por 24 horas. O destino pergunta "Continuar aqui?" ao voltar para a janela e a cada minuto com ela à vista. O Android também recebe um aviso sem dizer qual é a tela, porque ele passa pelo Google. Vai o endereço da tela e do item, não a posição da rolagem. O navegador comum envia, mas não recebe: ele não tem identidade de aparelho. Não há presença: a central mostra só o último uso. Na nota, quem salva por último nunca apaga: a versão vira cópia, com um aviso que leva até ela.

- **Voz e personagem (US13)**: as duas são preferências do computador e vêm desligadas. `voice.rs` usa o reconhecedor do Windows só enquanto o botão está pressionado: soltar, perder a janela, bloquear ou passar de 60 segundos desliga o microfone. O texto volta para o campo do Chat, e a pessoa revisa e envia. Quem transcreve é o Windows, pelo serviço da Microsoft, e a tela avisa para não falar de saúde. `character.rs` mostra a personagem numa janela local transparente: clicar abre a conversa pequena. Ela não tem som nem animação em repouso e some no bloqueio, em tela cheia e em apresentação. A arte é o retrato que o site já usa; trocar depende da T069.

- **Rotinas (US14)**: `routines.rs` guarda programas e rotinas em `routines.json`. Um programa só entra pela janela de escolha do Windows, e o site conhece só o nome e o número dele. A prévia mostra os passos e deixa desmarcar. Depois, um painel executa um passo por vez, espera nas telas, para quando a pessoa quiser e desfaz foco e troca de tela. Programa aberto fica aberto: a Makima nunca fecha nada. Trabalho, Estudo e Encerrar o dia vêm prontas e podem ser mudadas.
- **Fila sem conexão (US14)**: cada conta tem a sua fila, e nada é enviado antes de o servidor confirmar quem está conectado. Uma janela envia por vez. "Envios guardados" mostra o estado de cada item e deixa cancelar. Se uma nota mudou em outro aparelho, a tela mostra as duas versões lado a lado. Sair tenta enviar antes e só apaga com confirmação.

## Desenho do marco 1

1. **Abrir**: tela local → testa o servidor → há sessão no cofre? Renova e abre o Hoje. Não há? Oferece entrar. Sem servidor? Tela de recuperação.
2. **Entrar**: Rust cria o segredo da tentativa → navegador padrão → Google → código de uso único volta a `127.0.0.1` → Rust troca por tokens → guarda no cofre → põe o cookie de sessão no WebView. Contrato em [contracts/auth.md](contracts/auth.md).
3. **Usar**: o site consulta a ponte e adapta a tela. Contrato em [contracts/bridge.md](contracts/bridge.md).
4. **Atualizar o site**: o aviso da PWA já existe e já permite adiar. Falta proteger rascunho e foco e mostrar as duas versões.

## Arquitetura dos marcos 2 e 3

| História | Base existente | O que falta |
|---|---|---|
| US5 Bandeja | rotas do Hub e de foco | `tray.rs`, início opcional, política de fechar |
| US6 Atualização | padrão de segredos do `android-apk.yml` | chaves do atualizador, manifesto, canal, recuperação |
| US7 Avisos | `notifications/`, `/api/push/*` | entrega ao programa, deduplicação, botões no Windows |
| US8 Quick | captura e Desfazer da spec 097 (`capture_store.py`, `src/quick/`) | janela, atalho global e retorno de foco |
| US9 Mini janelas | `/api/tasks/focus/*`, Caderno e chat | rotas compactas do React em janelas pequenas |
| US10 Importação | importadores de cada agente | prévia local, seleção, região, links `makima://` |
| US11 Widgets | dados de `/api/widgets/*` | janelas próprias e configuração por instância |
| US12 Continuidade | aparelhos e push do Android | envio com aceite, presença opcional |
| US13 Voz e personagem | chat do Hermes | protótipo, licença da arte, botão de falar |
| US14 Rotinas e offline | `offlineWrites.ts`, `Idempotency-Key` | cadastro de programas, execução por passo, conflito |

## Riscos

| Risco | Como reduzir |
|---|---|
| Sem Windows para testar | Confirmar antes da T001. Sem isso, a história 1 não pode ser aceita |
| Cookie colocado pelo Rust não funcionar como esperado no WebView2 | T007 prova isso primeiro. Alternativa em R3 da [pesquisa](research.md) |
| Site com falha alcançar o Windows | Lista curta de comandos, sem arquivo, sem processo, sem token |
| Alerta do Windows por falta de assinatura | Aceito no teste. Decisão de certificado na US6 |

## Complexity Tracking

| Exceção | Por que é necessária | Alternativa mais simples recusada |
|---|---|---|
| Projeto novo em Rust | Bandeja, cofre, atalho global e janelas não existem para um site | PWA: já existe, continua disponível e não faz isso |
| Tabela `desktop_login_codes` | Código de uso único precisa valer uma vez, mesmo com o servidor reiniciado | Guardar em memória: se perde no reinício e falha com mais de um processo |
