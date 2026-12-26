//! Atualização do próprio programa.
//!
//! Cada pacote é assinado com uma chave que só o dono da Makima tem. O programa confere a assinatura
//! antes de instalar: pacote alterado, incompleto ou de outra origem é recusado e nada muda.

use crate::bridge::require_site;
use crate::diagnostics::record;
use crate::prefs;
use serde::Serialize;
use std::time::Duration;
use tauri::{AppHandle, Manager, Url, WebviewWindow};
use tauri_plugin_updater::{Update, UpdaterExt};

/// Onde ficam as descrições dos pacotes publicados. Os endereços não levam nenhum dado da pessoa.
const RELEASES: &str =
    "https://github.com/GustavoBarreto13/makima_personal_agent/releases/download/desktop-atual/";
/// Tempo máximo da consulta. O download não tem limite, porque depende da internet da pessoa.
const TIMEOUT: Duration = Duration::from_secs(20);

/// Uma versão disponível.
#[derive(Serialize)]
pub struct Available {
    version: String,
    notes: String,
    /// A pessoa voltou desta versão para a anterior: não oferecer sozinho de novo.
    skipped: bool,
}

/// Consulta uma descrição publicada. `None` = não há versão que sirva.
async fn find(app: &AppHandle, file: &str, any_other: bool) -> Result<Option<Update>, String> {
    let error = |_| "Não consegui consultar as versões agora. Tente mais tarde.".to_string();
    let url: Url = format!("{RELEASES}{file}")
        .parse()
        .map_err(|_| "Endereço inválido.")?;
    let mut builder = app
        .updater_builder()
        .timeout(TIMEOUT)
        .endpoints(vec![url])
        .map_err(error)?;
    if any_other {
        // Para voltar, serve uma versão menor que a atual
        builder = builder.version_comparator(|current, found| found.version != current);
    }
    builder.build().map_err(error)?.check().await.map_err(error)
}

/// Baixa, confere a assinatura e instala. No Windows o programa fecha e abre de novo sozinho.
async fn install(app: &AppHandle, update: Update) -> Result<(), String> {
    record(app, "atualizando", None);
    update
        .download_and_install(|_, _| {}, || {})
        .await
        .map_err(|_| {
            record(app, "atualizacao-recusada", None);
            "A atualização não passou na conferência ou o download parou. Nada mudou.".to_string()
        })?;
    app.restart()
}

/// Procura uma versão nova do programa.
#[tauri::command]
pub async fn check_update(window: WebviewWindow) -> Result<Option<Available>, String> {
    require_site(&window)?;
    let app = window.app_handle();
    let skip = prefs::current(app).skip_version;
    Ok(find(app, "latest.json", false).await?.map(|u| Available {
        skipped: u.version == skip,
        version: u.version,
        notes: u.body.unwrap_or_default(),
    }))
}

/// Instala a versão nova. O site já conferiu se há texto não salvo.
#[tauri::command]
pub async fn install_update(window: WebviewWindow) -> Result<(), String> {
    require_site(&window)?;
    let app = window.app_handle();
    match find(app, "latest.json", false).await? {
        Some(update) => install(app, update).await,
        None => Err("Não há versão nova.".into()),
    }
}

/// Volta para a versão anterior publicada, quando a atual tem defeito.
#[tauri::command]
pub async fn restore_previous(window: WebviewWindow) -> Result<(), String> {
    require_site(&window)?;
    let app = window.app_handle();
    let update = find(app, "anterior.json", true)
        .await?
        .ok_or("Não há versão anterior publicada.")?;
    // Sem isto, o programa ofereceria de volta a versão com defeito
    prefs::skip_version(app, &app.package_info().version.to_string())?;
    install(app, update).await
}
