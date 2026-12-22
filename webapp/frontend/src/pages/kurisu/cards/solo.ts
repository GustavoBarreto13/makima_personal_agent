// Um som por vez na tela toda: campo, prévia e revisão param uns aos outros.
let current = () => {}

/** Para o som que estiver tocando. `stop` é como parar o que vai começar agora. */
export function solo(stop: () => void = () => {}) {
  if (stop !== current) current()
  current = stop
}
