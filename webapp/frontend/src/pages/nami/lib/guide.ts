// Todo o texto do guia da Nami no app (spec 092, US 8): o passeio, o "Como funciona" e as palavras explicadas.
// Mudou o que uma tela faz? Mude aqui e em docs/referencia/NAMI_GUIA_DE_USO.md, na mesma entrega (FR-047).
// Medida: cada parte tem no máximo 3 frases, e cada palavra, 2.

import type { IconName } from '../../../design'
import type { ViewId } from '../context'
import { SCREENS } from './menu'

// ─── Palavras ───

interface Word { title: string; text: string }

export const WORDS = {
  fatura: { title: 'Fatura', text: 'É a conta do cartão. Junta as compras de um mês para você pagar de uma vez.' },
  fechamento: { title: 'Fechamento', text: 'É o dia em que a fatura para de receber compras. O que vier depois entra na próxima.' },
  vencimento: { title: 'Vencimento', text: 'É o último dia para pagar sem juros nem multa.' },
  parcela: { title: 'Parcela', text: 'É um pedaço de uma compra dividida. Cada mês traz uma, até acabar.' },
  transferencia: { title: 'Transferência', text: 'É dinheiro que só muda de lugar, como de uma conta para outra. Não é gasto nem entrada.' },
  estorno: { title: 'Estorno', text: 'É o dinheiro de uma compra que voltou para você. A Nami abate do que você gastou.' },
  folga: { title: 'Folga', text: 'É um dinheiro que fica com você todo mês, fora das dívidas. Serve para imprevistos.' },
  rotativo: { title: 'Rotativo', text: 'Quando a fatura não é paga inteira, o que faltou vira uma dívida com juros muito altos. Sair dele primeiro costuma ser o melhor passo.' },
  minimo: { title: 'Mínimo', text: 'É o menor valor que o banco aceita para a fatura não atrasar. Ajuda num mês difícil, mas o resto vai para o rotativo.' },
  parcelar: { title: 'Parcelar a fatura', text: 'O banco divide a fatura em parcelas fixas. Quase sempre custa menos que o rotativo e tem data para acabar.' },
  mais_cara: { title: 'Mais cara primeiro', text: 'O dinheiro extra vai para a dívida com juros maiores. É a ordem em que você paga menos no total.' },
  menor_primeiro: { title: 'Menor primeiro', text: 'O dinheiro extra vai para a menor dívida, que some logo. Pode custar um pouco mais de juros.' },
} satisfies Record<string, Word>

export type WordId = keyof typeof WORDS

/** As que "Minhas dívidas" lista em "Entenda as palavras" (FR-059). */
export const DEBT_WORDS: WordId[] = ['rotativo', 'minimo', 'parcelar', 'mais_cara', 'menor_primeiro']

// ─── "Como funciona" ───

export type PartId = 'livre' | 'conferir' | 'linha' | 'cartoes' | 'metas' | 'dividas' | 'regras' | 'importar' | 'avisos' | 'recomecar'

/** Lugar do Início para onde o guia leva: a tela rola até ele. */
export type Spot = 'inicio' | 'conferir' | 'lancar' | 'recomecar'

export interface GuidePart {
  id: PartId
  title: string
  icon: IconName
  text: string
  /** Um exemplo do que se escreve ou se vê ali. */
  sample?: string
  /** O botão que leva até lá. `notices` (Avisos) é uma tela que chega por outra entrega: ver `PARTS`. */
  go: { label: string; view: ViewId | 'notices'; spot?: Spot }
}

