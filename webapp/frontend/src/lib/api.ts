/**
 * Wrapper tipado para chamadas à API do backend Makima.
 *
 * Todas as requisições incluem `credentials: 'include'` para que o navegador
 * envie automaticamente o cookie de sessão `makima_session` em cada chamada.
 * Sem isso, os cookies não seriam enviados em requisições fetch por padrão.
 *
 * Usage:
 *   import { api } from '@/lib/api'
 *   const user = await api.get<{ email: string; name: string }>('/auth/me')
 */


/**
 * Base da API. Vazia no site (mesma origem do servidor: `/api/...` funciona direto).
 * No app Android o `dist/` roda do próprio aparelho, então as chamadas precisam do endereço
 * absoluto do servidor — definido no build por `VITE_API_BASE_URL` (ex.: https://makima.exemplo.com).
 */
let apiBase = normalizeBase(import.meta.env?.VITE_API_BASE_URL)

/** Tira espaços e a barra final ("https://x.com/" → "https://x.com"). */
function normalizeBase(value: unknown): string {
  return typeof value === 'string' ? value.trim().replace(/\/+$/, '') : ''
}

/** Troca a base da API em tempo de execução (o app nativo e os testes usam). */
export function setApiBase(url: string): void {
  apiBase = normalizeBase(url)
}

/**
 * Monta a URL final de uma rota do backend.
 * Caminhos relativos ("/api/...") ganham a base; URLs absolutas passam intactas.
 * Use também para `src` de imagens servidas pelo backend (ex.: `/uploads/...`) no app.
 *
 * @example apiUrl('/api/hub/summary') // site: '/api/hub/summary' · app: 'https://x.com/api/hub/summary'
 */
export function apiUrl(path: string): string {
  return /^https?:\/\//i.test(path) ? path : `${apiBase}${path}`
}

/** Quem fornece o token de acesso do app (bearer). No site fica sem provedor e vale o cookie. */
type TokenProvider = () => string | null | Promise<string | null>
let tokenProvider: TokenProvider | null = null

/**
 * Registra a função que devolve o token de acesso atual (o app nativo a define no início).
 * Pode ser assíncrona: é o lugar certo para renovar o token expirado antes de cada chamada.
 * Passe `null` para voltar ao modo cookie.
 */
export function setAuthTokenProvider(provider: TokenProvider | null): void {
  tokenProvider = provider
}

/**
 * `fetch` do projeto: aplica a base da API, envia o cookie de sessão e, se houver token do app,
 * o cabeçalho `Authorization: Bearer`. Todo acesso ao backend deve passar por aqui
 * (inclusive uploads multipart, que o `api.post` — só JSON — não cobre).
 *
 * @param path - Rota do backend (ex.: '/api/finances/uploads/icon')
 * @param init - Opções do fetch (método, corpo, cabeçalhos…)
 */
export async function authFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers)
  const token = tokenProvider ? await tokenProvider() : null
  if (token) headers.set('Authorization', `Bearer ${token}`)
  return fetch(apiUrl(path), { ...init, headers, credentials: 'include' })
}

/**
 * Erro de uma resposta HTTP malsucedida. Carrega o `status` para quem precisa distinguir
 * "sessão inválida" (401/403) de "servidor/rede fora do ar" (sem status, ou 5xx).
 */
export class ApiError extends Error {
  status: number
  /** Quando o servidor manda mais que uma frase (ex.: o que mudou, num conflito 409), o conteúdo inteiro fica aqui. */
  detail?: unknown
  constructor(message: string, status: number, detail?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

/** Nome de variável de ambiente (`GEMINI_API_KEY`): diz algo a quem cuida do servidor, nada a quem usa a tela. */
const TECHNICAL = /\b[A-Z][A-Z0-9]*_[A-Z0-9_]+\b/

/**
 * Extrai a mensagem de erro de uma resposta HTTP malsucedida.
 *
 * O backend (FastAPI) devolve erros como JSON {"detail": "mensagem"}. Esta
 * função lê esse `detail` para que o usuário veja a mensagem amigável do
 * servidor (ex.: "Data inválida. Use MM-DD..."), em vez de um genérico
 * "HTTP 400". Cai para "HTTP <status>" se o corpo não for o JSON esperado.
 *
 * @param res - Resposta fetch com res.ok === false
 * @returns Error com a mensagem mais informativa disponível
 */
export async function errorFromResponse(res: Response): Promise<ApiError> {
  try {
    const data: any = await res.json()
    // FastAPI usa a chave "detail"; aceita também um corpo string direto
    const msg =
      typeof data?.detail === 'string'
        ? data.detail
        : typeof data === 'string'
          ? data
          : null
    if (msg && TECHNICAL.test(msg)) {
      console.warn('Erro técnico do servidor:', msg)
      return new ApiError('O servidor não conseguiu fazer isso agora. Tente de novo mais tarde.', res.status)
    }
    if (msg) return new ApiError(msg, res.status)
    if (typeof data?.detail?.message === 'string') return new ApiError(data.detail.message, res.status, data.detail)
  } catch {
    // corpo vazio ou não-JSON — usa o fallback genérico abaixo
  }
  return new ApiError(`HTTP ${res.status}`, res.status)
}

/**
 * Camada do app Android que guarda leituras e gravações para usar sem internet (spec 102, `offline/layer.ts`).
 * No site ela não existe, e cada chamada vai direto ao servidor. Ela se registra aqui para este arquivo não depender dela.
 */
export interface OfflineLayer {
  read<T>(path: string, network: (path: string) => Promise<T>): Promise<T>
  write<T>(method: 'POST' | 'PATCH' | 'PUT' | 'DELETE', path: string, body: unknown, network: () => Promise<T>): Promise<T>
}
let offline: OfflineLayer | null = null
export function setOfflineLayer(layer: OfflineLayer | null): void { offline = layer }

/** Pedido com corpo JSON, direto ao servidor. */
async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  // `credentials: 'include'` (em authFetch) manda o cookie de sessão; sem ele as rotas responderiam 401.
  const res = await authFetch(path, body === undefined ? { method } : { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!res.ok) throw await errorFromResponse(res)
  // 204: o servidor confirmou e não mandou corpo. Tentar ler causaria erro.
  return (res.status === 204 ? {} : await res.json()) as T
}

/**
 * Objeto principal de chamadas à API.
 * Encapsula `fetch` com configurações padrão de autenticação via cookie.
 */
export const api = {
  /**
   * Lê uma rota.
   *
   * @param path - Caminho da rota no backend (ex: '/api/tasks')
   * @throws ApiError se a resposta HTTP não for 2xx
   */
  get: <T>(path: string): Promise<T> => (offline ? offline.read<T>(path, (p) => send<T>('GET', p)) : send<T>('GET', path)),

  /** Cria ou aciona algo. O corpo vai em JSON. */
  post: <T>(path: string, body: unknown): Promise<T> => change<T>('POST', path, body),

  /** Muda só os campos enviados. */
  patch: <T>(path: string, body: unknown): Promise<T> => change<T>('PATCH', path, body),

  /** Troca um recurso inteiro (ex.: salvar um formulário completo). */
  put: <T>(path: string, body: unknown): Promise<T> => change<T>('PUT', path, body),

  /** Remove um recurso. Não envia corpo: o identificador fica na URL. */
  del: <T>(path: string): Promise<T> => change<T>('DELETE', path, undefined),
}

function change<T>(method: 'POST' | 'PATCH' | 'PUT' | 'DELETE', path: string, body: unknown): Promise<T> {
  const network = () => send<T>(method, path, body)
  return offline ? offline.write<T>(method, path, body, network) : network()
}
