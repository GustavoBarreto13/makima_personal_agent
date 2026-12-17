# Plano e Pesquisa — Agente de Nutrição & Cuidado Alimentar (Spec 084)

> **Status**: Rascunho inicial de descoberta e pesquisa (pré-especificação)  
> **Data**: 2026-12-11  
> **Foco central**: Planejamento de refeições em 4 blocos, receitas/compras com a Nami, diário visual por foto com leitura por IA e cuidado psicológico/físico adaptado para **Doença de Crohn e subalimentação (comer pouco)**.

---

## 1. O que a pesquisa mostra: a relação psicológica com a comida no Crohn

Quase todos os aplicativos de nutrição do mercado partem da premissa errada para este contexto: eles assumem que o usuário quer *restringir* ou *comer menos*. Quando o desafio real é **comer pouco e ter dificuldade para se alimentar por causa da Doença de Crohn**, a ciência de **Psicogastroenterologia** (estudo do eixo intestino-cérebro nas DIIs) mostra mecanismos muito específicos que o agente precisa acolher:

1. **Medo Condicionado da Comida (*Food Fear* / aversão protetora):**
   - Quando comer já resultou em dor abdominal, cólica, estufamento ou urgência, o cérebro cria uma memória de proteção e passa a registrar o ato de comer como **ameaça física**.
   - Isso dispara **ansiedade antecipatória** antes da refeição: o eixo intestino-cérebro contrai o trato digestivo, dá nó/enjoo no estômago e **desliga o apetite** justamente na hora de comer.
2. **Falta de Apetite e Fadiga Autoimune (não é "falta de esforço"):**
   - A própria atividade inflamatória (citocinas) suprime os sinais biológicos de fome e drena a energia física. Se na hora do almoço ainda é preciso *decidir* o que fazer e *cozinhar do zero*, o cansaço vence e a refeição é pulada.
3. **Armadilha da Lista Cada Vez Menor (*Safe Foods* encolhendo):**
   - Por medo de passar mal, é comum ir cortando alimentos até sobrarem pouquíssimas opções — o que gera monotonia, enjoo da mesma comida, perda de peso/nutrientes e culpa tanto por **"não ter conseguido comer"** quanto por **"ter comido algo que fez mal"**.
4. **O risco dos trackers de sintomas tradicionais (Hipervigilância):**
   - Apps clínicos de DII muitas vezes criam paranoia: se você comeu X e sentiu dor, o app marca X como "proibido". Só que no Crohn, **estresse, noite ruim ou fase inflamatória** causam sintomas até com comida segura. Culpar o alimento rápido demais aumenta o medo de comer.

### Referências combinadas no desenho deste agente

| Referência | O que faz bem | Como adaptamos para Crohn + Subalimentação |
|---|---|---|
| **Crohn's / My IBD Care & FlareCare** | Consciência de fase (**Remissão vs. Crise/Sensível**) e registro rápido de tolerância | O agente muda as sugestões e expectativas conforme o estado do intestino no dia, mapeando **Comidas Seguras** sem criar fobia alimentar. |
| **Ate Food Journal** | Registro visual por **foto em 3 segundos**, sem contagem obsessiva | Tirar foto poupa energia nos dias de fadiga e constrói uma galeria visual positiva das refeições que **deram certo**. |
| **Recovery Record (TCC / Psicogastro)** | Check-in emocional, ansiedade antes/depois e acolhimento sem culpa | Desenhado para **ansiedade antes de comer**, falta de apetite, vitória por pequenas porções e regulação do eixo intestino-cérebro. |
| **Plan to Eat & Paprika** | Planejamento em blocos, *meal prep* modular e lista de compras | Ter comida segura já pronta/planejada e ingredientes comprados na **Nami** elimina a barreira da exaustão na hora da fome. |

