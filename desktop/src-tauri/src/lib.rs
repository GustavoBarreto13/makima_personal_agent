//! Makima Desktop: abre o site publicado numa janela do Windows.
//!
//! O programa não copia as telas da Makima. Ele mostra o site, e por isso uma mudança publicada
//! aparece aqui sem reinstalar. Spec: `specs/093-makima-desktop/`.

mod auth;
mod bridge;
mod diagnostics;
mod hello;
mod lock;
mod prefs;
mod startup;
mod vault;

use bridge::{classify, Destination};
use tauri::webview::NewWindowResponse;
use tauri::{AppHandle, Manager, Url, WebviewUrl, WebviewWindowBuilder};
use tauri_plugin_opener::OpenerExt;

/// Nome interno da janela principal (os arquivos de `capabilities/` usam o mesmo nome).
pub const MAIN: &str = "main";

/// Abre um endereço no navegador padrão. Uma falha aqui não pode derrubar o programa.
fn open_in_browser(app: &AppHandle, url: &Url) {
    if app.opener().open_url(url.as_str(), None::<&str>).is_err() {
        // Sem o endereço na mensagem, porque ele pode conter informação pessoal.
        eprintln!("não foi possível abrir um link no navegador");
    }
}

/// Cria a janela principal e define o que acontece quando alguém clica num link.
fn open_main_window(app: &AppHandle, visible: bool) -> tauri::Result<()> {
    let for_links = app.clone();
    let for_popups = app.clone();

    // Começa na tela local "conectando"; `startup::connect` troca pelo site quando ele responde.
    WebviewWindowBuilder::new(app, MAIN, WebviewUrl::App("index.html".into()))
        .title("Makima")
        .inner_size(1280.0, 820.0)
        .min_inner_size(400.0, 560.0)
        .visible(visible)
        // Link comum: o site continua na janela; o resto vai para o navegador, que não tem ponte.
        .on_navigation(move |url| match classify(url) {
            Destination::Inside => true,
            Destination::Browser => {
                open_in_browser(&for_links, url);
                false
            }
            Destination::Blocked => false,
        })
        // Link que pediria uma janela nova: nunca cria uma janela sem as regras acima.
        .on_new_window(move |url, _| {
            match classify(&url) {
                Destination::Inside => {
                    if let Some(window) = for_popups.get_webview_window(MAIN) {
                        let _ = window.navigate(url);
                    }
                }
                Destination::Browser => open_in_browser(&for_popups, &url),
                Destination::Blocked => {}
            }
            NewWindowResponse::Deny
        })
        .build()?;
    Ok(())
}

/// Liga o programa e só termina quando ele é fechado.
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .manage(auth::AuthState::default())
        .manage(lock::LockState::default())
        .on_window_event(|window, event| {
            lock::on_window_event(window.app_handle(), window.label(), event)
        })
        .invoke_handler(tauri::generate_handler![
            bridge::desktop_info,
            startup::connect,
            auth::sign_in,
            auth::cancel_sign_in,
            auth::sign_out,
            auth::clear_local_data,
            prefs::get_prefs,
            prefs::set_pref,
            lock::lock_now,
            lock::lock_info,
            lock::unlock,
            lock::cancel_unlock
        ])
        .setup(|app| {
            let app = app.handle();
            prefs::load(app)?;
            // Bloqueado, a Makima abre escondida e só aparece depois da identificação
            let locked = lock::start(app);
            open_main_window(app, !locked)?;
            if locked {
                lock::open_window(app, false)?;
            }
            lock::watch(app);
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("erro ao abrir a Makima");
}
