// Corpos das notas que nascem prontas (desenho e código), sem depender dos modelos da pasta Modelos/.
import { buildDrawing, emptyDrawing } from './excalidrawMd'

/** Nota de desenho vazia (formato do plugin Excalidraw): abre direto no canvas. */
export function drawingBody(title: string): string {
  return buildDrawing(emptyDrawing(), title)
}

/** Nota de código: frontmatter `tipo: codigo` + descrição + um bloco de código para preencher. */
export function codeNoteBody(title: string, lang = 'python'): string {
  return `---\ntipo: codigo\nlinguagem: ${lang}\n---\n# ${title}\n\nO que este código faz e quando usar.\n\n\`\`\`${lang} title="${title}"\n\n\`\`\`\n`
}