> **Princípio central do agente ("Nutrir com Segurança, Sem Pressão"):**  
> Aqui, **"comer bem" depende da fase do corpo**. Num dia de crise ou intestino sensível, comer arroz bem cozido, um caldo ou metade de uma porção macia **é 100% sucesso e autocuidado**, nunca "comer errado". Qualquer quantidade que se consiga nutrir conta como vitória — zero barras vermelhas (`--ds-danger`), zero pressão para raspar o prato.

---

## 2. Mapa de Features do Agente

### Pilar A — Planejamento de Refeições Consciente da Fase (4 Blocos + Micro-porções)

O planejamento é centrado nos **4 blocos principais do dia**:
1. **Café da manhã**
2. **Almoço**
3. **Café da tarde**
4. **Janta**
*(+ suporte natural a **Pequenas Doses / Lanche Extra**, já que no Crohn fracionar em volumes menores costuma descer muito melhor do que pratos grandes).*

**Features pensadas sob medida para Crohn e baixo apetite:**
- **Seletor do Estado do Dia (`Dia Bom / Estável` · `Intestino Sensível` · `Em Crise / Flare`):**
  - Muda suavemente o comportamento do planejador: num dia marcado como *Sensível* ou *Crise*, o agente esconde sugestões pesadas/fibrosas (cruas, integrais, gordurosas) e oferece imediatamente as **opções seguras de fácil digestão**, ajustando a expectativa do dia sem culpa.
- **Banco de "Comidas Seguras" & "Resgate de Apetite Zero" (Plano B):**
  - Uma prateleira rápida com 4–6 opções que **descem fácil mesmo sem fome ou em dia ruim** (ex.: caldo nutritivo, purê com frango desfiado macio, ovos mexidos suaves, vitamina/suplemento tolerado, torrada/arroz bem cozido).
  - Botão de 1 toque no bloco: **"Tô sem apetite / Dia difícil"** → troca a refeição planejada por um Resgate leve em vez de deixar pular a refeição.
- **Densidade Nutritiva em Pouco Volume ("Nutrir mais comendo menos"):**
  - Como comer pratos grandes é difícil, o planejador e a IA ajudam com **adições gentis de baixo volume** (ex.: um fio de azeite, um ovo, caldo nutritivo coado, proteína macia) para absorver mais energia e proteína sem precisar empurrar comida.
- **"Cozinhar 1x, garantir 3 refeições seguras" (Marmita / Congelados Seguros):**
  - Planejar um preparo único nos dias com boa energia para deixar porções pequenas e seguras prontas na geladeira/freezer para os dias de fadiga autoimune.

---

### Pilar B — Receitas, Preparo Digestivo e Modo Cozinha

No Crohn, **o modo de preparo muda tudo** (ex.: vegetais crus ou com casca/semente podem agredir em fase sensível, enquanto os mesmos vegetais bem cozidos, descascados ou batidos descem super bem).

- **Fichário de Receitas com Tags de Digestibilidade:**
  - Nível de tolerância pessoal: `Segura até na Crise (Baixo resíduo)`, `Fácil de descer (Macia / Líquida)`, `Alta nutrição em pouco volume`, `Para dias estáveis (Remissão)`.
  - Nível de energia para fazer: `Zero esforço (5 min)`, `Rápida (15–20 min)`, `Preparo de fim de semana`.
  - **Notas de Adaptação para o Intestino ("Modo Sensível"):** dentro da própria receita, campo opcional de como adaptá-la num dia sensível (ex.: *"Em dia sensível: fazer sem a casca do tomate e trocar o brócolis por cenoura bem cozida"*).
- **Cozinha Modular:** cadastrar bases neutras (arroz macio, frango desfiado, purê) + complementos opcionais dependendo de como o estômago acordou.
- **Importação sem fricção + Modo Cozinha:** colar link/texto/foto para a IA estruturar ingredientes e passos, e tela limpa com checkboxes e escala de porções (`0.5x`, `1x`, `2x`, `4x`).

---

### Pilar C — Lista de Compras integrada com a Nami (+ Estoque de Segurança)

