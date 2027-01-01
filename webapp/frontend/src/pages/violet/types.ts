// Tipos da Violet · Diário — espelham o que a API /api/journal/* devolve (spec 076).

// Tipos de momento do diário.
export type BulletKind = 'bullet' | 'highlight' | 'dream' | 'idea' | 'wisdom' | 'note'
// Fontes de escrita disponíveis no diário (normal, roteiro e cursiva).
export type Font = 'normal' | 'roteiro' | 'cursiva'

/** Resumo da análise do Tutor de Idiomas ligada a um momento (para o botão/aviso no próprio texto). */
export interface BulletTutorMeta {
  analysis_id: number
  has_correction: boolean
  error_count: number
  /** Só no cliente: o texto mudou depois da análise. */
  stale?: boolean
}

/** Um momento (linha) do diário; `position` ordena dentro do dia. */
export interface Bullet {
  id: number
  page_id: number
  kind: BulletKind
  content: string
  position: number
  created_at: string | null
  favorite: boolean
  tutor?: BulletTutorMeta | null
}

/** O dia. Sem conteúdo ainda, `id` é null (ler não cria página). */
export interface Page {
  id: number | null
  date: string
  type_id: number
  dream: string | null
  font: Font | null
  num: number
  created_at: string | null
  updated_at: string | null
}

/** Resposta de abrir um dia: a página e seus momentos. */
export interface PageResponse { page: Page; bullets: Bullet[] }

/** Linha do Arquivo (um dia escrito) com contagens e indicadores para a lista, sem trazer o texto todo. */
export interface EntryListItem {
  date: string
  num: number
  font: Font | null
  excerpt: string
  excerpt_kind: 'bullet' | 'dream' | 'letter' | null
  bullet_count: number
  word_count: number
  emotion_count: number
  letter_count: number
  has_highlight: boolean
  has_dream: boolean
  has_favorite: boolean
  has_counsel: boolean
}

/** Momento solto numa coleção (favoritos, ideias, sabedoria…), já com a data e a fonte do dia de origem. */
export interface CollectionItem {
  id: number
  kind: BulletKind
  content: string
  favorite: boolean
  created_at: string | null
  date: string
  font: Font | null
  entry_num: number | null
}

/** Sonho registrado num dia. */
export interface DreamItem { page_id: number; date: string; font: Font | null; entry_num: number; dream: string }

/** Quantas vezes uma tag ou pessoa foi citada e quando foi a última vez (`person_id` só para pessoas da Komi). */
export interface MentionCount { value: string; person_id: string | null; count: number; last_date: string }

/** Bullets agrupados por dia (filtro por pessoa/tag/referência e busca). */
export interface DayBullets { date: string; bullets: { id: number; content: string; kind?: BulletKind; favorite?: boolean }[] }

// ── Pessoas e referências ───────────────────────────────────────────────────

/** Pessoa sugerida pelo `@` (vem da Komi); `alias` é o apelido que casou com o que foi digitado, se for o caso. */
export interface PersonSuggestion { id: string; name: string; relationship: string | null; avatar_url: string | null; alias: string | null }

/** Fonte do `/` (Kaguya, Akane…): `aliases` são as palavras que ativam essa fonte. */
export interface RefProvider { key: string; aliases: string[]; label: string; hint: string }

// Resultado de busca de referência em outros agentes para o seletor `/`.
export interface RefResult {
  agent: string
  entity_type: string
  entity_id: string
  label: string
  sublabel: string | null
  cover_url: string | null
  deep_link: string | null
  token: string
}

// Contagem de citações de uma referência de agente no diário.
export interface RefCount { agent: string; entity_type: string; entity_id: string; label: string; count: number; last_date: string }

// ── Emoções ─────────────────────────────────────────────────────────────────

// Emoção cadastrada (predefinida ou criada pelo usuário).
export interface Emotion { id: number; name: string; is_predefined: boolean }

