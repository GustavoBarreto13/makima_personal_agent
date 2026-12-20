// Aba "Receitas" da Maomao (spec 084, Fatia 2): freezer com ajuste de 1 toque e catálogo de receitas.
// Tom: aviso de reposição é um convite gentil (nunca cobrança, nunca vermelho); poucas escolhas por vez.
import { useEffect, useState } from 'react'
import { Button, Chip, EmptyState, ErrorState, Field, Icon, Input, LoadingState, SectionHeader, SegmentedControl, Tag } from '../../design'
import { useLoad } from '../makima/lib'
import {
  adjustFreezer,
  digestibilityLabels,
  getFreezer,
  getRecipes,
  pluralize,
  portionsByRecipe,
  prepEnergyLabels,
  recipeCategoryLabels,
  seedNutritionistBase,
  thawLabels,
  type FreezerItem,
  type LowSafeAlert,
  type Recipe,
  type RecipeCategory,
} from './maomao'
import type { Actions } from './MaomaoShell'

type Tab = 'freezer' | 'receitas'
const categories = Object.keys(recipeCategoryLabels) as RecipeCategory[]
const noAccents = (s: string) => s.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()

/** Aviso suave de Comida Segura acabando, com atalho para repor pela Nami. */
export function RestockNote({ alerts, open }: { alerts: LowSafeAlert[]; open: Actions['open'] }) {
  const [all, setAll] = useState(false)
  if (!alerts.length) return null
  const shown = all ? alerts : alerts.slice(0, 2)
  const extra = alerts.length - shown.length
  return (
    <div className="mm-note mm-restock" role="status">
      <span>{shown.map((a) => a.message).join(' ')}</span>
      <span className="mm-chips">
        {extra > 0 && (
          <Button size="sm" variant="ghost" iconRight="down" onClick={() => setAll(true)}>
            +{extra} {extra === 1 ? 'outra' : 'outras'}
          </Button>
        )}
        <Button size="sm" icon="cart" onClick={() => open({ kind: 'shopping', recipeIds: alerts.map((a) => a.recipe_id) })}>
          Repor na Nami
        </Button>
      </span>
    </div>
  )
}

