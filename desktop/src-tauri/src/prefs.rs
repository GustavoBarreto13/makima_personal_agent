//! Preferências deste computador, guardadas em `prefs.json` na pasta do programa. Nada secreto aqui.

use crate::bridge::require_site;
use crate::{character, hello, quick, tray, voice, windows};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use tauri::{AppHandle, Manager, WebviewWindow};
use tauri_plugin_autostart::ManagerExt;

/// Tempos de inatividade aceitos, em minutos. 0 = nunca bloquear por inatividade.
const IDLE_CHOICES: [u64; 4] = [0, 5, 15, 30];

/// O que fazer ao fechar a janela principal.
#[derive(Clone, Copy, Debug, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "lowercase")]
pub enum CloseAction {
    Ask,
    Tray,
    Quit,
}

/// O que a pessoa pode escolher.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Prefs {
    pub lock_enabled: bool,
    pub lock_on_minimize: bool,
    pub lock_idle_minutes: u64,
    pub close_action: CloseAction,
    /// Vale só ao iniciar com o Windows.
    pub start_minimized: bool,
    /// Tela que aparece ao abrir, como caminho do site.
    pub open_at: String,
    /// Atalho do Quick. Vazio = desligado.
    pub quick_shortcut: String,
    pub notices: bool,
    /// Mostrar o conteúdo no aviso, e não só "Você tem um aviso".
    pub notices_text: bool,
    /// Botão de falar no Chat. Desligado, o microfone nunca é usado.
    pub voice: bool,
    /// Personagem na tela.
    pub character: bool,
    /// Versão com defeito, da qual a pessoa voltou.
    pub skip_version: String,
}

impl Default for Prefs {
    fn default() -> Self {
        Self {
            lock_enabled: false,
            lock_on_minimize: false,
            lock_idle_minutes: 15,
            close_action: CloseAction::Ask,
            start_minimized: true,
            open_at: "/".into(),
            quick_shortcut: String::new(),
            notices: false,
            notices_text: false,
            voice: false,
            character: false,
            skip_version: String::new(),
        }
    }
}

impl Prefs {
    /// Muda uma preferência e devolve o valor anterior, para o Desfazer. `None` = pedido inválido.
    fn set(&mut self, key: &str, value: &Value) -> Option<Value> {
        let previous = match key {
            "lock_enabled" => json!(std::mem::replace(&mut self.lock_enabled, value.as_bool()?)),
            "lock_on_minimize" => {
                json!(std::mem::replace(
                    &mut self.lock_on_minimize,
                    value.as_bool()?
                ))
            }
            "lock_idle_minutes" => {
                let minutes = value.as_u64().filter(|m| IDLE_CHOICES.contains(m))?;
                json!(std::mem::replace(&mut self.lock_idle_minutes, minutes))
            }
            "close_action" => {
                let action = serde_json::from_value(value.clone()).ok()?;
                json!(std::mem::replace(&mut self.close_action, action))
            }
            "start_minimized" => {
                json!(std::mem::replace(
                    &mut self.start_minimized,
                    value.as_bool()?
                ))
            }
            "open_at" => {
                let path = value.as_str().filter(|p| windows::is_agent_path(p))?;
                json!(std::mem::replace(&mut self.open_at, path.into()))
            }
            "quick_shortcut" => {
                let keys = value.as_str().filter(|k| quick::SHORTCUTS.contains(k))?;
                json!(std::mem::replace(&mut self.quick_shortcut, keys.into()))
            }
            "notices" => json!(std::mem::replace(&mut self.notices, value.as_bool()?)),
            "notices_text" => {
                json!(std::mem::replace(&mut self.notices_text, value.as_bool()?))
            }
            "voice" => json!(std::mem::replace(&mut self.voice, value.as_bool()?)),
            "character" => json!(std::mem::replace(&mut self.character, value.as_bool()?)),
            _ => return None,
        };
        Some(previous)
    }

    /// Lê o arquivo. Sem arquivo, vale o padrão. Arquivo estragado liga o bloqueio: na dúvida, é melhor
    /// pedir identificação à toa do que mostrar os dados de quem tinha ligado a proteção.
    fn read(file: &Path) -> Self {
        let locked = Self {
            lock_enabled: true,
            ..Self::default()
        };
        match std::fs::read(file) {
            Ok(bytes) => serde_json::from_slice(&bytes).unwrap_or(locked),
            Err(e) if e.kind() == std::io::ErrorKind::NotFound => Self::default(),
            Err(_) => locked,
        }
    }

    fn write(&self, file: &Path) -> std::io::Result<()> {
        save_json(file, self)
    }
}

/// Grava num arquivo ao lado e troca de uma vez, para uma queda de luz não deixar metade gravada.
pub fn save_json(file: &Path, value: &impl Serialize) -> std::io::Result<()> {
    if let Some(folder) = file.parent() {
        std::fs::create_dir_all(folder)?;
    }
    let draft = file.with_extension("tmp");
    std::fs::write(&draft, serde_json::to_vec_pretty(value)?)?;
    std::fs::rename(draft, file)
}

/// Preferências em uso e o arquivo de onde vieram.
pub struct PrefsState {
    file: PathBuf,
    prefs: Mutex<Prefs>,
}

