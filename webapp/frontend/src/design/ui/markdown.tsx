// <MarkdownEditor> — notas em Markdown: lê renderizado e edita no lugar (clique no texto), com barra de formatação,
// atalhos (Ctrl+B / I / K), continuação de listas no Enter, Tab para aninhar, colar URL sobre seleção vira link,
// checklists clicáveis (a marcação reescreve o texto) com contagem "3/7", callouts (`> [!NOTE]`) e botão de copiar
// nos blocos de código. Toda a lógica de texto vive em core/markdown (pura e testada); aqui só há o encaixe no DOM.
// Sem rede: as sugestões de `@pessoa` e `[[tarefa` vêm de `mentions` e os links de domínio entram por `renderLink`.

import { useLayoutEffect, useCallback, useEffect, useRef, useState, type ClipboardEvent, type KeyboardEvent, type ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import 'katex/dist/katex.min.css'
import {
  applyMention, checklistStats, continueList, expandLegacyMentions, findMention, indentLines, linkSelection, pasteUrlOverSelection, toggleChecklistItem, toggleLinePrefix, wrapSelection,
  type Edit, type MentionMatch,
} from '../core/markdown'
import { Icon } from './Icon'
import type { IconName } from './icons'
import { cx } from './primitives'
import { renderMermaid } from './note-editor/richRender'
import { highlightToSegments, segmentsToLines, type CodeSegment } from './note-editor/codeHighlight'
import { isHighlighted, languageLabel, parseFenceInfo } from './note-editor/codeFence'

/** Um item sugerido ao digitar `@` ou `[[`. */
// Item individual exibido no popover de sugestões de menção.
export interface MentionItem { id: string; label: string; hint?: string }

/** Uma fonte de menções: o gatilho, a busca e o texto Markdown que entra no lugar do gatilho. */
// Contrato de uma fonte de menções plugável no MarkdownEditor.
export interface MentionSource {
  trigger: '@' | '[['
  search: (query: string) => MentionItem[] | Promise<MentionItem[]>
  format: (item: MentionItem) => string
}

// Propriedades do editor de Markdown (texto, callbacks e fontes de menção).
export interface MarkdownEditorProps {
  /** Resumo recolhível, edição por duplo clique e altura automática. */
  compactDescription?: boolean
  value: string
  /** Chamado a cada edição (digitar ou marcar uma checklist). */
  onChange: (value: string) => void
  /** Chamado ao sair da edição (blur, Esc ou Ctrl+Enter) — hora de salvar no servidor. */
  onCommit?: (value: string) => void
  placeholder?: string
  /** Troca o desenho de um link de domínio (ex.: `komi:`, `task:`); devolver undefined usa o link padrão. */
  renderLink?: (href: string, children: ReactNode) => ReactNode | undefined
  /** Rótulo acessível. */
  label?: string
  /** Começa editando (ex.: nota nova). */
  startEditing?: boolean
  /** Sugestões ao digitar `@pessoa` e `[[tarefa`. Sem isto, só o texto é editado. */
  mentions?: MentionSource[]
}

// Botões da barra de formatação do editor de Markdown.
const TOOLS: { id: string; icon: IconName; label: string; run: (t: string, s: number, e: number) => Edit }[] = [
  { id: 'bold', icon: 'bold', label: 'Negrito (Ctrl+B)', run: (t, s, e) => wrapSelection(t, s, e, '**') },
  { id: 'italic', icon: 'italic', label: 'Itálico (Ctrl+I)', run: (t, s, e) => wrapSelection(t, s, e, '*') },
  { id: 'code', icon: 'code', label: 'Código', run: (t, s, e) => wrapSelection(t, s, e, '`') },
  { id: 'link', icon: 'link', label: 'Link (Ctrl+K)', run: (t, s, e) => linkSelection(t, s, e, 'https://') },
  { id: 'heading', icon: 'heading', label: 'Título', run: (t, s, e) => toggleLinePrefix(t, s, e, '## ') },
  { id: 'quote', icon: 'quote', label: 'Citação', run: (t, s, e) => toggleLinePrefix(t, s, e, '> ') },
  { id: 'list', icon: 'list', label: 'Lista', run: (t, s, e) => toggleLinePrefix(t, s, e, '- ') },
  { id: 'ordered', icon: 'list-ordered', label: 'Lista numerada', run: (t, s, e) => toggleLinePrefix(t, s, e, '1. ') },
  { id: 'check', icon: 'checklist', label: 'Checklist', run: (t, s, e) => toggleLinePrefix(t, s, e, '- [ ] ') },
]

// `> [!NOTE] texto` vira `> **Nota** texto` antes de renderizar; o blockquote reconhece o rótulo e ganha a cara de aviso.
const CALLOUT_LABEL: Record<string, string> = { NOTE: 'Nota', TIP: 'Dica', WARN: 'Atenção', WARNING: 'Atenção', IMPORTANT: 'Importante' }
// Mapeia o rótulo em português para a classe CSS do tipo de callout.
const CALLOUT_KIND: Record<string, string> = { Nota: 'note', Dica: 'tip', 'Atenção': 'warn', Importante: 'important' }
// Converte os marcadores de aviso (> [!NOTE]) em texto em negrito que o blockquote reconhece.
const withCallouts = (md: string): string =>
  md.replace(/^(\s*>\s*)\[!(NOTE|TIP|WARN|WARNING|IMPORTANT)\]\s*/gim, (_m, pre: string, k: string) => `${pre}**${CALLOUT_LABEL[k.toUpperCase()]}** `)

/** O react-markdown só deixa passar http/mailto…; links de domínio (`komi:`, `task:`) precisam de esquema próprio.
 *  Bloqueia os perigosos e deixa o resto: quem desenha o link é o `renderLink` (ou o <a> externo padrão). */
// Filtra esquemas de URL perigosos mantendo links de domínio personalizados.
const safeUrl = (url: string): string => (/^\s*(javascript|data|vbscript):/i.test(url) ? '' : url)

/** Texto puro dos filhos de um nó React (para detectar o marcador de callout). */
// Extrai recursivamente o texto puro de um nó React.
function textOf(node: ReactNode): string {
  if (typeof node === 'string') return node
  if (Array.isArray(node)) return node.map(textOf).join('')
  if (node && typeof node === 'object' && 'props' in node) return textOf((node as { props: { children?: ReactNode } }).props.children)
  return ''
}

/** Campo de Markdown: lê formatado e, ao clicar, vira editor com atalhos, listas, menções e colagem de link. */
// Editor/leitor de Markdown inline com barra de formatação, checklists e menções.
export function MarkdownEditor({ compactDescription, value, onChange, onCommit, placeholder = 'Escreva em Markdown…', renderLink, label = 'Notas', startEditing, mentions }: MarkdownEditorProps) {
  // Indica se o componente está em modo de edição (textarea) ou leitura.
  const [editing, setEditing] = useState(!!startEditing) // true = editando; false = lendo o texto formatado
  // Área de texto do modo edição.
  const area = useRef<HTMLTextAreaElement>(null)
  // Seleção a restaurar depois de uma edição programática.
  const pendingSel = useRef<[number, number] | null>(null)
  // Contagem de itens marcados da checklist (mostrada no topo).
  const stats = checklistStats(value)

  // Menções: ao digitar @ ou [[, busca (com um respiro, por causa da rede) e mostra a lista sob o texto.
  const [mention, setMention] = useState<{ match: MentionMatch; source: MentionSource; items: MentionItem[]; index: number } | null>(null)
  // Número da busca de menção mais recente: respostas atrasadas são ignoradas.
  const searchSeq = useRef(0)
  // Vê se o cursor está logo depois de um gatilho (@ ou [[) e busca sugestões.
  const detectMention = useCallback((text: string, caret: number) => {
    if (!mentions?.length) return
    const match = findMention(text, caret, mentions.map((m) => m.trigger))
    const source = match && mentions.find((m) => m.trigger === match.trigger)
    if (!match || !source) { setMention(null); return }
    const seq = ++searchSeq.current
    const run = () => Promise.resolve(source.search(match.query)).then((items) => { if (seq === searchSeq.current) setMention(items.length ? { match, source, items: items.slice(0, 6), index: 0 } : null) }).catch(() => { if (seq === searchSeq.current) setMention(null) })
    if (source.trigger === '[[') window.setTimeout(() => { if (seq === searchSeq.current) void run() }, 220)
    else void run()
  }, [mentions])
  // Insere a menção escolhida no lugar do gatilho digitado.
  const pickMention = useCallback((item: MentionItem) => {
    if (!mention || !area.current) return
    const edit = applyMention(value, mention.match, area.current.selectionStart, mention.source.format(item))
    setMention(null)
    pendingSel.current = [edit.start, edit.end]
    onChange(edit.text)
  }, [mention, value, onChange])

  // Depois de uma edição programática, devolve o cursor para onde a lógica pediu.
  useEffect(() => {
    if (editing && pendingSel.current && area.current) {
      area.current.setSelectionRange(...pendingSel.current)
      pendingSel.current = null
    }
  })
  const [long, setLong] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const preview = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    if (!compactDescription) return
    const el = editing ? area.current : preview.current
    if (!el) return
    function measure() {
      if (!el) return
      if (!editing) setLong(el.scrollHeight > el.clientHeight + 1)
      else if (!globalThis.CSS?.supports?.('field-sizing', 'content')) {
        el.style.height = 'auto'
        el.style.height = (el.scrollHeight + 2) + 'px'
      }
    }
    measure()
    if (typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(measure)
    observer.observe(el)
    return () => observer.disconnect()
  }, [compactDescription, editing, value, expanded])

  // Ao entrar no modo edição, foca a área de texto.
  useEffect(() => { if (editing) area.current?.focus() }, [editing])

  // Aplica uma edição (novo texto + seleção) vinda dos atalhos.
  const apply = useCallback((edit: Edit) => {
    pendingSel.current = [edit.start, edit.end]
    onChange(edit.text)
  }, [onChange])

  // Sai do modo edição e avisa quem usa o componente.
  const commit = useCallback(() => { setExpanded(false); setEditing(false); onCommit?.(value) }, [onCommit, value])

  // Atalhos do editor: negrito, itálico, link, listas, Tab e Enter dentro de lista.
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    const el = e.currentTarget
    const { selectionStart: s, selectionEnd: en } = el
    const mod = e.ctrlKey || e.metaKey
    // Com a lista de menções aberta, as setas/Enter/Tab/Esc são dela.
    if (mention) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); setMention({ ...mention, index: (mention.index + (e.key === 'ArrowDown' ? 1 : -1) + mention.items.length) % mention.items.length }); return }
      if (e.key === 'Enter' || e.key === 'Tab') { e.preventDefault(); pickMention(mention.items[mention.index]); return }
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); setMention(null); return }
    }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); commit(); return }
    if (mod && e.key === 'Enter') { e.preventDefault(); commit(); return }
    if (mod && e.key.toLowerCase() === 'b') { e.preventDefault(); apply(wrapSelection(value, s, en, '**')); return }
    if (mod && e.key.toLowerCase() === 'i') { e.preventDefault(); apply(wrapSelection(value, s, en, '*')); return }
    if (mod && e.key.toLowerCase() === 'k') { e.preventDefault(); apply(linkSelection(value, s, en, 'https://')); return }
    if (mod && e.shiftKey && e.key === '7') { e.preventDefault(); apply(toggleLinePrefix(value, s, en, '1. ')); return }
    if (mod && e.shiftKey && e.key === '8') { e.preventDefault(); apply(toggleLinePrefix(value, s, en, '- ')); return }
    if (mod && e.shiftKey && e.key === '9') { e.preventDefault(); apply(toggleLinePrefix(value, s, en, '- [ ] ')); return }
    if (e.key === 'Enter' && !e.shiftKey && !mod && s === en) {
      const next = continueList(value, s)
      if (next) { e.preventDefault(); apply(next) }
      return
    }
    if (e.key === 'Tab') {
      const next = indentLines(value, s, en, e.shiftKey)
      if (next) { e.preventDefault(); apply(next) }
    }
  }

  // Colar uma URL sobre texto selecionado vira link Markdown.
  const onPaste = (e: ClipboardEvent<HTMLTextAreaElement>) => {
    const el = e.currentTarget
    const next = pasteUrlOverSelection(value, el.selectionStart, el.selectionEnd, e.clipboardData.getData('text'))
    if (next) { e.preventDefault(); apply(next) }
  }

  // Cada checkbox renderizado conta na ordem; o índice dele é o da checklist no texto.
  let checkIndex = 0

  // Visualização renderizada do Markdown em modo leitura.
  const read = (
    <div ref={preview} className={cx('ds-md', expanded && 'ds-expanded')}
      onClick={(e) => { if (!compactDescription && !(e.target as HTMLElement).closest('a, input, button, pre')) setEditing(true) }}
      onDoubleClick={(e) => { if (compactDescription && !(e.target as HTMLElement).closest('a, input, button, pre')) setEditing(true) }}>
      {value.trim() ? (
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkMath]}
          rehypePlugins={[[rehypeKatex, { strict: 'ignore', throwOnError: false }]]}
          urlTransform={safeUrl}
          components={{
            a: ({ href = '', children }) => renderLink?.(href, children) ?? (
              <a href={href} target="_blank" rel="noreferrer noopener" className="ds-md-a">{children}<Icon name="forward" size={11} /></a>
            ),
            input: (props) => {
              if (props.type !== 'checkbox') return <input {...props} />
              const i = checkIndex++
              return (
                <input
                  type="checkbox"
                  checked={!!props.checked}
                  aria-label="Item da checklist"
                  onChange={() => { const next = toggleChecklistItem(value, i); onChange(next); onCommit?.(next) }}
                />
              )
            },
            blockquote: ({ children }) => {
              const kind = CALLOUT_KIND[textOf(children).trim().split(/\s/)[0]] ?? null
              return <blockquote className={cx(kind && 'ds-callout', kind && `ds-callout-${kind}`)}>{children}</blockquote>
            },
            pre: ({ node, children }) => <CodeBlock node={node as unknown as HastNode | undefined}>{children}</CodeBlock>,
          }}
        >
          {withCallouts(expandLegacyMentions(value))}
        </ReactMarkdown>
      ) : (
        <p className="ds-md-empty">{placeholder}</p>
      )}
    </div>
  )

  return (
    <div className={cx('ds-mde', compactDescription && 'ds-description', editing && 'ds-editing')} role="group" aria-label={label}>
      <div className="ds-mde-bar">
        {editing ? (
          <div className="ds-mde-tools" role="toolbar" aria-label="Formatação">
            {TOOLS.map((t) => (
              <button
                key={t.id}
                type="button"
                className="ds-iconbtn"
                title={t.label}
                aria-label={t.label}
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => { const el = area.current; if (el) apply(t.run(value, el.selectionStart, el.selectionEnd)) }}
              >
                <Icon name={t.icon} size={15} />
              </button>
            ))}
          </div>
        ) : compactDescription ? <button type="button" className="ds-edit-desc" onClick={() => setEditing(true)}><Icon name="edit" size={13} /> Editar</button> : <span className="ds-mde-hint">Clique no texto para editar</span>}
        {stats.total > 0 && <span className="ds-mde-count" title="Checklist">{stats.done}/{stats.total}</span>}
      </div>
      {editing ? (
        <textarea
          ref={area}
          className="ds-textarea ds-mde-area"
          value={value}
          placeholder={placeholder}
          aria-label={label}
          rows={Math.min(14, Math.max(5, value.split('\n').length + 1))}
          onChange={(e) => { onChange(e.target.value); detectMention(e.target.value, e.target.selectionStart) }}
          onClick={(e) => detectMention(e.currentTarget.value, e.currentTarget.selectionStart)}
          onKeyDown={onKeyDown}
          onPaste={onPaste}
          onBlur={(e) => { setMention(null); if (!e.relatedTarget || !(e.relatedTarget as HTMLElement).closest('.ds-mde-tools')) commit() }}
        />
      ) : read}
      {compactDescription && !editing && (long || expanded) && (
        <button type="button" className="ds-read-desc" aria-expanded={expanded} onClick={() => {
          if (expanded) requestAnimationFrame(() => preview.current?.scrollIntoView?.({ block: 'nearest' }))
          setExpanded(!expanded)
        }}>{expanded ? 'Ver menos' : 'Ver mais'}</button>
      )}
      {editing && mention && (
        <ul className="ds-mde-mentions" role="listbox" aria-label={mention.source.trigger === '@' ? 'Pessoas' : 'Tarefas'}>
          {mention.items.map((it, i) => (
            <li key={it.id} role="option" aria-selected={i === mention.index} className={i === mention.index ? 'ds-on' : undefined}
              onMouseDown={(e) => { e.preventDefault(); pickMention(it) }}>
              <b>{it.label}</b>{it.hint && <small>{it.hint}</small>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** O pedaço da árvore do react-markdown que interessa ao bloco de código. */
// Subconjunto mínimo de um nó HAST usado para inspecionar blocos de código.
interface HastNode { type: string; value?: string; tagName?: string; properties?: { className?: string[] }; data?: { meta?: string }; children?: HastNode[] }

// Junta o texto de um nó da árvore do react-markdown (e de seus filhos).
const hastText = (n: HastNode): string => (n.type === 'text' ? n.value ?? '' : (n.children ?? []).map(hastText).join(''))

/**
 * Bloco de código da leitura: o mesmo visual do editor (cabeçalho com linguagem e título, número de linha, linhas
 * destacadas, recolher e copiar). A cor chega depois que a gramática da linguagem carrega; até lá o texto aparece simples.
 */
// Renderiza um bloco de código em modo leitura com destaque, cópia e recolhimento.
function CodeBlock({ node, children }: { node?: HastNode; children: ReactNode }) {
  // Nó filho `<code>` dentro do `<pre>` na árvore HAST.
  const codeEl = node?.children?.find((c) => c.tagName === 'code')
  // Classe CSS `language-*` usada para detectar a linguagem do bloco.
  const langClass = (codeEl?.properties?.className ?? []).find((c) => c.startsWith('language-'))
  // Metadados parseados da cerca de código (linguagem, título, linhas destacadas, fold).
  const info = parseFenceInfo(`${langClass ? langClass.slice(9) : ''} ${codeEl?.data?.meta ?? ''}`)
  // Sem o nó (uso fora do react-markdown) cai no texto dos filhos.
  const code = (codeEl ? hastText(codeEl) : textOf(children)).replace(/\n$/, '')
  // Feedback temporário de cópia para a área de transferência.
  const [copied, setCopied] = useState(false) // mostra “Copiado” por 1,5 s
  // Controla se o bloco de código está recolhido.
  const [collapsed, setCollapsed] = useState(info.fold) // bloco recolhido?
  // Segmentos de sintaxe destacados carregados assincronamente.
  const [segments, setSegments] = useState<CodeSegment[] | null>(null) // trechos coloridos (null até a gramática carregar)
  useEffect(() => {
    let alive = true
    setSegments(null)
    void highlightToSegments(code, info.lang).then((s) => { if (alive) setSegments(s) })
    return () => { alive = false }
  }, [code, info.lang])

  if (info.lang === 'mermaid') return <MermaidView code={code} />

  const framed = !!(info.lang || info.title)
  const lines = segmentsToLines(segments ?? [{ text: code, cls: '' }])
  // Copia o código para a área de transferência.
  const copy = () => { void navigator.clipboard?.writeText(code); setCopied(true); window.setTimeout(() => setCopied(false), 1500) }

  if (!framed) {
    return (
      <div className="ds-md-code">
        <button type="button" className="ds-iconbtn ds-md-copy" aria-label={copied ? 'Copiado' : 'Copiar código'} onClick={copy}>
          <Icon name={copied ? 'check' : 'copy'} size={14} />
        </button>
        <pre>{children}</pre>
      </div>
    )
  }
  return (
    <div className="ds-md-code ds-md-framed">
      <div className="ds-md-codehead">
        <span className="ds-md-codelang">{languageLabel(info.lang)}</span>
        {info.title && <span className="ds-md-codetitle">{info.title}</span>}
        {collapsed && <span className="ds-md-codemeta">{lines.length} {lines.length === 1 ? 'linha' : 'linhas'}</span>}
        <span className="ds-md-codeactions">
          <button type="button" className="ds-iconbtn" aria-label={copied ? 'Copiado' : 'Copiar código'} onClick={copy}><Icon name={copied ? 'check' : 'copy'} size={14} /></button>
          <button type="button" className="ds-iconbtn" aria-expanded={!collapsed} aria-label={collapsed ? 'Expandir o bloco' : 'Recolher o bloco'} onClick={() => setCollapsed((c) => !c)}>
            <Icon name={collapsed ? 'right' : 'down'} size={14} />
          </button>
        </span>
      </div>
      {!collapsed && (
        <pre className="ds-md-codebody">
          <code>
            {lines.map((line, i) => (
              <span key={i} className={cx('ds-md-codeline', isHighlighted(info, i + 1) && 'is-hl')} data-ln={i + 1}>
                {line.length ? line.map((seg, j) => <span key={j} className={seg.cls || undefined}>{seg.text}</span>) : '\u200b'}
                {'\n'}
              </span>
            ))}
          </code>
        </pre>
      )}
    </div>
  )
}

/** Diagrama Mermaid na leitura. Erro de sintaxe mostra o motivo e o código, em vez de sumir. */
// Renderiza um diagrama Mermaid em SVG no modo leitura do Markdown.
function MermaidView({ code }: { code: string }) {
  // Resultado assíncrono da renderização Mermaid (SVG ou erro).
  const [res, setRes] = useState<{ svg?: string; error?: string } | null>(null) // resultado do desenho (null = ainda desenhando)
  useEffect(() => {
    let alive = true
    void renderMermaid(code).then((r) => { if (alive) setRes(r) })
    return () => { alive = false }
  }, [code])
  if (!res) return <div className="ds-md-mermaid" role="img" aria-label="Diagrama">Desenhando o diagrama…</div>
  if (res.error) {
    return (
      <div className="ds-md-mermaid is-error" role="img" aria-label="Diagrama com erro">
        <p className="nb-mermaid-error">Diagrama com erro: {res.error}</p>
        <pre className="nb-mermaid-src">{code}</pre>
      </div>
    )
  }
  // O Mermaid (modo strict) já limpa o SVG que devolve.
  return <div className="ds-md-mermaid is-ready" role="img" aria-label="Diagrama" dangerouslySetInnerHTML={{ __html: res.svg ?? '' }} />
}
