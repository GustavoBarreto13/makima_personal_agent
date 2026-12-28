// Shell da Maomao (spec 084): AppShell padrão com "Hoje" e "Diário". Todo registro abre um formulário curto.
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { AppShell, useShellRoute, Page, SegmentedControl, SettingRow, toast, usePrefs, type NavGroup } from '../../design'
import { getAgent } from '../../design/core/agents'
import { carried } from '../../incoming/carry'
import { useDocumentTitle } from '../../hooks/useDocumentTitle'
import { AGENT_TABS } from '../../lib/agentTabs'
import { ScreenBoundary } from '../akane/components/ScreenBoundary'
import { BottleForm, HydrationForm, MealForm, SupplementForm, SymptomForm, WeightForm } from './Forms'
import { DiaryView } from './DiaryView'
import { TodayView } from './TodayView'
import { StatsView } from './StatsView'
import { ConsultationReportModal, DifficultMealModal, ExperimentCreateModal, ExperimentReviewModal } from './SupportModals'
import { RecipesFreezerView } from './RecipesFreezerView'
import { askArchive, CookingModeModal, FreezerAddModal, RecipeFormModal, RecipeImportModal, ShoppingPreviewModal } from './RecipesModals'
import { api } from '../../lib/api'
import { base, getRecipes, today, type Block, type Bottle, type Experiment, type Meal, type Recipe, type RecipeDraft, type Supplement } from './maomao'
import './maomao.css'

const nav: NavGroup[] = [
  {
    label: 'Cuidado',
    items: [
      { id: 'hoje', label: 'Hoje', icon: 'home', key: 'h' },
      { id: 'diario', label: 'Diário', icon: 'camera', key: 'd' },
      { id: 'receitas', label: 'Receitas', icon: 'food', key: 'r' },
      { id: 'padroes', label: 'Padrões', icon: 'stats', key: 'p' },
    ],
  },
]
const agent = getAgent('maomao')

type Dialog =
  | { kind: 'meal'; block: Block; planning?: boolean; meal?: Meal; freezer?: boolean }
  | { kind: 'supplement'; supplement?: Supplement }
  | { kind: 'bottle'; bottle?: Bottle }
  | { kind: 'symptom' | 'weight' | 'hydration' | 'import-recipe' | 'difficult-meal' | 'experiment-create' | 'report' }
  | { kind: 'experiment-review'; experiment: Experiment }
  | { kind: 'recipe'; recipe?: Recipe; draft?: RecipeDraft }
  | { kind: 'cook'; recipe: Recipe }
  | { kind: 'freezer-add'; recipeId?: number }
  | { kind: 'shopping'; recipeIds?: number[] }
export type Actions = {
  open: (dialog: Dialog) => void
  run: (operation: () => Promise<unknown>, message?: string, after?: () => void, makeUndo?: (result: unknown) => (() => Promise<unknown>) | undefined) => void
}

