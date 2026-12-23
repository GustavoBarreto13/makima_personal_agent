// Guarda pequenos dados na sessão da aba: sobrevivem ao F5 e somem quando a aba fecha.
// Usado para o Desfazer e para o que a pessoa digitou no assistente de começo.

/** Lê um valor salvo; devolve `reserva` se não houver nada ou se o navegador bloquear o acesso. */
export function readSession<T>(key: string, reserva: T): T {
  try {
    const text = sessionStorage.getItem(key)
    return text ? (JSON.parse(text) as T) : reserva
  } catch { return reserva }
}

/** Salva um valor. Se o navegador não deixar (modo restrito, cheio), a tela segue sem essa memória. */
export function writeSession(key: string, value: unknown): void {
  try { sessionStorage.setItem(key, JSON.stringify(value)) } catch { return }
}