Aproveitando o módulo que a Nami já possui em [`agents/nami/tools_shopping.py`](../../agents/nami/tools_shopping.py):

```mermaid
flowchart LR
    P["Plano da Semana + Kit de Comidas Seguras"] --> C["Consolidador de Ingredientes"]
    C --> D["Checagem Rápida: 'Já tenho em casa'"]
    D --> N["Nami: Lista 'Mercado' (tools_shopping.py)"]
    N --> F["Finalizar Compra -> Transação Supermercado"]
```

- **Consolidação automática da semana:** soma ingredientes de todas as receitas planejadas nos 4 blocos e envia com 1 clique para a lista ativa `"Mercado"` da Nami (`add_shopping_items`).
- **"Kit Salva-Vidas de Crise/Sem Fome":** uma sub-lista favorita de itens que **nunca podem faltar no armário/freezer** para dias em que o Crohn ataca ou não há energia para cozinhar — 1 toque garante que esses itens entrem na lista da Nami antes de acabarem.

---

### Pilar D — Foto da Comida + Leitura por IA (Poupar Energia + Histórico Real)

**Viabilidade confirmada com a stack atual do repositório:**
- **Webapp:** `google-genai` (Gemini Flash Vision one-shot com `response_schema`) + Google Cloud Storage (mesmo padrão de [`agents/kurisu/notes/attachments.py`](../../agents/kurisu/notes/attachments.py)).
- **Telegram / WhatsApp / Discord (Hermes):** `image_input_mode: auto` + toolset `vision` já ativos no Gemini em [`hermes/config.yaml`](../../hermes/config.yaml) (com ponte/upload opcional para também persistir a mídia enviada pelo chat no GCS).

**Fluxo pensado para poupar energia nos dias de fadiga:**
1. **Foto em 2 segundos** (pela câmera no Webapp ou mandando direto no WhatsApp/Telegram para o Hermes).
2. **Leitura pelo Gemini Vision com olhar adaptado para Crohn:**
   - Identifica os alimentos **e a textura/preparo visível** (ex.: *"Frango desfiado, arroz branco e cenoura cozida"* vs. *"Salada crua / fritura"*) — informação útil para cruzar depois com a resposta do intestino, sem precisar digitar.
   - Identifica gentilmente os grupos nutritivos presentes (*proteína, energia/carboidrato, hidratação/vegetal cozido*) para acompanhar a nutrição da semana.
3. **Proporção consumida sem culpa:** junto da foto, um seletor simples de 1 toque:
   - `Comi tudo` · `Comi metade / Boa parte` · `Só umas garfadas (o que deu hoje)` — assim a foto de um prato do qual só desceu um terço registra a realidade sem distorcer os dados nem gerar cobrança.

---

### Pilar E — Parte Psicológica & Eixo Intestino-Cérebro

Redesenhada para **quem come pouco, sente medo de passar mal ou frustração com o próprio corpo**:

#### 1. Micro-check-in em 2 tempos (Como foi comer + Como o intestino reagiu)
- **Na hora da refeição (3–5 segundos, por chips):**
  - **Estado emocional / apetite:** `Com fome real e tranquilo` · `Sem fome, mas comi pra me cuidar` · `Com medo de passar mal / Tenso` · `Enjoado / Estômago fechado` · `Exausto pra preparar` · `Frustrado / Desanimado` · `Comi com prazer!`
  - **Quanto consegui comer:** `Porção normal` · `Porção pequena` · `Líquido / Suave` · `Não consegui comer agora`
- **Retorno digestivo (1 toque rápido, na hora ou horas depois):**
  - Como no Crohn a reação costuma vir **2 a 6 horas depois**, cada refeição registrada tem 3 botões discretos para marcar depois (ou na refeição seguinte):
  - `Caiu super bem (Seguro)` · `Estufou / Desconforto leve` · `Deu dor / Urgência`

