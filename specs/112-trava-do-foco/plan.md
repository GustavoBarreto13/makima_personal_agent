# Implementation Plan: Trava do Foco no celular

**Branch**: `111-timer-visual` | **Date**: 2026-12-31 | **Spec**: [spec.md](spec.md)

## Summary

O código nativo (`FocusLock.kt`) decide tudo: fixar, soltar, acender a tela, contar os 15 segundos e encerrar. A tela (`FocusLock.tsx`) só mostra. No servidor, foco que chegou ao fim passa a ser concluído.

## Technical Context

**Language/Version**: Kotlin e Java no app Android; TypeScript com React 19; Python 3.12

**Primary Dependencies**: nenhuma nova. **Permissões do Android**: nenhuma nova

**Storage**: nenhuma coluna nova. No celular, o número do foco travado e a hora da saída ficam junto do aviso do foco

**Testing**: pytest com banco, teste Kotlin de regra pura

## Constitution Check

I a V: OK. Tudo na Kaguya, em português, sem tabela, dependência ou job novo.

## Decisões

| # | Decisão | Por quê |
|---|---|---|
| D1 | Fixação de tela do Android (`startLockTask`), sem ser dono do aparelho | É o máximo que um app comum pode. O bloqueio total exigiria restaurar o celular de fábrica |
| D2 | A trava guarda o número do foco e segue `FocusNotice.show/clear` | Pausar, retomar ou acabar em qualquer aparelho já passa por ali |
| D3 | A saída é decidida no nativo, por alarme exato e pela hora ao voltar | O Android congela o app em segundo plano: o JavaScript não conta tempo lá |
| D4 | Confere de novo 1 segundo depois de sair da frente | Apagar a tela também tira o app da frente, e o estado dela pode chegar atrasado |
| D5 | Encerrar usa a fila dos widgets, com a hora da saída | Funciona sem internet, tem Desfazer pronto e não vira "concluído" por chegar tarde |
| D6 | Brilho e primeiro toque tratados na janela nativa | O toque que acorda não chega aos botões |
| D7 | Fim alcançado = `completed`, por um caminho só para fechar, desistir e substituir | Uma regra, um lugar. `abandoned` fica para a pausa esquecida |

## Project Structure

```text
agents/kaguya/tools_focus.py                       # muda: fim alcançado e hora da saída
webapp/backend/widget_content.py, routers/widgets.py # muda: passo `leave`
webapp/frontend/android/app/src/main/java/br/com/gustavo/makima/
├── focus/FocusLock.kt                             # novo: a trava
├── focus/FocusNotice.kt, FocusNoticePlugin.kt, MainActivity.java, widgets/WidgetLog.kt # mudam
webapp/frontend/src/
├── focusLock/FocusLock.tsx, focusLock.css         # novo: a tela travada
├── native/focusNotice.ts, focusBell/prefs.ts      # mudam
└── pages/kaguya/components/FocusSession.tsx       # muda: opção e cadeado
```

## Riscos

- **Sem aparelho aqui**: compila e testa a regra; fixar, ligações e lembretes ficam para o teste do Gustavo no celular.
- **Fabricantes que mudam a fixação**: se falhar, vale a contagem dos 15 segundos.
