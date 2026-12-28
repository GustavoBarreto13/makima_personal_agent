// Lista de compras: adicione itens numa frase ("arroz, feijão 2kg, leite"), marque no carrinho e finalize —
// a compra vira UM gasto de supermercado e a lista abre de novo com o que ficou faltando.

import { useRef, useState } from 'react'
import { toast } from '../../../design/headless/toast'
import { confirm } from '../../../design/headless/confirm'
import { useHotkeys } from '../../../design/headless/useHotkeys'
import { Button, CancelButton, Chip, EmptyState, ErrorState, Field, IconButton, Input, LoadingState, Modal, MoneyInput, Page, SectionHeader, Select, Tabs } from '../../../design'
import { useFormDraft } from '../../../lib/useFormDraft'
import { cx } from '../../../design/ui/primitives'
import { useNami } from '../context'
import { useLoad } from '../lib/useLoad'
import { namiApi } from '../namiApi'
import type { ShoppingItem, ShoppingList, ShoppingListDetail } from '../types'

// Tela da Lista de compras: várias listas ativas (Mercado, Farmácia…), itens com carrinho, frequentes e "Finalizar compra".
export function Shopping() {
  const nami = useNami()
  const lists = useLoad(() => namiApi.getShoppingLists('ativa'), [nami.rev])
  // `picked` = lista escolhida pelo usuário; sem escolha (ou escolha que sumiu) usa a primeira.
  const [picked, setPicked] = useState<string | null>(null)
  // Qual modal está aberto: nova lista, renomear, finalizar compra, ou editar um item específico.
  const [modal, setModal] = useState<'new' | 'rename' | 'finish' | { item: ShoppingItem } | null>(null)

  const all = lists.state.status === 'ok' ? lists.state.data.lists : []
  const current = all.find((l) => l.id === picked) ?? all[0] ?? null
  // Itens da lista atual (depende só do id: trocar de lista recarrega, editar item não).
  const detail = useLoad<ShoppingListDetail | null>(() => (current ? namiApi.getShoppingList(current.id) : Promise.resolve(null)), [current?.id, nami.rev])
  // Itens mais recorrentes nas listas já arquivadas, para re-adicionar com um toque.
  const frequent = useLoad(() => namiApi.getFrequentItems(8), [current?.id, nami.rev])
  const [text, setText] = useState('')
  const field = useRef<HTMLInputElement>(null)   // a lista vazia leva o cursor para cá

  if (lists.state.status === 'loading') return <Page><LoadingState variant="row" count={4} /></Page>
  if (lists.state.status === 'error') return <Page><ErrorState onRetry={lists.retry} /></Page>

  const d = detail.state.status === 'ok' ? detail.state.data : null

  // Aceita uma frase com vários itens ("arroz, feijão 2kg"); o servidor separa e interpreta quantidade/unidade.
  const add = async (value: string) => {
    if (!current || !value.trim()) return
    try { await namiApi.addShoppingItems(current.id, value.trim()); nami.noUndo(); setText(''); detail.refresh(); frequent.refresh() }
    catch (e) { toast(e instanceof Error ? e.message : 'Não foi possível adicionar.', { tone: 'error' }) }
  }

  // Marca/desmarca no carrinho.
  const toggle = (it: ShoppingItem) => {
    if (!d) return
    // atualização otimista: o item vira "no carrinho" na hora; se o servidor recusar, volta
    const items = d.items.map((x) => (x.id === it.id ? { ...x, checked: !x.checked } : x))
    const checked = items.filter((x) => x.checked).length
    detail.set({ ...d, items, checked_count: checked, pendentes_count: items.length - checked })
    namiApi.updateShoppingItem(it.id, { checked: !it.checked }).then(nami.noUndo).catch(() => { toast('Não foi possível marcar o item.', { tone: 'error' }); detail.refresh() })
  }

  // Remove o item da tela na hora (otimista) e confirma no servidor.
  const removeItem = (it: ShoppingItem) => {
    if (!d) return
    detail.set({ ...d, items: d.items.filter((x) => x.id !== it.id) })
    namiApi.deleteShoppingItem(it.id).then(
      () => nami.offerUndo(`Removido: ${it.name}`, { type: 'shopping-item-deleted', listId: current!.id, name: it.name }),
      () => { toast('Não foi possível remover.', { tone: 'error' }); detail.refresh() },
    )
  }

  // Exclui a lista inteira, mas só depois de o usuário confirmar (apaga os itens junto).
  const removeList = async (l: ShoppingList) => {
    const ok = await confirm({ title: `Excluir a lista ${l.name}?`, body: 'Os itens dela somem junto.', confirmLabel: 'Excluir', danger: true })
    if (!ok) return
    try { await namiApi.deleteShoppingList(l.id); nami.noUndo(); setPicked(null); lists.refresh(); toast(`Lista ${l.name} excluída`) }
    catch (e) { toast(e instanceof Error ? e.message : 'Não foi possível excluir.', { tone: 'error' }) }
  }

  // Sem nenhuma lista: mostra o convite para criar a primeira.
  if (all.length === 0) {
    return (
      <Page>
        <EmptyState icon="cart" title="Nenhuma lista ainda" hint="Crie a primeira (Mercado, Farmácia…) e adicione itens numa frase só." action={<Button variant="primary" icon="add" onClick={() => setModal('new')}>Nova lista</Button>} />
        {modal === 'new' && <ListModal list={null} onClose={() => setModal(null)} onDone={(id) => { nami.noUndo(); setPicked(id); lists.refresh() }} />}
      </Page>
    )
  }

  // Divide os itens: o que ainda falta comprar x o que já está no carrinho.
  const pending = d?.items.filter((i) => !i.checked) ?? []
  const inCart = d?.items.filter((i) => i.checked) ?? []

  return (
    <Page>
      <div className="nm-lists">
        <Tabs label="Listas" value={current?.id ?? ''} onChange={setPicked} tabs={all.map((l) => ({ id: l.id, label: l.name }))} />
        <IconButton icon="add" label="Nova lista" onClick={() => setModal('new')} />
        {current && <IconButton icon="edit" label="Renomear lista" onClick={() => setModal('rename')} />}
        {current && <IconButton icon="delete" label="Excluir lista" onClick={() => void removeList(current)} />}
      </div>

      <form className="nm-add" onSubmit={(e) => { e.preventDefault(); void add(text) }}>
        <Input ref={field} value={text} onChange={(e) => setText(e.target.value)} placeholder="Adicionar: arroz, feijão 2kg, leite" aria-label="Adicionar itens à lista" autoComplete="off" />
        <Button type="submit" variant="primary" icon="add" disabled={!text.trim()}>Adicionar</Button>
      </form>

      {frequent.state.status === 'ok' && frequent.state.data.items.length > 0 && (
        <div className="nm-suggest" role="group" aria-label="Itens frequentes">
          <span className="ds-hint">Costuma comprar:</span>
          {frequent.state.data.items.map((f) => <Chip key={f.name} icon="add" onClick={() => void add(f.name)}>{f.name}</Chip>)}
        </div>
      )}

      {detail.state.status === 'loading' && <LoadingState variant="row" count={4} />}
      {detail.state.status === 'error' && <ErrorState onRetry={detail.retry} />}
      {d && d.items.length === 0 && <EmptyState icon="cart" title="Lista vazia" hint="O que você escrever acima aparece aqui, para marcar no mercado." action={<Button variant="primary" icon="add" onClick={() => field.current?.focus()}>Escrever itens</Button>} />}

      {d && d.items.length > 0 && (
        <>
          <SectionHeader title="Falta comprar" mono={`${pending.length}`} />
          <div className="ds-list">{pending.map((it) => <ItemRow key={it.id} item={it} onToggle={toggle} onRemove={removeItem} onEdit={(i) => setModal({ item: i })} />)}</div>
          {inCart.length > 0 && (
            <>
              <SectionHeader title="No carrinho" mono={`${inCart.length}`} />
              <div className="ds-list">{inCart.map((it) => <ItemRow key={it.id} item={it} onToggle={toggle} onRemove={removeItem} onEdit={(i) => setModal({ item: i })} />)}</div>
            </>
          )}
          <div className="nm-total ds-card">
            <span>{d.checked_count} de {d.items.length} no carrinho · estimado <b className="nm-amt">{nami.money(d.total_estimado)}</b></span>
            <Button variant="primary" icon="check" onClick={() => setModal('finish')}>Finalizar compra</Button>
          </div>
        </>
      )}

      {modal === 'new' && <ListModal list={null} onClose={() => setModal(null)} onDone={(id) => { nami.noUndo(); setPicked(id); lists.refresh() }} />}
      {modal === 'rename' && current && <ListModal list={current} onClose={() => setModal(null)} onDone={() => { nami.noUndo(); lists.refresh() }} />}
      {modal === 'finish' && current && d && <FinishModal list={current} estimated={d.total_estimado} onClose={() => setModal(null)} onDone={() => { lists.refresh(); detail.refresh(); nami.reload() }} />}
      {modal && typeof modal === 'object' && <ItemModal item={modal.item} onClose={() => setModal(null)} onDone={() => { nami.noUndo(); detail.refresh() }} />}
    </Page>
  )
}