function FreezerTab({ items, alerts, recipes, open, run }: { items: FreezerItem[]; alerts: LowSafeAlert[]; recipes: Recipe[]; open: Actions['open']; run: Actions['run'] }) {
  const [showEmpty, setShowEmpty] = useState(false)
  const shown = items.filter((i) => showEmpty || i.portions_available > 0)
  const hidden = items.length - items.filter((i) => i.portions_available > 0).length

  if (recipes.length === 0) {
    return (
      <EmptyState
        icon="food"
        title="Vamos começar pela base da nutri"
        hint="Carrego as marmitas modulares (carboidratos, proteínas, legumes) e as opções de Resgate de Apetite Zero. Dá para editar tudo depois."
        action={
          <Button variant="primary" icon="download" onClick={() => run(() => seedNutritionistBase(), 'Base carregada', () => undefined)}>
            Carregar base da nutri
          </Button>
        }
      />
    )
  }
  // Resumo gentil por papel modular: quantas porções há de cada, para montar a marmita sem abrir lista nenhuma.
  const roles: { cat: RecipeCategory; label: string }[] = [
    { cat: 'carboidrato', label: 'Carboidratos' },
    { cat: 'proteina', label: 'Proteínas' },
    { cat: 'legume_complemento', label: 'Legumes' },
  ]
  const totalOf = (cat: RecipeCategory) => items.filter((i) => i.category === cat).reduce((n, i) => n + i.portions_available, 0)
  return (
    <>
      <RestockNote alerts={alerts} open={open} />
      <div className="mm-summary" role="group" aria-label="Porções disponíveis">
        <div className="mm-kpis">
          {roles.map((r) => {
            const total = totalOf(r.cat)
            return (
              <div key={r.cat} className="ds-kpi ds-card">
                <span className="ds-mono">{r.label}</span>
                <span className="ds-v">
                  {total} <small>{pluralize(total, 'porção', 'porções')}</small>
                </span>
              </div>
            )
          })}
        </div>
        <Button variant="primary" icon="dining" onClick={() => open({ kind: 'meal', block: 'almoco', freezer: true })}>
          Montar marmita no dia
        </Button>
      </div>
      {shown.length === 0 ? (
        <EmptyState
          icon="archive"
          title="O freezer está vazio por enquanto"
          hint="Quando congelar porções, elas aparecem aqui e dão para montar o prato em 2 toques."
          action={<Button variant="primary" icon="add" onClick={() => open({ kind: 'freezer-add' })}>Congelar primeira porção</Button>}
        />
      ) : (
        categories.map((cat) => {
          const rows = shown.filter((i) => i.category === cat)
          if (!rows.length) return null
          return (
            <section key={cat}>
              <SectionHeader title={recipeCategoryLabels[cat]} />
              {rows.map((i) => (
                <div key={i.id} className="mm-row">
                  <div className="mm-row-body">
                    <strong>{i.name}</strong>
                    <span className="mm-soft">
                      {[i.thaw_acceptance ? thawLabels[i.thaw_acceptance] : '', `feito em ${i.prepared_at.split('-').reverse().slice(0, 2).join('/')}`].filter(Boolean).join(' · ')}
                    </span>
                  </div>
                  <div className="mm-stepper">
                    <Button size="sm" icon="minus" aria-label={`Tirar uma porção de ${i.name}`} disabled={i.portions_available === 0} onClick={() => run(() => adjustFreezer(i.id, -1), 'Anotado', () => undefined)} />
                    <span className="mm-count" aria-label={`${i.portions_available} ${pluralize(i.portions_available, 'porção', 'porções')}`}>
                      {i.portions_available}x
                    </span>
                    <Button size="sm" icon="add" aria-label={`Somar uma porção de ${i.name}`} onClick={() => run(() => adjustFreezer(i.id, 1), 'Anotado', () => undefined)} />
                  </div>
                </div>
              ))}
            </section>
          )
        })
      )}
      <div className="mm-chips">
        {/* Freezer vazio já tem o convite "Congelar primeira porção": um CTA só. */}
        {shown.length > 0 && (
          <Button icon="add" onClick={() => open({ kind: 'freezer-add' })}>
            Congelar porções
          </Button>
        )}
        {hidden > 0 && (
          <Chip on={showEmpty} onClick={() => setShowEmpty(!showEmpty)}>
            Mostrar o que acabou ({hidden})
          </Chip>
        )}
      </div>
    </>
  )
}

/** Cartão de uma receita: o essencial à vista e as 3 ações (Modo Cozinha, freezer, editar). */
function RecipeCard({ recipe, portions, open }: { recipe: Recipe; portions: number; open: Actions['open'] }) {
  return (
    <article className="mm-recipe">
      <div className="mm-row-body">
        <strong>{recipe.name}</strong>
        <span className="mm-tags">
          <Tag>
            <Icon name="timer" size={12} /> {prepEnergyLabels[recipe.prep_energy]}
          </Tag>
          {recipe.digestibility_tags.map((t) => (
            <Tag key={t}>{digestibilityLabels[t]}</Tag>
          ))}
          {recipe.is_safe_food ? <Tag pr>Comida segura</Tag> : null}
        </span>
        <span className="mm-soft">
          {[recipe.thaw_acceptance ? thawLabels[recipe.thaw_acceptance] : '', portions > 0 ? `${portions}x no freezer` : ''].filter(Boolean).join(' · ')}
        </span>
      </div>
      <div className="mm-chips">
        <Button size="sm" icon="timer" onClick={() => open({ kind: 'cook', recipe })}>
          Modo Cozinha
        </Button>
        <Button size="sm" variant="ghost" icon="add" onClick={() => open({ kind: 'freezer-add', recipeId: recipe.id })}>
          Freezer
        </Button>
        <Button size="sm" variant="ghost" icon="edit" onClick={() => open({ kind: 'recipe', recipe })}>
          Editar
        </Button>
      </div>
    </article>
  )
}

