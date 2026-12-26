# Data Model: Makima Desktop

## Marco 1, no servidor

Alterações idempotentes em `webapp/backend/schema_pg.sql`.

### `mobile_devices` (existente)

| Campo novo | Tipo | Regra |
|---|---|---|
| `platform` | TEXT NOT NULL DEFAULT 'android' | `android` ou `windows` |

### `desktop_login_codes` (nova)

| Campo | Tipo | Regra |
|---|---|---|
| `code_hash` | TEXT PK | SHA-256 do código; o código nunca é gravado |
| `challenge` | TEXT NOT NULL | Resumo PKCE (S256), 43 caracteres |
| `email`, `name` | TEXT NOT NULL | Conta já autorizada |
| `device_name` | TEXT NOT NULL | Até 80 caracteres |
| `expires_at` | TIMESTAMPTZ NOT NULL | Criação + 60 s |
| `used_at` | TIMESTAMPTZ | Preenchido na primeira tentativa de troca, certa ou errada |

**Estados**: criado → usado, ou criado → expirado. A troca é um único `UPDATE ... WHERE used_at IS NULL AND expires_at > NOW() RETURNING`, para que duas tentativas simultâneas não passem. Vencidos são apagados a cada login novo.

### Cookie do programa

Mesmo formato assinado do site, com `did` (id do aparelho) a mais. Cookie sem `did` segue como hoje.

## Marco 1, no computador

| Dado | Onde | Conteúdo |
|---|---|---|
| Token de renovação | Gerenciador de Credenciais | Nunca em arquivo |
| Preferências | `prefs.json` na pasta do programa | Bloqueio, destino ao abrir, atalhos. Sem segredo |
| Janelas | plugin `window-state` | Tamanho, posição e monitor |

## Marco 2, no servidor

| Onde | Campo ou tabela | Regra |
|---|---|---|
| `notifications` | `action` JSONB | Botões do aviso: tipo e id do item. Vazio = aviso sem botões |
| `notification_deliveries` (nova) | `notification_id`, `device_id`, `delivered_at` | Um aviso é entregue uma vez por aparelho |
| `focus_sessions` | `paused_at` TIMESTAMPTZ | Preenchido = pausada. Ao retomar, `started_at` anda para a frente o tempo da pausa |

O Desfazer do botão de tarefa viaja num token assinado com o estado anterior. Nada novo no banco.

## Marco 2, no computador

`prefs.json` ganha `close_action`, `start_minimized`, `open_at`, `quick_shortcut`, `notices`, `notices_text` e `skip_version`. O início com o Windows fica no registro do Windows. O site guarda só o id da última nota e conversa da mini janela.

## Marco 3

**US10, no servidor**: `kurisu_attachments` ganha `private` BOOLEAN. Verdadeiro = nunca sai da Makima. Reenviar o mesmo arquivo como privado marca o que já existe; o contrário nunca acontece sozinho. A pasta `Privado` do Caderno é a mesma regra para notas. No computador, nada é guardado.

**US11, no computador**: `widgets.json` com `hidden`, `next` e a lista `widgets`: `id`, `kind` (`dia`, `agenda`, `foco`, `habitos`) e `reveal` (mostrar itens privados; começa falso). Posição e tamanho ficam no plugin `window-state`, pelo nome `widget-<id>`. O id nunca é reaproveitado.

**US12, no servidor**: `device_handoffs` com `id`, `email`, `from_device` (vazio = navegador), `from_name`, `to_device`, `path`, `title`, `status` (`pending`, `accepted`, `refused`, `cancelled`), `created_at`, `answered_at` e `expires_at` (24 horas). Só o destino responde, e uma vez. Recusado volta a `pending` pelo Desfazer enquanto vale. Desconectar um aparelho recusa o que o esperava. Envios com mais de 7 dias são apagados.

**US13, no computador**: `prefs.json` ganha `voice` e `character`, as duas falsas. O áudio nunca é gravado, e o texto falado só existe na memória até ir para o campo do Chat.

**US14, no computador**: `routines.json` tem `programs` (`id`, `name`, `path`) e `routines` (`id`, `name`, `steps`). Passo é `program`, `screen`, `focus` ou `mini`. O caminho do programa nunca sai do computador nem chega ao site.

**US14, no aparelho**: a fila fica em `makima-offline-queue:<conta>`, com `:failed` (recusados, com motivo) e `:conflicts` (nota e cópia a comparar).

As demais entram na revisão de cada história. Previsto:

| Entidade | História | Onde |
|---|---|---|
| Envio entre aparelhos (destino, estado, validade) | US12 | servidor |
| Rotina, passo e resultado | US14 | computador |
| Pendência (rascunho, pendente, sincronizada, conflito) | US14 | computador, por conta |