// Uma linha da lista: botão de carrinho, nome/quantidade/preço (toque abre a edição) e botão de remover.
function ItemRow({ item, onToggle, onRemove, onEdit }: { item: ShoppingItem; onToggle: (i: ShoppingItem) => void; onRemove: (i: ShoppingItem) => void; onEdit: (i: ShoppingItem) => void }) {
  const { money } = useNami()
  return (
    <div className="ds-lrow nm-act" style={{ cursor: 'default' }}>
      <IconButton icon={item.checked ? 'success' : 'add'} label={item.checked ? `Tirar ${item.name} do carrinho` : `Colocar ${item.name} no carrinho`} onClick={() => onToggle(item)} />
      <button type="button" className={cx('nm-item', item.checked && 'nm-done')} onClick={() => onEdit(item)}>
        <b>{item.name}</b>
        {(item.quantidade || item.preco_estimado) && <span>{[item.quantidade, item.preco_estimado ? money(item.preco_estimado) : ''].filter(Boolean).join(' · ')}</span>}
      </button>
      <IconButton icon="delete" label={`Remover ${item.name}`} onClick={() => onRemove(item)} />
    </div>
  )
}

// Modal de criar (list=null) ou renomear uma lista; devolve o id da lista salva em `onDone`.
function ListModal({ list, onClose, onDone }: { list: ShoppingList | null; onClose: () => void; onDone: (id: string) => void }) {
  const [name, setName] = useState(list?.name ?? '')
  const [error, setError] = useState<string | null>(null)
  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('lista-compras', { name }, (v) => { setName(v.name) }, { item: list?.id, title: (v) => v.name.trim() || 'uma lista' })
  const save = async () => {
    if (!name.trim()) { setError('Dê um nome à lista.'); return }
    try {
      if (list) { await namiApi.updateShoppingList(list.id, { name: name.trim() }); onDone(list.id) }
      else { const r = await namiApi.createShoppingList(name.trim()); onDone(r.id) }
      kept.done()
      onClose()
    } catch (e) { kept.failed(e); setError(e instanceof Error ? e.message : 'Não foi possível salvar.') }
  }
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (ev) => { ev.preventDefault(); void save() } }])
  return (
    <Modal size="sm" title={list ? 'Renomear lista' : 'Nova lista'} onClose={onClose} draft={kept} footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" onClick={() => void save()}>Salvar</Button></>}>
      <Field label="Nome" error={error}>{(a) => <Input {...a} data-autofocus="" value={name} placeholder="Ex.: Farmácia" autoComplete="off" onChange={(e) => { setName(e.target.value); setError(null) }} />}</Field>
    </Modal>
  )
}

