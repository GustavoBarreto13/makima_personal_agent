import { expect, it } from 'vitest'
import { dictate } from './dictation'

it.each([
  ['comprar pão vírgula leite e ovos ponto final depois ligar', 'Comprar pão, leite e ovos. Depois ligar'],
  ['lista de compras nova tarefa pão nova tarefa leite', 'Lista de compras\n- [ ] Pão\n- [ ] Leite'],
  ['ideias dois pontos novo item viajar próximo item ler', 'Ideias:\n- Viajar\n- Ler'],
  ['tudo certo ponto de interrogação novo parágrafo sim ponto e vírgula talvez', 'Tudo certo?\n\nSim; talvez'],
  ['ele disse abre aspas vamos fecha aspas abre parênteses hoje fecha parênteses', 'Ele disse "vamos" (hoje)'],
  // Palavra comum não vira comando.
  ['cheguei a um ponto em que cada item importa', 'Cheguei a um ponto em que cada item importa'],
  ['', ''],
])('%s', (said, wanted) => expect(dictate(said)).toBe(wanted))
