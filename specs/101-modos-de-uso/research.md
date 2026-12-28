# Pesquisa e decisões: Modos de uso

| # | Decisão | Por quê | Alternativa descartada |
|---|---|---|---|
| D1 | Modos em `ds:prefs:makima`, junto das preferências atuais do Hoje | O plano pede preferências visuais por aparelho. Sem tabela nem rota | Tabela no servidor |
| D2 | Um modo é uma combinação de `BlockPrefs` com atalhos do catálogo do Registrar | Reusa `blockList`, `moveBlock` e `setBlockMode` | Uma tela para cada modo |
| D3 | `lightDay` vira `mode: 'calma'` com data de fim | Evita dois recursos iguais. A leitura antiga é convertida uma vez | Manter os dois |
| D4 | Blocos novos: `projeto`, `estudo`, `lazer`, `viagem` | O resto já existe | Repetir blocos com filtros escondidos |
| D5 | Lazer por regra no servidor (`leisure_pick.py`): itens em andamento primeiro, depois a lista de desejos, cabendo no tempo | Previsível, sem custo e sem mandar gosto pessoal para fora | Pedir ao Hermes |
| D6 | "Disposição" tem duas opções: leve ou tanto faz | Mais opções viram outra decisão | Escala de humor |
| D7 | Tamanho do bloco com dois valores | Arrastar borda é difícil com o polegar | Tamanho livre |
| D8 | Fixar formulário usa `hub_pins` com `kind='action'` e o id do catálogo | Retirar e restaurar já funcionam lá. A tabela não limita tipos, mas `hub_pins.py` só mostra os que a busca conhece: o formulário ganha um caminho próprio nele | Outra lista de favoritos |

**T001, conferido**: `hub_pins.items()` só mostra tipos com leitura própria (`_KINDS`), então `kind='action'` ganhou o catálogo `ACTIONS` no mesmo arquivo, com nome, ícone, agente e endereço. Formulários do painel abrem por `/?registrar=1&tipo=<id>`; os outros, na tela do agente.

**Pergunta original**: como `hub_pins.py` monta nome e ícone de um fixado que não vem da busca.
