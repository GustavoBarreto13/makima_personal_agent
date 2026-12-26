//! Janelas: a principal, os agentes em janela própria e a volta à área visível.

use crate::bridge::{classify, is_site, require_site, Destination, SITE};
use crate::{lock, MAIN};
use tauri::webview::NewWindowResponse;
use tauri::{
    AppHandle, Manager, PhysicalPosition, PhysicalSize, Url, WebviewUrl, WebviewWindow,
    WebviewWindowBuilder,
};
use tauri_plugin_opener::OpenerExt;

/// Começo do nome interno das janelas de agente (`capabilities/site.json` usa o mesmo).
const AGENT: &str = "agent-";
/// Agentes que podem abrir em janela própria: o primeiro pedaço do endereço. Vazio = a tela inicial.
const ROUTES: [&str; 14] = [
    "", "frieren", "violet", "nami", "kaguya", "akane", "marin", "futaba", "maomao", "mai", "komi",
    "kurisu", "yato", "avisos",
];
/// Quanto da janela precisa estar à vista para dar para arrastá-la, em pixels.
const GRIP: i64 = 80;

/// Abre um endereço no navegador padrão. Uma falha aqui não pode derrubar o programa.
fn open_in_browser(app: &AppHandle, url: &Url) {
    if app.opener().open_url(url.as_str(), None::<&str>).is_err() {
        // Sem o endereço na mensagem, porque ele pode conter informação pessoal.
        eprintln!("não foi possível abrir um link no navegador");
    }
}

/// Prepara uma janela que mostra a Makima, com as regras de link iguais para todas.
pub fn site_window<'a>(
    app: &'a AppHandle,
    label: &str,
    url: WebviewUrl,
) -> WebviewWindowBuilder<'a, tauri::Wry, AppHandle> {
    let (for_links, for_popups, own) = (app.clone(), app.clone(), label.to_owned());
    WebviewWindowBuilder::new(app, label, url)
        .title("Makima")
        // Sem isto, o Tauri segura o arrastar no Windows e a página não recebe nada: nem arquivo, nem tarefa do quadro
        .disable_drag_drop_handler()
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
                    if let Some(window) = for_popups.get_webview_window(&own) {
                        let _ = window.navigate(url);
                    }
                }
                Destination::Browser => open_in_browser(&for_popups, &url),
                Destination::Blocked => {}
            }
            NewWindowResponse::Deny
        })
}

/// Cria a janela principal. Começa na tela local "conectando"; `startup::connect` troca pelo site.
pub fn open_main(app: &AppHandle, visible: bool) -> tauri::Result<()> {
    site_window(app, MAIN, WebviewUrl::App("index.html".into()))
        .inner_size(1280.0, 820.0)
        .min_inner_size(400.0, 560.0)
        .visible(visible)
        .build()?;
    Ok(())
}

/// Mostra uma janela, restaurada e à frente das outras.
pub fn bring_to_front(window: &WebviewWindow) {
    let _ = window.unminimize();
    let _ = window.show();
    let _ = window.set_focus();
}

/// Traz a Makima à frente. Bloqueada, mostra só a tela de bloqueio.
pub fn show_makima(app: &AppHandle) {
    let label = if lock::is_locked(app) {
        lock::LOCK
    } else {
        MAIN
    };
    if let Some(window) = app.get_webview_window(label) {
        bring_to_front(&window);
    } else if label == lock::LOCK {
        // Bloqueou enquanto estava na bandeja: a tela de bloqueio só nasce quando alguém a procura
        lock::ask_identity(app, false);
    }
}

/// Leva a janela a uma tela sem recarregar, para não perder o que está escrito nela.
///
/// `target` é um caminho (`/avisos`) ou um link `makima://…`. Quem confere e navega é o site.
pub fn go_to(window: &WebviewWindow, target: &str) {
    // `Value` escreve o texto entre aspas e com escape: ele nunca vira código
    let detail = serde_json::Value::from(target);
    let _ = window.eval(format!(
        "window.dispatchEvent(new CustomEvent('makima:go', {{ detail: {detail} }}))"
    ));
}

/// Janelas que mostram o site (todas, menos as telas do próprio programa).
pub fn site_windows(app: &AppHandle) -> Vec<WebviewWindow> {
    app.webview_windows()
        .into_values()
        .filter(|w| w.url().is_ok_and(|url| is_site(&url)))
        .collect()
}

/// Confere o caminho pedido pelo site e devolve o endereço e o nome da janela.
fn agent_target(path: &str) -> Option<(Url, String)> {
    // "//outro.com" e "/\outro.com" viram outro site quando o navegador interpreta
    if !path.starts_with('/') || path.starts_with("//") || path.contains('\\') {
        return None;
    }
    let url = SITE.parse::<Url>().ok()?.join(path).ok()?;
    let agent = url.path_segments()?.next()?.to_owned();
    if !is_site(&url) || !ROUTES.contains(&agent.as_str()) {
        return None;
    }
    let name = if agent.is_empty() { "makima" } else { &agent };
    Some((url, format!("{AGENT}{name}")))
}