// Registro emocional de um dia com situação, pensamento automático e reavaliação.
export interface EmotionLog {
  id: number
  page_id: number
  date?: string
  emotion_id: number
  emotion_name: string
  intensity: number
  situation: string | null
  automatic_thought: string | null
  adaptive_response: string | null
  reappraised_intensity: number | null
  distortions: string[] | null
  created_at: string
}

// Achado/padrão identificado na análise de emoções.
export interface EmotionFinding {
  id: string
  kind: 'trigger' | 'when' | 'trend' | 'reappraisal' | 'distortion' | 'life' | 'change'
  title: string
  detail: string
  severity: 'alta' | 'media' | 'baixa'
  evidence: number[]
}

// Resumo estatístico e padrões emocionais em um período.
export interface EmotionPatterns {
  since: string
  until: string
  summary: {
    total: number
    avg_intensity: number
    avg_relief: number | null
    reappraised: number
    top_emotion: string | null
    by_emotion: { name: string; count: number; avg_intensity: number }[]
    series: { date: string; value: number | null; count: number }[]
    by_hour: { bucket: string; count: number }[]
  }
  findings: EmotionFinding[]
}

// Fonte bibliográfica ou link citada em análises e conselhos.
export interface Source { n: number; fonte: string; uri: string; titulo: string }

// Análise emocional em texto com experimentos sugeridos e fontes.
export interface EmotionAnalysis {
  since: string
  until: string
  essay_md: string
  experiments: { titulo: string; como: string; porque: string }[]
  sources: Source[]
  log_count: number
  created_at: string | null
}

// ── Cartas ──────────────────────────────────────────────────────────────────

// Pessoa associada a uma carta ou não dito.
export interface LetterPerson { id: string; name: string; avatar_url?: string | null }

// Carta escrita no diário (rascunho ou selada).
export interface Letter {
  id: number
  page_id: number
  date?: string
  recipient: string
  title: string | null
  body: string
  font: Font
  status: 'draft' | 'sealed'
  sealed_at: string | null
  created_at: string
  updated_at: string | null
  people: LetterPerson[]
  /** Carta para o futuro: dia (AAAA-MM-DD) em que ela chega; null = carta comum. */
  deliver_on: string | null
  /** Quando o dono abriu antes da data; null = não abriu. */
  opened_at: string | null
  /** Lacrada e ainda esperando a data: o servidor manda o corpo vazio. */
  hidden: boolean
}

// ── Não ditos ───────────────────────────────────────────────────────────────

// Motivo pelo qual um "não dito" permaneceu guardado.
export type UnsaidReason = 'nao_posso' | 'nao_quero' | 'nao_consigo'
/** guardado · acabei falando · deixei ir */
export type UnsaidStatus = 'kept' | 'said' | 'let_go'

// Registro de algo não dito a uma pessoa, com motivo e desfecho.
export interface Unsaid {
  id: number
  page_id: number
  date?: string
  recipient: string
  body: string
  reason: UnsaidReason
  why: string | null
  status: UnsaidStatus
  outcome_note: string | null
  resolved_at: string | null
  created_at: string
  updated_at: string | null
  people: LetterPerson[]
}

// ── Conselho, revisão semanal ───────────────────────────────────────────────

// Ação sugerida em um conselho ou revisão semanal, com vínculo opcional a tarefa.
export interface CounselAction { texto: string; motivo: string; task_id: number | null }

// Item de ferramenta prática sugerido no formato legado do conselho.
export interface CounselToolkitItem {
  titulo: string; porque: string; como: string; exemplo_hoje: string; lembrete: string; fonte: string; uri: string; origem: 'base' | 'web'
}

/** Conversa sobre o conselho: fala dele, resposta da Violet ou divisória de "conselho regerado". */
export interface CounselMessage {
  id: number
  role: 'user' | 'violet' | 'marker'
  content_md: string
  sources: Source[]
  created_at: string | null
}

