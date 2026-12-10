// Motor PURO dos blocos de código do Caderno (sem DOM, sem CodeMirror): lê e escreve a "info-string" que vem depois
// das três crases de abertura e adivinha a linguagem de um texto colado.
//
// Formato em disco (continua sendo Markdown válido; o Obsidian ignora o que não conhece):
//   ```sql title="gastos.sql" {2,4-6} fold
//   SELECT ...
//   ```
// - a 1ª palavra é a linguagem (`sql`, `python`, `ts`…);
// - `title="…"` é o nome do arquivo mostrado no cabeçalho do bloco;
// - `{2,4-6}` marca linhas para destacar (contadas a partir da 1ª linha do código);
// - `fold` faz o bloco começar recolhido.

/** O que a info-string de um bloco diz. */
export interface FenceInfo {
  /** Linguagem como foi escrita (minúscula, sem espaços). Vazia = bloco sem linguagem. */
  lang: string
  /** Nome do arquivo para o cabeçalho; vazio = sem título. */
  title: string
  /** Linhas destacadas, contadas a partir de 1 dentro do bloco. */
  highlight: number[]
  /** O bloco começa recolhido? */
  fold: boolean
}

export interface CodeLanguage {
  /** Identificador gravado no Markdown (o que o Obsidian também entende). */
  id: string
  /** Nome para mostrar na lista. */
  label: string
  /** Outras formas de escrever a mesma linguagem (``py``, ``ts``…). */
  aliases: string[]
}

/** Linguagens que o seletor oferece. A ordem é a da lista (as mais usadas em documentação técnica primeiro). */
export const CODE_LANGUAGES: CodeLanguage[] = [
  { id: 'sql', label: 'SQL', aliases: ['postgres', 'postgresql', 'psql', 'mysql', 'sqlite'] },
  { id: 'python', label: 'Python', aliases: ['py', 'python3'] },
  { id: 'typescript', label: 'TypeScript', aliases: ['ts', 'tsx'] },
  { id: 'javascript', label: 'JavaScript', aliases: ['js', 'jsx', 'node'] },
  { id: 'json', label: 'JSON', aliases: ['jsonc', 'json5'] },
  { id: 'yaml', label: 'YAML', aliases: ['yml'] },
  { id: 'bash', label: 'Bash', aliases: ['sh', 'shell', 'zsh', 'console', 'terminal'] },
  { id: 'dockerfile', label: 'Dockerfile', aliases: ['docker'] },
  { id: 'html', label: 'HTML', aliases: ['htm', 'xml', 'svg'] },
  { id: 'css', label: 'CSS', aliases: ['scss', 'less'] },
  { id: 'markdown', label: 'Markdown', aliases: ['md'] },
  { id: 'java', label: 'Java', aliases: [] },
  { id: 'go', label: 'Go', aliases: ['golang'] },
  { id: 'rust', label: 'Rust', aliases: ['rs'] },
  { id: 'cpp', label: 'C++', aliases: ['c', 'c++', 'h', 'hpp'] },
  { id: 'php', label: 'PHP', aliases: [] },
  { id: 'toml', label: 'TOML', aliases: [] },
  { id: 'diff', label: 'Diff', aliases: ['patch'] },
  { id: 'mermaid', label: 'Mermaid', aliases: [] },
  { id: 'text', label: 'Texto simples', aliases: ['txt', 'plain', 'plaintext'] },
]

/** Resolve um apelido (`py`, `ts`, `sh`…) para o `id` da linguagem; devolve `null` se não conhece. */
export function canonicalLang(raw: string): string | null {
  const key = raw.trim().toLowerCase()
  if (!key) return null
  for (const l of CODE_LANGUAGES) if (l.id === key || l.aliases.includes(key)) return l.id
  return null
}

/** Nome bonito da linguagem para o cabeçalho; sem linguagem conhecida mostra o texto escrito (ou "Código"). */
export function languageLabel(raw: string): string {
  const id = canonicalLang(raw)
  const found = id ? CODE_LANGUAGES.find((l) => l.id === id) : undefined
  return found?.label ?? (raw.trim() || 'Código')
}

/** Lê `{2,4-6}` e devolve as linhas (sem repetição, em ordem, limitadas para não travar com `{1-999999}`). */
function parseHighlight(spec: string): number[] {
  const out = new Set<number>()
  for (const part of spec.split(',')) {
    const m = /^\s*(\d+)(?:\s*-\s*(\d+))?\s*$/.exec(part)
    if (!m) continue
    const a = Number(m[1])
    const b = m[2] ? Number(m[2]) : a
    for (let n = Math.max(1, Math.min(a, b)); n <= Math.min(Math.max(a, b), 5000); n++) out.add(n)
  }
  return [...out].sort((x, y) => x - y)
}

/** Interpreta o texto que vem depois das crases de abertura. Sempre devolve algo (info vazia = tudo vazio). */
export function parseFenceInfo(info: string): FenceInfo {
  let rest = (info ?? '').trim()
  const result: FenceInfo = { lang: '', title: '', highlight: [], fold: false }

  // title="…" (ou '…'): tirado primeiro porque o título pode ter espaços e chaves.
  rest = rest.replace(/\btitle\s*=\s*(?:"([^"]*)"|'([^']*)')/i, (_m, dq: string | undefined, sq: string | undefined) => {
    result.title = (dq ?? sq ?? '').trim()
    return ' '
  })
  // {2,4-6}
  rest = rest.replace(/\{([^}]*)\}/, (_m, spec: string) => {
    result.highlight = parseHighlight(spec)
    return ' '
  })
  // O que sobrou são palavras soltas: a primeira é a linguagem; `fold` liga o recolhimento.
  for (const word of rest.split(/\s+/).filter(Boolean)) {
    if (word.toLowerCase() === 'fold') result.fold = true
    else if (!result.lang) result.lang = word.toLowerCase()
  }
  return result
}

