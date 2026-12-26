//! Widgets: janelas sem moldura que ficam na área de trabalho, atrás dos outros programas.
//!
//! Aqui mora só a configuração de cada um. O conteúdo é uma página do site, que esconde itens
//! privados até a pessoa pedir para ver naquele widget.

use crate::bridge::{require_site, SITE};
use crate::{auth, lock, prefs, tray, windows};
use serde::{Deserialize, Serialize};
use std::path::PathBuf;
use std::sync::{Mutex, MutexGuard};
use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindow};

/// Começo do nome interno das janelas (`capabilities/site.json` usa o mesmo).
const PREFIX: &str = "widget-";
/// Cada widget é uma página aberta o tempo todo: mais que isto pesaria no computador.
const MAX: usize = 8;

/// O que o widget mostra.
#[derive(Clone, Copy, Debug, Deserialize, PartialEq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    Dia,
    Agenda,
    Foco,
    Habitos,
}

impl Kind {
    /// Nome no endereço.
    fn name(self) -> &'static str {
        match self {
            Kind::Dia => "dia",
            Kind::Agenda => "agenda",
            Kind::Foco => "foco",
            Kind::Habitos => "habitos",
        }
    }
}

/// Um widget. Lugar e tamanho ficam no plugin `window-state`, pelo nome da janela.
#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub struct Widget {
    id: u32,
    kind: Kind,
    /// Mostrar os itens privados. Começa desligado.
    #[serde(default)]
    reveal: bool,
}

/// O que fica em `widgets.json`.
#[derive(Clone, Debug, Default, Deserialize, PartialEq, Serialize)]
#[serde(default)]
struct Shelf {
    widgets: Vec<Widget>,
    hidden: bool,
    /// Próximo id. Nunca volta atrás: um id repetido herdaria o lugar de um widget removido.
    next: u32,
}

impl Shelf {
    /// Acrescenta um widget. `None` = já há muitos.
    fn add(&mut self, kind: Kind) -> Option<Widget> {
        if self.widgets.len() >= MAX {
            return None;
        }
        let widget = Widget {
            id: self.next,
            kind,
            reveal: false,
        };
        self.next += 1;
        self.widgets.push(widget.clone());
        Some(widget)
    }

    /// Recoloca um widget removido. Recusa id que nunca existiu ou que está em uso.
    fn restore(&mut self, widget: Widget) -> bool {
        let known = widget.id < self.next && self.widgets.iter().all(|w| w.id != widget.id);
        let fits = known && self.widgets.len() < MAX;
        if fits {
            self.widgets.push(widget);
            self.widgets.sort_by_key(|w| w.id);
        }
        fits
    }

    fn remove(&mut self, id: u32) -> Option<Widget> {
        let at = self.widgets.iter().position(|w| w.id == id)?;
        Some(self.widgets.remove(at))
    }
}

/// Configuração em uso e o arquivo de onde veio.
pub struct WidgetState {
    file: PathBuf,
    shelf: Mutex<Shelf>,
}

impl WidgetState {
    fn shelf(&self) -> MutexGuard<'_, Shelf> {
        self.shelf.lock().unwrap_or_else(|e| e.into_inner())
    }
}

/// Lê a configuração ao abrir o programa. Arquivo estragado = nenhum widget: a Makima abre mesmo assim.
pub fn load(app: &AppHandle) -> tauri::Result<()> {
    let file = app.path().app_config_dir()?.join("widgets.json");
    let shelf = std::fs::read(&file)
        .ok()
        .and_then(|bytes| serde_json::from_slice(&bytes).ok())
        .unwrap_or_default();
    app.manage(WidgetState {
        file,
        shelf: Mutex::new(shelf),
    });
    Ok(())
}

/// Aplica uma mudança e grava. Só vale depois de gravada; depois avisa as telas abertas.
fn change<T>(
    app: &AppHandle,
    edit: impl FnOnce(&mut Shelf) -> Result<T, &'static str>,
) -> Result<T, &'static str> {
    let state = app.state::<WidgetState>();
    let answer = {
        let mut shelf = state.shelf();
        let mut next = shelf.clone();
        let answer = edit(&mut next)?;
        prefs::save_json(&state.file, &next).map_err(|_| "disco")?;
        *shelf = next;
        answer
    };
    for window in windows::site_windows(app) {
        let _ = window.eval("window.dispatchEvent(new Event('makima:widgets'))");
    }
    tray::refresh(app);
    Ok(answer)
}

fn label(id: u32) -> String {
    format!("{PREFIX}{id}")
}

/// Esta janela é um widget?
pub fn is_widget(label: &str) -> bool {
    label.starts_with(PREFIX)
}

/// Os widgets estão escondidos? `None` = não há nenhum.
pub fn hidden(app: &AppHandle) -> Option<bool> {
    let state = app.state::<WidgetState>();
    let shelf = state.shelf();
    (!shelf.widgets.is_empty()).then_some(shelf.hidden)
}

/// Abre os widgets que ainda não estão na tela.
pub fn open_all(app: &AppHandle) {
    if lock::is_locked(app) || !auth::has_account() {
        return;
    }
    let missing: Vec<Widget> = {
        let state = app.state::<WidgetState>();
        let shelf = state.shelf();
        if shelf.hidden {
            return;
        }
        let closed = |w: &&Widget| app.get_webview_window(&label(w.id)).is_none();
        shelf.widgets.iter().filter(closed).cloned().collect()
    };
    // Criar janela dentro de um evento trava o Windows; por isso vai à parte
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        for widget in missing {
            // Bloqueou enquanto abria: o resto espera a identificação
            if lock::is_locked(&app) {
                break;
            }
            let _ = open(&app, &widget);
        }
        windows::keep_reachable(&app);
    });
}

