// Filtros da tela de cards em árvore, como a barra lateral do navegador do Anki. Só aparece o que tem cards.
import { useState, type ReactNode } from 'react'
import { Button, ErrorState, Icon, LoadingState, fmtNumber, type IconName } from '../../../design'
import type { Facet, Facets } from './api/cardsApi'

/** Uma seção aceita um filtro por vez, e as seções se combinam. A chave é também o nome no endereço da página. */
export const SECTIONS = ['hoje', 'bandeira', 'estado', 'tipo', 'baralho', 'etiqueta'] as const
export type Section = typeof SECTIONS[number]
export type Picks = Partial<Record<Section, string>>

const today: Record<string, string> = { added: 'Adicionados', studied: 'Estudados', again: 'Errados', due: 'Para hoje' }
const states: Record<string, string> = { new: 'Novos', learn: 'Aprendendo', review: 'Em revisão', suspended: 'Desativados', buried: 'Escondidos até amanhã' }
const titles: Record<Section, [label: string, icon: IconName]> = {
  hoje: ['Hoje', 'calendar'], bandeira: ['Bandeiras', 'flag'], estado: ['Estado', 'stats'], tipo: ['Tipos de card', 'template'], baralho: ['Baralhos', 'cards'], etiqueta: ['Etiquetas', 'tag'],
}

/** Item da árvore. Sem `facet` é só um nível no caminho, como `JLPT` quando os cards têm `JLPT::N5`. */
interface Node { key: string; label: string; facet?: Facet; children: Node[] }

/** Monta a árvore de nomes com `::`, criando os níveis do meio que não têm cards próprios. */
function nest(items: readonly (Facet & { name: string })[]): Node[] {
  const top: Node[] = []
  const known = new Map<string, Node>()
  function at(name: string): Node {
    const old = known.get(name)
    if (old) return old
    const cut = name.lastIndexOf('::')
    const node: Node = { key: name, label: cut < 0 ? name : name.slice(cut + 2), children: [] }
    known.set(name, node)
    ;(cut < 0 ? top : at(name.slice(0, cut)).children).push(node)
    return node
  }
  for (const item of items) at(item.name).facet = item
  return top
}
const leaf = (label: string, facet: Facet): Node => ({ key: facet.query, label, facet, children: [] })

/** Todas as seções com o que cada uma oferece. Com um só tipo de nota, os tipos de card vão direto na raiz. */
function sections(f: Facets): Record<Section, Node[]> {
  const kinds = f.notetypes.map(t => ({ ...leaf(t.name, t), children: t.cards.length > 1 ? t.cards.map(c => leaf(c.name, c)) : [] }))
  return {
    hoje: f.today.map(x => leaf(today[x.key] ?? x.key, x)),
    bandeira: f.flags.map(x => leaf('Bandeira ' + x.flag, x)),
    estado: f.states.map(x => leaf(states[x.key] ?? x.key, x)),
    tipo: kinds.length === 1 && kinds[0].children.length ? kinds[0].children : kinds,
    baralho: f.decks.length > 1 ? nest(f.decks) : [], // o próprio baralho da tela não separa nada
    etiqueta: f.tags.length ? [...nest(f.tags), ...f.untagged ? [leaf('Sem etiqueta', f.untagged)] : []] : [],
  }
}
/** Nome de um filtro ligado, para mostrar na etiqueta que o desliga. */
export function pickLabel(facets: Facets | undefined, section: Section, query: string): string {
  const find = (nodes: Node[]): string | undefined => {
    for (const n of nodes) { const hit = n.facet?.query === query ? n.label : find(n.children); if (hit) return hit }
  }
  return (facets && find(sections(facets)[section])) ?? titles[section][0]
}

export function CardFilters({ facets, failed, onRetry, picks, onPick }: {
  facets?: Facets; failed: boolean; onRetry: () => void; picks: Picks; onPick: (section: Section, query?: string) => void
}) {
  // Só "Tipos de card" nasce aberta: é o que separa os blocos de um baralho. O resto fica recolhido.
  const [open, setOpen] = useState<ReadonlySet<string>>(() => new Set(['tipo', ...Object.keys(picks)]))
  const flip = (key: string) => setOpen(old => { const next = new Set(old); if (!next.delete(key)) next.add(key); return next })
  if (!facets) return failed ? <ErrorState title="Os filtros não abriram" onRetry={onRetry} /> : <LoadingState variant="stat" count={2} />

  function branch(section: Section, nodes: Node[]): ReactNode {
    return <ul className="kc-facets">{nodes.map(({ key, label, facet, children }) => {
      const id = section + key
      const on = !!facet && picks[section] === facet.query
      const shown = open.has(id)
      return <li key={key}>
        <div className="kc-facet" data-on={on}>
          {children.length > 0 && <button type="button" className="kc-twist" aria-expanded={shown} aria-label={(shown ? 'Recolher ' : 'Abrir ') + label} onClick={() => flip(id)}><Icon name="right" size={14} /></button>}
          {facet ? <button type="button" className="kc-pickone" aria-pressed={on} onClick={() => onPick(section, on ? undefined : facet.query)}><span>{label}</span><small>{fmtNumber(facet.count)}</small></button>
            : <button type="button" className="kc-pickone" onClick={() => flip(id)}><span>{label}</span></button>}
        </div>
        {shown && children.length > 0 && branch(section, children)}
      </li>
    })}</ul>
  }
  const all = sections(facets)
  const useful = SECTIONS.filter(s => all[s].length)
  return <nav className="kc-side-tree" aria-label="Filtros dos cards">
    {!useful.length && <p>Os filtros aparecem quando houver cards.</p>}
    {failed && <Button size="sm" icon="refresh" onClick={onRetry}>Atualizar contagens</Button>}
    {useful.map(section => {
      const [label, icon] = titles[section]
      const shown = open.has(section)
      return <section key={section}>
        <button type="button" className="kc-secthead" aria-expanded={shown} onClick={() => flip(section)}>
          <Icon name="right" size={14} /><Icon name={icon} size={16} /><span>{label}</span>{!shown && picks[section] && <i aria-label="com filtro ligado" />}</button>
        {shown && branch(section, all[section])}
      </section>
    })}
  </nav>
}
