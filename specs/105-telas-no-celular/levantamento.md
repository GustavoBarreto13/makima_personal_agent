# Levantamento: telas dos agentes no celular

Feito em 27/12/2026. Diz o que cada formulário mostra primeiro e o que fica em "Mais detalhes". Para trocar um campo de lugar, basta dizer o nome dele.

## O que vale para todos

- **Rascunho:** o que foi escrito e não foi salvo fica no aparelho, separado por conta e por item. Ao abrir de novo, uma faixa oferece "Continuar" ou "Descartar", e o descarte tem Desfazer.
- **Item mudou em outro lugar:** a faixa avisa antes de continuar. Se o item foi apagado, ela oferece copiar o texto.
- **"Mais detalhes"** abre sozinho quando há algo preenchido lá dentro.
- **Violet e Maomao:** a faixa usa um nome genérico ("um registro"), nunca o texto, e o rascunho sai junto com a conta.

## Formulários

| Agente | Formulário | Primeiro | Em "Mais detalhes" |
|---|---|---|---|
| Kaguya | Tarefa, hábito, meta, experimento, lista, grupo e filtro | Nome e o que define o item | Cor, ícone, descrição e ajustes |
| Nami | Lançamento, recorrente, conta, cartão, empréstimo, meta, limite, regra e compras | Valor, nome, data e conta | Observação e dados raros |
| Kurisu | Flashcard | O texto do card | (não tem) |
| Frieren | Livro | Título, autor, situação, nota e resenha | Capa, gênero, idioma, ano, formato, ISBN, datas, sinopse e loja |
| Frieren | Leitura, sessão e estante | Livro, página e data | Anotação |
| Marin | Episódio e lista | Anime, episódio e nota | Anotação e descrição |
| Akane | Sessão, filme e lista | Filme, data e nota | Local, pessoas, etiquetas e ficha |
| Futaba | Sessão | Jogo, dia, tempo e nota | (não tem) |
| Futaba | Jogo | Título, situação, plataforma e nota | Preço, datas, quem indicou e motivo de abandono; ficha em "Dados do catálogo" |
| Mai | Episódio | Série, episódio e nota | Anotação |
| Yato | Viagem, lugar e gasto | Nome, datas e valor | Como chego, custo e anotações |
| Komi | Pessoa, contato, data, interação e anotação | Nome, tipo e data | Outros nomes, grupos e dados raros |
| Violet | Não dito e registro emocional | O texto e a emoção | Seções que já existiam |
| Maomao | Refeição, sintoma, suplemento, receita e experimento | O que comi ou senti | Receita: sabor, textura, ingredientes e passos |

Escrever no diário, cartas, notas do Caderno e o editor de flashcards já salvavam sozinhos e não mudaram.

**Sem rascunho, de propósito:** confirmações de um a três valores já preenchidos (pagar fatura, guardar ou usar dinheiro de uma meta, finalizar compra, peso, água, coluna do quadro) e janelas só de busca (adicionar livro, filme, anime, série ou jogo).

## Primeira tela e ação principal

| Agente | Primeiro | Ação principal |
|---|---|---|
| Kaguya | Hoje | Nova tarefa |
| Nami | Livre pra gastar | Lançar |
| Kurisu | Notas recentes | Nova nota |
| Violet | Escrever | Escrever |
| Maomao | O dia | Registrar refeição |
| Komi | Pessoas e datas | Registrar contato |
| Frieren | Leitura atual | Registrar leitura |
| Akane | Último filme | Logar filme |
| Marin | Continue assistindo | Logar o próximo episódio |
| Futaba | Jogando agora | Nova sessão |

Todas já seguiam a tabela da spec. Abrir uma tela não abre o teclado.

## Listas

- Salvar busca os dados por trás, sem "carregando": só o item que mudou se redesenha. A Futaba remontava a página inteira e foi corrigida.
- Filtros abrem no painel que sobe do pé, e a lista fica no lugar.

## Peso das capas (SC-004)

Amostra de 10 capas reais por agente, em 27/12/2026:

| Onde | Antes | Depois | Diferença |
|---|---|---|---|
| Filmes, na lista | 875 KB | 441 KB | 50% a menos |
| Filmes, na miniatura da busca | 875 KB | 121 KB | 86% a menos |
| Jogos, na miniatura | 215 KB | 117 KB | 46% a menos |

Livros e jogos na lista usam a imagem que existe, como decidido no plano (D4).