const ALL_PARTS: GuidePart[] = [
  { id: 'livre', title: 'Livre esta semana', icon: 'savings', text: 'É quanto dá para gastar nos próximos 7 dias, ou até o mês acabar. As contas do mês, as metas e o que está em Pra conferir já saíram dele. Toque em Mês para ver o mês inteiro.', go: { label: 'Ver o número', view: 'home', spot: 'inicio' } },
  { id: 'conferir', title: 'Pra conferir', icon: 'inbox', text: 'Aqui aparecem as compras que vieram do banco, do e-mail ou de um arquivo. Nada é lançado sozinho: Tá certo lança, e Ignorar tira da lista. Tocou errado? Use Desfazer.', go: { label: 'Ir para Pra conferir', view: 'home', spot: 'conferir' } },
  { id: 'linha', title: 'Linha rápida', icon: 'edit', text: 'Escreva o valor, o que foi e de onde saiu. Também entende ontem e 10x. Se faltar algo, a Nami pergunta.', sample: '45 ifood @nubank', go: { label: 'Escrever um gasto', view: 'home', spot: 'lancar' } },
  { id: 'cartoes', title: 'Cartões e faturas', icon: 'card', text: 'Toque num cartão para ver a fatura de cada mês. A compra sai do livre quando você a faz. Por isso, pagar a fatura não conta de novo.', go: { label: 'Ver os cartões', view: 'cards' } },
  { id: 'metas', title: 'Metas', icon: 'goal', text: 'Diga o que quer juntar, comprar ou quitar. A Nami mostra quanto separar por semana e já tira isso do livre. Guardou o dinheiro? Toque em Separei.', go: { label: 'Ver as metas', view: 'goals' } },
  { id: 'dividas', title: 'Minhas dívidas', icon: 'loan', text: 'A tela mostra um passo por vez. Do livre sai só a parte deste mês, nunca o total. Num mês difícil, toque em Este mês só o mínimo.', go: { label: 'Ver as dívidas', view: 'debts' } },
  { id: 'regras', title: 'Minhas regras', icon: 'values', text: 'O que você pede uma vez continua valendo, no app e na conversa. Dá para dizer o que não cortar, como a academia. Para voltar atrás, abra Últimas mudanças.', go: { label: 'Ver as regras', view: 'rules' } },
  { id: 'importar', title: 'Importar do banco', icon: 'import', text: 'No app do Nubank ou do Itaú, baixe a fatura ou o extrato: Excel, PDF, CSV, OFX ou foto. Escolha o arquivo na Nami e veja o que vai entrar. O que já estava lá não repete.', go: { label: 'Importar um arquivo', view: 'import' } },
  { id: 'avisos', title: 'Avisos', icon: 'bell', text: 'Uma vez por semana, a Nami diz o que há pra conferir e quanto está livre. Quando uma conta vence, ela pergunta se você pagou. O que é de saúde chega sem nome; o nome aparece só aqui. No app do celular, dá para ligar a leitura das compras do banco.', go: { label: 'Escolher os avisos', view: 'notices' } },
  { id: 'recomecar', title: 'Recomeçar de hoje', icon: 'refresh', text: 'Ficou uns dias sem abrir? Tudo bem: os números podem contar só de hoje em diante, e o que venceu antes deixa de ser cobrado. Nada é apagado, e dá para desfazer.', go: { label: 'Ir para Recomeçar', view: 'home', spot: 'recomecar' } },
]

/** Só o que já funciona: a parte de uma tela que ainda não está no menu fica de fora e entra sozinha quando ela chegar. */
export const PARTS = ALL_PARTS.filter((p) => p.go.view in SCREENS)

/** A parte que explica cada tela; as que não estão aqui abrem na primeira. */
const PART_OF: Partial<Record<GuidePart['go']['view'], PartId>> = {
  transactions: 'linha', cards: 'cartoes', installments: 'cartoes', goals: 'metas', debts: 'dividas', loans: 'dividas', rules: 'regras', import: 'importar', notices: 'avisos',
}
export const partOf = (view: ViewId): PartId => PART_OF[view] ?? 'livre'

// ─── Passeio: até 5 passos, uma ideia em cada um ───

export interface TourStep {
  title: string
  text: string
  icon: IconName
  /** Um pedaço de tela inventado, só para reconhecer depois. */
  sample: { text: string; value?: string }
}

export const TOUR: TourStep[] = [
  { title: 'Quanto dá para gastar', icon: 'savings', text: 'O número grande do Início é o que está livre nos próximos 7 dias. As contas do mês já saíram dele.', sample: { text: 'Livre esta semana', value: 'R$ 320,00' } },
  { title: 'O banco avisa, você confere', icon: 'inbox', text: 'As compras avisadas ficam em Pra conferir. Um toque em Tá certo lança; sem o toque, nada entra.', sample: { text: 'Padaria', value: 'R$ 12,00' } },
  { title: 'Lançar é uma linha', icon: 'edit', text: 'Escreva o valor, o que foi e de onde saiu.', sample: { text: '45 ifood @nubank' } },
  { title: 'Tocou errado?', icon: 'undo', text: 'Use Desfazer. Ele aparece depois do toque e continua no Início por 10 minutos. Se não der agora, ele diz por quê, e dá para deixar pra lá.', sample: { text: 'Desfazer · Lançado: Padaria' } },
  { title: 'Pode sumir e voltar', icon: 'refresh', text: 'Comece por uma compra só, ou use Recomeçar de hoje. Este passeio fica guardado em Como funciona.', sample: { text: 'Como funciona' } },
]