export function MaomaoShell() {
  const navigate = useNavigate()
  const { sub: part, goto } = useShellRoute('/maomao')
  const view = nav.flatMap((g) => g.items).some((i) => i.id === part) ? part : 'hoje'
  const go = (path: string) => goto(path)
  const [prefs, setPrefs] = usePrefs('maomao', { art: 'herbario' })
  useDocumentTitle('Maomao · Nutrição', AGENT_TABS.maomao.icon)
  const [dialog, open] = useState<Dialog>()
  // Veio uma refeição do "Compartilhar" ou do Registrar: o formulário já abre, e ele mesmo pega o conteúdo.
  const { search } = useLocation()
  useEffect(() => { if (carried('meal')) open({ kind: 'meal', block: 'pequena_dose' }) }, [search])
  const [rev, refresh] = useState(0)
  const [busy, setBusy] = useState(false)
  const lock = useRef(false)
  // Dia ativo da tela Hoje: começa em hoje e muda ao tocar na faixa da semana (planejar amanhã e a semana toda).
  const [day, setDay] = useState(today)
  const close = () => open(undefined)
  // Receitas para o seletor do freezer (carregadas só quando o modal de congelar abre).
  const [recipes, setRecipes] = useState<Recipe[]>([])
  const wantsRecipes = dialog?.kind === 'freezer-add'
  const [recipesStatus, setRecipesStatus] = useState<'loading' | 'ok' | 'error'>('loading')
  const [recipeTries, setRecipeTries] = useState(0)
  useEffect(() => {
    if (!wantsRecipes) return
    setRecipesStatus('loading')
    getRecipes()
      .then((r) => {
        setRecipes(r.recipes)
        setRecipesStatus('ok')
      })
      .catch(() => setRecipesStatus('error'))
  }, [wantsRecipes, recipeTries])

  // Roda uma gravação: trava toque duplo, mostra aviso gentil, recarrega a tela e fecha o formulário.
  const run: Actions['run'] = (operation, message = 'Salvo', after = close, makeUndo) => {
    if (lock.current) return
    lock.current = true
    setBusy(true)
    void operation()
      .then((result) => {
        refresh((r) => r + 1)
        after()
        const reverse = makeUndo?.(result)
        const undo = () => {
          if (!reverse) return
          if (lock.current) {
            toast('Ainda estou salvando. Tente desfazer em um instante.', { tone: 'info', undo })
            return
          }
          run(reverse, 'Desfeito', () => undefined)
        }
        toast(message, { tone: 'success', undo: reverse ? undo : undefined })
      })
      .catch((e) => toast(e instanceof Error ? e.message : 'Não foi possível salvar agora.', { tone: 'error' }))
      .finally(() => {
        lock.current = false
        setBusy(false)
      })
  }
  const actions: Actions = { open, run }
  const mealDay = view === 'hoje' || view === 'receitas' ? day : today()
  const mealLabel = mealDay > today() ? 'Planejar refeição' : 'Registrar refeição'
  const form = { run, close, busy, day: view === 'hoje' ? day : today() }
  return (
    <AppShell
      agent={{ id: agent.id, name: agent.name, subtitle: 'Nutrição', portrait: agent.portrait }}
      nav={nav}
      active={view}
      onNavigate={go}
      mobileTabs={['hoje', 'diario', 'receitas', 'padroes']}
      primary={{ label: mealLabel, icon: 'add', key: 'n', onClick: () => open({ kind: 'meal', block: 'almoco' }) }}
      title={nav.flatMap((g) => g.items).find((i) => i.id === view)!.label}
      onGoAgent={(to) => navigate(to)}
      artValue={prefs.art}
      art={{
        value: prefs.art,
        options: [
          { value: 'herbario', label: 'Herbário' },
          { value: 'default', label: 'Padrão' },
        ],
        onChange: (art) => setPrefs({ art }),
      }}
      commands={[
        { id: 'maomao.difficult', label: 'Tá difícil comer agora', icon: 'heart', run: () => open({ kind: 'difficult-meal' }) },
        { id: 'maomao.experiment', label: 'Novo experimento da semana', icon: 'sparkles', run: () => open({ kind: 'experiment-create' }) },
        { id: 'maomao.report', label: 'Relatório de consulta', icon: 'page', run: () => open({ kind: 'report' }) },
        { id: 'maomao.meal', label: mealLabel, icon: 'dining', run: () => open({ kind: 'meal', block: 'almoco' }) },
        { id: 'maomao.symptom', label: 'Registrar sintoma', icon: 'pulse', run: () => open({ kind: 'symptom' }) },
        { id: 'maomao.weight', label: 'Anotar peso', icon: 'weight', run: () => open({ kind: 'weight' }) },
        { id: 'maomao.recipe', label: 'Nova receita', icon: 'food', run: () => open({ kind: 'recipe' }) },
        { id: 'maomao.import', label: 'Importar receita do texto', icon: 'sparkles', run: () => open({ kind: 'import-recipe' }) },
        { id: 'maomao.freezer', label: 'Congelar porções', icon: 'archive', run: () => open({ kind: 'freezer-add' }) },
        { id: 'maomao.shopping', label: 'Lista de compras na Nami', icon: 'cart', run: () => open({ kind: 'shopping' }) },
      ]}
      preferences={
        <SettingRow title="Visual">
          <SegmentedControl
            label="Estilo de arte"
            value={prefs.art}
            options={[
              { value: 'herbario', label: 'Herbário' },
              { value: 'default', label: 'Padrão' },
            ]}
            onChange={(art) => setPrefs({ art })}
          />
        </SettingRow>
      }
    >
      <ScreenBoundary resetKey={part} onHome={() => go('hoje')}>
        <Page className="mm-page" key={part}>
          {view === 'diario' ? (
            <DiaryView {...actions} rev={rev} />
          ) : view === 'receitas' ? (
            <RecipesFreezerView {...actions} rev={rev} />
          ) : view === 'padroes' ? (
            <StatsView {...actions} rev={rev} />
          ) : (
            <TodayView {...actions} day={day} setDay={setDay} rev={rev} />
          )}
        </Page>
      </ScreenBoundary>
      {dialog?.kind === 'meal' && <MealForm {...form} day={dialog.meal?.day ?? mealDay} block={dialog.block} planning={dialog.planning} meal={dialog.meal} openFreezer={dialog.freezer} />}
      {dialog?.kind === 'symptom' && <SymptomForm {...form} />}
      {dialog?.kind === 'supplement' && <SupplementForm {...form} supplement={dialog.supplement} />}
      {dialog?.kind === 'bottle' && <BottleForm {...form} bottle={dialog.bottle} />}
      {dialog?.kind === 'hydration' && <HydrationForm {...form} />}
      {dialog?.kind === 'weight' && <WeightForm {...form} />}
      {dialog?.kind === 'recipe' && (
        <RecipeFormModal
          {...form}
          recipe={dialog.recipe}
          draft={dialog.draft}
          onArchive={
            dialog.recipe
              ? () => {
                  const target = dialog.recipe!
                  void askArchive(target.name).then((ok) => ok && run(() => api.del(`${base}/recipes/${target.id}`), 'Receita arquivada'))
                }
              : undefined
          }
        />
      )}
      {dialog?.kind === 'import-recipe' && <RecipeImportModal {...form} onDraft={(draft) => open({ kind: 'recipe', draft })} />}
      {dialog?.kind === 'cook' && <CookingModeModal recipe={dialog.recipe} close={close} />}
      {dialog?.kind === 'freezer-add' && <FreezerAddModal {...form} recipes={recipes} recipeId={dialog.recipeId} status={recipesStatus} onRetry={() => setRecipeTries((n) => n + 1)} />}
      {dialog?.kind === 'difficult-meal' && <DifficultMealModal {...form} gut="" />}
      {dialog?.kind === 'experiment-create' && <ExperimentCreateModal {...form} />}
      {dialog?.kind === 'experiment-review' && <ExperimentReviewModal {...form} experiment={dialog.experiment} />}
      {dialog?.kind === 'report' && <ConsultationReportModal close={close} />}
      {dialog?.kind === 'shopping' && <ShoppingPreviewModal {...form} recipeIds={dialog.recipeIds} />}
    </AppShell>
  )
}