// Modal de edição de um item: nome, quantidade em texto livre ("2kg") e preço estimado.
function ItemModal({ item, onClose, onDone }: { item: ShoppingItem; onClose: () => void; onDone: () => void }) {
  const [name, setName] = useState(item.name)
  const [qty, setQty] = useState(item.quantidade ?? '')
  const [price, setPrice] = useState<number | null>(item.preco_estimado ?? null)
  // Rascunho: o que ainda não foi salvo fica no aparelho e volta quando a janela abrir de novo.
  const kept = useFormDraft('item-compras', { name, qty, price }, (v) => { setName(v.name); setQty(v.qty); setPrice(v.price) }, { item: item.id, title: (v) => v.name.trim() || 'um item' })
  const save = async () => {
    if (!name.trim()) return
    try { await namiApi.updateShoppingItem(item.id, { name: name.trim(), quantidade: qty, preco_estimado: price ?? undefined }); onDone(); kept.done(); onClose() }
    catch (e) { kept.failed(e); toast(e instanceof Error ? e.message : 'Não foi possível salvar.', { tone: 'error' }) }
  }
  return (
    <Modal size="sm" title="Editar item" onClose={onClose} draft={kept} footer={<><CancelButton draft={kept} onClose={onClose} /><Button variant="primary" onClick={() => void save()}>Salvar</Button></>}>
      <Field label="Nome">{(a) => <Input {...a} data-autofocus="" value={name} onChange={(e) => setName(e.target.value)} />}</Field>
      <div className="ds-cols2" style={{ gap: 12 }}>
        <Field label="Quantidade">{(a) => <Input {...a} value={qty} placeholder="Ex.: 2kg" onChange={(e) => setQty(e.target.value)} />}</Field>
        <Field label="Preço estimado">{(a) => <MoneyInput {...a} value={price} onChange={setPrice} />}</Field>
      </div>
    </Modal>
  )
}

