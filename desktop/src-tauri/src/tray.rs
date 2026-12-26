//! Bandeja: o ícone perto do relógio, com as ações que valem agora, e o que acontece ao fechar.

use crate::prefs::{self, CloseAction};
use crate::{auth, imports, lock, mini, notices, quick, widgets, windows, MAIN};
use serde::Deserialize;
use tauri::menu::{Menu, MenuBuilder, MenuItemBuilder};
use tauri::tray::{MouseButton, MouseButtonState, TrayIconBuilder, TrayIconEvent};
use tauri::{
    AppHandle, Manager, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent, Wry,
};

/// Nome interno do ícone.
const TRAY: &str = "makima";
/// Janela que pergunta o que fazer ao fechar.
pub const CLOSE: &str = "close";

/// Monta o menu só com o que dá para fazer agora.
fn menu(app: &AppHandle) -> tauri::Result<Menu<Wry>> {
    let item = |id: &str, text: &str| MenuItemBuilder::with_id(id, text).build(app);
    let menu = MenuBuilder::new(app);
    if lock::is_locked(app) {
        return menu
            .item(&item("open", "Desbloquear a Makima")?)
            .separator()
            .item(&item("quit", "Sair")?)
            .build();
    }
    let prefs = prefs::current(app);
    let mut menu = menu.item(&item("open", "Abrir a Makima")?);
    // Sem conta aberta, estas janelas só mostrariam a tela de login
    if auth::has_account() {
        menu = menu
            .item(&item("quick", "Registrar")?)
            .item(&item("focus", "Foco")?)
            .item(&item("chat", "Conversar")?)
            .item(&item("send", "Enviar arquivo ou texto")?);
        if let Some(hidden) = widgets::hidden(app) {
            let text = if hidden {
                "Mostrar widgets"
            } else {
                "Esconder widgets"
            };
            menu = menu.item(&item("widgets", text)?);
        }
        let text = if prefs.character {
            "Esconder personagem"
        } else {
            "Mostrar personagem"
        };
        menu = menu.item(&item("character", text)?);
        if prefs.notices {
            let text = if notices::silenced(app) {
                "Voltar a avisar"
            } else {
                "Silenciar avisos por 1 hora"
            };
            menu = menu.separator().item(&item("silence", text)?);
        }
        if prefs.lock_enabled {
            menu = menu.item(&item("lock", "Bloquear agora")?);
        }
    }
    menu.separator().item(&item("quit", "Sair")?).build()
}

/// Refaz o menu depois de bloquear, entrar, sair ou mudar uma preferência.
pub fn refresh(app: &AppHandle) {
    if let (Some(tray), Ok(menu)) = (app.tray_by_id(TRAY), menu(app)) {
        let _ = tray.set_menu(Some(menu));
    }
}

/// Cria o ícone ao abrir o programa.
pub fn create(app: &AppHandle) -> tauri::Result<()> {
    let mut tray = TrayIconBuilder::with_id(TRAY)
        .tooltip("Makima")
        .menu(&menu(app)?)
        // Clique esquerdo abre a Makima; o menu fica no direito, como nos outros programas
        .show_menu_on_left_click(false)
        .on_menu_event(|app, event| run(app, event.id().as_ref()))
        .on_tray_icon_event(|tray, event| {
            if let TrayIconEvent::Click {
                button: MouseButton::Left,
                button_state: MouseButtonState::Up,
                ..
            } = event
            {
                windows::show_makima(tray.app_handle());
            }
        });
    if let Some(icon) = app.default_window_icon() {
        tray = tray.icon(icon.clone());
    }
    tray.build(app)?;
    Ok(())
}

/// Executa um item do menu.
fn run(app: &AppHandle, id: &str) {
    match id {
        "open" => windows::show_makima(app),
        "quick" => quick::open(app),
        "focus" => mini::open(app, mini::Kind::Foco, None),
        "chat" => mini::open(app, mini::Kind::Conversa, None),
        "send" => imports::open(app),
        "widgets" => {
            let _ = widgets::set_hidden(app, widgets::hidden(app) == Some(false));
        }
        "character" => {
            let on = prefs::current(app).character;
            let _ = prefs::set_character(app, !on);
        }
        "lock" => lock::lock(app, "bloqueado-botao"),
        "silence" => {
            notices::toggle_silence(app);
            refresh(app);
        }
        "quit" => app.exit(0),
        _ => {}
    }
}

/// Decide o que acontece ao fechar a janela principal ou a de bloqueio.
pub fn on_window_event(app: &AppHandle, label: &str, event: &WindowEvent) {
    let WindowEvent::CloseRequested { api, .. } = event else {
        return;
    };
    let action = prefs::current(app).close_action;
    match (label, action) {
        (MAIN | lock::LOCK, CloseAction::Tray) => {
            api.prevent_close();
            if let Some(window) = app.get_webview_window(label) {
                let _ = window.hide();
            }
        }
        (MAIN, CloseAction::Ask) => {
            api.prevent_close();
            ask(app);
        }
        // Fechar a tela de bloqueio encerra: deixá-la aberta e invisível confundiria
        (MAIN | lock::LOCK, _) => app.exit(0),
        _ => {}
    }
}

/// Mostra a pergunta "encerrar ou deixar na bandeja?".
fn ask(app: &AppHandle) {
    if let Some(open) = app.get_webview_window(CLOSE) {
        windows::bring_to_front(&open);
        return;
    }
    // Criar janela dentro do evento de outra janela trava o Windows; por isso vai à parte
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let built = WebviewWindowBuilder::new(&app, CLOSE, WebviewUrl::App("close.html".into()))
            .title("Makima")
            .inner_size(460.0, 440.0)
            .resizable(false)
            .minimizable(false)
            .maximizable(false)
            .always_on_top(true)
            .center()
            .on_navigation(crate::bridge::is_local)
            .build();
        if built.is_err() {
            app.exit(0); // sem a pergunta, vale o que a pessoa pediu: fechar
        }
    });
}

/// Resposta à pergunta de fechar.
#[derive(Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum Choice {
    Tray,
    Quit,
    Cancel,
}

/// Aplica a resposta e, se a pessoa quiser, guarda para as próximas vezes.
#[tauri::command]
pub async fn close_choice(
    window: WebviewWindow,
    choice: Choice,
    remember: bool,
) -> Result<(), String> {
    if window.label() != CLOSE {
        return Err("Esta página não pode usar os recursos do programa.".into());
    }
    let app = window.app_handle();
    let action = match choice {
        Choice::Cancel => {
            let _ = window.destroy();
            return Ok(());
        }
        Choice::Tray => CloseAction::Tray,
        Choice::Quit => CloseAction::Quit,
    };
    if remember {
        prefs::remember_close(app, action)?;
    }
    if action == CloseAction::Quit {
        app.exit(0);
        return Ok(());
    }
    if let Some(main) = app.get_webview_window(MAIN) {
        let _ = main.hide();
    }
    let _ = window.destroy();
    Ok(())
}