/// O caminho é a tela de um agente conhecido?
pub fn is_agent_path(path: &str) -> bool {
    agent_target(path).is_some()
}

/// Abre um agente em janela própria, ou traz à frente a que já existe.
#[tauri::command]
pub async fn open_agent_window(window: WebviewWindow, path: String) -> Result<(), String> {
    require_site(&window)?;
    let app = window.app_handle();
    let (url, label) = agent_target(&path).ok_or("Endereço inválido.")?;
    if lock::is_locked(app) {
        return Err("A Makima está bloqueada.".into());
    }
    if let Some(open) = app.get_webview_window(&label) {
        bring_to_front(&open);
        return Ok(());
    }
    site_window(app, &label, WebviewUrl::External(url))
        .inner_size(960.0, 760.0)
        .min_inner_size(400.0, 480.0)
        .build()
        .map(|_| ())
        .map_err(|_| "Não foi possível abrir a janela.".into())
}

/// Leva a janela principal a uma tela, a pedido do Quick ou de uma mini janela.
#[tauri::command]
pub async fn open_in_main(window: WebviewWindow, path: String) -> Result<(), String> {
    require_site(&window)?;
    let app = window.app_handle();
    if !is_agent_path(&path) {
        return Err("Endereço inválido.".into());
    }
    if let (false, Some(main)) = (lock::is_locked(app), app.get_webview_window(MAIN)) {
        go_to(&main, &path);
    }
    show_makima(app);
    Ok(())
}

/// Liga ou desliga a tela cheia da janela que pediu.
#[tauri::command]
pub async fn toggle_fullscreen(window: WebviewWindow) -> Result<(), String> {
    require_site(&window)?;
    let full = window.is_fullscreen().unwrap_or(false);
    window
        .set_fullscreen(!full)
        .map_err(|_| "Não foi possível mudar a tela cheia.".into())
}

/// Dá para ver e arrastar a janela em algum monitor? Cada retângulo é posição e tamanho.
fn reachable(
    place: PhysicalPosition<i32>,
    size: PhysicalSize<u32>,
    monitors: &[(PhysicalPosition<i32>, PhysicalSize<u32>)],
) -> bool {
    let (left, top) = (i64::from(place.x), i64::from(place.y));
    let right = left + i64::from(size.width);
    monitors.iter().any(|(at, area)| {
        let (x, y) = (i64::from(at.x), i64::from(at.y));
        let (end_x, end_y) = (x + i64::from(area.width), y + i64::from(area.height));
        // Na vertical importa o topo, porque é pela barra de título que se arrasta
        right.min(end_x) - left.max(x) >= GRIP && top >= y - GRIP && top <= end_y - GRIP / 2
    })
}

/// Traz de volta as janelas que ficaram fora da tela, por exemplo quando um monitor é desligado.
pub fn keep_reachable(app: &AppHandle) {
    let Ok(found) = app.available_monitors() else {
        return;
    };
    let monitors: Vec<_> = found.iter().map(|m| (*m.position(), *m.size())).collect();
    if monitors.is_empty() {
        return; // tela apagada: não há para onde levar
    }
    for window in app.webview_windows().values() {
        // Escondida ou minimizada, a janela informa um lugar que não é o dela
        let shown = window.is_visible().unwrap_or(false) && !window.is_minimized().unwrap_or(true);
        if let (true, Ok(place), Ok(size)) = (shown, window.outer_position(), window.outer_size()) {
            if !reachable(place, size, &monitors) {
                let _ = window.set_position(monitors[0].0);
                let _ = window.center();
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn so_agentes_conhecidos_ganham_janela() {
        let label = |path: &str| agent_target(path).map(|(_, label)| label);
        assert_eq!(label("/nami/cartoes?x=1").as_deref(), Some("agent-nami"));
        assert_eq!(label("/#conversar").as_deref(), Some("agent-makima"));
        for bad in [
            "https://evil.com/nami",
            "//evil.com/nami",
            "/\\evil.com",
            "/auth/logout",
            "/nami/../api/tasks",
            "nami",
        ] {
            assert_eq!(label(bad), None, "{bad}");
        }
    }

    #[test]
    fn janela_do_monitor_desligado_volta() {
        let size = PhysicalSize::new(1000, 700);
        let screen = |x: i32| (PhysicalPosition::new(x, 0), PhysicalSize::new(1920, 1080));
        let two = [screen(0), screen(1920)];
        let on_second = PhysicalPosition::new(2200, 100);
        assert!(reachable(on_second, size, &two));
        assert!(!reachable(on_second, size, &two[..1]));
        // Encostada na borda de propósito, ainda dá para arrastar: não mexe
        assert!(reachable(PhysicalPosition::new(-800, 0), size, &two));
        assert!(!reachable(PhysicalPosition::new(0, 1070), size, &two));
    }
}
