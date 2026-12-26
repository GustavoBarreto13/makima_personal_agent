# Modelo de dados: Avisos, acesso e proteção

## Servidor

**`notification_device_prefs`** (nova, em `notifications/schema_pg.sql`)

| Coluna | Tipo | Regra |
|---|---|---|
| `device_id` | TEXT | Referência a `mobile_devices`, apagada junto |
| `kind` | TEXT | Tipo do catálogo `KINDS` |
| `enabled` | BOOLEAN | Sem linha = segue a regra geral |

Chave: `(device_id, kind)`.

**Colunas novas**

| Tabela | Coluna | Uso |
|---|---|---|
| `mobile_devices` | `quiet_until TIMESTAMPTZ` | Silêncio deste aparelho |
| `mobile_devices` | `unlock_until TIMESTAMPTZ` | Permissão, dada por outro aparelho, para criar outro código. Usada uma vez |
| `notifications` | `subject TEXT` | Assunto, para agrupar e retirar (ex.: `task:42`) |
| `notifications` | `resolved_at TIMESTAMPTZ` | Resolvido em algum aparelho |
| `notifications` | `remind_at TIMESTAMPTZ` | "Lembrar depois", uma vez |
| `focus_sessions` | `activity_kind`, `activity_ref TEXT` | `book`, `game`, `deck` e o id. Vazias = foco comum |

## No aparelho (armazenamento seguro, por conta)

| Chave | Conteúdo |
|---|---|
| `protected_agents` | Lista de agentes protegidos |
| `own_lock` | `kind` (`pin`, `pattern`, `password`), sal, conferência selada, conferência da recuperação, `biometry` ligada ou não |
| `own_lock_state` | Erros seguidos, espera até quando e último uso do código |
| `launcher_shortcuts` | Até 4 atalhos escolhidos |
| `focus_alarm` | Id da sessão e horário final |

O desbloqueio de uma área fica só na memória e nunca é gravado.
