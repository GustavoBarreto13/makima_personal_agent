// Exportar (spec 099, história 9): salvar no aparelho, compartilhar com outro app ou abrir a impressão, que salva em PDF.
// Diário e saúde pedem confirmação toda vez: depois de sair, a Makima não protege mais a cópia.

import { useEffect, useState } from 'react'
import { flushSync } from 'react-dom'
import { createRoot } from 'react-dom/client'
import { Button, Modal, SegmentedControl, confirm, toast } from '../design'
import { setListExporter } from '../design/headless/exporter'
import { kurisuApi } from '../pages/kurisu/kurisuApi'
import { canShareFiles, printHtml, saveFile, shareFiles } from '../native/files'
import { listCsv } from './csv'
import { closeExport, openExport, textFile, useExportJob, type ExportJob } from './exportStore'
import './media.css'

const asData = (blob: Blob) => new Promise<string>((ok, no) => { const r = new FileReader(); r.onload = () => ok(String(r.result)); r.onerror = no; r.readAsDataURL(blob) })
const escape = (s: string) => s.replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`)

/** Página simples, preta no branco, para imprimir. As imagens da nota entram dentro dela. */
export async function printable(title: string, markdown: string): Promise<string> {
  const images: string[] = []
  // `![[anexos/x.png]]` só o Caderno entende: vira uma marca, trocada pela imagem depois.
  const parts = markdown.replace(/^---\n[\s\S]*?\n---\n/, '').split(/!\[\[([^\]|]+)(?:\|[^\]]*)?\]\]/)
  let text = parts[0]
  for (let i = 1; i < parts.length; i += 2) {
    const blob = await kurisuApi.attachmentBlob(parts[i]).catch(() => null)
    text += blob?.type.startsWith('image/') ? `IMAGEM${images.push(await asData(blob)) - 1}FIM` : `(anexo: ${parts[i].split('/').pop()})`
    text += parts[i + 1]
  }
  const [{ default: Markdown }, { default: gfm }] = await Promise.all([import('react-markdown'), import('remark-gfm')])
  const box = document.createElement('div')
  const root = createRoot(box)
  flushSync(() => root.render(<Markdown remarkPlugins={[gfm]}>{text}</Markdown>))
  const body = box.innerHTML.replace(/IMAGEM(\d+)FIM/g, (_, n) => `<img alt="" src="${images[+n]}">`)
  root.unmount()
  return `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>${escape(title)}</title><style>
@page{margin:18mm}body{font:12pt/1.55 Georgia,serif;color:#111;background:#fff;margin:0}h1,h2,h3{line-height:1.25;break-after:avoid}img{max-width:100%}
pre,code{font:10pt/1.45 monospace;white-space:pre-wrap}table{border-collapse:collapse;width:100%}td,th{border:1px solid #999;padding:4px 8px;text-align:left}
blockquote{margin:0;padding-left:12pt;border-left:2pt solid #bbb}button,svg{display:none}</style></head><body>${body}</body></html>`
}

/** Camada global: a janela de exportar, e o exportador das listas. */
export function ExportMenu() {
  const job = useExportJob()
  useEffect(() => {
    setListExporter((schema, items) => {
      const [agent] = schema.scope.split(':')
      const sensitive = agent === 'violet' ? 'diário' : agent === 'maomao' ? 'saúde' : undefined
      openExport({ title: 'Lista da tela', sensitive, formats: [{ id: 'csv', label: 'Planilha', files: () => [textFile(`${agent} ${schema.scope.split(':')[1] ?? ''}`, listCsv(schema, items), 'csv')] }] })
    })
    return () => setListExporter(null)
  }, [])
  return job ? <Sheet key={job.title} job={job} /> : null
}

function Sheet({ job }: { job: ExportJob }) {
  const [id, setId] = useState(job.formats[0].id)
  const [busy, setBusy] = useState(false)
  const format = job.formats.find((f) => f.id === id)!

  const run = async (way: 'save' | 'share' | 'print') => {
    if (busy) return
    if (job.sensitive) {
      const ok = await confirm({
        title: `Isto é do seu ${job.sensitive === 'saúde' ? 'registro de saúde' : 'diário'}`,
        body: way === 'share' ? 'Quem receber vai poder ler. Fora da Makima, a cópia não fica protegida.' : 'O arquivo fica no aparelho, fora da proteção da Makima.',
        confirmLabel: way === 'share' ? 'Compartilhar' : 'Exportar', cancelLabel: 'Manter aqui',
      })
      if (!ok) return
    }
    setBusy(true)
    try {
      if (way === 'print') await printHtml(job.title, await printable(job.title, await format.print!()))
      else {
        const files = await format.files!()
        if (way === 'share') await shareFiles(files)
        else {
          const undos: (() => Promise<void>)[] = []
          for (const f of files) {
            const saved = await saveFile(f)
            if (!saved) { if (!undos.length) return; break } // desistiu de escolher onde salvar
            if (saved.undo) undos.push(saved.undo)
          }
          const failed = () => toast('Não consegui apagar. Apague pelo app Arquivos ou pela galeria.', { tone: 'error' })
          toast(files.length > 1 ? 'Arquivos salvos' : 'Arquivo salvo', { tone: 'success', undo: undos.length ? () => void Promise.all(undos.map((u) => u())).then(() => toast('Apagado do aparelho.'), failed) : undefined })
        }
      }
      closeExport()
    } catch (e) { toast(e instanceof Error && e.message ? e.message : 'Não consegui exportar agora. Tente de novo.', { tone: 'error' }) } finally { setBusy(false) }
  }

  return (
    <Modal title="Exportar" size="sm" onClose={closeExport}>
      <div className="md-export">
        <p className="md-hint">{job.title}</p>
        {job.formats.length > 1 && <SegmentedControl label="Formato" value={id} onChange={setId} options={job.formats.map((f) => ({ value: f.id, label: f.label }))} />}
        {format.print
          ? <><Button variant="primary" icon="files" disabled={busy} onClick={() => void run('print')}>{busy ? 'Preparando…' : 'Abrir a impressão'}</Button>
              <p className="md-hint">Na tela que abrir, escolha “Salvar como PDF”.</p></>
          : <div className="md-row">
              <Button variant="primary" icon="download" disabled={busy} onClick={() => void run('save')}>{busy ? 'Preparando…' : 'Salvar no aparelho'}</Button>
              {canShareFiles([new File(['x'], 'x.txt', { type: 'text/plain' })]) && <Button icon="share" disabled={busy} onClick={() => void run('share')}>Compartilhar</Button>}
            </div>}
      </div>
    </Modal>
  )
}
