// O que chega à janela Enviar: que tipo é, como mostrar e como vira texto de nota. Tudo no computador, sem rede.

/** O que a Makima sabe receber. `bank` = fatura ou extrato. */
export type IncomingKind = 'pdf' | 'image' | 'text' | 'bank'

export interface Incoming {
  kind: IncomingKind
  file: File
  /** Conteúdo lido, para texto e arquivo do banco. */
  text: string
  /** Nome sugerido para a nota. */
  title: string
  /** Só estava na área de transferência: não existe um arquivo original. */
  pasted: boolean
}

export const MAX_BYTES = 20 * 1024 * 1024

const KINDS: Record<string, IncomingKind> = {
  pdf: 'pdf', png: 'image', jpg: 'image', jpeg: 'image', gif: 'image', webp: 'image', avif: 'image',
  txt: 'text', md: 'text', csv: 'bank', ofx: 'bank',
}
const TYPES: Record<string, string> = { pdf: 'application/pdf', jpg: 'image/jpeg' }

/** Tira acentos e maiúsculas, para comparar palavras. */
const plain = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()

/**
 * O texto parece ser de saúde? Serve para já deixar a opção marcada: na dúvida, protege, e a pessoa pode desmarcar.
 * Não é a única defesa: quem escolhe é a pessoa.
 */
export function looksHealth(text: string): boolean {
  return /\b(exames?|laudos?|receitas?\s+medicas?|medic[oa]s?|remedios?|medicamentos?|comprimidos?|consultas?|hospital|clinicas?|laboratorio|diagnosticos?|hemograma|sangue|colonoscopia|endoscopia|biopsia|crohn|sintomas?|terapia|psiquiatr\w*|psicolog\w*|depressao|tdah|vacinas?|cid[\s-]?10|crm)\b/.test(plain(text).replace(/_/g, ' '))
}

/** Lê o texto. Arquivo antigo do Windows não usa UTF-8, e sem isto os acentos sairiam trocados. */
async function readText(file: File): Promise<string> {
  const bytes = await file.arrayBuffer()
  try { return new TextDecoder('utf-8', { fatal: true }).decode(bytes) } catch { return new TextDecoder('windows-1252').decode(bytes) }
}

/** Confere e prepara o que chegou. Falha com um `Error` cuja mensagem vai para a tela. */
export async function prepare(file: File, pasted = false): Promise<Incoming> {
  const dot = file.name.lastIndexOf('.')
  const ext = file.name.slice(dot + 1).toLowerCase()
  const kind = KINDS[ext]
  if (!kind) throw new Error(`Ainda não importo “${file.name}”. Vale PDF, imagem, texto, Markdown, CSV e OFX. O original continua no lugar.`)
  if (!file.size) throw new Error('O arquivo está vazio.')
  if (file.size > MAX_BYTES) throw new Error('O arquivo passa do limite de 20 MB.')
  const text = kind === 'text' || kind === 'bank' ? await readText(file) : ''
  if (text.includes('\0')) throw new Error(`“${file.name}” não é um arquivo de texto. O original continua no lugar.`)
  // O navegador precisa do tipo para mostrar a prévia; o programa entrega só nome e conteúdo
  const typed = file.type ? file : new File([file], file.name, { type: TYPES[ext] ?? (kind === 'image' ? `image/${ext}` : 'text/plain') })
  return { kind, file: typed, text, title: pasted && kind === 'text' ? firstLine(text) : file.name.slice(0, dot), pasted }
}

/** Primeira linha com conteúdo, sem marcas de título, para dar nome à nota. */
export function firstLine(text: string): string {
  const line = text.split('\n').map((l) => l.replace(/^[#>\s*-]+/, '').trim()).find(Boolean) ?? 'Texto colado'
  return line.length > 60 ? `${line.slice(0, 60).trimEnd()}…` : line
}

/** Corpo que entra na nota: o próprio texto, ou a citação do anexo. */
export const noteBlock = (item: Incoming, path?: string): string => (path ? `![[${path}]]` : item.text.trim())
