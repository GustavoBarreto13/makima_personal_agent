// IndexedDB de mentira, só para os testes (o Node não tem o banco do navegador e não queremos
// instalar uma biblioteca). Imita apenas o que o cardsDb.ts usa: abrir, criar "gavetas"
// (object stores), ler, gravar, apagar e limpar dentro de uma transação (tudo ou nada).

type Stores = Map<string, { keyPath: string; rows: Map<unknown, unknown> }>

/** Cria um "indexedDB" novo e vazio; cada teste usa o seu. */
export function fakeIndexedDB(): IDBFactory {
  const databases = new Map<string, Stores>()
  const connections = new Set<any>()
  return {
    deleteDatabase(name: string) {
      const request: any = {}
      setTimeout(() => {
        connections.forEach(db => db.onversionchange?.())
        databases.delete(name)
        request.onsuccess?.()
      })
      return request
    },
    open(name: string) {
      const isNew = !databases.has(name)
      const stores: Stores = databases.get(name) ?? new Map()
      databases.set(name, stores)
      const request: any = {}
      let closed = false
      const db = {
        objectStoreNames: { contains: (n: string) => stores.has(n) },
        createObjectStore: (n: string, o: { keyPath: string }) => stores.set(n, { keyPath: o.keyPath, rows: new Map() }),
        transaction: () => {
          if (closed) throw new Error('banco fechado')
          return transaction(stores)
        },
        close: () => { closed = true },
      }
      connections.add(db)
      // O navegador responde "depois"; o setTimeout imita essa espera.
      setTimeout(() => {
        request.result = db
        if (isNew) request.onupgradeneeded?.()
        request.onsuccess?.()
      })
      return request
    },
  } as unknown as IDBFactory
}

/** Transação: as mudanças ficam num rascunho e só valem se nada der errado até o fim. */
function transaction(stores: Stores) {
  // Mudanças anotadas em ordem e aplicadas só no fim, sobre o estado do momento: assim duas
  // transações simultâneas não apagam o trabalho uma da outra (no navegador elas fazem fila).
  const changes: (() => void)[] = []
  const table = (name: string) => stores.get(name)!.rows
  let aborted = false
  const tx: any = {
    abort: () => { aborted = true },
    objectStore(name: string) {
      const answer = (result: unknown) => ({ result })
      return {
        get: (key: unknown) => answer(structuredClone(table(name).get(key))),
        // Como no navegador, getAll devolve em ordem de chave.
        getAll: () => answer([...table(name)].sort(([a], [b]) => (a! < b! ? -1 : 1)).map(([, v]) => structuredClone(v))),
        put: (value: any) => {
          const key = value[stores.get(name)!.keyPath]
          if (key === undefined) throw new Error('registro sem chave')
          const copy = structuredClone(value)
          changes.push(() => table(name).set(key, copy))
          return answer(key)
        },
        delete: (key: unknown) => answer(changes.push(() => table(name).delete(key))),
        clear: () => answer(changes.push(() => table(name).clear())),
      }
    },
  }
  setTimeout(() => {
    if (aborted) return tx.onabort?.()
    changes.forEach(change => change())
    tx.oncomplete?.()
  })
  return tx
}