/// Cria a janela de um widget. O plugin `window-state` a leva para onde ela estava.
fn open(app: &AppHandle, widget: &Widget) -> tauri::Result<()> {
    let url = format!("{SITE}janela/widget/{}/{}", widget.kind.name(), widget.id)
        .parse()
        .expect("endereço da Makima inválido");
    // Os novos nascem em escada, para um não cobrir o outro por inteiro
    let step = 60.0 + 36.0 * f64::from(widget.id % 8);
    windows::site_window(app, &label(widget.id), WebviewUrl::External(url))
        .inner_size(320.0, 440.0)
        .min_inner_size(240.0, 180.0)
        .position(step, step)
        .decorations(false)
        // O site desenha o cartão arredondado; em volta dele aparece o papel de parede
        .transparent(true)
        // A sombra do Windows desenharia um retângulo em volta do cartão
        .shadow(false)
        .skip_taskbar(true)
        .always_on_bottom(true)
        // Aparecer não pode roubar o teclado de outro programa
        .focused(false)
        .build()?;
    Ok(())
}

/// Esconde ou mostra todos. Escondidos, eles são fechados, para não gastar memória.
pub fn set_hidden(app: &AppHandle, hidden: bool) -> Result<(), &'static str> {
    change(app, |shelf| {
        shelf.hidden = hidden;
        Ok(())
    })?;
    if hidden {
        for (name, window) in app.webview_windows() {
            if is_widget(&name) {
                let _ = window.destroy();
            }
        }
    } else {
        open_all(app);
    }
    Ok(())
}

/// O que a galeria e os widgets precisam saber.
#[derive(Serialize)]
pub struct List {
    widgets: Vec<Widget>,
    hidden: bool,
}

#[tauri::command]
pub async fn widgets_list(window: WebviewWindow) -> Result<List, &'static str> {
    require_site(&window)?;
    let state = window.state::<WidgetState>();
    let shelf = state.shelf().clone();
    Ok(List {
        widgets: shelf.widgets,
        hidden: shelf.hidden,
    })
}

/// Cria um widget e o mostra.
#[tauri::command]
pub async fn widget_add(window: WebviewWindow, kind: Kind) -> Result<Widget, &'static str> {
    require_site(&window)?;
    let app = window.app_handle();
    let widget = change(app, |shelf| {
        // Quem acabou de adicionar quer ver
        shelf.hidden = false;
        shelf.add(kind).ok_or("limite")
    })?;
    open_all(app);
    Ok(widget)
}

/// Remove um widget e devolve como ele era, para o Desfazer.
#[tauri::command]
pub async fn widget_remove(window: WebviewWindow, id: u32) -> Result<Widget, &'static str> {
    require_site(&window)?;
    let app = window.app_handle();
    let widget = change(app, |shelf| shelf.remove(id).ok_or("sumiu"))?;
    if let Some(open) = app.get_webview_window(&label(id)) {
        let _ = open.destroy();
    }
    Ok(widget)
}

/// Recoloca um widget removido, no mesmo lugar.
#[tauri::command]
pub async fn widget_restore(window: WebviewWindow, widget: Widget) -> Result<(), &'static str> {
    require_site(&window)?;
    let app = window.app_handle();
    change(app, |shelf| {
        shelf.restore(widget).then_some(()).ok_or("limite")
    })?;
    open_all(app);
    Ok(())
}

/// Mostra ou esconde os itens privados de um widget.
#[tauri::command]
pub async fn widget_reveal(
    window: WebviewWindow,
    id: u32,
    reveal: bool,
) -> Result<(), &'static str> {
    require_site(&window)?;
    change(window.app_handle(), |shelf| {
        let widget = shelf.widgets.iter_mut().find(|w| w.id == id);
        widget.ok_or("sumiu")?.reveal = reveal;
        Ok(())
    })
}

/// Esconde ou mostra todos, a pedido do site.
#[tauri::command]
pub async fn widgets_hide(window: WebviewWindow, hidden: bool) -> Result<(), &'static str> {
    require_site(&window)?;
    set_hidden(window.app_handle(), hidden)
}

/// Começa a arrastar o widget que pediu: sem moldura, ele não tem barra de título.
#[tauri::command]
pub async fn drag_widget(window: WebviewWindow) -> Result<(), &'static str> {
    require_site(&window)?;
    if !is_widget(window.label()) {
        return Err("janela");
    }
    window.start_dragging().map_err(|_| "janela")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn widget_removido_volta_igual_e_id_nao_se_repete() {
        let mut shelf = Shelf::default();
        let first = shelf.add(Kind::Dia).unwrap();
        let second = shelf.add(Kind::Dia).unwrap();
        // O padrão protege: item privado começa escondido
        assert!(!first.reveal && first.id != second.id);
        let before = shelf.clone();
        let gone = shelf.remove(first.id).unwrap();
        assert!(shelf.restore(gone.clone()));
        assert_eq!(shelf, before);
        // Repetir o Desfazer não duplica, e um id inventado é recusado
        assert!(!shelf.restore(gone.clone()));
        assert!(!shelf.restore(Widget { id: 99, ..gone }));
        shelf.remove(second.id);
        assert_eq!(shelf.add(Kind::Foco).unwrap().id, 2);
        while shelf.add(Kind::Foco).is_some() {}
        assert_eq!(shelf.widgets.len(), MAX);
    }
}
