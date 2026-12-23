# Flashcards: contrato da API da tabela de cards

Contrato da seção "Servidor" de [`2026-12-22-kurisu-cards-tabela.md`](2026-12-22-kurisu-cards-tabela.md). Todas as rotas ficam em `/api/kurisu/cards` e exigem sessão.

## 1. `GET /browser`

Mesmos parâmetros de antes (`q`, `mode`, `sort`, `order`, `limit`, `offset`, `ids_only`).

**Ordenação (`sort`)**
- Novos valores: `card_type`, `notetype` e `retrievability`. Só valem em `mode=cards`; em `mode=notes` dão **400**.
- `sort_field` é numérico nos dois modos (1, 2, 10), com os números antes dos textos; `desc` inverte a lista inteira.
- `due` desempata os cards novos por `due_order`.

**Linha em `mode=cards`**: os campos de antes, mais:

| Campo | Tipo | O que é |
|---|---|---|
| `front`, `back` | string | Texto simples, até 300 caracteres. Só com mídia: `(imagem)` ou `(áudio)`. Em lacunas, a frente esconde a lacuna do card e o verso começa pela resposta |
| `card_type` | string | Nome do card no tipo de nota; em lacunas, com o número (`Cloze 1`) |
| `kind` | `new` \| `learn` \| `day_learn` \| `review` | Fila real, mesmo com o card suspenso ou enterrado |
| `due_order` | int | O N de "Novo #N"; usar quando `kind` é `new` |
| `retrievability` | float \| null | Chance de lembrar agora, de 0 a 1 |
| `updated_at` | string ISO | Modificação do card, não da nota |

**Linha em `mode=notes`**: igual a antes.

## 2. Termos de busca novos

- `note:Nome`: tipo de nota. Aceita os coringas `*` e `_`.
- `card:Nome`: tipo de card. Aceita os mesmos coringas.
- `card:2`: posição do card na nota, como no Anki.

## 3. `GET /browser/facets?q=<escopo>`

`q` é o escopo no formato da busca (ex.: `did:12`); vazio conta tudo. Busca mal escrita: **400**.

```text
{
  status, total,
  today:     [{key: "added"|"studied"|"again"|"due", query, count}],
  flags:     [{flag: 1..7, query, count}],
  states:    [{key: "new"|"learn"|"review"|"suspended"|"buried", query, count}],
  decks:     [{id, name, parent_id, is_filtered, query, count}],
  notetypes: [{name, query, count, cards: [{name, query, count}]}],
  tags:      [{name: "JLPT::N5", query, count}],
  untagged:  {query, count} | null
}
```

- Só vêm itens com `count` maior que 0. A contagem é de **cards**, no escopo inteiro.
- Usar a `query` pronta de cada item, que já vem escapada: `(escopo) query` acha exatamente `count` cards; sem escopo, só a `query` (`()` vazio é busca inválida: **400**). Os parênteses só fazem diferença quando o escopo tem `or`.
- A `query` de `notetypes[].cards[]` já inclui o tipo de nota.
- Os estados se sobrepõem, como no `is:`: um card novo suspenso conta em `new` e em `suspended`.

## 4. `POST /browser/bulk` com `action: "move_deck"`

Destino, um dos dois:
- `deck_id`: baralho que já existe;
- `new_deck_name` (sem `::`, até 300 caracteres) + `parent_id` (inteiro): cria o subbaralho e move na mesma transação, copiando preset, idioma e `rag_indexed` do pai.

A resposta de quem criou um subbaralho ganha `created_deck: {id, name}`. Sem `approved`, só confere e conta. Nome em uso, pai inválido ou filtrado, ou seleção que não existe mais: **400**, e nada é criado.

Nome já usado por um **baralho apagado** (pela pessoa, ou sobra que outra ação ainda cita): **400**, já sem `approved`, com `detail` = "Esse nome já foi usado por um baralho apagado. Escolha outro nome.". O nome de um subbaralho removido pelo próprio Desfazer continua livre, salvo se outra ação ainda desfazível citar esse baralho (ex.: exclusão de preset ou nome do pai trocado).

## 5. `POST /browser/bulk/undo`

Um só Desfazer devolve os cards e trata o subbaralho criado. Nesse caso, a resposta traz `deck_removed`:
- `true`: o subbaralho saiu;
- `false`: os cards voltaram, mas o baralho ficou, porque tem card ou subbaralho (vivo ou apagado pela pessoa), ou porque uma ação posterior com Desfazer o cita (apagá-lo deixaria um **409** sem saída).

## 6. Importador

- `created_at` da nota e do card vem do id do Anki, na importação nova e na reimportação com "Atualizar" (`duplicate_policy=update`).
- Id que não é uma data plausível fica com a data da importação.

## O que mudou depois da revisão (2026-12-23)

Nenhum campo ou rota mudou. Para a tela:
- **Novo subbaralho:** pode vir o **400** novo de nome apagado; mostrar o `detail` como nos outros erros.
- **Desfazer em dois níveis**, do mais novo para o mais antigo: agora os dois respondem `deck_removed: true`.
- **Contagens:** `(escopo) query`. Com escopo `did:N` ou vazio, juntar com espaço dá o mesmo resultado.

## Avisos

- `card:` e `note:` são palavras reservadas: um campo de nota chamado "Card" ou "Note" não é mais pesquisável por `Card:valor` (igual ao Anki).
- Cards importados hoje não entram em "adicionados hoje" (`added:1`), porque vale a data de criação original, como no Anki.
