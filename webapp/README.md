# Makima · Webapp

Painel web e base do app Android (Capacitor) da Makima — FastAPI (backend) + React 19 (frontend) num único container, lendo e escrevendo o mesmo PostgreSQL dos agentes.

Importa diretamente as funções Python dos 11 domínios de `agents/`, `notifications/` e `agents/kurisu/notes/` (sem instanciar o ADK; o único canal de IA em chat aqui é a aba **Conversar**, que faz proxy para a API do Hermes).

---

## Rodar localmente

```bash
# 1. Na raiz do repositório — backend FastAPI na porta 8000
#    (o proxy do Vite em frontend/vite.config.ts aponta para http://localhost:8000;
#    em produção, o container uvicorn sobe na porta 8080 servindo frontend/dist/).
uvicorn webapp.backend.main:app --reload --port 8000

# 2. Em outro terminal — dev server do React em http://localhost:5173
cd webapp/frontend
npm install
npm run dev
```

Build de produção: `cd webapp/frontend && npm run build` (gera `webapp/frontend/dist/`, servido pelo FastAPI).

---

## Documentação (fonte única por tema)

| Documento | O que cobre |
|---|---|
| [`AGENTS.md`](AGENTS.md) | Regras de desenvolvimento do módulo (padrão de routers, segurança, fuso horário, entregas) |
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Arquitetura interna, autenticação (web cookie, Android Bearer, token de widgets), SPA |
| [`docs/API.md`](docs/API.md) | Referência completa de todos os endpoints REST (`/auth/*`, `/api/*`) |
| [`docs/FRONTEND.md`](docs/FRONTEND.md) | Stack React/Vite, rotas de `App.tsx`, shells por domínio, theming e build |
| [`docs/DESIGN_SYSTEM.md`](docs/DESIGN_SYSTEM.md) | Design System Makima (tokens `--ds-*`, componentes, captura, estatísticas, governança) |
| [`docs/DESIGN_CONFORMANCE.md`](docs/DESIGN_CONFORMANCE.md) | Status de conformidade por página (gerado por `npm run audit:design -- --report`) |
| [`docs/DEPLOY.md`](docs/DEPLOY.md) | Dockerfile, serviços Docker Compose, variáveis de ambiente e deploy no Dokploy/VPS |
| [`frontend/src/pages/AGENTS.md`](frontend/src/pages/AGENTS.md) | Convenções dos shells React, isolamento CSS e objetos `*Api` |