/** Junta `[3,4,5,9]` em `3-5,9` (o contrário de `parseHighlight`). */
function formatHighlight(lines: number[]): string {
  const sorted = [...new Set(lines)].sort((a, b) => a - b)
  const parts: string[] = []
  for (let i = 0; i < sorted.length; ) {
    let j = i
    while (j + 1 < sorted.length && sorted[j + 1] === sorted[j] + 1) j++
    parts.push(j > i ? `${sorted[i]}-${sorted[j]}` : String(sorted[i]))
    i = j + 1
  }
  return parts.join(',')
}

/** Monta a info-string de volta. Só escreve o que existe, para o Markdown continuar limpo. */
export function formatFenceInfo(info: FenceInfo): string {
  const parts: string[] = []
  if (info.lang) parts.push(info.lang)
  // Aspas dentro do título quebrariam o `title="…"`; viram aspas simples.
  if (info.title) parts.push(`title="${info.title.replace(/"/g, "'")}"`)
  if (info.highlight.length) parts.push(`{${formatHighlight(info.highlight)}}`)
  if (info.fold) parts.push('fold')
  return parts.join(' ')
}

/** A linha `n` (1 = primeira linha do código) está destacada? */
export function isHighlighted(info: FenceInfo, n: number): boolean {
  return info.highlight.includes(n)
}

// ── detecção de código colado ────────────────────────────────────────────────────────────────────────────────────

/** Resultado de `detectCode`: a linguagem mais provável. */
export interface DetectedCode { lang: string }

const SIGNALS: Array<{ lang: string; tests: RegExp[] }> = [
  { lang: 'sql', tests: [/^\s*(select|insert\s+into|update|delete\s+from|create\s+(table|index|view)|alter\s+table|with)\b/im, /\bfrom\s+\w+/i, /\bwhere\b|\bjoin\b|\bgroup\s+by\b/i] },
  { lang: 'python', tests: [/^\s*def\s+\w+\(.*\)\s*(->.*)?:\s*$/m, /^\s*(import|from)\s+[\w.]+(\s+import\s+.+)?\s*$/m, /^\s*class\s+\w+(\(.*\))?:\s*$/m, /\bself\b/, /^\s*(if|for|while|with|try).*:\s*$/m] },
  { lang: 'typescript', tests: [/\b(interface|type)\s+\w+\s*(=|\{)/, /:\s*(string|number|boolean|unknown)\b/, /\bexport\s+(default\s+)?(function|const|class|interface|type)\b/, /\bimport\s+.+\s+from\s+['"]/] },
  { lang: 'javascript', tests: [/\b(const|let|var)\s+\w+\s*=/, /=>\s*[{(]?/, /\bfunction\s*\w*\s*\(/, /console\.log\(/] },
  { lang: 'json', tests: [/^\s*[{[]\s*$/m, /^\s*"[^"\n]+"\s*:\s*.+,?\s*$/m] },
  { lang: 'yaml', tests: [/^[\w-]+:\s*(\S.*)?$/m, /^\s*-\s+[\w-]+:\s*.+$/m] },
  { lang: 'bash', tests: [/^#!\/(usr\/)?bin\/(env\s+)?(ba)?sh/m, /^\s*\$\s+\S+/m, /^\s*(sudo|apt(-get)?|npm|pip|docker|git|cd|ls|curl|chmod|export)\s+\S+/m] },
  { lang: 'html', tests: [/<\/?[a-z][\w-]*(\s[^>]*)?>/i, /<!doctype html>/i] },
  { lang: 'css', tests: [/^[.#]?[\w-]+(\s*[>+~,]\s*[.#]?[\w-]+)*\s*\{\s*$/m, /^\s*[\w-]+\s*:\s*[^;]+;\s*$/m] },
  { lang: 'dockerfile', tests: [/^\s*FROM\s+\S+/m, /^\s*(RUN|COPY|CMD|ENTRYPOINT|WORKDIR|EXPOSE)\s+/m] },
]

/**
 * Parece código? Devolve a linguagem provável, ou `null` para texto comum.
 *
 * É uma heurística de propósito simples: só olha texto com 2+ linhas (colar uma frase nunca oferece "virar código") e
 * exige pelo menos 2 sinais da mesma linguagem, ou 1 sinal forte somado à indentação/pontuação típica de código.
 */
export function detectCode(text: string): DetectedCode | null {
  const clean = (text ?? '').replace(/\r\n/g, '\n').trim()
  const lines = clean.split('\n')
  if (lines.length < 2 || clean.length < 12) return null
  // Prosa tem pouca pontuação de código e linhas longas; código tem `{}();=<>` e indentação.
  const punct = (clean.match(/[{}();=<>[\]]/g) ?? []).length
  const indented = lines.filter((l) => /^(\s{2,}|\t)\S/.test(l)).length
  const codeish = punct / clean.length > 0.02 || indented >= 2
  let best: { lang: string; score: number } | null = null
  for (const s of SIGNALS) {
    const score = s.tests.filter((re) => re.test(clean)).length
    if (score && (!best || score > best.score)) best = { lang: s.lang, score }
  }
  if (!best) return null
  // 2 sinais bastam; 1 sinal só conta se o texto tem cara de código (pontuação ou indentação).
  if (best.score >= 2 || (best.score === 1 && codeish && indented >= 1)) return { lang: best.lang }
  return null
}
