//! Personagem na tela: um retrato pequeno por cima das janelas. Clicar abre a conversa.
//!
//! Vem desligada. Não tem som nem animação em repouso, e some no bloqueio, em tela cheia e em
//! apresentação.

use crate::{auth, bridge::is_local, lock, mini, prefs};
use std::sync::atomic::{AtomicBool, Ordering};
use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindow, WebviewWindowBuilder};

/// Nome interno da janela (`capabilities/character.json` usa o mesmo).
pub const CHARACTER: &str = "personagem";
/// Lado da janela. O retrato ocupa menos, para sobrar lugar para o botão de esconder.
const SIDE: f64 = 112.0;
/// A janela está nascendo? A vigia passa a cada poucos segundos e não pode criar outra.
static OPENING: AtomicBool = AtomicBool::new(false);

/// A pessoa está em tela cheia, num jogo ou apresentando?
#[cfg(windows)]
fn presenting() -> bool {
    use ::windows::Win32::UI::Shell::{
        SHQueryUserNotificationState, QUNS_BUSY, QUNS_PRESENTATION_MODE,
        QUNS_RUNNING_D3D_FULL_SCREEN,
    };
    // SAFETY: só consulta o Windows; não recebe nada nosso.
    let state = unsafe { SHQueryUserNotificationState() };
    state.is_ok_and(|s| {
        [
            QUNS_BUSY,
            QUNS_PRESENTATION_MODE,
            QUNS_RUNNING_D3D_FULL_SCREEN,
        ]
        .contains(&s)
    })
}

#[cfg(not(windows))]
fn presenting() -> bool {
    false
}

/// Mostra, esconde ou fecha a personagem, conforme a preferência e o momento.
pub fn refresh(app: &AppHandle) {
    let window = app.get_webview_window(CHARACTER);
    if !prefs::current(app).character || !auth::has_account() {
        if let Some(window) = window {
            let _ = window.destroy();
        }
        return;
    }
    let show = !lock::is_locked(app) && !presenting();
    match window {
        Some(window) => {
            let visible = window.is_visible().unwrap_or(false);
            if show && !visible {
                let _ = window.show();
            } else if !show && visible {
                let _ = window.hide();
            }
        }
        None if show && !OPENING.swap(true, Ordering::SeqCst) => {
            // Criar janela dentro de um evento trava o Windows; por isso vai à parte
            let app = app.clone();
            tauri::async_runtime::spawn(async move {
                let _ = open(&app);
                OPENING.store(false, Ordering::SeqCst);
            });
        }
        None => {}
    }
}

fn open(app: &AppHandle) -> tauri::Result<()> {
    WebviewWindowBuilder::new(app, CHARACTER, WebviewUrl::App("character.html".into()))
        .title("Makima")
        .inner_size(SIDE, SIDE)
        .resizable(false)
        .decorations(false)
        .transparent(true)
        .shadow(false)
        .skip_taskbar(true)
        .always_on_top(true)
        // Aparecer não pode roubar o teclado de outro programa
        .focused(false)
        .on_navigation(is_local)
        .build()?;
    Ok(())
}

/// Só a própria personagem pode pedir.
fn require_character(window: &WebviewWindow) -> Result<(), &'static str> {
    (window.label() == CHARACTER)
        .then_some(())
        .ok_or("Esta página não pode usar os recursos do programa.")
}

/// Abre a conversa em janela pequena.
#[tauri::command]
pub async fn character_open(window: WebviewWindow) -> Result<(), &'static str> {
    require_character(&window)?;
    mini::open(window.app_handle(), mini::Kind::Conversa, None);
    Ok(())
}

/// Começa a arrastar.
#[tauri::command]
pub async fn character_drag(window: WebviewWindow) -> Result<(), &'static str> {
    require_character(&window)?;
    window.start_dragging().map_err(|_| "janela")
}

/// Esconde de vez. Volta pela bandeja ou por Preferências.
#[tauri::command]
pub async fn character_hide(window: WebviewWindow) -> Result<(), String> {
    require_character(&window)?;
    prefs::set_character(window.app_handle(), false)
}
