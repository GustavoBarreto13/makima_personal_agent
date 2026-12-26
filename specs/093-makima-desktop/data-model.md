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

## Marcos 2 e 3

Definir na revisão de cada história. Previsto:

| Entidade | História | Onde |
|---|---|---|
| Entrega de aviso por aparelho | US7 | servidor |
| Widget (instância, posição, monitor, privacidade) | US11 | computador |
| Envio entre aparelhos (destino, estado, validade) | US12 | servidor |
| Rotina, passo e resultado | US14 | computador |
| Pendência (rascunho, pendente, sincronizada, conflito) | US14 | computador, por conta |