/// Carrega as preferências ao abrir o programa.
pub fn load(app: &AppHandle) -> tauri::Result<()> {
    let file = app.path().app_config_dir()?.join("prefs.json");
    let prefs = Mutex::new(Prefs::read(&file));
    app.manage(PrefsState { file, prefs });
    Ok(())
}

/// Cópia das preferências atuais.
pub fn current(app: &AppHandle) -> Prefs {
    let state = app.state::<PrefsState>();
    let prefs = state.prefs.lock().unwrap_or_else(|e| e.into_inner());
    prefs.clone()
}

/// Aplica uma mudança e grava. Só vale depois de gravada.
fn change(app: &AppHandle, edit: impl FnOnce(&mut Prefs)) -> Result<(), String> {
    let state = app.state::<PrefsState>();
    let mut prefs = state.prefs.lock().unwrap_or_else(|e| e.into_inner());
    let mut next = prefs.clone();
    edit(&mut next);
    next.write(&state.file)
        .map_err(|_| "Não foi possível guardar a preferência.")?;
    *prefs = next;
    Ok(())
}

/// Guarda a resposta de "o que fazer ao fechar".
pub fn remember_close(app: &AppHandle, action: CloseAction) -> Result<(), String> {
    change(app, |p| p.close_action = action)
}

/// Mostra ou esconde a personagem, pela bandeja ou por ela mesma.
pub fn set_character(app: &AppHandle, on: bool) -> Result<(), String> {
    change(app, |p| p.character = on)?;
    character::refresh(app);
    tray::refresh(app);
    Ok(())
}

/// Marca uma versão com defeito, para não oferecê-la sozinha de novo.
pub fn skip_version(app: &AppHandle, version: &str) -> Result<(), String> {
    change(app, |p| p.skip_version = version.into())
}

/// O que a tela de Preferências precisa mostrar.
#[derive(Serialize)]
pub struct PrefsAnswer {
    #[serde(flatten)]
    prefs: Prefs,
    /// O Windows Hello está pronto? Sem ele, a identificação é pelo navegador.
    hello: bool,
    /// Abre junto com o Windows? Quem guarda isto é o próprio Windows.
    start_with_windows: bool,
    /// Atalhos que podem ser escolhidos para o Quick.
    shortcuts: &'static [&'static str],
}

/// Informa ao site as preferências deste computador.
#[tauri::command]
pub async fn get_prefs(window: WebviewWindow) -> Result<PrefsAnswer, String> {
    require_site(&window)?;
    let app = window.app_handle();
    Ok(PrefsAnswer {
        prefs: current(app),
        hello: hello::available().await,
        start_with_windows: app.autolaunch().is_enabled().unwrap_or(false),
        shortcuts: &quick::SHORTCUTS,
    })
}

/// Muda uma preferência conhecida e devolve o valor anterior.
#[tauri::command]
pub async fn set_pref(window: WebviewWindow, key: String, value: Value) -> Result<Value, String> {
    require_site(&window)?;
    let app = window.app_handle();
    let invalid = "Preferência inválida.";
    if key == "start_with_windows" {
        let on = value.as_bool().ok_or(invalid)?;
        let start = app.autolaunch();
        let before = start.is_enabled().unwrap_or(false);
        // Pedir o que já está valendo dá erro no Windows
        let result = match (before, on) {
            (false, true) => start.enable(),
            (true, false) => start.disable(),
            _ => Ok(()),
        };
        result.map_err(|_| "O Windows não deixou mudar o início automático.")?;
        return Ok(json!(before));
    }
    let before = current(app);
    let previous = before.clone().set(&key, &value).ok_or(invalid)?;
    if key == "quick_shortcut" {
        let next = value.as_str().unwrap_or_default();
        quick::change_shortcut(app, &before.quick_shortcut, next)?;
    }
    change(app, |p| {
        p.set(&key, &value);
    })?;
    if key == "voice" {
        voice::hush(app);
    }
    character::refresh(app);
    tray::refresh(app);
    Ok(previous)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn guarda_devolve_o_anterior_e_recusa_o_desconhecido() {
        let file = std::env::temp_dir().join(format!("makima-prefs-{}.json", std::process::id()));
        let mut prefs = Prefs::read(&file);
        assert_eq!(prefs, Prefs::default());
        assert_eq!(prefs.set("lock_enabled", &json!(true)), Some(json!(false)));
        assert_eq!(prefs.set("lock_idle_minutes", &json!(5)), Some(json!(15)));
        assert_eq!(prefs.set("lock_idle_minutes", &json!(7)), None);
        assert_eq!(prefs.set("token", &json!("x")), None);
        assert_eq!(prefs.set("open_at", &json!("//evil.com")), None);
        assert_eq!(prefs.set("quick_shortcut", &json!("Ctrl+C")), None);
        assert_eq!(
            prefs.set("close_action", &json!("tray")),
            Some(json!("ask"))
        );
        prefs.write(&file).unwrap();
        assert_eq!(Prefs::read(&file), prefs);

        // Arquivo estragado não pode desligar a proteção em silêncio
        std::fs::write(&file, "{").unwrap();
        assert!(Prefs::read(&file).lock_enabled);
        std::fs::remove_file(&file).unwrap();
    }
}