function RecipesTab({ recipes, portions, open }: { recipes: Recipe[]; portions: Map<number, number>; open: Actions['open'] }) {
  const [query, setQuery] = useState('')
  const [category, setCategory] = useState<RecipeCategory | ''>('')
  const [safeOnly, setSafeOnly] = useState(false)
  const filtered = recipes.filter(
    (r) => (!category || r.category === category) && (!safeOnly || r.is_safe_food) && (!query.trim() || noAccents(r.name).includes(noAccents(query.trim()))),
  )
  const rescue = filtered.filter((r) => r.category === 'resgate')
  const rest = filtered.filter((r) => r.category !== 'resgate')
  return (
    <>
      <Field label="Buscar receita">{(c) => <Input {...c} type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Ex.: arroz, frango" />}</Field>
      <div className="mm-chips" role="group" aria-label="Filtros">
        <Chip on={category === ''} onClick={() => setCategory('')}>
          Todas
        </Chip>
        {categories.map((c) => (
          <Chip key={c} on={category === c} onClick={() => setCategory(category === c ? '' : c)}>
            {recipeCategoryLabels[c]}
          </Chip>
        ))}
        <Chip on={safeOnly} icon="heart" onClick={() => setSafeOnly(!safeOnly)}>
          Só seguras
        </Chip>
      </div>
      {filtered.length === 0 && (
        <EmptyState icon="search" title="Nenhuma receita por aqui" hint="Tire um filtro ou cadastre uma receita nova." action={<Button onClick={() => open({ kind: 'recipe' })}>Nova receita</Button>} />
      )}
      {rescue.length > 0 && (
        <section className="mm-shelf">
          <SectionHeader title="Resgate de Apetite Zero" />
          <p className="mm-soft">Para quando o apetite some: pouco esforço, macio e morno. Qualquer quantidade já cuida.</p>
          {rescue.map((r) => (
            <RecipeCard key={r.id} recipe={r} portions={portions.get(r.id) ?? 0} open={open} />
          ))}
        </section>
      )}
      {categories
        .filter((c) => c !== 'resgate')
        .map((cat) => {
          const rows = rest.filter((r) => r.category === cat)
          if (!rows.length) return null
          return (
            <section key={cat}>
              <SectionHeader title={recipeCategoryLabels[cat]} />
              {rows.map((r) => (
                <RecipeCard key={r.id} recipe={r} portions={portions.get(r.id) ?? 0} open={open} />
              ))}
            </section>
          )
        })}
    </>
  )
}

export function RecipesFreezerView({ open, run, rev }: Actions & { rev: number }) {
  const [tab, setTab] = useState<Tab>('freezer')
  const { state, retry, refresh } = useLoad(() => Promise.all([getRecipes(), getFreezer()]))
  // Depois de qualquer gravação o shell sobe `rev`: recarrega sem piscar a tela.
  useEffect(() => {
    if (rev > 0) refresh()
  }, [rev, refresh])
  if (state.status === 'error') return <ErrorState onRetry={retry} />
  if (state.status === 'loading') return <LoadingState variant="row" />
  const [{ recipes }, { items, low_safe_alerts: alerts = [] }] = state.data
  return (
    <>
      <div className="mm-bar">
        <SegmentedControl<Tab>
          label="Freezer ou receitas"
          value={tab}
          options={[
            { value: 'freezer', label: 'Freezer' },
            { value: 'receitas', label: 'Receitas' },
          ]}
          onChange={setTab}
        />
        <div className="mm-chips">
          <Button size="sm" icon="add" onClick={() => open({ kind: 'recipe' })}>
            Nova receita
          </Button>
          <Button size="sm" variant="ghost" icon="sparkles" onClick={() => open({ kind: 'import-recipe' })}>
            Importar texto
          </Button>
          <Button size="sm" variant="ghost" icon="cart" onClick={() => open({ kind: 'shopping' })}>
            Lista na Nami
          </Button>
        </div>
      </div>
      {tab === 'freezer' ? (
        <FreezerTab items={items} alerts={alerts} recipes={recipes} open={open} run={run} />
      ) : recipes.length === 0 ? (
        <FreezerTab items={items} alerts={alerts} recipes={recipes} open={open} run={run} />
      ) : (
        <RecipesTab recipes={recipes} portions={portionsByRecipe(items)} open={open} />
      )}
    </>
  )
}
