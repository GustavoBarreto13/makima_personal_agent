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
mod windows;

use tauri::Manager;
use tauri_plugin_window_state::StateFlags;

/// Nome interno da janela principal (os arquivos de `capabilities/` usam o mesmo nome).
pub const MAIN: &str = "main";

/// Liga o programa e só termina quando ele é fechado.
pub fn run() {
    tauri::Builder::default()
        // Precisa ser o primeiro: abrir de novo traz a janela que já existe e encerra a cópia nova.
        // Duas cópias usariam a mesma credencial, e o servidor desconectaria o computador.
        .plugin(tauri_plugin_single_instance::init(|app, _args, _folder| {
            windows::show_makima(app)
        }))
        .plugin(tauri_plugin_opener::init())
        // Lembra tamanho e posição. Não lembra "visível", que mostraria a Makima estando bloqueada
        .plugin(
            tauri_plugin_window_state::Builder::default()
                .with_state_flags(StateFlags::SIZE | StateFlags::POSITION | StateFlags::MAXIMIZED)
                .with_denylist(&[lock::LOCK])
                .build(),
        )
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
            lock::cancel_unlock,
            windows::open_agent_window,
            windows::toggle_fullscreen
        ])
        .setup(|app| {
            let app = app.handle();
            prefs::load(app)?;
            // Bloqueado, a Makima abre escondida e só aparece depois da identificação
            let locked = lock::start(app);
            windows::open_main(app, !locked)?;
            if locked {
                lock::open_window(app, false)?;
            }
            lock::watch(app);
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("erro ao abrir a Makima");
}
