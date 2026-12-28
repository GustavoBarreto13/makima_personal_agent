// Modais de receitas, freezer e compras da Maomao (spec 084, Fatia 2).
// Divulgação progressiva: o essencial aparece primeiro; sabor, textura e detalhes ficam recolhidos.
import { openExport, textFormats } from '../../media/exportStore'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Button, CancelButton, Chip, Field, Input, Modal, MoreFields, NumberInput, SegmentedControl, Select, Textarea, Toggle, confirm } from '../../design'
import { useFormDraft } from '../../lib/useFormDraft'
import { api } from '../../lib/api'
import {
  base,
  digestibilityLabels,
  fmtQty,
  importRecipeText,
  prepEnergyLabels,
  previewShopping,
  recipeCategoryLabels,
  scaleQty,
  sendShoppingToNami,
  thawLabels,
  type DigestibilityTag,
  type PrepEnergy,
  type Recipe,
  type RecipeCategory,
  type RecipeDraft,
  type RecipeIngredient,
  type ShoppingItem,
  type ThawAcceptance,
} from './maomao'

type Run = (operation: () => Promise<unknown>, message?: string, after?: () => void) => void
type BaseProps = { run: Run; close: () => void; busy: boolean }

/** Grupo rotulado de chips (mesmo padrão dos formulários do dia). */
function Group({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) {
  return (
    <div className="ds-field" role="group" aria-label={label}>
      <span className="mm-label">{label}</span>
      {children}
      {hint ? <span className="ds-hint">{hint}</span> : null}
    </div>
  )
}

const categories = Object.keys(recipeCategoryLabels) as RecipeCategory[]
const energies = Object.keys(prepEnergyLabels) as PrepEnergy[]
const tags = Object.keys(digestibilityLabels) as DigestibilityTag[]
const thaws = Object.keys(thawLabels) as ThawAcceptance[]

// ── Receita: criar, editar ou revisar rascunho importado ─────────────────────

/** Cadastro/edição de receita. Com `draft` (importação) abre para revisão, já com os detalhes à vista. */
export function RecipeFormModal({ run, close, busy, recipe, draft, onArchive }: BaseProps & { recipe?: Recipe; draft?: RecipeDraft; onArchive?: () => void }) {
  const start = recipe ?? draft
  const [name, setName] = useState(start?.name ?? '')
  const [category, setCategory] = useState<RecipeCategory>(start?.category ?? 'prato_completo')
  const [energy, setEnergy] = useState<PrepEnergy>(start?.prep_energy ?? 'rapida')
  const [tagList, setTagList] = useState<DigestibilityTag[]>(start?.digestibility_tags ?? [])
  const [safe, setSafe] = useState(start?.is_safe_food ?? false)
  const [kit, setKit] = useState(start?.is_lifesaver_kit ?? false)
  const [flavor, setFlavor] = useState(start?.flavor_pref ?? '')
  const [texture, setTexture] = useState(start?.texture_note ?? '')
  const [thaw, setThaw] = useState<ThawAcceptance>(start?.thaw_acceptance ?? 'nao_testado')
  const [sensitive, setSensitive] = useState(start?.sensitive_adaptation ?? '')
  const [servings, setServings] = useState<number>(start?.servings_base ?? 1)
  const [ingredients, setIngredients] = useState<RecipeIngredient[]>(start?.ingredients ?? [])
  const [steps, setSteps] = useState((start?.steps ?? []).join('\n'))
  // Rascunho: o que ainda não foi salvo fica no aparelho. O nome na faixa é genérico, para nada de saúde aparecer.
  const kept = useFormDraft('receita', { name, category, energy, tagList, safe, kit, flavor, texture, thaw, sensitive, servings, ingredients, steps }, (v) => {
    setName(v.name); setCategory(v.category); setEnergy(v.energy); setTagList(v.tagList); setSafe(v.safe); setKit(v.kit); setFlavor(v.flavor); setTexture(v.texture)
    setThaw(v.thaw); setSensitive(v.sensitive); setServings(v.servings); setIngredients(v.ingredients); setSteps(v.steps)
  }, { item: recipe?.id, title: () => (recipe ? 'mudanças nesta receita' : 'uma receita'), seeded: !!draft })

  const toggleTag = (t: DigestibilityTag) => setTagList((cur) => (cur.includes(t) ? cur.filter((x) => x !== t) : [...cur, t]))
  const setIngredient = (i: number, patch: Partial<RecipeIngredient>) =>
    setIngredients((cur) => cur.map((row, idx) => (idx === i ? { ...row, ...patch } : row)))

  const save = () => {
    const body = {
      name,
      category,
      prep_energy: energy,
      digestibility_tags: tagList,
      is_safe_food: safe,
      is_lifesaver_kit: kit,
      flavor_pref: flavor,
      texture_note: texture,
      thaw_acceptance: thaw,
      sensitive_adaptation: sensitive,
      servings_base: servings || 1,
      ingredients: ingredients.filter((i) => i.name.trim()),
      steps: steps.split('\n').map((s) => s.trim()).filter(Boolean),
    }
    run(kept.saving(() => (recipe ? api.patch(`${base}/recipes/${recipe.id}`, body) : api.post(`${base}/recipes`, body))), 'Receita guardada')
  }

  return (
    <Modal
      title={recipe ? 'Editar receita' : draft ? 'Revisar receita importada' : 'Nova receita'}
      onClose={close}
      size="lg"
      draft={kept}
      footer={
        <>
          {recipe && onArchive ? (
            <Button variant="ghost" icon="archive" disabled={busy} onClick={onArchive}>
              Arquivar
            </Button>
          ) : null}
          <CancelButton draft={kept} onClose={close} disabled={busy} />
          <Button variant="primary" disabled={busy || !name.trim()} onClick={save}>
            Salvar
          </Button>
        </>
      }
    >
      <div className="mm-stack">
        {draft ? <p className="mm-soft mm-note">Lido do texto colado. Sabor, textura e digestibilidade ficam com você: revise e complete.</p> : null}
        <Field label="Nome">{(c) => <Input {...c} value={name} onChange={(e) => setName(e.target.value)} placeholder="Ex.: Carne de panela com cenoura" autoFocus />}</Field>
        <Group label="Categoria">
          <div className="mm-chips">
            {categories.map((c) => (
              <Chip key={c} on={category === c} onClick={() => setCategory(c)}>
                {recipeCategoryLabels[c]}
              </Chip>
            ))}
          </div>
        </Group>
        <Group label="Esforço de preparo">
          <SegmentedControl<PrepEnergy> label="Esforço de preparo" value={energy} options={energies.map((e) => ({ value: e, label: prepEnergyLabels[e] }))} onChange={setEnergy} />
        </Group>
        <Group label="Digestibilidade">
          <div className="mm-chips">
            {tags.map((t) => (
              <Chip key={t} on={tagList.includes(t)} onClick={() => toggleTag(t)}>
                {digestibilityLabels[t]}
              </Chip>
            ))}
          </div>
        </Group>
        <Group label="Marcações">
          <div className="mm-chips">
            <Chip on={safe} icon="heart" onClick={() => setSafe(!safe)}>
              Comida Segura
            </Chip>
            <Chip on={kit} icon="pill" onClick={() => setKit(!kit)}>
              Kit Salva-Vidas
            </Chip>
          </div>
        </Group>

        {/* Ao editar, abre se a receita já tem ingredientes ou passos: nada preenchido fica escondido. */}
        <MoreFields filled={!!draft || !!flavor || !!texture || !!sensitive || !!steps || ingredients.length > 0} label="Sabor, textura, ingredientes e passos">
            <Field label="Sabor (retorno da nutri)">{(c) => <Input {...c} value={flavor} onChange={(e) => setFlavor(e.target.value)} placeholder="Ex.: gosto de ervas, sem pimenta" />}</Field>
            <Field label="Textura">{(c) => <Input {...c} value={texture} onChange={(e) => setTexture(e.target.value)} placeholder="Ex.: bem macia, desmancha" />}</Field>
            <Group label="Depois de descongelar">
              <div className="mm-chips">
                {thaws.map((t) => (
                  <Chip key={t} on={thaw === t} onClick={() => setThaw(t)}>
                    {thawLabels[t]}
                  </Chip>
                ))}
              </div>
            </Group>
            <Field label="Nota para o Modo Sensível" hint="Como adaptar nos dias de intestino sensível.">
              {(c) => <Textarea {...c} rows={2} value={sensitive} onChange={(e) => setSensitive(e.target.value)} />}
            </Field>
            <Field label="Rende quantas porções?">
              {(c) => <NumberInput {...c} min={0.5} max={100} step={0.5} value={servings} onChange={(e) => setServings(Number(e.target.value))} />}
            </Field>
            <Group label="Ingredientes">
              {ingredients.map((ing, i) => (
                <div key={i} className="mm-ing">
                  <Input aria-label={`Ingrediente ${i + 1}`} value={ing.name} placeholder="Ingrediente" onChange={(e) => setIngredient(i, { name: e.target.value })} />
                  <NumberInput aria-label={`Quantidade ${i + 1}`} min={0} step="any" value={ing.qty ?? ''} placeholder="Qtd" onChange={(e) => setIngredient(i, { qty: e.target.value === '' ? null : Number(e.target.value) })} />
                  <Input aria-label={`Unidade ${i + 1}`} value={ing.unit} placeholder="Unidade" onChange={(e) => setIngredient(i, { unit: e.target.value })} />
                  <Button size="sm" variant="ghost" icon="close" aria-label={`Tirar ingrediente ${i + 1}`} onClick={() => setIngredients((cur) => cur.filter((_, idx) => idx !== i))} />
                </div>
              ))}
              <div>
                <Button size="sm" variant="ghost" icon="add" onClick={() => setIngredients((cur) => [...cur, { name: '', qty: null, unit: '' }])}>
                  Ingrediente
                </Button>
              </div>
            </Group>
            <Field label="Passos" hint="Um passo por linha.">{(c) => <Textarea {...c} rows={5} value={steps} onChange={(e) => setSteps(e.target.value)} />}</Field>
        </MoreFields>
      </div>
    </Modal>
  )
}

/** Confirma (com o diálogo do design) e arquiva a receita; o histórico das refeições continua. */
export async function askArchive(name: string): Promise<boolean> {
  return confirm({ title: `Arquivar "${name}"?`, body: 'Ela sai da lista, mas o histórico das refeições continua.', confirmLabel: 'Arquivar' })
}

// ── Importar receita por texto ───────────────────────────────────────────────

/** Cola o texto da receita; a IA devolve um rascunho que abre para revisão (nada é salvo antes). */
export function RecipeImportModal({ run, close, busy, onDraft }: BaseProps & { onDraft: (draft: RecipeDraft) => void }) {
  const [text, setText] = useState('')
  const draft = useRef<RecipeDraft | undefined>(undefined)
  // Rascunho: o que ainda não foi salvo fica no aparelho. O nome na faixa é genérico, para nada de saúde aparecer.
  const kept = useFormDraft('receita-colada', text, setText, { title: () => 'uma receita colada' })
  const isLink = /^\s*https?:\/\//i.test(text)
  return (
    <Modal
      title="Importar receita"
      onClose={close}
      draft={kept}
      footer={
        <Button
          variant="primary"
          icon="sparkles"
          disabled={busy || !text.trim() || isLink}
          onClick={() =>
            run(
              kept.saving(async () => {
                draft.current = (await importRecipeText(text)).draft_recipe
              }),
              'Rascunho pronto para revisar',
              () => draft.current && onDraft(draft.current),
            )
          }
        >
          Ler receita
        </Button>
      }
    >
      <div className="mm-stack">
        <p className="mm-soft">Cole o texto da receita (ingredientes e modo de preparo). Você revisa tudo antes de salvar.</p>
        <Field label="Texto da receita" error={isLink ? 'Ainda não abro links: cole o texto da receita aqui.' : undefined}>
          {(c) => <Textarea {...c} rows={10} value={text} onChange={(e) => setText(e.target.value)} autoFocus />}
        </Field>
      </div>
    </Modal>
  )
}

// ── Modo Cozinha ─────────────────────────────────────────────────────────────

const scales = [0.5, 1, 2, 4] as const
/** "1 porção" no singular; "N porções" nos demais casos. */
const servingsText = (n: number) => `${fmtQty(n)} ${n === 1 ? 'porção' : 'porções'}`

/** Receita para seguir passo a passo: escala 0,5x–4x e caixinhas para marcar o que já fez. */
export function CookingModeModal({ recipe, close }: { recipe: Recipe; close: () => void }) {
  const [scale, setScale] = useState<number>(1)
  const [done, setDone] = useState<Set<string>>(new Set())
  const flip = (key: string) =>
    setDone((cur) => {
      const next = new Set(cur)
      if (!next.delete(key)) next.add(key)
      return next
    })
  const label = (i: RecipeIngredient) => {
    const qty = scaleQty(i.qty, scale)
    return [qty === null ? '' : fmtQty(qty), i.unit, i.name].filter(Boolean).join(' ')
  }
  /** A receita em texto, na escala escolhida. */
  const sheet = () => [
    `# ${recipe.name}`, `Rende cerca de ${servingsText(Math.round(recipe.servings_base * scale * 10) / 10)}.`,
    `## Ingredientes\n\n${recipe.ingredients.map((i) => `- ${label(i)}`).join('\n')}`,
    `## Passo a passo\n\n${recipe.steps.map((s, i) => `${i + 1}. ${s}`).join('\n')}`,
    recipe.sensitive_adaptation ? `**Modo Sensível:** ${recipe.sensitive_adaptation}` : '',
  ].filter(Boolean).join('\n\n') + '\n'
  return (
    <Modal title={`Modo Cozinha · ${recipe.name}`} onClose={close} size="lg"
      footer={<Button icon="download" onClick={() => openExport({ title: recipe.name, sensitive: 'saúde', formats: textFormats(recipe.name, sheet) })}>Exportar</Button>}>
      <div className="mm-stack mm-cook">
        <Group label="Quanto fazer?" hint={`Rende cerca de ${servingsText(Math.round(recipe.servings_base * scale * 10) / 10)}.`}>
          <SegmentedControl
            label="Escala da receita"
            value={String(scale)}
            options={scales.map((s) => ({ value: String(s), label: `${fmtQty(s)}x` }))}
            onChange={(v) => setScale(Number(v))}
          />
        </Group>
        {recipe.sensitive_adaptation ? (
          <p className="mm-note">
            <strong>Modo Sensível:</strong> {recipe.sensitive_adaptation}
          </p>
        ) : null}
        <Group label="Ingredientes">
          {recipe.ingredients.length === 0 ? <p className="mm-soft">Sem ingredientes cadastrados.</p> : null}
          {recipe.ingredients.map((i, idx) => (
            <label key={idx} className="mm-check">
              <input type="checkbox" checked={done.has(`i${idx}`)} onChange={() => flip(`i${idx}`)} />
              <span>{label(i)}</span>
            </label>
          ))}
        </Group>
        <Group label="Passo a passo">
          {recipe.steps.length === 0 ? <p className="mm-soft">Sem passos cadastrados.</p> : null}
          {recipe.steps.map((s, idx) => (
            <label key={idx} className="mm-check">
              <input type="checkbox" checked={done.has(`s${idx}`)} onChange={() => flip(`s${idx}`)} />
              <span>
                {idx + 1}. {s}
              </span>
            </label>
          ))}
        </Group>
      </div>
    </Modal>
  )
}

// ── Congelar porções ─────────────────────────────────────────────────────────

/** Guardar um lote novo no freezer: receita, quantas porções e (opcional) o limite do aviso suave. */
export function FreezerAddModal({ run, close, busy, recipes, recipeId, status, onRetry }: BaseProps & { recipes: Recipe[]; recipeId?: number; status: 'loading' | 'ok' | 'error'; onRetry: () => void }) {
  const [id, setId] = useState<number | ''>(recipeId ?? '')
  const [portions, setPortions] = useState<number>(4)
  const [threshold, setThreshold] = useState<number>(2)
  const [more, setMore] = useState(false)
  return (
    <Modal
      title="Congelar porções"
      onClose={close}
      footer={
        <Button
          variant="primary"
          disabled={busy || id === '' || portions < 1}
          onClick={() => run(() => api.post(`${base}/freezer`, { recipe_id: id, portions_available: portions, low_threshold: threshold }), 'Freezer atualizado')}
        >
          Guardar
        </Button>
      }
    >
      <div className="mm-stack">
        {status === 'loading' && <p className="mm-soft">Buscando suas receitas…</p>}
        {status === 'error' && (
          <div className="mm-note mm-restock" role="alert">
            <span>Não consegui carregar as receitas agora.</span>
            <Button size="sm" icon="refresh" onClick={onRetry}>
              Tentar de novo
            </Button>
          </div>
        )}
        {status === 'ok' && recipes.length === 0 && <p className="mm-note">Ainda não há receitas. Cadastre uma ou carregue a base da nutri na aba Receitas.</p>}
        <Field label="O que você congelou?">
          {(c) => (
            <Select {...c} value={id} onChange={(e) => setId(e.target.value === '' ? '' : Number(e.target.value))}>
              <option value="">Escolha uma receita</option>
              {recipes.map((r) => (
                <option key={r.id} value={r.id}>
                  {r.name}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Quantas porções ou cubos?">
          {(c) => <NumberInput {...c} min={1} max={500} value={portions} onChange={(e) => setPortions(Number(e.target.value))} />}
        </Field>
        <Button variant="ghost" size="sm" iconRight={more ? 'up' : 'down'} onClick={() => setMore(!more)}>
          {more ? 'Menos' : 'Aviso suave de reposição (opcional)'}
        </Button>
        {more && (
          <Field label="Avisar quando restar até" hint="Só para Comidas Seguras. É um lembrete gentil, sem cobrança.">
            {(c) => <NumberInput {...c} min={0} max={50} value={threshold} onChange={(e) => setThreshold(Number(e.target.value))} />}
          </Field>
        )}
      </div>
    </Modal>
  )
}

// ── Lista de compras → Nami ──────────────────────────────────────────────────

const windows = [3, 7, 14] as const

/** Dia "AAAA-MM-DD" mais `n` dias, em dia local (sem Date em UTC). */
function addDays(iso: string, n: number): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Intl.DateTimeFormat('sv-SE').format(new Date(y, m - 1, d + n))
}

/** Prévia consolidada: escolha o período, desmarque o que já tem em casa e envie para a lista "Mercado" da Nami. */
export function ShoppingPreviewModal({ run, close, busy, day, recipeIds }: BaseProps & { day: string; recipeIds?: number[] }) {
  const [span, setSpan] = useState<number>(7)
  const [kit, setKit] = useState(false)
  const [items, setItems] = useState<ShoppingItem[] | null>(null)
  const [failed, setFailed] = useState(false)
  // "Já tenho em casa": itens desmarcados não vão para a Nami.
  const [have, setHave] = useState<Set<string>>(new Set())
  const [tries, setTries] = useState(0)
  // O contrato mínimo do preview só garante name, qty e source_recipes: unit e line podem faltar.
  const key = (i: ShoppingItem) => `${i.name.toLowerCase()}|${(i.unit ?? '').toLowerCase()}`
  const label = ({ name, qty, unit, line }: ShoppingItem) => {
    if (qty == null) return line || [name, unit].filter(Boolean).join(' ')
    const grams = unit === 'kg' && qty < 1
    const amount = grams ? qty * 1000 : qty
    return [name, fmtQty(Math.round(amount * 100) / 100), grams ? 'g' : unit].filter(Boolean).join(' ')
  }

  useEffect(() => {
    let live = true
    setItems(null)
    setFailed(false)
    previewShopping({
      start_date: day,
      end_date: addDays(day, span - 1),
      include_lifesaver_kit: kit,
      recipe_ids: recipeIds,
      // Reposição de Comida Segura: só as receitas pedidas, sem puxar o planejamento todo.
      include_planned: !recipeIds?.length,
    })
      .then((r) => live && setItems(r.items))
      .catch(() => live && setFailed(true))
    return () => {
      live = false
    }
  }, [day, span, kit, recipeIds, tries])

  const toSend = (items ?? []).filter((i) => !have.has(key(i)))
  return (
    <Modal
      title="Lista de compras"
      onClose={close}
      size="lg"
      footer={
        <Button
          variant="primary"
          icon="cart"
          disabled={busy || toSend.length === 0}
          onClick={() => run(() => sendShoppingToNami(toSend.map(({ name, qty, unit }) => ({ name, qty: qty ?? null, unit: unit ?? '' }))), 'Enviado para a Nami')}
        >
          Enviar para a Nami{toSend.length ? ` (${toSend.length})` : ''}
        </Button>
      }
    >
      <div className="mm-stack">
        {!recipeIds?.length && (
          <Group label="Período das refeições planejadas">
            <SegmentedControl
              label="Período"
              value={String(span)}
              options={windows.map((w) => ({ value: String(w), label: `${w} dias` }))}
              onChange={(v) => setSpan(Number(v))}
            />
          </Group>
        )}
        <div className="mm-chips">
          <Toggle checked={kit} onChange={setKit} label="Incluir Kit Salva-Vidas" />
          <span className="mm-soft">Incluir Kit Salva-Vidas</span>
        </div>
        {failed ? (
          <div className="mm-note mm-restock" role="alert">
            <span>Não consegui montar a lista agora.</span>
            <Button size="sm" icon="refresh" onClick={() => setTries((n) => n + 1)}>
              Tentar de novo
            </Button>
          </div>
        ) : null}
        {items === null && !failed ? <p className="mm-soft">Montando a lista…</p> : null}
        {items && items.length === 0 ? (
          <p className="mm-note">Nada para comprar por enquanto. Planeje refeições com receitas ou inclua o Kit Salva-Vidas.</p>
        ) : null}
        {items && items.length > 0 && (
          <Group label="Já tenho em casa" hint="Marque o que você já tem: esses itens ficam riscados e não vão para a Nami.">
            {items.map((i) => (
              <label key={key(i)} className="mm-check">
                <input
                  type="checkbox"
                  checked={have.has(key(i))}
                  onChange={() =>
                    setHave((cur) => {
                      const next = new Set(cur)
                      if (!next.delete(key(i))) next.add(key(i))
                      return next
                    })
                  }
                />
                <span>
                  {label(i)}
                  <span className="mm-soft"> · {(i.source_recipes ?? []).join(', ')}</span>
                </span>
              </label>
            ))}
          </Group>
        )}
      </div>
    </Modal>
  )
}
