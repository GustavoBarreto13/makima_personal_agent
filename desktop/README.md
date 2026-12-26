# Makima Desktop

Programa para Windows que abre o site da Makima e acrescenta recursos do sistema.

## Instalação

Use o instalador `Makima_<versão>_x64-setup.exe`. Ele ainda não tem assinatura, então o Windows pode mostrar "O Windows protegeu o computador". Escolha **Mais informações** e depois **Executar assim mesmo**, só se o arquivo veio de uma compilação sua.

## Compilar

**No GitHub:** aba Actions → Makima Desktop → Run workflow. O botão só aparece quando `desktop.yml` está na `master`.

**No Windows:** com Rust, Node 22 e as ferramentas de C++ da Microsoft:

```bash
cd desktop
npm ci
npm test
npm run build
```

O instalador fica em `src-tauri/target/release/bundle/nsis/`.

**No Linux (experimental):** `npx tauri build --runner cargo-xwin --target x86_64-pc-windows-msvc`, com `cargo-xwin`, `lld`, `clang` e NSIS 3.10 ou mais novo. O NSIS do Debian 12 é antigo e falha.

## Publicar uma versão

**Uma vez só**, em GitHub → Settings → Secrets and variables → Actions, criar dois segredos:

- `TAURI_SIGNING_PRIVATE_KEY`: o conteúdo do arquivo `updater.key`, guardado no servidor fora do repositório. Guarde também uma cópia no seu gerenciador de senhas: sem essa chave, os programas instalados não atualizam mais.
- `TAURI_SIGNING_PRIVATE_KEY_PASSWORD`: a senha da chave. Se ela não tem senha, não crie este.

**A cada versão:** aumentar `version` em `package.json`, levar à `master` e usar Actions → Makima Desktop → Run workflow, marcando **Publicar**. Sem marcar, sai só um instalador de teste.

**Certificado do Windows (opcional, pago).** A assinatura acima protege as atualizações, mas não tira o alerta "O Windows protegeu o computador" da primeira instalação. Para uso próprio, dá para seguir sem ele.

## Medir o consumo

Com o programa aberto e parado: `powershell -ExecutionPolicy Bypass -File scripts\medir.ps1`.

## Referência completa

[AGENTS.md](AGENTS.md) e `specs/093-makima-desktop/`.
