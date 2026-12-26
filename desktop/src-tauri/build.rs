//! Preparação antes de compilar.
//!
//! Declara os comandos que uma página pode pedir ao programa. Isso é importante: comando NÃO
//! declarado aqui fica liberado para todas as janelas. Declarado, só funciona onde um arquivo
//! de `capabilities/` permitir. Comando novo entra nesta lista e em `contracts/bridge.md`.

fn main() {
    let commands = tauri_build::AppManifest::new().commands(&[
        "desktop_info",
        "connect",
        "sign_in",
        "cancel_sign_in",
        "sign_out",
        "clear_local_data",
        "get_prefs",
        "set_pref",
        "lock_now",
        "lock_info",
        "unlock",
        "cancel_unlock",
        "open_agent_window",
        "open_in_main",
        "toggle_fullscreen",
        "close_choice",
        "check_update",
        "install_update",
        "restore_previous",
        "close_quick",
        "open_mini",
        "toggle_pin",
        "take_import",
        "open_import",
        "capture_region",
        "widgets_list",
        "widget_add",
        "widget_remove",
        "widget_restore",
        "widget_reveal",
        "widgets_hide",
        "drag_widget",
        "routines_get",
        "routines_save",
        "program_add",
        "program_remove",
        "program_restore",
        "program_open",
        "voice_start",
        "voice_stop",
        "voice_cancel",
        "character_open",
        "character_drag",
        "character_hide",
    ]);
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(commands))
        .expect("falha ao preparar o programa");
}
