// Ditado em notas (spec 099, FR-022): troca comandos falados por pontuação, linhas, itens e tarefas em Markdown.
// Só entram expressões que ninguém usa escrevendo ("nova linha", "ponto final"). "Ponto" e "item" sozinhos ficam como estão.

/** Comando falado → o que entra no texto. Os mais longos vêm antes, para "ponto e vírgula" não virar "ponto e ,". */
const COMMANDS: [RegExp, string][] = [
  [/ponto e vírgula/, ';'], [/ponto de interrogação/, '?'], [/ponto de exclamação/, '!'], [/ponto final/, '.'], [/dois pontos/, ':'], [/vírgula/, ','],
  [/novo parágrafo/, '\n\n'], [/(?:nova linha|pr[óo]xima linha|pula(?:r)? (?:uma )?linha)/, '\n'],
  [/(?:novo|pr[óo]ximo) item/, '\n- '], [/(?:nova|pr[óo]xima) tarefa/, '\n- [ ] '], [/novo t[íi]tulo/, '\n\n## '],
  [/abre par[êe]nteses/, '('], [/fecha par[êe]nteses/, ')'], [/(?:abre|fecha) aspas/, '"'],
]

/**
 * Traduz uma fala para Markdown.
 *
 * @example
 *   dictate('lista de compras nova tarefa pão nova tarefa leite') // 'Lista de compras\n- [ ] Pão\n- [ ] Leite'
 */
export function dictate(said: string): string {
  let text = said.trim()
  for (const [spoken, mark] of COMMANDS) text = text.replace(new RegExp(`(?<![\\p{L}])${spoken.source}(?![\\p{L}])`, 'giu'), () => ` ${mark} `)
  return text
    .replace(/[^\S\n]+([,;:.?!)])/g, '$1') // o sinal encosta na palavra de antes
    .replace(/\(\s+/g, '(')
    .replace(/"\s*([^"]*?)\s*"/g, '"$1"')
    .replace(/[^\S\n]*\n[^\S\n]*/g, '\n')
    .replace(/^(- \[ \]|-|##)[^\S\n]*/gm, '$1 ')
    .replace(/[^\S\n]{2,}/g, ' ')
    .replace(/(^|[.?!]\s+|\n(?:- \[ \] |- |## )?)(\p{Ll})/gu, (_, before: string, letter: string) => before + letter.toUpperCase())
    .replace(/^\n+/, '')
    .trimEnd()
}