// Conselho completo gerado pela Violet para uma página do diário.
export interface Counsel {
  page_id: number
  date: string
  mirror: string
  essay_md: string | null
  sources: Source[]
  digest: { humor?: string; principios?: string[]; observacoes?: string[] }
  /** Formato antigo (spec 061) — conselhos gerados antes da 076. */
  toolkit: CounselToolkitItem[]
  actions: CounselAction[]
  used_web: boolean
  tokens_in: number | null
  tokens_out: number | null
  created_at: string | null
  updated_at: string | null
  messages: CounselMessage[]
}

// Resumo de um conselho para exibição na lista de histórico.
export interface CounselHistoryItem { page_id: number; date: string; mirror: string; humor: string | null; principios: string[] }

// Revisão semanal da Violet com veredito, ensaio, métricas e ações.
export interface WeeklyReview {
  id: number
  week_start: string
  week_end: string
  verdict: string | null
  tone: 'tapa_na_cara' | 'guia' | null
  essay_md: string
  digest: { foi_bem?: string[]; piorou?: string[]; padroes?: string[] }
  sources: Source[]
  actions: CounselAction[]
  metrics: { forca?: number; forca_antes?: number; dias_escritos?: number; emocao_media?: number; foco_min?: number }
  sent_at: string | null
  created_at: string | null
}

// Item resumido de revisão semanal para listagem.
export interface WeeklyReviewItem { id: number; week_start: string; verdict: string | null; tone: string | null; sent: boolean }

// ── Força, Refletir, Insights ───────────────────────────────────────────────

// Métricas de consistência e força do hábito de escrita no diário.
export interface Strength {
  consistency: number
  trend: 'up' | 'down' | 'flat'
  recent_done: number
  recent_total: number
  weekly_target: number
  best: number
  series: { date: string; value: number; done?: boolean }[]
}

// Resumo estruturado de um dia escrito no diário.
export interface DayEntry {
  date: string
  font: Font | null
  dream: string | null
  bullets: { id: number; kind: BulletKind; content: string; favorite: boolean }[]
  bullet_count: number
  words: number
  emotions: { name: string; intensity: number }[]
  letter_count: number
}

// Payload da tela Refletir com prompt, memórias, foco, semana e revisão.
export interface ReflectPayload {
  date: string
  prompt: { index: number; text: string }
  gem: { id: number; content: string; date: string; font: Font | null } | null
  idea: { id: number; content: string; date: string; font: Font | null } | null
  focus: { id: number; title: string; why: string | null; life_area: string | null; progress_pct: number | null; days_remaining: number | null; deep_link: string }[]
  yesterday: { date: string; entry: DayEntry | null }
  week: {
    since: string; until: string
    highlights: { id: number; content: string; date: string }[]
    wisdom: { id: number; content: string; date: string }[]
    ideas: { id: number; content: string; date: string }[]
    favorites: { id: number; content: string; date: string }[]
    new_people: { value: string; person_id: string | null; first_date: string }[]
    new_tags: { value: string; first_date: string }[]
    refs: { agent: string; entity_type: string; entity_id: string; label: string; count: number }[]
  } | null
  pins: { pin: string; kind: 'tag' | 'person'; value: string; label: string; days: { date: string; count: number }[]; total: number }[]
  year_ago: { date: string; entry: DayEntry | null } | null
  memory_lane: { date: string; entry: DayEntry | null; days_ago: number } | null
  stats: { days_written: number; first_date: string | null }
  weekly_review: WeeklyReview | null
}

// ── Valores ─────────────────────────────────────────────────────────────────

// Chaves das pontuações avaliadas em cada domínio de valores.
export type ScoreKey = 'possibility' | 'importance_now' | 'importance_general' | 'action' | 'satisfaction' | 'concern'

