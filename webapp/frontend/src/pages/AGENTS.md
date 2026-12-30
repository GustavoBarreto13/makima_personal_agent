## Módulo: webapp/frontend/src/pages

Shells ativos por domínio + referência do Design System (`design/`) e `Login.tsx` na raiz.

---

### Mapa dos domínios

| Pasta | Shell | API object | CSS | Rota |
|---|---|---|---|---|
| `violet/` | `VioletShell.tsx` (sobre o `AppShell` do DS, spec 076) | `violetApi` em `violet/violetApi.ts` | `violet.css` (só complementos `.vl-*` do DS) | `/violet/*` |
| `nami/` | `NamiShell.tsx` (sobre o `AppShell` do DS) | `namiApi` em `nami/namiApi.ts` | `nami.css` (só complementos do DS, tokens `--ds-*`) | `/nami/*` |
| `frieren/` | `FrierenShell.tsx` (sobre o `AppShell` do DS, spec 073) | `frierenApi` em `frieren/frierenApi.ts` | `frieren.css` (só complementos `.fr-*` do DS) | `/frieren/*` |
| `kaguya/` | `KaguyaShell.tsx` | `kaguyaApi` em `kaguya/api.ts` | `kaguya.css` + `legacy.css` (Design System) | `/kaguya/*` |
| `akane/` | `AkaneShell.tsx` (sobre o `AppShell` do DS) | `akaneApi` em `akane/akaneApi.ts` | `akane.css` (só complementos do DS, tokens `--ds-*`) | `/akane/*` |
| `marin/` | `MarinShell.tsx` (sobre o `AppShell` do DS, spec 074) | `marinApi` em `marin/marinApi.ts` | `marin.css` (só complementos `.mr-*` do DS) | `/marin/*` |
| `mai/` | `MaiShell.tsx` (sobre o `AppShell` do DS, spec 106) | `maiApi` em `mai/maiApi.ts` | `mai.css` (só complementos `.ma-*` do DS) | `/mai/*` |
| `komi/` | `KomiShell.tsx` (sobre o `AppShell` do DS, spec 077) | `komiApi` em `komi/komiApi.ts` | `komi.css` (só complementos `.km-*` do DS) | `/komi/*` |
| `yato/` | `YatoShell.tsx` (sobre o `AppShell` do DS, spec 107) | `yatoApi` em `yato/yatoApi.ts` | `yato.css` (só complementos `.yt-*` do DS) | `/yato/*` |
| `makima/` | `MakimaShell.tsx` (sobre o `AppShell` do DS) | `makimaApi` em `makima/makimaApi.ts` | `makima.css` | `/` (exata, `#hoje`, `#conversar`, `#agentes` = tela Apps) |
| `kurisu/` | `KurisuShell.tsx` (sobre o `AppShell` do DS, spec 080) | `kurisuApi` em `kurisu/kurisuApi.ts` | `kurisu.css` (complementos do DS) | `/kurisu/*` |
| `avisos/` | `AvisosShell.tsx` (sobre o `AppShell` do DS, spec 078) | `avisosApi` em `avisos/notificationsApi.ts` | `avisos.css` (complementos do DS) | `/avisos/*` |
| `design/` | `DesignShell.tsx` (referência viva do DS + Laboratório) | — (dados fictícios) | `design/*.css` | `/design` |
| `Login.tsx` | — | `api` de `lib/api.ts` | global CSS | exibida quando sem sessão (`/auth/me` 401) |

---

### Tela de login vs Shells

Na raiz de `pages/` só existe `Login.tsx` (as antigas páginas soltas de finanças e o `Layout` global foram removidos na spec 071 — as URLs antigas redirecionam para `/nami/…`, via `lib/legacyRoutes.tsx`). Os Shells assumem controle total das sub-rotas.

**Rotas por nome do agente (sem `#hash`):** todo shell lê a tela de `useShellRoute('/<agente>')` (`design/headless/useShellRoute.ts`): `sub` vem do caminho (`/frieren/livro/12` → `livro/12`) e `goto(sub, replace?)` navega para caminho limpo. `#hash` antigo (`/frieren#livro/12`) é convertido sozinho. Endereços antigos (`/books`, `/journal`…) redirecionam em `lib/legacyRoutes.tsx`. Só o hub (`/`, `MakimaShell`) ainda usa `#conversar` por dentro. Testes dos shells usam `ShellRouter` (`design/test-router.tsx`).

---

### CSS: isolamento por domínio

