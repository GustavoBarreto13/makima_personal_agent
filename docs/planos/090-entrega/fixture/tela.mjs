// Sobe o Vite do frontend apontando para a API de TESTE (porta 8097), sem editar o vite.config.ts do projeto.
// Rodar de dentro de webapp/frontend (o servidor.sh já faz isso).
import { createRequire } from 'node:module'
import { pathToFileURL } from 'node:url'

// Acha o Vite instalado no frontend (este arquivo mora fora de lá).
const exige = createRequire(`${process.cwd()}/package.json`)
const { createServer } = await import(pathToFileURL(exige.resolve('vite')).href)

const api = 'http://127.0.0.1:8097'
const servidor = await createServer({
  // Cache próprio: o node_modules/.vite pode ter arquivos de outro usuário do sistema.
  cacheDir: `${process.env.ESTADO ?? '/tmp/caderno090'}/vite-cache`,
  server: { host: '127.0.0.1', port: 5197, strictPort: true, proxy: { '/api': api, '/auth': api } },
})
await servidor.listen()
servidor.printUrls()
