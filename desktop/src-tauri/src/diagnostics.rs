//! Registro de acontecimentos, para entender um problema depois.
//!
//! Só aceita códigos fixos, escritos no próprio programa (`&'static str`), e um número. Assim é
//! impossível gravar por engano um endereço, um token ou algo que a pessoa escreveu.

use std::fs::{self, OpenOptions};
use std::io::Write;
use tauri::webview::cookie::time::OffsetDateTime;
use tauri::{AppHandle, Manager};

/// Acima deste tamanho o arquivo recomeça, para nunca crescer sem limite.
const MAX_BYTES: u64 = 256 * 1024;

/// Acrescenta uma linha a `makima.log`. Uma falha aqui nunca atrapalha o uso do programa.
pub fn record(app: &AppHandle, code: &'static str, number: Option<u16>) {
    let Ok(folder) = app.path().app_log_dir() else {
        return;
    };
    let _ = fs::create_dir_all(&folder);
    let file = folder.join("makima.log");
    let restart = fs::metadata(&file).is_ok_and(|m| m.len() > MAX_BYTES);
    let opened = OpenOptions::new()
        .create(true)
        .write(true)
        .append(!restart)
        .truncate(restart)
        .open(&file);
    if let Ok(mut log) = opened {
        let number = number.map(|n| format!(" {n}")).unwrap_or_default();
        let _ = writeln!(log, "{} {code}{number}", OffsetDateTime::now_utc());
    }
}
