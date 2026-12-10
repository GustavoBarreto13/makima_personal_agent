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
    return { type: 'excalidraw', version: data.version ?? 2, source: data.source ?? 'makima', elements: data.elements as DrawingElement[], appState: data.appState ?? {}, files: {} }
  } catch {
    return null
  }
}

/** Textos do desenho, um por linha com o id no fim (`texto ^id`), como o plugin faz. Ignora elementos apagados. */
export function textElements(elements: DrawingElement[]): string[] {
  return elements.filter((e) => e.type === 'text' && !e.isDeleted && (e.text ?? '').trim()).map((e) => `${(e.text ?? '').replace(/\r?\n/g, ' ').trim()} ^${e.id}`)
}

/** Monta o texto da nota. Imagens coladas ficam de fora (o arquivo ficaria enorme em base64) e `files` vai vazio. */
export function buildDrawing(data: DrawingData, title = ''): string {
  const elements = data.elements.filter((e) => !e.isDeleted && e.type !== 'image')
  // Só o que importa do estado da tela: o resto (zoom, seleção) mudaria o arquivo a cada clique sem mudar o desenho.
  const appState = { viewBackgroundColor: data.appState.viewBackgroundColor ?? 'transparent', gridSize: data.appState.gridSize ?? null }
  const json = JSON.stringify({ type: 'excalidraw', version: data.version, source: data.source, elements, appState, files: {} })
  const texts = textElements(elements)
  return [
    DRAWING_HEADER.trimEnd(),
    title ? `# ${title}\n` : '',
    '# Excalidraw Data\n',
    '## Text Elements',
    texts.length ? texts.join('\n') : '',
    '',
    '%%',
    '## Drawing',
    '```json',
    json,
    '```',
    '%%',
    '',
  ].join('\n')
}

/** Título (`# Algo` antes do bloco de dados) para reescrever a nota sem perdê-lo. */
export function drawingTitle(md: string): string {
  const m = /^---[\s\S]*?\n---[ \t]*\r?\n+#[ \t]+(?!Excalidraw Data)(.+)$/m.exec(md ?? '')
  return m ? m[1].trim() : ''
}
