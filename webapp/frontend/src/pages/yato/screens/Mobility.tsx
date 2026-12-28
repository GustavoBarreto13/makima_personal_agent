// Mobilidade: pesquisar qualquer cidade, com ou sem viagem marcada.

import { useState } from 'react'
import { Button, Chip, EmptyState, Field, Input, Page, SectionHeader, Select } from '../../../design'
import { Dossier } from '../components/Dossier'
import { useYato } from '../context'
import { UFS, tripPlace } from '../lib/trips'

export function Mobility({ place }: { place: string | null }) {
  const yato = useYato()
  const [uf = '', city = ''] = place ? [place.slice(0, 2), place.slice(3)] : []
  const [f, setF] = useState({ uf, city })
  const [error, setError] = useState<string | null>(null)
  const open = (u: string, c: string) => yato.goto('mobility', `${u}/${c}`)
  const submit = () => { if (!f.city.trim() || !f.uf) setError('Diga a cidade e o estado.'); else open(f.uf, f.city.trim()) }
  // Atalhos: cidades das viagens cadastradas, sem repetir.
  const cities = [...new Map(yato.trips.map((t) => [tripPlace(t), t])).values()].slice(0, 6)
  return (
    <Page>
      <section className="ds-panel ds-card" aria-label="Escolher cidade">
        <form className="yt-search" onSubmit={(e) => { e.preventDefault(); submit() }}>
          <Field label="Cidade" error={error}>{(a) => <Input {...a} value={f.city} autoComplete="off" placeholder="Ouro Preto" onChange={(e) => { setF({ ...f, city: e.target.value }); setError(null) }} />}</Field>
          <Field label="Estado">{(a) => <Select {...a} value={f.uf} onChange={(e) => { setF({ ...f, uf: e.target.value }); setError(null) }}><option value="">UF</option>{UFS.map((u) => <option key={u}>{u}</option>)}</Select>}</Field>
          <Button type="submit" variant="primary" icon="search">Ver cidade</Button>
        </form>
        {cities.length > 0 && <div className="yt-actions">{cities.map((t) => <Chip key={t.id} icon="place" on={place === `${t.state_uf}/${t.city}`} onClick={() => open(t.state_uf, t.city)}>{tripPlace(t)}</Chip>)}</div>}
      </section>
      {place && city
        ? <><SectionHeader title={`${city}/${uf}`} /><Dossier key={place} uf={uf} city={city} /></>
        : <EmptyState icon="car" title="Dá para ficar sem carro?" hint="São sete passos curtos, um por vez: apps, ônibus, transfer e distâncias. O que você descobrir fica guardado para a próxima viagem." />}
    </Page>
  )
}