#### 2. Botão "Tá difícil comer agora" (Apoio Psicogastro Antes da Refeição)
Para momentos de **bloqueio, ansiedade antecipatória, enjoo ou zero apetite**:
- **Regulação rápida do Eixo Intestino-Cérebro (60s):** guia uma pausa curta de respiração diafragmática lenta antes de tentar comer (comprovada na psicogastroenterologia para reduzir o tônus simpático/espasmo intestinal e diminuir a náusea por ansiedade).
- **Redução da montanha ("Regra das 3 colheradas"):** tira o peso do "preciso almoçar um prato inteiro", sugerindo começar com uma micro-porção morna/segura, devagar, sabendo que parar na metade é permitido.
- **Sugestão imediata de substituição segura:** mostra 2 opções do *Resgate de Apetite Zero* já toleradas em dias parecidos.

#### 3. Acolhimento para "Comi algo que me fez mal" ou "Passei o dia sem comer"
- **Espaço de desabafo e acolhimento (TCC):** registro livre de como está se sentindo (*ansioso, culpado, com dor, cansado da doença*).
- **Quebra da autocrítica:** monta um **plano de recuperação suave para as próximas 24h** (hidratação/soro, caldos, comida macia nos próximos blocos) sem julgamento.

#### 4. Padrões Inteligentes SEM criar Fobia Alimentar (+ Resumo para Médico/Nutri)
Na tela de Padrões (`StatsPage` do Design System):
- **Proteção contra falsos gatilhos:** só sinaliza um ingrediente como "possível sensibilidade" quando o padrão se repete em dias **estáveis** — separando quando o desconforto veio de **alta ansiedade/estresse ou crise já ativa**, evitando cortar comidas inocentes por medo.
- **Mapa de Comidas Mais Confiáveis (*Top Safe Foods*):** destaca os pratos mais marcados como `Caiu super bem` + `Fácil de comer`.
- **Termômetro Gentil de Nutrição & Janela de Apetite:** mostra quantos blocos foram nutridos na semana (contando pequenas porções e resgates como sucesso) e em quais horários do dia o estômago costuma aceitar melhor comida.
- **Relatório de Consulta (Gastro / Nutricionista):** gera um resumo limpo dos últimos 30 dias (fases de remissão vs. dias sensíveis, frequência alimentar real, alimentos mais tolerados e sintomas) para levar em consultas.

---

## 3. Fluxo Diário sem Fricção

```mermaid
flowchart TD
    Estado["Topo do Dia: Estável | Sensível | Crise"] --> Bloco["4 Blocos: Café · Almoço · Tarde · Janta"]
    Bloco --> Ok["1 Toque: 'Comi o planejado' (Tudo / Parte)"]
    Bloco --> Foto["Foto rápida (App ou Hermes) -> IA lê o prato e preparo"]
    Bloco --> Dif["Botão: 'Tá difícil comer' -> Respiração + Opção Segura de 5 min"]
    Ok --> Check["Chips rápidos: Apetite / Emoção"]
    Foto --> Check
    Dif --> Check
    Check --> Digest["Horas depois (1 toque opcional): 'Caiu bem' | 'Desconforto' | 'Dor'"]
```

---

## 4. Integração com o Ecossistema Makima e Identidade

