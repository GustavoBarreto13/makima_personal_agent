// A conferência pergunta, nunca escreve nem reprova (specs/113-metas-com-valores/contracts/conferencia.md).
import { describe, expect, it } from 'vitest'
import { checkGoal, dateInText, rhythmInText, type CheckInput } from './goalCheck'

const TODAY = '2027-01-04'
/** Confere uma meta com o resto vazio, mudando só o que o caso precisa; devolve { ponto: pergunta }. */
const asks = (title: string, over: Partial<CheckInput> = {}) => Object.fromEntries(
  checkGoal({ title, weeklyTarget: null, weeklyCurrent: null, metricTarget: null, why: '', valueArea: null, deadlineChosen: false, ...over }, TODAY)
    .filter((p) => !p.clear).map((p) => [p.key, p.question]))

describe('conferência da meta', () => {
  it('meta vaga pergunta nos cinco pontos; meta completa não pergunta nada', () => {
    expect(Object.keys(asks('melhorar a saúde'))).toEqual(['what', 'measure', 'fits', 'why', 'when'])
    expect(asks('treinar 3 vezes por semana, 40 minutos, até abril', { weeklyTarget: 3, deadlineChosen: true, valueArea: 'lazer' })).toEqual({})
    expect(checkGoal({ title: '  ', weeklyTarget: null, weeklyCurrent: null, metricTarget: null, why: '', valueArea: null, deadlineChosen: false }, TODAY)).toEqual([])
  })

  it('cada jeito de escrever recebe a pergunta certa', () => {
    expect(asks('Não ficar no celular à noite').what).toBe('O que você vai fazer no lugar?')
    expect(asks('Quero ser mais paciente').what).toMatch(/parece um valor/)
    expect(asks('que me promovam no trabalho').what).toBe('Qual é a sua parte nisso?')
    expect(asks('terminar 12 livros').what).toBe('Qual ação sua leva até lá?')
    // Na dúvida, claro: resultado com ritmo e frase que só lembra outra regra não viram cobrança.
    expect(asks('terminar 12 livros', { weeklyTarget: 3 }).what).toBeUndefined()
    expect(asks('ler o livro que me deram').what).toBeUndefined()
  })

  it('salto grande no ritmo vira pergunta, e o de sempre não', () => {
    expect(asks('treinar', { weeklyTarget: 5, weeklyCurrent: 1 }).fits).toMatch(/começar menor/)
    expect(asks('treinar', { weeklyTarget: 3, weeklyCurrent: 1 }).fits).toBeUndefined()
  })

  it('lê ritmo e data do texto sem inventar', () => {
    expect(['ler 3x por semana', 'dois treinos por semana', 'escrever todo dia', 'nadar toda terça e quinta', 'ler 12 livros', 'dentista na segunda'].map(rhythmInText))
      .toEqual([3, 2, 7, 2, null, null])
    expect(['correr até abril', 'ler por 30 dias', 'estudar até 15/02', 'nadar até 31/02', 'correr até 10 km', 'ler mais', 'ler até dezembro'].map((t) => dateInText(t, TODAY)))
      .toEqual(['2027-04-30', '2027-02-03', '2027-02-15', null, null, null, '2027-12-31'])
  })
})
