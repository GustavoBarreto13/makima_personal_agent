// Nota de desenho: o desenho do Excalidraw guardado como Markdown, no formato do plugin Excalidraw do Obsidian
// (sem compressão), para a mesma nota abrir lá. Motor PURO (sem React, sem Excalidraw): só lê e escreve texto.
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

/** Verdadeiro se o texto é uma nota de desenho (frontmatter `tipo: desenho`). */
export function isDrawingNote(md: string): boolean {
  const m = /^---[ \t]*\r?\n([\s\S]*?)\r?\n---/.exec(md ?? '')
  return !!m && /^\s*tipo:\s*desenho\s*$/m.test(m[1])
}

/** Lê o desenho da nota. `null` se não há JSON legível (nota nova, formato comprimido do plugin ou JSON quebrado). */
export function parseDrawing(md: string): DrawingData | null {
  const m = /```json[ \t]*\r?\n([\s\S]*?)\r?\n```/.exec(md ?? '')
  if (!m) return null
  try {
    const data = JSON.parse(m[1]) as Partial<DrawingData>
    if (!data || !Array.isArray(data.elements)) return null
    return { type: 'excalidraw', version: data.version ?? 2, source: data.source ?? 'makima', elements: data.elements as DrawingElement[], appState: data.appState ?? {}, files: data.files ?? {} }
  } catch {
    return null
  }
}

/** Textos do desenho, um por linha com o id no fim (`texto ^id`), como o plugin faz. Ignora elementos apagados. */
export function textElements(elements: DrawingElement[]): string[] {
  return elements.filter((e) => e.type === 'text' && !e.isDeleted && (e.text ?? '').trim()).map((e) => `${(e.text ?? '').replace(/\r?\n/g, ' ').trim()} ^${e.id}`)
}

/** O texto tem um desenho que não sabemos ler (comprimido pelo plugin ou JSON quebrado)? Abrir em branco o apagaria. */
export function isUnreadableDrawing(md: string): boolean {
  return parseDrawing(md) === null && (/```(?:compressed-)?json/.test(md ?? '') || /^## Drawing/m.test(md ?? ''))
}

/** Imagens do desenho guardadas como anexo: `id do arquivo → caminho` (seção "Embedded Files" do plugin). */
export function embeddedFiles(md: string): Record<string, string> {
  const section = /^## Embedded Files[ \t]*\r?\n([\s\S]*?)(?=^(?:%%|## Drawing|## Element Links|## Text Elements)[ \t]*\r?$)/m.exec(md ?? '')?.[1] ?? ''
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
  const json = JSON.stringify({ type: 'excalidraw', version: data.version, source: data.source, elements, appState, files: own?.files ?? {} })
  const texts = textElements(elements)
  if (own) return patchDrawing(base, json, texts, embedded)
  // Nota sem desenho ainda: o que já está escrito nela fica acima dos dados.
  const written = base.split(/^# Excalidraw Data[ \t]*\r?$/m)[0].trimEnd()
  return [
    ...(written ? [`${written}\n`] : [DRAWING_HEADER.trimEnd(), title ? `# ${title}\n` : '']),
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
}

const embeddedSection = (embedded: Record<string, string>) => {
  const lines = Object.entries(embedded).map(([id, path]) => `${id}: [[${path}]]`)
  return lines.length ? ['## Embedded Files', ...lines, ''] : []
}

/** Troca, no texto da nota, só o JSON, a lista de textos e as imagens novas. */
function patchDrawing(base: string, json: string, texts: string[], embedded: Record<string, string>): string {
  const eol = base.includes('\r\n') ? '\r\n' : '\n'
  // Funções no lugar do texto novo: um `$` do desenho não pode ser lido como comando do replace.
  let out = base.replace(/(```json[ \t]*\r?\n)[\s\S]*?(\r?\n```)/, (_m, open: string, close: string) => open + json + close)
  const known = embeddedFiles(base)
  const fresh = Object.fromEntries(Object.entries(embedded).filter(([id]) => !(id in known)))
  const list = [...texts, ''].join(eol) + eol
  const END = '(?=^(?:%%|## Drawing|## Element Links|## Embedded Files)[ \\t]*\\r?$)'
  out = out.replace(new RegExp(`(^## Text Elements[ \\t]*\\r?\\n)[\\s\\S]*?${END}`, 'm'), (_m, head: string) => head + (texts.length ? list : eol + eol))
  if (!Object.keys(fresh).length) return out
  const rows = Object.entries(fresh).map(([id, path]) => `${id}: [[${path}]]${eol}`).join('')
  if (/^## Embedded Files[ \t]*\r?$/m.test(out)) return out.replace(/^## Embedded Files[ \t]*\r?\n/m, (head) => head + rows)
  return out.replace(/^(?=(?:%%[ \t]*\r?\n)?## Drawing[ \t]*\r?$)/m, () => `## Embedded Files${eol}${rows}${eol}`)
}

/** Título (`# Algo` antes do bloco de dados) para reescrever a nota sem perdê-lo. */
export function drawingTitle(md: string): string {
  const m = /^---[\s\S]*?\n---[ \t]*\r?\n+#[ \t]+(?!Excalidraw Data)(.+)$/m.exec(md ?? '')
  return m ? m[1].trim() : ''
}
