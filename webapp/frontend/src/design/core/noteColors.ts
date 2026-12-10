// Cores do texto e do fundo nas notas (estilo Notion) — motor PURO, sem React nem DOM.
//
// FORMATO NO ARQUIVO (o que vai para o Postgres e para o Obsidian pelo espelho Git): HTML que o Obsidian pinta sozinho,
//   <span style="color:#D44C47">texto</span>         → cor do texto
//   <mark style="background:#FDEBEC">texto</mark>     → cor do fundo (marca-texto colorido)
// com uma PALETA FIXA de 9 cores, igual à do Notion. O hex é só o "nome" da cor dentro do arquivo: na tela o app
// NUNCA usa esse hex — ele vira o nome da cor (ex.: "red") e o editor pinta com os tokens do Design System
// (--ds-editor-ink-red / --ds-editor-bg-red), que têm versão clara e escura com contraste conferido. Hex fora da
// paleta não é reconhecido: o trecho aparece como texto cru, sem pintar.
//
// Por que os hex abaixo estão escritos sem "#": são DADOS do arquivo, não cores de interface; o "#" é posto de volta
// só ao montar a etiqueta (`openTag`). Assim nenhuma cor literal entra na UI.
// Espelho de `_COLOR_RE`/`strip_colors` em agents/kurisu/notes/mdparse.py.

/** As 9 cores, na ordem em que aparecem no seletor. */
export const NOTE_COLORS = ['gray', 'brown', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink', 'red'] as const
export type NoteColor = typeof NOTE_COLORS[number]
/** `text` = cor das letras (`<span>`); `bg` = cor do fundo (`<mark>`). */
export type ColorKind = 'text' | 'bg'

/** Nome em português de cada cor (rótulo do seletor e do leitor de tela). */
export const NOTE_COLOR_LABEL: Record<NoteColor, string> = {
  gray: 'Cinza', brown: 'Marrom', orange: 'Laranja', yellow: 'Amarelo', green: 'Verde',
  blue: 'Azul', purple: 'Roxo', pink: 'Rosa', red: 'Vermelho',
}

/** Hex (sem "#") gravado no arquivo para cada cor: os mesmos tons do Notion, para o Obsidian mostrar algo parecido. */
const FILE_HEX: Record<NoteColor, Record<ColorKind, string>> = {
  gray: { text: '787774', bg: 'F1F1EF' },
  brown: { text: '9F6B53', bg: 'F4EEEE' },
  orange: { text: 'D9730D', bg: 'FBECDD' },
  yellow: { text: 'CB912F', bg: 'FBF3DB' },
  green: { text: '448361', bg: 'EDF3EC' },
  blue: { text: '337EA9', bg: 'E7F3F8' },
  purple: { text: '9065B0', bg: 'F6F3F9' },
  pink: { text: 'C14C8A', bg: 'FAF1F5' },
  red: { text: 'D44C47', bg: 'FDEBEC' },
}

/** Etiqueta HTML de cada tipo: `span` para a cor do texto, `mark` para a cor do fundo. */
export const COLOR_TAG: Record<ColorKind, 'span' | 'mark'> = { text: 'span', bg: 'mark' }

/**
 * Um trecho colorido: `<span style="color:#xxxxxx">…</span>` ou `<mark style="background:#xxxxxx">…</mark>`.
 * Grupos: 1 = span|mark, 2 = propriedade, 3 = hex (6 dígitos), 4 = texto de dentro. Só numa linha e sem `<` dentro.
 */
export const COLOR_SPAN_RE = /<(span|mark) style="(color|background(?:-color)?):\s*#([0-9a-fA-F]{6});?">([^<\n]*?)<\/\1>/g

/** Etiqueta de abertura no formato do arquivo. Ex.: `openTag('text', 'red')` → `<span style="color:#D44C47">`. */
export function openTag(kind: ColorKind, color: NoteColor): string {
  const hex = FILE_HEX[color][kind]
  return kind === 'text' ? `<span style="color:#${hex}">` : `<mark style="background:#${hex}">`
}

/** Etiqueta de fechamento (`</span>` ou `</mark>`). */
export function closeTag(kind: ColorKind): string {
  return `</${COLOR_TAG[kind]}>`
}

/** Qual cor da paleta é este hex (com ou sem "#", qualquer caixa)? `null` = fora da paleta. */
export function colorFromHex(hex: string, kind: ColorKind): NoteColor | null {
  const h = hex.replace(/^#/, '').toUpperCase()
  return NOTE_COLORS.find((c) => FILE_HEX[c][kind] === h) ?? null
}

/** Tipo da etiqueta a partir do nome dela no texto (`span` → texto, `mark` → fundo). */
export function kindOfTag(tag: string): ColorKind {
  return tag === 'mark' ? 'bg' : 'text'
}

/** Texto sem as etiquetas de cor (mantém o que estava dentro). Repete até estabilizar: um `<mark>` pode conter um `<span>`. */
export function stripColors(md: string): string {
  let prev = ''
  let cur = md
  while (prev !== cur) {
    prev = cur
    cur = cur.replace(COLOR_SPAN_RE, (_m, _tag, _prop, _hex, inner: string) => inner)
  }
  return cur
}

/** Um trecho colorido achado numa linha, com posições relativas ao começo do texto passado. */
export interface ColorSpan {
  kind: ColorKind
  /** Cor da paleta, ou `null` se o hex não é da paleta (aí o editor não pinta). */
  color: NoteColor | null
  /** Começo da etiqueta de abertura. */
  from: number
  /** Fim da etiqueta de abertura = começo do texto de dentro. */
  innerFrom: number
  /** Fim do texto de dentro = começo da etiqueta de fechamento. */
  innerTo: number
  /** Fim da etiqueta de fechamento. */
  to: number
}

/** Todos os trechos coloridos de um texto (inclusive um `<span>` dentro de um `<mark>`). */
export function findColorSpans(text: string): ColorSpan[] {
  const out: ColorSpan[] = []
  // Os de dentro aparecem primeiro; trocamos cada achado por espaços do mesmo tamanho e procuramos de novo,
  // assim o de fora (que contém o de dentro) também casa, sem mudar as posições.
  let work = text
  for (let guard = 0; guard < 4; guard++) {
    let found = false
    work = work.replace(COLOR_SPAN_RE, (m: string, tag: string, prop: string, hex: string, inner: string, at: number) => {
      found = true
      const kind = kindOfTag(tag)
      // A propriedade precisa combinar com a etiqueta (span+color, mark+background); senão não é nosso formato.
      const okProp = kind === 'text' ? prop === 'color' : prop.startsWith('background')
      if (okProp) {
        const innerFrom = at + m.indexOf('>') + 1
        const innerTo = innerFrom + inner.length
        out.push({ kind, color: colorFromHex(hex, kind), from: at, innerFrom, innerTo, to: at + m.length })
      }
      return ' '.repeat(m.length)
    })
    if (!found) break
  }
  return out.sort((a, b) => a.from - b.from)
}
