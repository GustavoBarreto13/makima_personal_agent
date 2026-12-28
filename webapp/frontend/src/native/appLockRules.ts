// Regras da trava: quando o app e as áreas protegidas pedem a digital ou o código de novo.
//
// O app pede ao abrir e ao voltar depois de um tempo em segundo plano — assim uma troca rápida de app não incomoda, mas um
// celular esquecido fica protegido.

/** Tempo fora (ms) a partir do qual pedimos de novo. Vale para o app e para cada área protegida. */
export const LOCK_GRACE_MS = 2 * 60 * 1000

/** Janela (ms) após o pedido de biometria em que ignoramos pausa/volta do app (o prompt é outra Activity). */
export const PROMPT_SETTLE_MS = 2000

/**
 * Ao VOLTAR do segundo plano: deve bloquear de novo?
 *
 * A abertura a frio não passa por aqui — o componente já nasce bloqueado. Sem registro de quando o app
 * foi para o segundo plano (`null`), não há o que medir e NÃO bloqueamos: tratar `null` como "bloquear"
 * fazia a volta do próprio prompt da biometria reabrir o prompt, num laço sem fim.
 *
 * @param s.backgroundedAt - Instante (ms) em que o app foi para o segundo plano; `null` = não foi.
 * @param s.now - Instante atual (ms).
 * @param s.graceMs - Tolerância em segundo plano antes de pedir de novo.
 */
export function shouldLock(s: { backgroundedAt: number | null; now: number; graceMs?: number }): boolean {
  if (s.backgroundedAt === null) return false
  return s.now - s.backgroundedAt >= (s.graceMs ?? LOCK_GRACE_MS)
}

/**
 * Áreas protegidas já abertas (spec 100, FR-021). Só na memória: fechar o app tranca tudo.
 *
 * Dentro da área não há prazo. Fora dela, vale por 2 minutos. O app sair da tela tranca todas.
 */
export class OpenAreas {
  /** Área → quando a pessoa saiu dela; `null` = está dentro. */
  private left = new Map<string, number | null>()

  open(agent: string): void { this.left.set(agent, null) }

  isOpen(agent: string, now: number): boolean {
    const at = this.left.get(agent)
    return at !== undefined && (at === null || now - at < LOCK_GRACE_MS)
  }

  /** Entrou na tela da área. Se o prazo venceu, ela continua trancada. */
  enter(agent: string, now: number): void {
    if (this.isOpen(agent, now)) this.open(agent)
    else this.left.delete(agent)
  }

  leave(agent: string, now: number): void {
    if (this.left.get(agent) === null) this.left.set(agent, now)
  }

  closeAll(): void { this.left.clear() }
}

/** Tempo de espera por extenso: `0:07`, `2:00`. */
export const waitLabel = (ms: number): string => {
  const s = Math.ceil(Math.max(0, ms) / 1000)
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}
