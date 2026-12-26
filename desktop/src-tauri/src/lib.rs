//! Makima Desktop: abre o site publicado numa janela do Windows.
//!
//! O programa não copia as telas da Makima. Ele mostra o site, e por isso uma mudança publicada
//! aparece aqui sem reinstalar. Spec: `specs/093-makima-desktop/`.

mod auth;
mod bridge;
mod character;
mod diagnostics;
mod hello;
mod imports;
mod lock;
mod mini;
mod notices;
mod prefs;
mod quick;
mod routines;
mod startup;
mod tray;
mod updates;
mod vault;
mod voice;
mod widgets;
mod windows;

use tauri::Manager;
use tauri_plugin_autostart::MacosLauncher;
use tauri_plugin_window_state::StateFlags;

/// Nome interno da janela principal (os arquivos de `capabilities/` usam o mesmo nome).
pub const MAIN: &str = "main";
/// O Windows passa este argumento quando abre o programa sozinho.
const AUTOSTART: &str = "--com-o-windows";

/// Liga o programa e só termina quando ele é fechado.
pub fn run() {
    tauri::Builder::default()
        // Precisa ser o primeiro: abrir de novo traz a janela que já existe e encerra a cópia nova.
        // Duas cópias usariam a mesma credencial, e o servidor desconectaria o computador.
        .plugin(tauri_plugin_single_instance::init(|app, args, _folder| {
            // "Enviar para" e links `makima://` chegam aqui quando o programa já está aberto
            if !imports::receive(app, &args) || lock::is_locked(app) || !auth::has_account() {
                windows::show_makima(app);
            }
            imports::deliver(app);
        }))
        .plugin(tauri_plugin_autostart::init(
            MacosLauncher::LaunchAgent,
            Some(vec![AUTOSTART]),
        ))
        .plugin(tauri_plugin_global_shortcut::Builder::new().build())
        .plugin(tauri_plugin_updater::Builder::new().build())
        .plugin(tauri_plugin_opener::init())
        // Lembra tamanho e posição. Não lembra "visível", que mostraria a Makima estando bloqueada
        .plugin(
            tauri_plugin_window_state::Builder::default()
                .with_state_flags(StateFlags::SIZE | StateFlags::POSITION | StateFlags::MAXIMIZED)
                .with_denylist(&[lock::LOCK, tray::CLOSE, quick::QUICK])
                .build(),
        )
        .manage(auth::AuthState::default())
        .manage(lock::LockState::default())
        .manage(quick::QuickState::default())
        .manage(imports::ImportState::default())
        .manage(notices::NoticeState::default())
        .manage(voice::VoiceState::default())
        .on_window_event(|window, event| {
            let (app, label) = (window.app_handle(), window.label());
            lock::on_window_event(app, label, event);
            tray::on_window_event(app, label, event);
            quick::on_window_event(app, label, event);
            voice::on_window_event(app, event);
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
            windows::open_in_main,
            windows::toggle_fullscreen,
            tray::close_choice,
            updates::check_update,
            updates::install_update,
            updates::restore_previous,
            quick::close_quick,
            mini::open_mini,
            mini::toggle_pin,
            imports::take_import,
            imports::open_import,
            imports::capture_region,
            widgets::widgets_list,
            widgets::widget_add,
            widgets::widget_remove,
            widgets::widget_restore,
            widgets::widget_reveal,
            widgets::widgets_hide,
            widgets::drag_widget,
            routines::routines_get,
            routines::routines_save,
            routines::program_add,
            routines::program_remove,
            routines::program_restore,
            routines::program_open,
            voice::voice_start,
            voice::voice_stop,
            voice::voice_cancel,
            character::character_open,
            character::character_drag,
            character::character_hide
        ])
        .setup(|app| {
            let app = app.handle();
            prefs::load(app)?;
            widgets::load(app)?;
            routines::load(app)?;
            // Bloqueado, a Makima abre escondida e só aparece depois da identificação
            let locked = lock::start(app);
            let prefs = prefs::current(app);
            let args: Vec<String> = std::env::args().collect();
            imports::receive(app, &args);
            let quiet = prefs.start_minimized && args.iter().any(|a| a == AUTOSTART);
            windows::open_main(app, !locked && !quiet)?;
            if locked && !quiet {
                lock::open_window(app, false)?;
            }
            tray::create(app)?;
            // Outro programa pode ter pegado o atalho desde ontem: a Makima abre mesmo assim
            if quick::change_shortcut(app, "", &prefs.quick_shortcut).is_err() {
                diagnostics::record(app, "atalho-em-uso", None);
            }
            notices::watch(app);
            lock::watch(app);
            Ok(())
        })
        .run(tauri::generate_context!())
        .expect("erro ao abrir a Makima");
}
