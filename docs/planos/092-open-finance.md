# Pesquisa: Open Finance para Itaú e Nubank na Nami (spec 092, US 9, FR-048/049)

**Data da pesquisa:** 25/12/2026 · **Escopo:** apenas pesquisa pública (sem criar conta nem enviar dados pessoais).

## Resumo e recomendação

**Vale testar como complemento opcional — principalmente para o Itaú — mas NÃO substitui a notificação do celular (Nubank) nem a importação de arquivo.**

- **Por que vale considerar:** o **Pluggy Passport** (novo nome do **Meu Pluggy**) é **gratuito** para 1 pessoa, usa o Open Finance regulado pelo Banco Central (sem senha do banco), cobre **Itaú e Nubank (conta e cartão)** e atualiza sozinho 1× por dia. Para o Itaú — onde a notificação de compra costuma falhar — e para reduzir o trabalho manual de lembrar de importar extratos, ajuda bastante.
- **Por que não substitui tudo:** as compras **não chegam na hora** (atraso de até 24h do robô + 1 a 2 dias no cartão de crédito), e todo o seu histórico bancário fica **guardado nos servidores da Pluggy** enquanto a conexão estiver ativa.
- **Quando NÃO vale:** se você não quiser seus extratos espelhados na nuvem de um terceiro, ou se notificação Android + e-mail da Lucy + importação pontual de CSV/OFX já resolverem sem esforço.

---

## 1. Meu Pluggy e alternativas cobrem Itaú e Nubank (conta e cartão)?

O **Meu Pluggy** agora se chama **Pluggy Passport** (`meu.pluggy.ai` redireciona para `passport.pluggy.ai`).

| Opção | Cobre Itaú (conta e cartão)? | Cobre Nubank (conta e cartão)? | Serve para uso pessoal na Nami? |
|---|---|---|---|
| **Pluggy Passport** (antigo Meu Pluggy) | **Sim** (conta, extrato, cartão, fatura fechada e agendamentos futuros) | **Sim** (conta, extrato, cartão e fatura fechada) | **Sim**, via API pessoal (e também MCP). |
| **Malvo** (`malvo.io`) | Provável (usa Celcoin e Pluggy por baixo; cita Itaú no site) | Provável (cita Nubank no site) | **Sim**, tem plano Personal pago, mas adiciona mais um intermediário. |
| **Belvo, Klavi, Lina Open X, TecnoSpeed** | Sim (rede Open Finance) | Sim (rede Open Finance) | **Não** — vendem só para empresas (B2B/CNPJ), não para 1 pessoa física. |
| **Conexão direta ao Open Finance Brasil** | — | — | **Não** — o Banco Central só libera acesso direto para instituições autorizadas (regra da Resolução Conjunta nº 1/2020). |
| **Apps prontos (Mobills, Organizze)** | Sim, dentro do app deles | Sim, dentro do app deles | **Não** — não oferecem API pessoal para mandar os dados para a Nami. |

> **Detalhe útil:** a Pluggy **não puxa boletos a vencer (DDA)**; ela só vê boletos já pagos ou pagamentos já agendados na conta (no Itaú, agendamentos aparecem até 90 dias à frente).

---

## 2. Custo para uso pessoal de uma pessoa

- **Pluggy Passport (uso pessoal):** **R$ 0 (grátis)** para ler apenas as suas próprias contas, com limite de **até 5 conexões ativas no mesmo CPF** (contas PJ suas também contam). Itaú + Nubank usam 2 de 5.
  - *Atenção:* a própria central de ajuda avisa que o botão **"Acesso via API" ainda não aparece para todas as contas**; se não aparecer, é preciso pedir ao suporte (`meu-suporte@pluggy.ai`).
- **Pluggy comercial (plano Dados):** a partir de **R$ 2.500/mês** (inviável para 1 pessoa).
- **Malvo Personal:** **R$ 79/mês** (até 10 conexões ativas).
- **Belvo / Klavi / Lina / TecnoSpeed:** só contrato empresarial sob consulta.

---

## 3. Onde ficam os dados e quem os vê?

No **Pluggy Passport** (operado pela **Pluggy Brasil Instituição de Pagamento LTDA**, CNPJ `37.943.755/0001-30`, regulada pelo Banco Central):