// Modal de finalizar a compra: pede o valor real e com o que pagou; o servidor lança UM gasto e abre a próxima lista com o que sobrou.
function FinishModal({ list, estimated, onClose, onDone }: { list: ShoppingList; estimated: number; onClose: () => void; onDone: () => void }) {
  const nami = useNami()
  const [valor, setValor] = useState<number | null>(estimated > 0 ? estimated : null)
  const [source, setSource] = useState(nami.defaultSource ? `${nami.defaultSource.kind}:${nami.defaultSource.id}` : '')
  const [error, setError] = useState<string | null>(null)
  const save = async () => {
    // Valor obrigatório e positivo; o estimado só serve de sugestão inicial.
    if (valor === null || !(valor > 0)) { setError('Informe quanto deu a compra.'); return }
    const s = nami.sources.find((x) => `${x.kind}:${x.id}` === source)
    if (!s) { setError('Escolha com o que pagou.'); return }
    try {
      // Cartão vai por id; conta vai pelo nome (é o que a API da Nami espera).
      await namiApi.finishShopping(list.id, { valor_total: valor, ...(s.kind === 'card' ? { card_id: s.id } : { conta: s.name }) })
      nami.noUndo()
      toast(`Compra de ${nami.money(valor)} lançada em Supermercado`, { tone: 'success' })
      onDone()
      onClose()
    } catch (e) { setError(e instanceof Error ? e.message : 'Não foi possível finalizar.') }
  }
  useHotkeys([{ keys: 'mod+enter', global: true, handler: (ev) => { ev.preventDefault(); void save() } }])
  return (
    <Modal size="sm" title="Finalizar compra" onClose={onClose} footer={<><Button onClick={onClose}>Cancelar</Button><Button variant="primary" onClick={() => void save()}>Lançar gasto</Button></>}>
      <Field label="Quanto deu" error={error} hint="O valor real do caixa, não o estimado. O que ficou sem marcar vai para a próxima lista.">
        {(a) => <MoneyInput {...a} value={valor} onChange={(v) => { setValor(v); setError(null) }} />}
      </Field>
      <Field label="Pago com">
        {(a) => (
          <Select {...a} value={source} onChange={(e) => setSource(e.target.value)}>
            {nami.sources.map((s) => <option key={`${s.kind}:${s.id}`} value={`${s.kind}:${s.id}`}>{s.name}</option>)}
          </Select>
        )}
      </Field>
    </Modal>
  )
}
