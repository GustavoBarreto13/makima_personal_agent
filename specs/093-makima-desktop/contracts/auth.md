# Contrato: login do programa

| Rota | Quem chama | Entrada | Saída |
|---|---|---|---|
| `GET /auth/desktop/start` | navegador | `challenge`, `state`, `port`, `device_name` | 302 ao Google; 400 se inválido |
| `GET /auth/callback` (existente) | Google | como hoje | com tentativa do programa na sessão: 302 para `http://127.0.0.1:{port}/callback?code=&state=`; sem ela: como hoje |
| `POST /auth/desktop/token` | Rust | `code`, `verifier` | mesma resposta de `/auth/mobile`; 401 se inválido, vencido ou usado |
| `POST /auth/desktop/session` | Rust, com Bearer | vazio | `{cookie: {name, value, max_age}}`, ligado ao aparelho |
| `POST /auth/mobile/refresh` (existente) | Rust | `refresh_token` | novo par |
| `POST /auth/mobile/logout` (existente) | Rust | `refresh_token` | aparelho revogado |
| `GET /api/devices`, `DELETE /api/devices/{id}` (existentes) | site | — | incluem `platform` |

## Quando não dá certo no navegador

O retorno traz `error` no lugar de `code`, sempre com o `state`: `cancelled` (a pessoa desistiu ou o Google recusou), `denied` (conta não autorizada) ou `expired` (passou de 5 minutos).

## Regras

- `port` é inteiro de 1024 a 65535, e o destino é sempre `127.0.0.1`, nunca um endereço recebido.
- `challenge` só no formato S256; `state` até 128 caracteres seguros para URL.
- `start` apaga tentativa anterior da sessão. `/auth/login` também apaga, para um login do site nunca virar login do programa.
- O programa aceita um único retorno, com o `state` dele, e fecha a porta. Cancelar ou passar 5 minutos fecha a porta e descarta o segredo, o que inutiliza o código.
- O código passa pela URL local por no máximo 60 s e não serve sem o segredo. Token e cookie nunca passam por URL.
- `/auth/desktop/session` recusa aparelho que não seja `windows`.
- `require_user` e `/auth/me` recusam cookie com `did` revogado.
- Nada disso é gravado em registros: `code`, `verifier`, tokens e cookie.
- `GET /auth/logout` com cookie do programa também revoga o aparelho.
