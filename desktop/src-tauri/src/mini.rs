//! Mini janelas: foco, nota e conversa, pequenas e por cima dos outros programas.
//!
//! Elas mostram páginas do site. O estado fica no servidor, então fechar a janela não para nada.

use crate::bridge::{require_site, SITE};
use crate::{lock, windows};
use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager, Url, WebviewUrl, WebviewWindow};

/// Começo do nome interno das mini janelas (`capabilities/site.json` usa o mesmo).
const PREFIX: &str = "mini-";

/// O que a mini janela mostra.
#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    Foco,
    Nota,
    Conversa,
}

impl Kind {
    /// Nome no endereço e tamanho inicial. Depois vale o tamanho que a pessoa deixou.
    fn shape(self) -> (&'static str, f64, f64) {
        match self {
            Kind::Foco => ("foco", 340.0, 400.0),
            Kind::Nota => ("nota", 440.0, 560.0),
            Kind::Conversa => ("conversa", 440.0, 640.0),
        }
    }
}

/// Endereço da mini janela. `id` é a nota ou a conversa; só letras, números, `-` e `_`.
fn target(kind: Kind, id: Option<&str>) -> Option<Url> {
    let safe = |c: char| c.is_ascii_alphanumeric() || c == '-' || c == '_';
    let end = match id {
        Some(id) if id.is_empty() || id.len() > 80 || !id.chars().all(safe) => return None,
        Some(id) => format!("/{id}"),
        None => String::new(),
    };
    format!("{SITE}janela/{}{end}", kind.shape().0).parse().ok()
}

/// Abre a mini janela, ou traz à frente a que já existe.
pub fn open(app: &AppHandle, kind: Kind, id: Option<&str>) {
    if lock::is_locked(app) {
        windows::show_makima(app);
        return;
    }
    let Some(url) = target(kind, id) else {
        return;
    };
    let (name, width, height) = kind.shape();
    let label = format!("{PREFIX}{name}");
    if let Some(open) = app.get_webview_window(&label) {
        // Pediram outra nota ou conversa: troca dentro da mesma janela
        if id.is_some() {
            windows::go_to(&open, url.path());
        }
        windows::bring_to_front(&open);
        return;
    }
    // Criar janela dentro de um evento trava o Windows; por isso vai à parte
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let _ = windows::site_window(&app, &label, WebviewUrl::External(url))
            .inner_size(width, height)
            .min_inner_size(300.0, 320.0)
            .always_on_top(true)
            .build();
    });
}

/// Abre uma mini janela a pedido do site.
#[tauri::command]
pub async fn open_mini(
    window: WebviewWindow,
    kind: Kind,
    id: Option<String>,
) -> Result<(), String> {
    require_site(&window)?;
    if target(kind, id.as_deref()).is_none() {
        return Err("Endereço inválido.".into());
    }
    open(window.app_handle(), kind, id.as_deref());
    Ok(())
}

/// Liga ou desliga "ficar por cima" na mini janela que pediu. Devolve como ficou.
#[tauri::command]
pub async fn toggle_pin(window: WebviewWindow) -> Result<bool, String> {
    require_site(&window)?;
    let error = |_| "Não foi possível mudar a janela.".to_string();
    if !window.label().starts_with(PREFIX) {
        return Err("Só vale nas mini janelas.".into());
    }
    let pinned = !window.is_always_on_top().map_err(error)?;
    window.set_always_on_top(pinned).map_err(error)?;
    Ok(pinned)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn endereco_da_mini_janela_nao_escapa() {
        let path = |id| target(Kind::Nota, id).map(|u| u.path().to_owned());
        assert_eq!(path(None).as_deref(), Some("/janela/nota"));
        assert_eq!(path(Some("a1-b_2")).as_deref(), Some("/janela/nota/a1-b_2"));
        for bad in ["", "../api", "a/b", "a?b", "é"] {
            assert_eq!(path(Some(bad)), None, "{bad}");
        }
    }
}
