//! Preferências deste computador, guardadas em `prefs.json` na pasta do programa. Nada secreto aqui.

use crate::bridge::require_site;
use crate::hello;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::path::{Path, PathBuf};
use std::sync::Mutex;
use tauri::{AppHandle, Manager, WebviewWindow};

/// Tempos de inatividade aceitos, em minutos. 0 = nunca bloquear por inatividade.
const IDLE_CHOICES: [u64; 4] = [0, 5, 15, 30];

/// O que a pessoa pode escolher.
#[derive(Clone, Debug, PartialEq, Serialize, Deserialize)]
#[serde(default)]
pub struct Prefs {
    pub lock_enabled: bool,
    pub lock_on_minimize: bool,
    pub lock_idle_minutes: u64,
}

impl Default for Prefs {
    fn default() -> Self {
        Self {
            lock_enabled: false,
            lock_on_minimize: false,
            lock_idle_minutes: 15,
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

    /// Grava num arquivo ao lado e troca de uma vez, para uma queda de luz não deixar metade gravada.
    fn write(&self, file: &Path) -> std::io::Result<()> {
        if let Some(folder) = file.parent() {
            std::fs::create_dir_all(folder)?;
        }
        let draft = file.with_extension("tmp");
        std::fs::write(&draft, serde_json::to_vec_pretty(self)?)?;
        std::fs::rename(draft, file)
    }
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

/// O que a tela de Preferências precisa mostrar.
#[derive(Serialize)]
pub struct PrefsAnswer {
    #[serde(flatten)]
    prefs: Prefs,
    /// O Windows Hello está pronto? Sem ele, a identificação é pelo navegador.
    hello: bool,
}

/// Informa ao site as preferências deste computador.
#[tauri::command]
pub async fn get_prefs(window: WebviewWindow) -> Result<PrefsAnswer, String> {
    require_site(&window)?;
    Ok(PrefsAnswer {
        prefs: current(window.app_handle()),
        hello: hello::available().await,
    })
}

/// Muda uma preferência conhecida e devolve o valor anterior.
#[tauri::command]
pub async fn set_pref(window: WebviewWindow, key: String, value: Value) -> Result<Value, String> {
    require_site(&window)?;
    let state = window.state::<PrefsState>();
    let mut prefs = state.prefs.lock().unwrap_or_else(|e| e.into_inner());
    let mut next = prefs.clone();
    let previous = next.set(&key, &value).ok_or("Preferência inválida.")?;
    next.write(&state.file)
        .map_err(|_| "Não foi possível guardar a preferência.")?;
    *prefs = next; // só vale depois de gravada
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
        prefs.write(&file).unwrap();
        assert_eq!(Prefs::read(&file), prefs);

        // Arquivo estragado não pode desligar a proteção em silêncio
        std::fs::write(&file, "{").unwrap();
        assert!(Prefs::read(&file).lock_enabled);
        std::fs::remove_file(&file).unwrap();
    }
}
