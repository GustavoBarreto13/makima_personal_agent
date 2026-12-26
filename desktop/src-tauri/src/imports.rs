//! Conteúdo que vem de fora: "Enviar para", links `makima://` e recorte da tela.
//!
//! O programa só entrega ao site o arquivo que a pessoa escolheu no Windows, uma vez, para a janela
//! Enviar. Nada é transmitido antes de ela confirmar ali. O original é lido, nunca mudado, e nenhuma
//! cópia vai para o disco: cancelar é só esquecer o que está na memória.

use crate::bridge::{require_site, SITE};
use crate::{auth, lock, mini, quick, windows, MAIN};
use base64::{engine::general_purpose::STANDARD, Engine};
use serde::Serialize;
use std::collections::VecDeque;
use std::io::Read;
use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard};
use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindow};

/// Nome interno da janela Enviar.
const IMPORT: &str = "enviar";
/// Argumento do atalho "Enviar para", criado pelo instalador.
const SEND: &str = "--enviar";
/// O mesmo limite do Caderno.
const MAX_BYTES: u64 = 20 * 1024 * 1024;
/// Selecionar uma pasta inteira por engano não pode virar uma fila sem fim.
const MAX_FILES: usize = 10;

/// O que chegou e ainda não foi mostrado.
#[derive(Default)]
pub struct ImportState {
    files: Mutex<VecDeque<PathBuf>>,
    link: Mutex<Option<Target>>,
}

/// Pega o conteúdo mesmo se outra tarefa falhou no meio.
fn hold<T>(mutex: &Mutex<T>) -> MutexGuard<'_, T> {
    mutex.lock().unwrap_or_else(|e| e.into_inner())
}

/// Para onde um link `makima://` leva. Nenhum deles grava nada.
#[derive(Clone, Debug, PartialEq)]
enum Target {
    Quick,
    Focus,
    Send,
    /// Tela de um agente, como caminho do site.
    Screen(String),
}

/// Lê um link. `None` = desconhecido ou malformado: não abre nada.
fn parse_link(link: &str) -> Option<Target> {
    const SCHEME: &str = "makima://";
    let start = link.get(..SCHEME.len())?;
    if link.len() > 300 || !start.eq_ignore_ascii_case(SCHEME) {
        return None;
    }
    let path = link[SCHEME.len()..].split(['?', '#']).next()?;
    let parts: Vec<&str> = path.split('/').filter(|p| !p.is_empty()).collect();
    // Só letras, números e `_ - ~ .`; e um pedaço só de pontos significaria "subir de pasta"
    let safe = |p: &&str| {
        p.chars()
            .all(|c| c.is_ascii_alphanumeric() || "_-~.".contains(c))
            && !p.chars().all(|c| c == '.')
    };
    if !parts.iter().all(safe) {
        return None;
    }
    match parts.as_slice() {
        ["capturar"] => Some(Target::Quick),
        ["foco"] => Some(Target::Focus),
        ["enviar"] => Some(Target::Send),
        ["makima"] => Some(Target::Screen("/".into())),
        ["avisos", id] if id.chars().all(|c| c.is_ascii_digit()) => {
            Some(Target::Screen(format!("/avisos/ler/{id}")))
        }
        [] => None,
        _ => Some(format!("/{}", parts.join("/")))
            .filter(|p| windows::is_agent_path(p))
            .map(Target::Screen),
    }
}

/// O que veio nos argumentos do programa: um link ou arquivos.
///
/// Havendo um link, o resto é ignorado: uma página na internet escolhe o texto do link, e não pode
/// conseguir passar arquivos junto.
fn read_args(args: &[String]) -> (Option<&str>, Vec<PathBuf>) {
    let is_link = |a: &&String| a.to_ascii_lowercase().starts_with("makima:");
    if let Some(link) = args.iter().find(is_link) {
        return (Some(link), vec![]);
    }
    let files = args.iter().skip_while(|a| *a != SEND).skip(1);
    (None, files.take(MAX_FILES).map(PathBuf::from).collect())
}

/// Guarda o que veio ao abrir o programa. `false` = abertura comum, sem nada para mostrar.
pub fn receive(app: &AppHandle, args: &[String]) -> bool {
    let (link, files) = read_args(args);
    let state = app.state::<ImportState>();
    let target = link.and_then(parse_link);
    let found = target.is_some() || !files.is_empty();
    if target.is_some() {
        *hold(&state.link) = target;
    }
    let mut queue = hold(&state.files);
    queue.extend(files);
    queue.truncate(MAX_FILES);
    found
}

/// Tela pedida por um link antes de o site abrir. Quem abre o site já começa por ela.
pub fn first_screen(app: &AppHandle) -> Option<String> {
    let state = app.state::<ImportState>();
    let mut link = hold(&state.link);
    let Some(Target::Screen(path)) = link.clone() else {
        return None;
    };
    *link = None;
    Some(path)
}

