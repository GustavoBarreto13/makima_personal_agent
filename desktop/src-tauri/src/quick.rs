//! Makima Quick: um painel que abre por cima de qualquer programa com um atalho do teclado.

use crate::bridge::{require_site, SITE};
use crate::{lock, vault, windows};
use std::sync::atomic::{AtomicIsize, Ordering};
use tauri::{AppHandle, Manager, PhysicalPosition, WebviewUrl, WebviewWindow, WindowEvent};
use tauri_plugin_global_shortcut::{GlobalShortcutExt, ShortcutState};

/// Nome interno do painel.
pub const QUICK: &str = "quick";

/// Combinações oferecidas. Vazio = desligado. Uma lista curta evita combinação que o Windows já usa.
pub const SHORTCUTS: [&str; 5] = [
    "",
    "Ctrl+Alt+Space",
    "Ctrl+Shift+Space",
    "Alt+Shift+M",
    "Ctrl+Alt+M",
];

/// Tamanho do painel, sem contar a escala do monitor.
const SIZE: (f64, f64) = (640.0, 460.0);

/// Janela em que a pessoa estava, para devolver o foco. 0 = nenhuma.
#[derive(Default)]
pub struct QuickState(AtomicIsize);

/// Troca o atalho. Se o novo já é de outro programa, o anterior continua valendo.
pub fn change_shortcut(app: &AppHandle, old: &str, new: &str) -> Result<(), &'static str> {
    let shortcuts = app.global_shortcut();
    if !new.is_empty() && !shortcuts.is_registered(new) {
        shortcuts
            .on_shortcut(new, |app, _, event| {
                if event.state == ShortcutState::Pressed {
                    open(app);
                }
            })
            .map_err(|_| "atalho-em-uso")?;
    }
    if !old.is_empty() && old != new {
        let _ = shortcuts.unregister(old);
    }
    Ok(())
}

/// Janela que está em uso agora.
#[cfg(windows)]
fn foreground() -> isize {
    // SAFETY: só pergunta; não recebe nem guarda ponteiro nosso.
    unsafe { ::windows::Win32::UI::WindowsAndMessaging::GetForegroundWindow() }.0 as isize
}

/// Devolve o foco para a janela em que a pessoa estava.
#[cfg(windows)]
fn focus_back(window: isize) {
    use ::windows::Win32::Foundation::HWND;
    use ::windows::Win32::UI::WindowsAndMessaging::SetForegroundWindow;
    if window != 0 {
        // SAFETY: se a janela já fechou, o Windows só recusa o pedido.
        let _ = unsafe { SetForegroundWindow(HWND(window as _)) };
    }
}

#[cfg(not(windows))]
fn foreground() -> isize {
    0
}

#[cfg(not(windows))]
fn focus_back(_window: isize) {}

/// Põe o painel no monitor em que está o mouse, no alto e no centro.
fn place(window: &WebviewWindow) {
    let monitor = window
        .cursor_position()
        .ok()
        .and_then(|at| window.monitor_from_point(at.x, at.y).ok().flatten())
        .or_else(|| window.primary_monitor().ok().flatten());
    let Some(monitor) = monitor else {
        return;
    };
    // Conta pelo tamanho pedido: recém-criada, a janela ainda pode informar tamanho zero
    let width = (SIZE.0 * monitor.scale_factor()) as u32;
    let (at, area) = (monitor.position(), monitor.size());
    let _ = window.set_position(PhysicalPosition::new(
        at.x + (area.width.saturating_sub(width) / 2) as i32,
        at.y + (area.height / 6) as i32,
    ));
}

/// Mostra o painel já criado e avisa a página para focar o campo.
fn show(window: &WebviewWindow) {
    place(window);
    windows::bring_to_front(window);
    let _ = window.eval("window.dispatchEvent(new Event('makima:quick-open'))");
}

/// Abre o painel. Bloqueada ou sem conta, mostra a tela que resolve isso.
pub fn open(app: &AppHandle) {
    if lock::is_locked(app) || !matches!(vault::load(), Ok(Some(_))) {
        windows::show_makima(app);
        return;
    }
    let existing = app.get_webview_window(QUICK);
    // Já aberto: a captura pendente vem à frente, sem esquecer de onde a pessoa veio
    if !existing
        .as_ref()
        .is_some_and(|w| w.is_visible().unwrap_or(false))
    {
        let state = app.state::<QuickState>();
        state.0.store(foreground(), Ordering::SeqCst);
    }
    if let Some(window) = existing {
        show(&window);
        return;
    }
    let url = format!("{SITE}janela/registrar")
        .parse()
        .expect("endereço da Makima inválido");
    // Criar janela dentro de um evento trava o Windows; por isso vai à parte
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let built = windows::site_window(&app, QUICK, WebviewUrl::External(url))
            .inner_size(SIZE.0, SIZE.1)
            .decorations(false)
            .resizable(false)
            .always_on_top(true)
            .skip_taskbar(true)
            .visible(false)
            .build();
        if let Ok(window) = built {
            show(&window);
        }
    });
}

/// Esconde o painel e devolve o foco. O texto não enviado continua lá.
fn hide(app: &AppHandle) {
    if let Some(window) = app.get_webview_window(QUICK) {
        let _ = window.hide();
        focus_back(app.state::<QuickState>().0.swap(0, Ordering::SeqCst));
    }
}

/// Fechar o painel (Alt+F4) só esconde.
pub fn on_window_event(app: &AppHandle, label: &str, event: &WindowEvent) {
    if let (QUICK, WindowEvent::CloseRequested { api, .. }) = (label, event) {
        api.prevent_close();
        hide(app);
    }
}

/// O painel pediu para sair da frente (Esc ou registro salvo).
#[tauri::command]
pub async fn close_quick(window: WebviewWindow) -> Result<(), String> {
    require_site(&window)?;
    if window.label() == QUICK {
        hide(window.app_handle());
    }
    Ok(())
}
