// Publica a versão montada do Makima Desktop no release "desktop-atual" do GitHub. Usado só por desktop.yml.
//
// O programa lê dois arquivos desse release: latest.json (a versão nova) e anterior.json (para voltar atrás).
// O latest.json vai por último: se o envio parar no meio, ninguém recebe uma versão pela metade.

import { execFileSync } from 'node:child_process'
import { readFileSync, writeFileSync } from 'node:fs'

const TAG = 'desktop-atual'
const REPO = process.env.GITHUB_REPOSITORY
const PASTA = 'src-tauri/target/release/bundle/nsis/'

/** Roda o programa do GitHub e devolve o que ele escreveu. */
const gh = (...args) => execFileSync('gh', [...args, '--repo', REPO], { encoding: 'utf8' })
const enviar = (arquivo) => gh('release', 'upload', TAG, arquivo, '--clobber')

const { version } = JSON.parse(readFileSync('package.json', 'utf8'))
const instalador = `Makima_${version}_x64-setup.exe`
// Lida antes de tudo: sem assinatura não há o que publicar
const signature = readFileSync(`${PASTA}${instalador}.sig`, 'utf8')

// A lista de releases separa "ainda não existe" de "o GitHub falhou"; falha interrompe tudo
const tags = JSON.parse(gh('release', 'list', '--limit', '1000', '--json', 'tagName')).map((r) => r.tagName)
if (!tags.includes(TAG)) {
  // prerelease: não toma o lugar de "última versão" da Makima
  gh('release', 'create', TAG, '--prerelease', '--title', 'Makima Desktop', '--notes', 'Arquivos do programa para Windows. Não apague: os programas instalados procuram as versões aqui.')
}

const nomes = JSON.parse(gh('release', 'view', TAG, '--json', 'assets')).assets.map((a) => a.name)
if (nomes.includes('latest.json')) {
  gh('release', 'download', TAG, '--pattern', 'latest.json', '--output', 'anterior.json', '--clobber')
  const atual = JSON.parse(readFileSync('anterior.json', 'utf8')).version
  if (atual === version) throw new Error(`A versão ${version} já foi publicada. Aumente "version" em desktop/package.json.`)
}

enviar(`${PASTA}${instalador}`)
if (nomes.includes('latest.json')) enviar('anterior.json')
writeFileSync('latest.json', JSON.stringify({
  version,
  notes: process.env.NOVIDADES || 'Melhorias e correções.',
  pub_date: new Date().toISOString(),
  platforms: { 'windows-x86_64': { signature, url: `https://github.com/${REPO}/releases/download/${TAG}/${instalador}` } },
}, null, 2))
enviar('latest.json')
console.log(`Versão ${version} publicada.`)