/// Mostra o que está esperando. Bloqueada ou sem conta, nada se perde: volta a ser chamada depois.
pub fn deliver(app: &AppHandle) {
    if lock::is_locked(app) || !auth::has_account() {
        return;
    }
    let state = app.state::<ImportState>();
    let link = hold(&state.link).take();
    match link {
        Some(Target::Quick) => quick::open(app),
        Some(Target::Focus) => mini::open(app, mini::Kind::Foco, None),
        Some(Target::Send) => open(app),
        Some(Target::Screen(path)) => {
            if let Some(main) = app.get_webview_window(MAIN) {
                windows::go_to(&main, &path);
                windows::bring_to_front(&main);
            }
        }
        None => {}
    }
    if !hold(&state.files).is_empty() {
        open(app);
    }
}

/// Esquece tudo, ao sair da conta.
pub fn forget(app: &AppHandle) {
    let state = app.state::<ImportState>();
    hold(&state.files).clear();
    *hold(&state.link) = None;
}

/// Abre a janela Enviar, ou avisa a que já existe que chegou mais.
pub fn open(app: &AppHandle) {
    if lock::is_locked(app) {
        windows::show_makima(app);
        return;
    }
    if let Some(window) = app.get_webview_window(IMPORT) {
        windows::bring_to_front(&window);
        let _ = window.eval("window.dispatchEvent(new Event('makima:import'))");
        return;
    }
    let url = format!("{SITE}janela/enviar")
        .parse()
        .expect("endereço da Makima inválido");
    // Criar janela dentro de um evento trava o Windows; por isso vai à parte
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let _ = windows::site_window(&app, IMPORT, WebviewUrl::External(url))
            .inner_size(520.0, 640.0)
            .min_inner_size(360.0, 420.0)
            .build();
    });
}

/// Um arquivo escolhido pela pessoa.
#[derive(Debug, Serialize)]
pub struct Import {
    name: String,
    /// Conteúdo em base64.
    data: String,
    /// Quantos ainda esperam.
    left: usize,
}

/// O conteúdo combina com a extensão? `None` = formato que a Makima não importa.
fn matches_kind(extension: &str, bytes: &[u8]) -> Option<bool> {
    let starts = |magic: &[u8]| bytes.starts_with(magic);
    Some(match extension {
        "pdf" => starts(b"%PDF-"),
        "png" => starts(b"\x89PNG\r\n\x1a\n"),
        "jpg" | "jpeg" => starts(b"\xff\xd8\xff"),
        "gif" => starts(b"GIF8"),
        "webp" => starts(b"RIFF") && bytes.get(8..12) == Some(b"WEBP"),
        "avif" => bytes.get(4..12) == Some(b"ftypavif"),
        // Um arquivo de programa renomeado para .txt tem bytes zerados; texto não tem
        "txt" | "md" | "csv" | "ofx" => !bytes.contains(&0),
        _ => return None,
    })
}

/// Lê e confere um arquivo. O erro é um código que o site traduz.
fn read(path: &Path) -> Result<(String, Vec<u8>), &'static str> {
    let text = |part: Option<&std::ffi::OsStr>| part.map(|p| p.to_string_lossy().into_owned());
    let name = text(path.file_name()).ok_or("sumiu")?;
    let extension = text(path.extension())
        .unwrap_or_default()
        .to_ascii_lowercase();
    // Confere o formato antes de abrir: um vídeo de 4 GB não precisa ser lido para ser recusado
    matches_kind(&extension, &[]).ok_or("formato")?;
    let info = std::fs::metadata(path).map_err(|_| "sumiu")?;
    if !info.is_file() {
        return Err("formato");
    }
    if info.len() == 0 {
        return Err("vazio");
    }
    let file = std::fs::File::open(path).map_err(|_| "sumiu")?;
    let mut bytes = Vec::new();
    // O arquivo pode crescer depois de medido: o limite vale na leitura
    file.take(MAX_BYTES + 1)
        .read_to_end(&mut bytes)
        .map_err(|_| "sumiu")?;
    if bytes.len() as u64 > MAX_BYTES {
        return Err("grande");
    }
    if matches_kind(&extension, &bytes) != Some(true) {
        return Err("conteudo");
    }
    Ok((name, bytes))
}

/// Entrega o próximo arquivo à janela Enviar, uma única vez. `None` = nada esperando.
#[tauri::command]
pub async fn take_import(window: WebviewWindow) -> Result<Option<Import>, &'static str> {
    require_site(&window)?;
    let app = window.app_handle();
    if window.label() != IMPORT || lock::is_locked(app) {
        return Err("janela");
    }
    let state = app.state::<ImportState>();
    let (next, left) = {
        let mut files = hold(&state.files);
        (files.pop_front(), files.len())
    };
    let Some(path) = next else {
        return Ok(None);
    };
    let (name, bytes) = read(&path)?;
    Ok(Some(Import {
        name,
        data: STANDARD.encode(bytes),
        left,
    }))
}