// Definição de um domínio de vida no guia de valores. Os campos de ajuda são opcionais porque a cópia do guia
// guardada no app para usar sem internet pode ser de uma versão anterior.
export interface ValuesDomain {
  key: string
  label: string
  about: string
  questions: string[]
  /** O que a área não pergunta. */
  not_about?: string
  /** O que vai nesta área e o que vai na vizinha. */
  neighbor?: string
  /** Pergunta única para começar, a partir de uma lembrança concreta. */
  start?: string
  /** Começo de frase para fechar o texto. */
  stem?: string
  /** Finais possíveis para `stem`. */
  examples?: string[]
  /** Cuidado próprio da área. */
  care?: string
  /** O que conta como ação na hora da nota. */
  action_hint?: string
  /** Exemplo de ação pequena, com a versão do dia difícil. */
  small_action?: string
}

// Etapas do assistente que têm dicas próprias.
export type ValuesTipStep = 'describe' | 'score' | 'diagnosis' | 'narrative' | 'commit'

// Guia estático de preenchimento da avaliação de valores.
export interface ValuesGuide {
  intro: { title: string; body: string }[]
  domains: ValuesDomain[]
  scores: { key: ScoreKey; label: string; help: string; low?: string; high?: string }[]
  tips?: Partial<Record<ValuesTipStep, string[]>>
  key_question: string
}

// Respostas e pontuações de um domínio específico na avaliação de valores.
export interface ValuesArea extends Partial<Record<ScoreKey, number | null>> {
  domain_key: string
  description?: string | null
  narrative?: string | null
  skipped: boolean
  hints: string[]
}

// Domínio ranqueado no diagnóstico de valores com lacuna e alerta.
export interface ValuesRanked {
  domain_key: string; label: string; importance: number | null; satisfaction: number | null; action: number | null
  concern: number | null; gap: number | null; alert: boolean
}

// Avaliação completa de valores com áreas, compromissos e diagnóstico.
export interface ValuesAssessment {
  id: number
  status: 'draft' | 'complete'
  started_at: string
  completed_at: string | null
  summary_md: string | null
  areas: ValuesArea[]
  commitments: { id: number; domain_key: string; text: string; task_id: number | null; created_at: string }[]
  diagnosis: { alerts: string[]; ranked: ValuesRanked[]; complete: boolean; avg_satisfaction: number | null; avg_action: number | null }
}

// ── Tutor de Idiomas (spec 031) ─────────────────────────────────────────────

// Erro gramatical ou de uso detectado pelo Tutor de Idiomas.
export interface TutorError {
  concept_slug: string; concept_label: string; wrong: string; right: string; explanation: string; severity: 'low' | 'medium' | 'high'
}

// Análise completa do Tutor de Idiomas para um momento do diário.
export interface TutorAnalysis {
  id: number; bullet_id: number; language: string; original_text: string; corrected_text: string; natural_rewrite: string
  errors: TutorError[]; concepts_used_correctly: string[]; summary: string; score: number; created_at: string
}

// Resumo de uma análise do Tutor de Idiomas para listagem.
export interface TutorAnalysisSummary { id: number; bullet_id: number; score: number; error_count: number; summary: string; created_at: string }
// Conceito linguístico identificado pelo Tutor de Idiomas.
export interface TutorConcept { slug: string; label: string }
// Nível de domínio e tendência de um conceito no Tutor de Idiomas.
export interface TutorSkill {
  concept_slug: string; concept_label: string; mastery_pct: number; trend: 'up' | 'down' | 'flat' | null; samples: number
  correct: number; enough_data: boolean; is_target: boolean; last_seen: string | null
}
// Guia ativo de estudo com conceitos-alvo no Tutor de Idiomas.
export interface TutorGuide { id: number; language: string; description: string; target_concepts: string[]; created_at: string; updated_at: string }
// Progresso geral do usuário em um idioma no Tutor de Idiomas.
export interface TutorProgress {
  language: string
  level: { level: 'A1' | 'A2' | 'B1' | 'B2' | 'C1' | 'C2' | null; preliminary: boolean }
  next_focus: { concept_slug: string; concept_label: string; reason: string } | null
  active_guide: TutorGuide | null
  skills: TutorSkill[]
}
