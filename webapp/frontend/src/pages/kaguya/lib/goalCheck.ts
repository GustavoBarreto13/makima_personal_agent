// A conferência da meta: cinco pontos, cada um "claro" ou com UMA pergunta curta.
//
// Regra principal: a meta é de quem escreve. Este arquivo só lê o texto e faz perguntas; ele nunca devolve um texto de
// meta, nota ou porcentagem, e nunca impede de salvar. Não usa IA nem internet. Na dúvida, o ponto fica claro: é melhor
// deixar passar do que cobrar à toa. As regras estão em specs/113-metas-com-valores/contracts/conferencia.md.

import { addDaysISO, parseISODate, isoDate } from '../../../design/core/format'

export type PointKey = 'what' | 'measure' | 'fits' | 'why' | 'when'

/** Um ponto da conferência. `question` só existe quando ele ainda não está claro. */
export interface CheckPoint { key: PointKey; label: string; clear: boolean; question?: string }

/** O que já foi preenchido na tela. */
export interface CheckInput {
  title: string
  /** Quantas vezes por semana (campo). */
  weeklyTarget: number | null
  /** Quantas vezes por semana já faz hoje. */
  weeklyCurrent: number | null
  metricTarget: number | null
  why: string
  valueArea: string | null
  /** A pessoa escolheu ou confirmou o prazo? (Sugerido não conta.) */
  deadlineChosen: boolean
}

const LABELS: Record<PointKey, string> = {
  what: 'O que vou fazer', measure: 'Como sei que fiz', fits: 'Cabe na minha semana', why: 'Por que importa', when: 'Até quando',
}

/** Minúsculas e sem acento, para as regras não dependerem de como a pessoa digitou. */
const plain = (s: string): string => s.toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/\s+/g, ' ').trim()
/** Tira o começo que não muda o sentido: "eu quero", "vou", "minha meta é". */
const core = (s: string): string => plain(s).replace(/^(minha meta e |eu |quero |vou |preciso |gostaria de )+/, '')

// Números por extenso que aparecem em metas.
const WORDS: Record<string, number> = { uma: 1, um: 1, duas: 2, dois: 2, tres: 3, quatro: 4, cinco: 5, seis: 6, sete: 7 }
const NUMBER = `(\\d+|${Object.keys(WORDS).join('|')})`
const toNumber = (s: string): number => WORDS[s] ?? Number(s)