/// Abre a janela Enviar a pedido do site.
#[tauri::command]
pub async fn open_import(window: WebviewWindow) -> Result<(), &'static str> {
    require_site(&window)?;
    open(window.app_handle());
    Ok(())
}

/// Quantas vezes a área de transferência mudou. É só um contador: o conteúdo não é lido.
#[cfg(windows)]
fn clipboard_changes() -> u32 {
    // SAFETY: só pergunta um número.
    unsafe { ::windows::Win32::System::DataExchange::GetClipboardSequenceNumber() }
}

#[cfg(not(windows))]
fn clipboard_changes() -> u32 {
    0
}

/// Abre o recorte de tela do Windows. `true` = a pessoa recortou, e a imagem espera um Ctrl+V.
///
/// Quem lê a imagem é a página, quando a pessoa cola. O programa nunca lê a área de transferência.
#[tauri::command]
pub async fn capture_region(window: WebviewWindow) -> Result<bool, &'static str> {
    use std::time::Duration;
    use tauri_plugin_opener::OpenerExt;
    require_site(&window)?;
    if window.label() != IMPORT {
        return Err("janela");
    }
    let before = clipboard_changes();
    // Sai da frente, para dar para recortar o que está atrás
    let _ = window.hide();
    let opened = window
        .app_handle()
        .opener()
        .open_url("ms-screenclip:", None::<&str>)
        .is_ok();
    let mut captured = false;
    if opened {
        for _ in 0..240 {
            tokio::time::sleep(Duration::from_millis(250)).await;
            captured = clipboard_changes() != before;
            if captured || lock::is_locked(window.app_handle()) {
                break;
            }
        }
    }
    // Bloqueou no meio do recorte: a janela continua escondida até a identificação
    if lock::is_locked(window.app_handle()) {
        lock::show_later(window.app_handle(), IMPORT);
    } else {
        windows::bring_to_front(&window);
    }
    if opened {
        Ok(captured)
    } else {
        Err("recorte")
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn link_so_abre_destino_conhecido() {
        let screen = |p: &str| Some(Target::Screen(p.into()));
        assert_eq!(parse_link("makima://capturar"), Some(Target::Quick));
        assert_eq!(parse_link("MAKIMA://foco/"), Some(Target::Focus));
        assert_eq!(
            parse_link("makima://kaguya/hoje?x=1"),
            screen("/kaguya/hoje")
        );
        assert_eq!(parse_link("makima://avisos/41"), screen("/avisos/ler/41"));
        for bad in [
            "makima://",
            "makima://desconhecido",
            "makima://api/tasks",
            "makima://nami/../auth/logout",
            "makima://nami/%2e%2e/x",
            "makima://nami\\x",
            "https://makima.gusstavo42-labs.com/nami",
            "é",
        ] {
            assert_eq!(parse_link(bad), None, "{bad}");
        }
    }

    #[test]
    fn link_nao_traz_arquivo_junto() {
        let args = |list: &[&str]| list.iter().map(|a| a.to_string()).collect::<Vec<_>>();
        let both = args(&["makima.exe", "makima://nami", SEND, "C:\\segredo.txt"]);
        assert_eq!(read_args(&both), (Some("makima://nami"), vec![]));
        let after = args(&["makima.exe", SEND, "C:\\a.txt", "makima://nami"]);
        assert!(read_args(&after).1.is_empty());
        let sent = args(&["makima.exe", SEND, "C:\\a.pdf"]);
        assert_eq!(read_args(&sent), (None, vec![PathBuf::from("C:\\a.pdf")]));
        assert!(read_args(&args(&["makima.exe", "C:\\a.pdf"])).1.is_empty());
    }

    #[test]
    fn arquivo_e_conferido_pelo_conteudo_e_o_original_fica() {
        let folder = std::env::temp_dir().join(format!("makima-enviar-{}", std::process::id()));
        std::fs::create_dir_all(&folder).unwrap();
        let file = |name: &str, bytes: &[u8]| {
            let path = folder.join(name);
            std::fs::write(&path, bytes).unwrap();
            path
        };
        let good = file("nota.PDF", b"%PDF-1.7 x");
        assert_eq!(read(&good).unwrap().0, "nota.PDF");
        assert!(good.exists());
        assert_eq!(read(&file("falso.pdf", b"MZ\x90\0")), Err("conteudo"));
        assert_eq!(read(&file("programa.txt", b"MZ\0\0")), Err("conteudo"));
        assert_eq!(read(&file("programa.exe", b"MZ")), Err("formato"));
        assert_eq!(read(&file("nada.txt", b"")), Err("vazio"));
        assert_eq!(read(&folder.join("sumiu.txt")), Err("sumiu"));
        std::fs::remove_dir_all(&folder).unwrap();
    }
}
