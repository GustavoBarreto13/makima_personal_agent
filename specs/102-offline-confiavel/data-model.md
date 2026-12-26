# Modelo de dados: Tudo sem internet

Nenhuma tabela nova no servidor. A chave de envio passa a guardar a conta (`idempotency_keys.email`).

## No aparelho (IndexedDB `makima-<conta>`, conteúdo cifrado)

**`reads`**: `key` (resumo do endereço), `agent`, `version`, `savedAt`, `size`, `data`. O endereço também é cifrado, porque pode ter nome de pessoa ou data do diário.

**`files`**: fotos, capas e anexos, com `agent`, `size`, `usedAt` e conteúdo. Ao chegar ao limite, sai o de uso mais antigo.

**`queue`**: a fila atual, ampliada.

| Campo | Uso |
|---|---|
| `id` | Vai no `Idempotency-Key`, igual em toda tentativa |
| `method`, `path`, `body` | O envio |
| `base` | Versão de origem e valor anterior de cada campo mudado |
| `state` | `saved`, `sending`, `checking`, `failed`, `conflict` |
| `actedAt` | Quando a pessoa agiu |
| `label`, `error` | Nome curto e causa em português |

```text
saved ──envia──▶ sending ──ok──▶ (sai da fila)
  ▲                 ├── resposta perdida ──▶ checking ──▶ já gravou: sai │ não gravou: saved
  │                 ├── recusado ──▶ failed ──corrigir──▶ saved
  │                 └── versão mudou ──▶ conflict ──escolher──▶ saved ou sai
  └── editar
```

O banco `kurisu_cards_v1` continua separado e entra no cofre.

## O que vai para o aparelho

| Agente | Textos e números | Arquivos |
|---|---|---|
| Hoje e Kaguya | Tudo em aberto, 12 meses de concluídas e agenda, hábitos, metas e experimentos | Nenhum |
| Violet | Todas as páginas, cartas, não ditos e registros emocionais | Nenhum |
| Maomao | Todos os dias, receitas, freezer, suplementos e relatório | Fotos de refeição |
| Nami | Contas, cartões, plano, recorrentes, dívidas e 24 meses de lançamentos | Boletos guardados |
| Kurisu | Todas as notas, inclusive Privado, e os cartões | Anexos e mídia |
| Frieren, Akane, Marin, Mai, Futaba | Biblioteca, diário, listas e estatísticas | Capas |
| Komi | Pessoas, datas, notas e interações | Avatares |
| Yato | Viagens, roteiro, mobilidade, gastos e checklist | Nenhum |
| Avisos | 90 dias | Imagens de newsletter, só as abertas |

O que é mais antigo que os prazos de Kaguya, Nami e Avisos pede internet, e a tela diz isso.
