// Rascunho das Propriedades por nota: o valor que ainda não foi aceito volta depois de recarregar a página (F5).
// Fica só na sessão do navegador, separado por conta, e sai quando o valor é salvo ou descartado, ou no logout.

/** Valores digitados e ainda não aceitos, por campo. `base` é o que estava salvo quando a pessoa começou a digitar. */
export type FieldDrafts = Map<string, { base: string; value: string }>

/** O que o painel tem por salvar: os campos e a propriedade nova que está sendo escrita. */
export interface PropertyDraft { fields: FieldDrafts; adding: boolean; key: string; value: string }

type Session = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>
const PREFIX = 'kurisu:properties:v1:'
const keyOf = (account: string, noteId: string) => `${PREFIX}${encodeURIComponent(account)}:${noteId}`

/** O navegador pode proibir o armazenamento: aí o rascunho vale só enquanto a página está aberta. */
function session(): Session | null {
  try { return window.sessionStorage } catch { return null }
}

const isText = (v: unknown): v is string => typeof v === 'string'

/** Lê o rascunho da nota. Conteúdo que não dá para entender vale como "sem rascunho". */
export function readPropertyDraft(account: string, noteId: string): PropertyDraft {
  const fields: FieldDrafts = new Map()
  const none = { fields, adding: false, key: '', value: '' }
  if (!account.trim()) return none
  try {
    const raw = JSON.parse(session()?.getItem(keyOf(account, noteId)) ?? 'null') as Record<string, unknown> | null
    if (!raw || !Array.isArray(raw.fields)) return none
    for (const row of raw.fields as unknown[]) {
      if (!Array.isArray(row)) continue
      const [label, base, value] = row as unknown[]
      if (isText(label) && isText(base) && isText(value)) fields.set(label, { base, value })
    }
    return { fields, adding: raw.adding === true, key: isText(raw.key) ? raw.key : '', value: isText(raw.value) ? raw.value : '' }
  } catch { return none }
}

/** Guarda o rascunho, ou apaga a cópia se não há mais nada por salvar. */
export function writePropertyDraft(account: string, noteId: string, draft: PropertyDraft): void {
  if (!account.trim()) return
  const adding = draft.adding && !!(draft.key || draft.value)
  try {
    if (!draft.fields.size && !adding) { session()?.removeItem(keyOf(account, noteId)); return }
    session()?.setItem(keyOf(account, noteId), JSON.stringify({
      fields: [...draft.fields].map(([label, d]) => [label, d.base, d.value]),
      ...(adding ? { adding, key: draft.key, value: draft.value } : {}),
    }))
  } catch { /* sem espaço ou proibido: o valor continua na tela */ }
}

/** Logout: apaga os rascunhos de todas as notas nesta aba do navegador. */
export function clearPropertyDrafts(storage: Storage): void {
  for (const key of Array.from({ length: storage.length }, (_, i) => storage.key(i))) {
    if (key?.startsWith(PREFIX)) storage.removeItem(key)
  }
}