const MONTHS = ['janeiro', 'fevereiro', 'marco', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro']
const WEEKDAYS = 'segunda|terca|quarta|quinta|sexta|sabado|domingo'

/** Ritmo por semana escrito no texto ("3 vezes por semana", "todo dia"), ou `null`. */
export function rhythmInText(title: string): number | null {
  const t = plain(title)
  // "3 vezes por semana", "3x na semana", "dois treinos por semana": o número vem até 2 palavras antes.
  const perWeek = t.match(new RegExp(`\\b${NUMBER} ?(?:x|[a-z]+)?(?: [a-z]+)? (?:por|na|a cada|cada|/) ?semana`))
  if (perWeek) return Math.min(7, Math.max(1, toNumber(perWeek[1])))
  if (/\b(todo dia|todos os dias|diariamente|por dia|toda noite|toda manha|todas as noites|todas as manhas)\b/.test(t)) return 7
  const days = new Set(t.match(new RegExp(`\\b(${WEEKDAYS})s?\\b`, 'g'))?.map((d) => d.replace(/s$/, '')))
  // Dia da semana só conta como ritmo quando se repete ("toda segunda", "aos sábados").
  return days.size && /\b(toda|todo|todas|todos|aos|as)\b/.test(t) ? days.size : null
}

/** Data escrita no texto ("até abril", "por 30 dias", "até 15/04"), em `AAAA-MM-DD`, ou `null`. */
export function dateInText(title: string, today: string): string | null {
  const t = plain(title)
  const now = parseISODate(today)
  // Monta a data e recusa dia que não existe (31/02 viraria março).
  const iso = (y: number, m: number, d: number) => {
    const date = new Date(y, m, d)
    return date.getMonth() === m && date.getDate() === d ? isoDate(date) : null
  }
  const exact = t.match(/\bate (?:o )?(?:dia )?(\d{1,2})\/(\d{1,2})(?:\/(\d{4}))?\b/)
  if (exact) {
    const [d, m] = [Number(exact[1]), Number(exact[2]) - 1]
    if (m > 11) return null
    const thisYear = iso(Number(exact[3]) || now.getFullYear(), m, d)
    return thisYear && !exact[3] && thisYear < today ? iso(now.getFullYear() + 1, m, d) : thisYear
  }
  // "até abril" = o último dia de abril que ainda vem.
  const month = MONTHS.findIndex((m) => new RegExp(`\\bate (?:o )?(?:fim de |final de )?${m}\\b`).test(t))
  if (month >= 0) return isoDate(new Date(now.getFullYear() + (month < now.getMonth() ? 1 : 0), month + 1, 0))
  const span = t.match(new RegExp(`\\b(?:por|durante|em) ${NUMBER} (dia|semana|mes)`))
  if (span) return addDaysISO(today, toNumber(span[1]) * { dia: 1, semana: 7, mes: 30 }[span[2] as 'dia' | 'semana' | 'mes'])
  return null
}

/** O texto fala de um fim, mesmo que não dê para virar data ("até o Natal", "até o fim do ano")? */
const mentionsEnd = (title: string, today: string): boolean =>
  dateInText(title, today) !== null || /\bate (o |a )?(fim|final|natal|proxim|ano|carnaval|ferias|20\d\d)/.test(plain(title))

/** Pergunta do ponto "O que vou fazer": a primeira regra que casar vale. */
function askWhat(t: string, hasRhythm: boolean, rhythmWritten: boolean): string | undefined {
  if (/^(nao|parar de|evitar|deixar de|nunca)\b/.test(t)) return 'O que você vai fazer no lugar?'
  if (/^(ser|ter) (mais|menos|uma pessoa|um homem|uma mulher|melhor)\b/.test(t)) return 'Isso parece um valor. Qual ação sua mostraria isso?'
  if (/^(que |fazer com que |ser (promovid|aceit|contratad|aprovad))|\bme (promov|contrat|aceit|respeit|valoriz)/.test(t)) return 'Qual é a sua parte nisso?'
  if (!hasRhythm && /^(terminar|perder|chegar|alcancar|atingir|conseguir|ganhar|passar (no|na|em)|bater|completar|zerar|quitar|juntar|emagrecer)\b/.test(t)) return 'Qual ação sua leva até lá?'
  if (!rhythmWritten && /^(melhorar|cuidar|focar|me dedicar|evoluir|me organizar|crescer|aproveitar)\b/.test(t)) return 'O que você vai fazer, na prática?'
  return undefined
}

/**
 * Confere os cinco pontos de uma meta.
 *
 * @returns Lista vazia se ainda não há texto; senão os cinco pontos, sempre na mesma ordem.
 */
export function checkGoal(input: CheckInput, today: string): CheckPoint[] {
  const t = core(input.title)
  if (!t) return []
  const written = rhythmInText(input.title)
  const rhythm = input.weeklyTarget ?? written
  const hasAmount = input.metricTarget !== null || /\d/.test(t) || new RegExp(`\\b(${Object.keys(WORDS).filter((w) => w !== 'um' && w !== 'uma').join('|')})\\b`).test(t)
  // Dobrar de uma vez costuma não caber: 3 dias a mais do que já faz vira uma pergunta.
  const bigJump = rhythm !== null && input.weeklyCurrent !== null && rhythm - input.weeklyCurrent >= 3
  const questions: Record<PointKey, string | undefined> = {
    what: askWhat(t, rhythm !== null, written !== null),
    measure: rhythm === null && !hasAmount ? 'Como você vai saber que fez?' : undefined,
    fits: rhythm === null ? 'Quantas vezes por semana cabe na sua vida hoje?' : bigJump ? 'Cabe na sua semana? Dá para começar menor e aumentar depois.' : undefined,
    why: !input.valueArea && !input.why.trim() ? 'Por que isso importa para você?' : undefined,
    when: !input.deadlineChosen && !mentionsEnd(input.title, today) ? 'Até quando você quer tentar?' : undefined,
  }
  return (Object.keys(LABELS) as PointKey[]).map((key) => ({ key, label: LABELS[key], clear: !questions[key], ...(questions[key] ? { question: questions[key] } : {}) }))
}