Cada Shell tem seu próprio arquivo CSS com tokens OKLCH (`--garnet`, `--sapphire`, etc.) declarados dentro de um seletor de escopo — a classe raiz do Shell (`.vl-app`, `.nami-app`, ``.akane-shell`, `.marin-shell`, `.mkA`). Tokens de um domínio **não são visíveis** no outro.

- Usar somente os tokens declarados no CSS do próprio domínio.
- Não importar `nami.css` dentro de `violet/`, nem o inverso.
- Os shells **não** compartilham tokens: `--ink-*`, `--line-*`, `--mist` etc. são redeclarados em cada CSS de domínio (o `index.css` só tem a paleta hex legada do Tailwind). O padrão compartilhado é o Design System (abaixo).

---

### Design System — telas novas e migrações usam `src/design/`

Existe um padrão único (tokens `--ds-*`, `AppShell`, `Hero`, `useCollection`, `QuickCapture`, `StatsPage`,
`DetailPage`, `Stars`/`RateInput`, ícones Lucide, `Modal`/`Toast`/`confirm()`…). Guia completo:
[`webapp/docs/DESIGN_SYSTEM.md`](../../../docs/DESIGN_SYSTEM.md); referência viva: rota `/design`;
status por página: [`DESIGN_CONFORMANCE.md`](../../../docs/DESIGN_CONFORMANCE.md).

- **Toda mudança de UI segue o fluxo da skill `impeccable`** (`impeccable context` → comando adequado:
  `shape`/`craft`/`polish`/`critique`… → `impeccable detect`) **sobre a skill `makima-design-system`**
  (pergunta a direção de arte da página, segue o checklist, roda `npm run audit:design` e atualiza
  `src/design/conformance.json`). Conflito entre os dois: o Design System vence.
- **Filtro é sempre o painel ao lado da lista** (`CollectionLayout`, ou `FilterBar` + `FilterSplit`): nada de modal, menu ou fileira de
  chips próprios. A auditoria reprova. Guia: `DESIGN_SYSTEM.md`, seção "Filtros ao lado da lista".
- **Não crie** tokens, raios, fontes, ícones, Toast, TweaksPanel, modais, botões ou pickers locais:
  use os do `design/`. Shells legados continuam como estão até serem migrados, um por vez.
- **Ao entregar uma feature de domínio**, declare quais métricas ela acrescenta à `StatsPage` do
  agente (métricas mínimas por domínio em `conformance.json` → `statsRequired`).
- `npm test` inclui a auditoria (`audit.test.ts`) e os testes de componente; página `conformant`
  que perder qualquer item do padrão falha o teste.

---

### Estado: apenas React hooks

Nenhum gerenciador de estado externo (Redux, Zustand, Jotai). Tudo via `useState` / `useEffect` / `useCallback`. Dados são buscados no mount da tela e re-buscados quando o identificador relevante muda (ex.: `year`, `date`).

---

### API: objeto por domínio — nunca `fetch` direto

Cada domínio usa seu objeto de API. Componentes nunca chamam `fetch` diretamente.

```ts
// Correto:
violetApi.heatmap(year)     // violet
namiApi.getStats(year)      // nami
frierenApi.list()           // frieren

// Proibido:
fetch('/api/journal/heatmap?year=2026', { credentials: 'include' })
```

---

### Estrutura interna de cada Shell

```
<dominio>/
├── <Dominio>Shell.tsx   # raiz: sidebar, navegação, roteamento interno
├── TweaksPanel.tsx      # painel lateral de preferências (se existir)
├── types.ts             # interfaces TypeScript espelhando o backend
├── <dominio>.css        # tokens e classes do domínio
├── screens/             # uma tela por seção
├── modals/              # modais de criação/edição (nami tem isso)
├── components/          # componentes compostos reutilizados no domínio
└── ui/                  # primitivos visuais (charts, icons, etc.)
```

Todos os domínios têm arquivo de API próprio dentro da sua pasta (`violet/violetApi.ts`, `nami/namiApi.ts`, `frieren/frierenApi.ts`, `kaguya/api.ts`, `akane/akaneApi.ts`, `marin/marinApi.ts`, `mai/maiApi.ts`, `komi/komiApi.ts`, `kurisu/kurisuApi.ts`, `yato/yatoApi.ts`, `avisos/notificationsApi.ts`, `makima/makimaApi.ts`); `lib/api.ts` guarda o wrapper base (`api`, `apiUrl`, `authFetch`, `ApiError`).

---

### DnD: padrão de carregamento silencioso (obrigatório)

Telas com drag-and-drop que recebem um `reloadKey` do shell **nunca devem piscar o spinner "Carregando…" ao soltar um card**. O padrão obrigatório usa `useRef` para distinguir o mount dos bumps posteriores:

```tsx
const firstLoad = useRef(true)

const load = useCallback(async (silent = false) => {
  if (!silent) setLoading(true)
  // ... fetch
  if (!silent) setLoading(false)
}, [deps])

// Spinner só no mount; reloadKey bumps (incluindo os vindos de onChanged após drops)
// são sempre silenciosos.
useEffect(() => {
  const silent = !firstLoad.current
  firstLoad.current = false
  load(silent)
}, [load, reloadKey])
```

**Por que:** `onChanged()` nas telas DnD chama `bump()` no shell (incrementa `reloadKey`), o que dispara o `useEffect`. Sem o `firstLoad` ref, o spinner acende a cada drop, mesmo com optimistic update já aplicado — experiência péssima.

**Onde aplicado:** `EisenhowerScreen`, `ListScreen`, `TodayScreen`. Replicar em qualquer nova tela com DnD + `reloadKey`.

---

### O que NÃO fazer aqui

- **Não criar arquivo de rota na raiz de `pages/` para Shells** — a Route está em `App.tsx` e os Shells usam wildcard (`/violet/*`); criar `Journal.tsx` na raiz criaria conflito
- **Não usar `className` de outro domínio** — ex.: `.heat-mo` é de violet; `.book-card` é de frieren
- **Não adicionar estado global** — qualquer dado compartilhado entre Shells passa pela API (banco), não por contexto React compartilhado
- **Não fazer lazy load manual** — Vite já faz code splitting; importar o Shell normalmente
- **Não criar tela em `screens/` sem registrar no Shell** — a tela não será acessível até o Shell conhecer a rota interna
