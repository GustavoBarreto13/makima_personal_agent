// Nota de desenho: o desenho do Excalidraw guardado como Markdown, no formato do plugin Excalidraw do Obsidian
// para a mesma nota abrir lá. O nosso nasce em JSON puro; o que o plugin compactou (```compressed-json) é lido e
// regravado compactado. Motor PURO (sem React, sem Excalidraw): só lê e escreve texto.
//
//   ---
//   excalidraw-plugin: parsed
//   tipo: desenho
//   ---
//   # Excalidraw Data
//   ## Text Elements
//   Servidor ^abc123           ← todos os textos do desenho, em texto puro (é o que a busca e a IA leem)
//   %%
//   ## Drawing
//   ```json
//   {"type":"excalidraw", ...}  ← o desenho, numa linha só (o espelho Git junta por linha: uma linha = um bloco)
//   ```
//   %%

import { compressToBase64, decompressFromBase64 } from 'lz-string'

export interface DrawingData {
  type: 'excalidraw'
  version: number
  source: string
  elements: DrawingElement[]
  appState: Record<string, unknown>
  files: Record<string, unknown>
}

/** O mínimo que interessa de um elemento do Excalidraw; o resto passa intacto. */
export interface DrawingElement { id: string; type: string; text?: string; isDeleted?: boolean; [k: string]: unknown }

export const DRAWING_HEADER = '---\nexcalidraw-plugin: parsed\ntipo: desenho\n---\n'

/** Desenho vazio (o que uma nota de desenho nova guarda). */
export function emptyDrawing(): DrawingData {
  return { type: 'excalidraw', version: 2, source: 'makima', elements: [], appState: { viewBackgroundColor: 'transparent' }, files: {} }
}