- **Nami** ([`agents/nami/tools_shopping.py`](../../agents/nami/tools_shopping.py)): envio consolidado da semana + reposição do *Kit Salva-Vidas* direto para a lista `"Mercado"`.
- **Violet & Kurisu** ([`agents/journal/AGENTS.md`](../../agents/journal/AGENTS.md)): cruzamento opcional de **picos de estresse/ansiedade no diário da Violet** com **dias de intestino sensível ou falta de apetite** (eixo intestino-cérebro em dados reais) + notas de receitas/consultas no Caderno da Kurisu se desejado.
- **Kaguya**: lembretes gentis nos horários da "janela de melhor apetite" (sem tom de cobrança) e tarefa opcional de *meal prep* em dia bom.
- **Komi** ([`agents/komi/integration.py`](../../agents/komi/integration.py)): vínculo opcional `@Pessoa` em refeições sociais (eventos sociais costumam gerar ansiedade extra em quem tem Crohn).
- **Design System v3 ("Vidro Líquido"):** `AppShell` padrão, **Verde Sálvia / Matcha (`hue: 145, chroma: 0.13`)** — faixa cromática calmante e ainda inédita em [`webapp/frontend/src/design/agents.json`](../../webapp/frontend/src/design/agents.json).
- **Candidatos de Personagem:**
  - **Senshi** (*Dungeon Meshi*): guardião que cuida para ninguém do grupo ficar fraco ou sem comer, adapta o preparo (caldos, cozidos macios) para o corpo aguentar a jornada.
  - **Maomao** (*Kusuriya no Hitorigoto*): olhar calmo de boticária/investigadora sobre como cada ingrediente, preparo e estado do corpo reage — zero julgamento moral, pura curiosidade cuidadosa.
  - **Megumi Tadokoro** (*Shokugeki no Soma*): especialista em hospitalidade e comida quentinha, gentil e reconfortante (*comfort food* leve, chás, caldos) que acalma quem está ansioso ou exausto.

---

## 5. Proposta de Telas no Webapp (`AppShell`)

1. **Hoje & Semana (Início):** seletor de estado do dia (`Estável` / `Sensível` / `Crise`) + os 4 blocos do dia (`Café da manhã`, `Almoço`, `Café da tarde`, `Janta`) com 1 toque (`Comi o planejado` / `Foto` / `Tá difícil comer`) + grade dos 7 dias da semana e botão `Gerar lista na Nami`.
2. **Diário Visual & Bem-Estar:** linha do tempo com as fotos dos pratos, proporção consumida, emoção/apetite, retorno digestivo (`Caiu bem` / `Desconforto` / `Dor`) e acolhimento psicológico.
3. **Receitas & Comidas Seguras:** catálogo pessoal com importador por IA, tags de digestibilidade (`Crise`, `Macia`, `Alta densidade`, `Remissão`), prateleira de *Resgate de 5 min* e **Modo Cozinha**.
4. **Padrões & Consulta (`StatsPage`):** *Top Safe Foods*, termômetro gentil de nutrição, janela de apetite, cruzamento estresse × sintomas sem falsos alarmes e resumo exportável para gastro/nutricionista.

---

## 6. Decisões em Aberto para Quando Retomar (`speckit-specify` / `speckit-clarify`)

1. **Personagem e nome do pacote/rota:** escolher personagem definitivo (ex.: `senshi`, `maomao`, `megumi` ou outro), retrato e direção de arte.
2. **Profundidade dos sintomas do Crohn:** confirmar se apenas `Estado do Dia` + `Retorno pós-refeição (3 níveis)` basta ou se vale incluir marcadores extras do dia (enjoo, fadiga, idas ao banheiro, dia de medicação/biológico).
3. **Suplementos e hidratação:** decidir se entra bloco discreto opcional para hidratação/soro e suplementos nutricionais/vitaminas (ex.: Modulen/shakes, ferro, B12, vit. D).
4. **Canal prioritário da foto e fatiamento:** definir prioridade entre foto via **Webapp** vs. **Hermes (WhatsApp/Telegram)** (ambos viáveis) e validar a divisão em 3–4 fatias incrementais:
   - *Fatia 1:* Estado do Dia + Planejamento dos 4 blocos (Hoje/Semana) + Registro rápido com Foto/Gemini Vision + Check-in emocional e digestivo.
   - *Fatia 2:* Receitas com tags de digestibilidade + Comidas Seguras/Resgate + Modo Cozinha + Lista de Compras integrada com a Nami.
   - *Fatia 3:* Apoio Psicogastro ("Tá difícil comer" / TCC) + Padrões/Insights sem fobia alimentar + Relatório para médico/nutri + Pontes (Violet/Kurisu/Komi/Kaguya).
