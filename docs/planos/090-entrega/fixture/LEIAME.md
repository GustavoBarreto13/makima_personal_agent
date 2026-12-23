# Servidor de teste do Caderno (spec 090)

Banco descartável, 23 notas do protótipo, nada de produção.

```bash
cd docs/planos/090-entrega/fixture
./servidor.sh subir     # banco em 55493, API em 8097, tela em http://127.0.0.1:5197/kurisu
./servidor.sh semear    # cria as 23 notas e fixa Canais de Acesso e Atalhos do Caderno
./servidor.sh derrubar  # para os processos e apaga o banco
```

Precisa de Docker, `.venv` do repositório e Node 22. Logs em `/tmp/caderno090` (mude com `ESTADO=...`).

**Login:** cookie `makima_session` assinado com o segredo de teste:

```bash
../../../../.venv/bin/python -c "import itsdangerous;print(itsdangerous.URLSafeTimedSerializer('teste-090',salt='makima-session').dumps({'email':'teste@example.com','name':'Teste'}))"
```

No portal: `maestri portal evaluate` com `document.cookie="makima_session=<valor>; path=/"`.

**Capturas** (imagem oficial do Playwright; o host não tem as bibliotecas do Chromium):

```bash
docker run --rm --network host -e SESSION_COOKIE="<valor>" -v "$PWD:/fx:ro" -v "<saida>:/out" \
  mcr.microsoft.com/playwright:v1.55.0-noble bash -c \
  'mkdir /w && cd /w && npm i playwright@1.55.0 && cp /fx/capturar.cjs . && node capturar.cjs /out'
```

`-e SO=nome1,nome2` repete só essas fotos. Os nomes de botão usados em `capturar.cjs` são da tela **antiga**.

**Conferência da tela nova:** `conferir.cjs` checa abas cortadas, toque de 44 px, Desfazer da propriedade depois do F5 e erro da IA.
Com uma pasta de saída, refaz as 13 capturas de `depois/`. Roda como o `capturar.cjs`; sai com erro se algo falhar.

**Paridade:** `paridade.cjs` confere as linhas da matriz que não têm teste automático (rotas, atalhos, cliques, cápsula, modelos, preferências).
Roda como o `conferir.cjs`; aceita grupos (`node paridade.cjs rotas,cliques`). Cria notas e não apaga: derrube, suba e semeie depois.

**Acessibilidade:** `acessibilidade.cjs` roda o axe-core em 13 telas (claro e escuro), confere papéis e nomes para leitor de
tela, arrasta um cartão com o mouse e testa o F5 das propriedades. Precisa de `playwright` e `axe-core` numa pasta sua, fora do
app (`npm i playwright@1.55.0 axe-core`), montada como `node_modules` ao lado do roteiro. Cria notas e não apaga: derrube, suba e semeie depois.