/** A mesma regra do plugin do Obsidian: a propriedade `excalidraw-plugin` existe e tem um valor verdadeiro. */
const PLUGIN_KEY = /^(["']?)excalidraw-plugin\1[ \t]*:[ \t]+(?!(?:false|null|~|0|""|'')?[ \t]*(?:#.*)?\r?$)\S/im

/** Verdadeiro se o texto é uma nota de desenho: `tipo: desenho` ou arquivo do plugin, que não escreve o `tipo`. */
export function isDrawingNote(md: string): boolean {
  const m = /^---[ \t]*\r?\n([\s\S]*?)\r?\n---/.exec(md ?? '')
  return !!m && (/^\s*tipo:\s*desenho\s*$/m.test(m[1]) || PLUGIN_KEY.test(m[1]))
}

/** Bloco do desenho no texto: a cerca de abertura, o conteúdo e a de fechamento. */
const FENCE = /(```(?:compressed-)?json[ \t]*\r?\n)([\s\S]*?)(\r?\n```)/
/** Onde começam os dados do plugin. O que a pessoa escreveu acima nunca é lido nem trocado como se fosse deles. */
const dataAt = (md: string) => Math.max(0, md.search(/^# Excalidraw Data[ \t]*\r?$/m))
/** Onde procurar o bloco: a partir de "## Drawing" ("# Drawing" em arquivos antigos do plugin), para um exemplo de JSON
 * escrito antes não ser confundido com ele. */
const drawingAt = (md: string) => {
  const from = dataAt(md)
  return from + Math.max(0, md.slice(from).search(/^##? Drawing[ \t]*\r?$/m))
}
const isCompressed = (open: string) => open.startsWith('```compressed-')

/** O plugin compacta com LZString em base64 e quebra em pedaços de 256 letras separados por uma linha vazia. */
function compress(json: string, eol: string): string {
  return (compressToBase64(json).match(/.{1,256}/g) ?? []).join(eol + eol)
}

/** Lê o desenho da nota. `null` se não há desenho legível (nota nova ou conteúdo quebrado). */
export function parseDrawing(md: string): DrawingData | null {
  const m = FENCE.exec((md ?? '').slice(drawingAt(md ?? '')))
  if (!m) return null
  try {
    const data = JSON.parse(isCompressed(m[1]) ? decompressFromBase64(m[2].replace(/\s+/g, '')) : m[2]) as Partial<DrawingData> | null
    if (!data || !Array.isArray(data.elements)) return null
    return { ...data, type: 'excalidraw', version: data.version ?? 2, source: data.source ?? 'makima', elements: data.elements as DrawingElement[], appState: data.appState ?? {}, files: data.files ?? {} }
  } catch {
    return null
  }
}

/** Textos do desenho, um por linha com o id no fim (`texto ^id`), como o plugin faz. Ignora elementos apagados. */
export function textElements(elements: DrawingElement[]): string[] {
  return elements.filter((e) => e.type === 'text' && !e.isDeleted && (e.text ?? '').trim()).map((e) => `${(e.text ?? '').replace(/\r?\n/g, ' ').trim()} ^${e.id}`)
}

/** O texto tem um desenho que não sabemos ler (compactação ou JSON quebrado)? Abrir em branco o apagaria. */
export function isUnreadableDrawing(md: string): boolean {
  return parseDrawing(md) === null && (/```(?:compressed-)?json/.test(md ?? '') || /^## Drawing/m.test(md ?? ''))
}

/** Imagens do desenho guardadas como anexo: `id do arquivo → caminho` (seção "Embedded Files" do plugin). */
export function embeddedFiles(md: string): Record<string, string> {
  const section = /^##? Embedded [Ff]iles[ \t]*\r?\n([\s\S]*?)(?=^(?:%%|##? Drawing|##? Element Links|##? Text Elements)[ \t]*\r?$)/m.exec((md ?? '').slice(dataAt(md ?? '')))?.[1] ?? ''
  return Object.fromEntries([...section.matchAll(/^([\w-]+):\s*\[\[([^\]|]+)/gm)].map((m) => [m[1], m[2].trim()]))
}

/**
 * Monta o texto da nota. Imagem só entra se o arquivo dela está guardado (em `embedded` ou no próprio desenho): o
 * base64 deixaria a nota enorme. Com `base` (o texto que estava na nota), troca só o desenho e a lista de textos;
 * propriedades, seções do plugin e o resto ficam como estavam.
 */
export function buildDrawing(data: DrawingData, title = '', base = '', embedded: Record<string, string> = {}): string {
  const kept = (e: DrawingElement) => e.type !== 'image' || String(e.fileId) in embedded || String(e.fileId) in data.files
  const elements = data.elements.filter((e) => !e.isDeleted && kept(e))
  // Só o que importa do estado da tela: o resto (zoom, seleção) mudaria o arquivo a cada clique sem mudar o desenho.
  const own = parseDrawing(base)
  const appState = { ...own?.appState, viewBackgroundColor: data.appState.viewBackgroundColor ?? 'transparent', gridSize: data.appState.gridSize ?? null }
  const json = JSON.stringify({ ...own, type: 'excalidraw', version: data.version, source: data.source, elements, appState, files: own?.files ?? {} })
  const texts = textElements(elements)
  if (own) return patchDrawing(base, json, texts, embedded)
  // Nota sem desenho ainda: o que já está escrito nela fica acima dos dados.
  const written = base.split(/^# Excalidraw Data[ \t]*\r?$/m)[0].trimEnd()
  const rest = [
    ...(written ? ['\n'] : [DRAWING_HEADER.trimEnd(), title ? `# ${title}\n` : '']),
    '# Excalidraw Data\n',
    '## Text Elements',
    texts.length ? texts.join('\n') : '',
    '',
    ...embeddedSection(embedded),
    '%%',
    '## Drawing',
    '```json',
    json,
    '```',
    '%%',
    '',
  ].join('\n')
  return written + (eolOf(base) === '\n' ? rest : rest.replaceAll('\n', '\r\n'))
}

/** Quebra que os trechos novos usam: a que a nota já tem. */
const eolOf = (md: string) => (md.includes('\r\n') ? '\r\n' : '\n')

const embeddedSection = (embedded: Record<string, string>) => {
  const lines = Object.entries(embedded).map(([id, path]) => `${id}: [[${path}]]`)
  return lines.length ? ['## Embedded Files', ...lines, ''] : []
}

/** Troca, no texto da nota, só o JSON, a lista de textos e as imagens novas. */
function patchDrawing(base: string, json: string, texts: string[], embedded: Record<string, string>): string {
  const eol = eolOf(base)
  // Funções no lugar do texto novo: um `$` do desenho não pode ser lido como comando do replace.
  const at = drawingAt(base)
  const from = dataAt(base)
  const written = base.slice(0, from)
  let out = base.slice(from, at) + base.slice(at).replace(FENCE, (_m, open: string, _old: string, close: string) => open + (isCompressed(open) ? compress(json, eol) : json) + close)
  const known = embeddedFiles(base)
  const fresh = Object.fromEntries(Object.entries(embedded).filter(([id]) => !(id in known)))
  const list = [...texts, ''].join(eol) + eol
  const END = '(?=^(?:%%|##? Drawing|##? Element Links|##? Embedded [Ff]iles)[ \\t]*\\r?$)'
  out = out.replace(new RegExp(`(^##? Text Elements[ \\t]*\\r?\\n)[\\s\\S]*?${END}`, 'm'), (_m, head: string) => head + (texts.length ? list : eol + eol))
  if (!Object.keys(fresh).length) return written + out
  const rows = Object.entries(fresh).map(([id, path]) => `${id}: [[${path}]]${eol}`).join('')
  if (/^##? Embedded [Ff]iles[ \t]*\r?$/m.test(out)) return written + out.replace(/^##? Embedded [Ff]iles[ \t]*\r?\n/m, (head) => head + rows)
  return written + out.replace(/^(?=(?:%%[ \t]*\r?\n)?##? Drawing[ \t]*\r?$)/m, () => `## Embedded Files${eol}${rows}${eol}`)
}

/** O que a pessoa escreveu acima dos dados do plugin (o "verso" do desenho), sem as propriedades nem o aviso do plugin. */
function writtenAbove(md: string): string {
  const from = dataAt(md)
  // Arquivo antigo do plugin não tem o título "Excalidraw Data": os dados começam na primeira seção dele.
  const old = from || isDrawingNote(md) === false || !FENCE.test(md) ? -1 : md.search(/^##? (?:Text Elements|Embedded [Ff]iles|Drawing)[ \t]*\r?$/m)
  return (from ? md.slice(0, from) : old < 0 ? md : md.slice(0, old))
    .replace(/^---[ \t]*\r?\n[\s\S]*?\r?\n---[ \t]*(?:\r?\n|$)/, '')
    .replace(/^==\u26A0.*EXCALIDRAW VIEW.*$/m, '')
    .replace(/\s*^%%\s*$(?![\s\S])/m, '')
    .trim()
}

/** Texto do desenho para mostrar na tela. O título que só repete o nome da nota já aparece no topo, então fica de fora. */
export function drawingText(md: string, name = ''): string {
  const text = writtenAbove(md)
  const m = /^#[ \t]+(.+?)[ \t]*(?:\r?\n|$)/.exec(text)
  if (!m) return text
  const rest = text.slice(m[0].length).trim()
  // Título sozinho é o que o app escreve ao criar o desenho, e renomear a nota não o muda.
  return !rest || m[1] === name ? rest : text
}

/** Palavras que a pessoa lê num desenho: os textos dele e o que estiver escrito acima dos dados. */
export function drawingWords(md: string): number {
  const drawn = (parseDrawing(md)?.elements ?? []).filter((e) => !e.isDeleted && e.type === 'text').map((e) => e.text ?? '')
  return [writtenAbove(md), ...drawn].join(' ').match(/[\p{L}\p{N}]+(?:['’-][\p{L}\p{N}]+)*/gu)?.length ?? 0
}

/** Título (`# Algo` antes do bloco de dados) para reescrever a nota sem perdê-lo. */
export function drawingTitle(md: string): string {
  const m = /^---[\s\S]*?\n---[ \t]*\r?\n+#[ \t]+(?!Excalidraw Data)(.+)$/m.exec(md ?? '')
  return m ? m[1].trim() : ''
}