- **Senha do banco:** nunca é informada à Pluggy. Você autoriza dentro do app/site do Itaú e do Nubank.
- **Onde ficam:** enquanto a conexão existir, os dados (saldos, extratos, compras, faturas, limites e dados cadastrais) ficam **armazenados nos servidores da Pluggy** (criptografados) e a Makima puxa uma cópia pela API para o seu servidor. O Aviso de Privacidade admite **armazenamento fora do Brasil** via fornecedores de infraestrutura, sem informar em qual país/nuvem.
- **Quem vê:**
  1. A **própria Pluggy** (acesso interno restrito) e seus **fornecedores de infraestrutura/hospedagem**.
  2. **Só os apps que você autorizar** (no caso, a sua Makima). A Pluggy diz que **não vende dados**, mas o aviso de privacidade permite usá-los em **estudos, estatísticas e melhoria do produto** (preferencialmente anonimizados/agregados).
  3. **Órgãos reguladores/Justiça**, se houver obrigação legal.
- **Como sair:** você revoga o acesso no app do banco ou em `passport.pluggy.ai/revoke` (ou apaga a conta). Dados operacionais são excluídos/anonimizados em até **30 dias** e backups em até **7 dias** (registros de consentimento ficam guardados por obrigação legal — 5 anos no Open Finance).

*(Na Malvo, os servidores da plataforma ficam na AWS nos EUA — `us-east-1` — além dos dados passarem por Celcoin ou Pluggy.)*

---

## 4. Renovação de consentimento

- **Regra atual do Banco Central:** desde a **Resolução Conjunta nº 7/2023**, acabou o limite obrigatório de 12 meses. O Open Finance permite **consentimento por prazo indeterminado** (você só revoga se quiser) e renovação simplificada.
- **Na Pluggy:** por padrão, ela pede **consentimento sem data de vencimento** (`expiresAt: null`), mas você pode escolher prazo menor na tela do banco se preferir.
- **Na prática:** se o consentimento vencer, for revogado ou o banco pedir nova confirmação por segurança, a sincronização para sozinha. Basta abrir a Carteira no Passport e tocar em **"Reconectar"** (confirmando no app do banco), sem perder o histórico.
- **Chave da API (`Client Secret`):** na documentação geral da Pluggy, segredos de API expiram a cada **180 dias** e precisam ser trocados (no fluxo antigo do Dashboard com conector MeuPluggy, a autorização durava 1 ano).

---

## 5. Atraso das transações

**Não é em tempo real.** Espere dois atrasos somados:

1. **Robô do Pluggy Passport:** atualiza cada banco **1 vez a cada 24 horas**, automaticamente. A API pessoal **não permite forçar atualização** (`PATCH`); para atualizar antes das 24h, só abrindo o site do Passport na mão e clicando em "Atualizar".
2. **Processamento do banco (principalmente cartão):** compras no cartão costumam ficar como **pendentes** até o banco confirmar (em geral 24h a 48h, podendo levar mais em fim de semana). Além disso, no Open Finance a **fatura aberta não vem como fatura fechada (`Bill`)** — só quando fecha — e compras parceladas normalmente chegam parcela a parcela, não todas de uma vez.
3. **Limites do Open Finance:** o Banco Central limita cada CPF+banco a 240 leituras/mês de transações recentes e 30/mês de faturas. Com 1 atualização por dia em uma única conexão por banco, **não chega perto do limite** (só estoura se conectar o mesmo banco em vários apps repetidos).

Na primeira conexão, a Pluggy traz até **12 meses** de histórico; depois, confere sempre os últimos **7 dias** para pegar ajustes e compensações.

---

## 6. O que o dono teria de fazer se decidir ativar

1. Criar conta gratuita em `https://passport.pluggy.ai` e validar o CPF.
2. Conectar **Itaú** e **Nubank** na Carteira (autorizando nos apps dos dois bancos).
3. Abrir **Acesso via API** no Passport (se a opção não aparecer, enviar e-mail para `meu-suporte@pluggy.ai` pedindo liberação), marcar Itaú e Nubank, gerar `Client ID` e `Client Secret` (o segredo só aparece uma vez) e copiar o `itemId` de cada banco.
4. Configurar essas credenciais na Makima e ligar uma rotina diária na Nami para importar as transações novas na caixa **"Pra conferir"**, passando pela mesma conciliação que já evita duplicar com notificação e e-mail.
5. Só mexer de novo quando a Nami avisar que a conexão pediu reconexão (ou quando o `Client Secret` precisar de renovação).

