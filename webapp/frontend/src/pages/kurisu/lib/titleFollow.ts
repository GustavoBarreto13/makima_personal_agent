// "O título conduz o arquivo": o nome do arquivo acompanha o `# Título`, mas só quando o título ASSENTA — senão digitar
// "Plano de estudos" renomearia o arquivo a cada letra. Assenta quando: o cursor sai da linha do título que se editava,
// o editor perde o foco, a nota é trocada/fechada, ou passam 2,5 s sem digitar. Motor puro (sem React) para testar o
// tempo; o gancho `useTitleFollow` só liga isto ao editor.

export const TITLE_IDLE_MS = 2500
const H1 = /^#\s/

export class TitleFollower {
  private timer: ReturnType<typeof setTimeout> | undefined
  private touched = false
  private onTitleLine = false
  private running = false
  private again = false

  /** `run` grava o texto e pede ao servidor para sincronizar o nome. Nunca roda duas vezes ao mesmo tempo. */
  constructor(private run: () => Promise<void>, private idleMs = TITLE_IDLE_MS) {}

  /** O texto mudou; `line` é a linha do cursor. */
  edit(line: string) {
    this.touched = true
    this.onTitleLine = H1.test(line)
    clearTimeout(this.timer)
    this.timer = setTimeout(() => this.fire(), this.idleMs)
  }

  /** O cursor foi para outra linha (sem digitar): se deixou o título que estava editando, assentou. */
  move(line: string) {
    if (this.touched && this.onTitleLine && !H1.test(line)) this.fire()
  }

  /** O editor perdeu o foco, ou a nota vai ser trocada/fechada. */
  settle() { this.fire() }

  dispose() { clearTimeout(this.timer) }

  private fire() {
    clearTimeout(this.timer)
    if (!this.touched) return
    this.touched = false
    this.onTitleLine = false
    if (this.running) { this.again = true; return }
    void this.exec()
  }

  private async exec() {
    this.running = true
    try { await this.run() } catch { /* sincronizar o nome é melhor esforço: a nota já está salva */ } finally {
      this.running = false
      if (this.again) { this.again = false; this.touched = true; this.fire() }
    }
  }
}