---

## O que não consegui confirmar (sem criar conta real)

1. **Se o "Acesso via API" vem liberado na hora para conta nova:** a ajuda do Passport diz que ainda não está disponível para todas as contas.
2. **Qualidade exata dos dados de cartão PF de Itaú e Nubank:** a tabela da Pluggy junta Pessoa Física e Jurídica na mesma linha (🟢 para ambos); só conectando uma conta real dá para confirmar nome da loja, parcelas e atraso exato de cada um.
3. **Nuvem e país exatos onde a Pluggy guarda os dados:** o Aviso de Privacidade admite transferência internacional, mas não lista provedor (AWS/GCP) nem região.
4. **Expiração do `Client Secret` e webhooks no fluxo novo do Passport:** a doc geral fala em 180 dias para `Client Secret` e a página do Passport menciona webhooks, mas não há confirmação pública de como ambos se comportam na conta pessoal sem entrar no painel.
5. **Se Itaú ou Nubank impõem prazo menor que indeterminado** na tela de consentimento hoje.
6. **Cobertura detalhada de cartão PF na Malvo:** não há tabela pública por banco/produto.

---

## Fontes (todas conferidas em 25/12/2026)

- Pluggy Passport (visão geral, grátis para uso pessoal, mudança de Meu Pluggy para Passport): https://www.pluggy.ai/passport e https://passport.pluggy.ai/
- Guia oficial da API pessoal do Passport: https://passport.pluggy.ai/api-guide · https://docs.pluggy.ai/en/docs/guides/meu-pluggy-personal-use · https://github.com/pluggyai/meu-pluggy (último commit em 16/12/2026)
- Central de ajuda do Passport (limite de 5 conexões, sync a cada 24h, disponibilidade gradual da API, exclusão): https://passport.pluggy.ai/support
- Aviso de Privacidade – Meu Pluggy (Versão 1, atualizado em 02/12/2026): https://passport.pluggy.ai/legal/privacidade
- Cobertura de instituições Open Finance na Pluggy (Itaú e Nubank): https://docs.pluggy.ai/en/docs/open-finance/institutions-coverage
- Comportamento de sync, Meu Pluggy (24h, sem atualização manual via API), cartões, faturas, agendamentos do Itaú e limites operacionais: https://docs.pluggy.ai/en/docs/connections/item · https://docs.pluggy.ai/en/docs/open-finance/considerations-faq · https://docs.pluggy.ai/en/docs/open-finance/rate-limits · https://docs.pluggy.ai/en/docs/products/credit-card-bills · https://docs.pluggy.ai/en/docs/products/transactions
- Consentimentos e expiração na Pluggy: https://docs.pluggy.ai/en/docs/connections/consents
- Proteção de dados e validade de `Client Secret` (180 dias) na Pluggy: https://docs.pluggy.ai/en/docs/security/data-protection · https://docs.pluggy.ai/en/docs/security/overview
- Preços comerciais da Pluggy (Dados a partir de R$ 2.500/mês): https://www.pluggy.ai/precos
- Banco Central — Open Finance (regra de instituição receptora e fim do limite fixo de 12 meses): Resolução Conjunta nº 1/2020 (04/05/2020) https://www.bcb.gov.br/estabilidadefinanceira/exibenormativo?tipo=Resolu%C3%A7%C3%A3o%20Conjunta&numero=1 e Resolução Conjunta nº 7/2023 (26/10/2023) https://www.bcb.gov.br/estabilidadefinanceira/exibenormativo?tipo=Resolu%C3%A7%C3%A3o%20Conjunta&numero=7
- Malvo (plano Personal R$ 79/mês, privacidade e subprocessadores AWS `us-east-1`/Celcoin/Pluggy, atualizados em 03/09/2026 e 17/12/2026): https://malvo.io/mudanca-de-plano · https://malvo.io/privacy · https://malvo.io/subprocessors
- Alternativas B2B (Belvo, Klavi, Lina Open X): https://developers.belvo.com/ · https://klavi.ai/ · https://linaopenx.com.br/
