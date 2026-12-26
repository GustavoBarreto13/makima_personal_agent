//! Rotinas: sequências que a pessoa montou, e os programas que elas podem abrir.
//!
//! Um programa só entra no cadastro pela janela de escolha do Windows. O site conhece o número e o
//! nome dele, nunca o caminho, e por isso não consegue abrir outra coisa. Nada aqui fecha programas.

use crate::bridge::require_site;
use crate::{lock, mini, prefs, windows};
use serde::{Deserialize, Serialize};
use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard};
use tauri::{AppHandle, Manager, WebviewWindow};

const MAX_ROUTINES: usize = 20;
const MAX_STEPS: usize = 12;
const MAX_PROGRAMS: usize = 30;

/// Um programa escolhido pela pessoa.
#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
struct Program {
    id: u32,
    name: String,
    path: PathBuf,
    /// Tirado do cadastro, mas ainda dá para desfazer. Some ao fechar a Makima.
    #[serde(skip)]
    removed: bool,
}

/// O que o site vê de um programa: sem o caminho.
#[derive(Debug, Serialize)]
pub struct ProgramView {
    id: u32,
    name: String,
}

impl From<&Program> for ProgramView {
    fn from(program: &Program) -> Self {
        Self {
            id: program.id,
            name: program.name.clone(),
        }
    }
}

/// Um passo da rotina.
#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "lowercase")]
enum Step {
    Program { id: u32 },
    Screen { path: String, label: String },
    Focus { minutes: u32 },
    Mini { mini: mini::Kind },
}

/// Uma sequência com nome.
#[derive(Clone, Debug, Deserialize, PartialEq, Serialize)]
pub struct Routine {
    id: String,
    name: String,
    steps: Vec<Step>,
}

/// O que fica em `routines.json`.
#[derive(Clone, Debug, Default, Deserialize, Serialize)]
#[serde(default)]
struct Book {
    programs: Vec<Program>,
    /// `None` = a pessoa nunca mudou nada, e o site mostra as que já vêm prontas.
    routines: Option<Vec<Routine>>,
    /// Próximo id de programa. Nunca volta atrás: um id repetido abriria outro programa numa rotina antiga.
    next: u32,
}

impl Book {
    fn program(&self, id: u32) -> Option<&Program> {
        self.programs.iter().find(|p| p.id == id && !p.removed)
    }

    /// Cadastra um programa, ou devolve o que já existe com o mesmo caminho.
    fn add(&mut self, path: PathBuf) -> Result<ProgramView, &'static str> {
        let extension = path.extension().unwrap_or_default().to_ascii_lowercase();
        // Só programa e atalho: um documento ou um script abriria algo que a pessoa não vê aqui
        if extension != "exe" && extension != "lnk" {
            return Err("formato");
        }
        if let Some(known) = self.programs.iter_mut().find(|p| p.path == path) {
            known.removed = false;
            return Ok((&*known).into());
        }
        if self.programs.iter().filter(|p| !p.removed).count() >= MAX_PROGRAMS {
            return Err("limite");
        }
        let name = path
            .file_stem()
            .ok_or("formato")?
            .to_string_lossy()
            .into_owned();
        let program = Program {
            id: self.next,
            name,
            path,
            removed: false,
        };
        self.next += 1;
        self.programs.push(program);
        Ok(self.programs.last().expect("acabou de entrar").into())
    }

    /// As rotinas vindas do site são aceitáveis?
    fn accepts(&self, routines: &[Routine]) -> bool {
        let text = |t: &str, max: usize| !t.trim().is_empty() && t.chars().count() <= max;
        routines.len() <= MAX_ROUTINES
            && routines.iter().all(|r| {
                text(&r.id, 60)
                    && text(&r.name, 60)
                    && r.steps.len() <= MAX_STEPS
                    && r.steps.iter().all(|step| match step {
                        // Vale também o programa removido: a rotina avisa que ele não está mais no cadastro
                        Step::Program { id } => *id < self.next,
                        Step::Screen { path, label } => {
                            text(label, 80) && path.len() <= 300 && windows::is_agent_path(path)
                        }
                        Step::Focus { minutes } => (1..=180).contains(minutes),
                        Step::Mini { .. } => true,
                    })
            })
    }
}

/// Cadastro em uso e o arquivo de onde veio.
pub struct RoutineState {
    file: PathBuf,
    book: Mutex<Book>,
}

impl RoutineState {
    fn book(&self) -> MutexGuard<'_, Book> {
        self.book.lock().unwrap_or_else(|e| e.into_inner())
    }
}

/// Lê o cadastro ao abrir o programa. Arquivo estragado = as rotinas prontas: a Makima abre mesmo assim.
pub fn load(app: &AppHandle) -> tauri::Result<()> {
    let file = app.path().app_config_dir()?.join("routines.json");
    let book = std::fs::read(&file)
        .ok()
        .and_then(|bytes| serde_json::from_slice(&bytes).ok())
        .unwrap_or_default();
    app.manage(RoutineState {
        file,
        book: Mutex::new(book),
    });
    Ok(())
}

/// Aplica uma mudança e grava. Só vale depois de gravada.
fn change<T>(
    app: &AppHandle,
    edit: impl FnOnce(&mut Book) -> Result<T, &'static str>,
) -> Result<T, &'static str> {
    let state = app.state::<RoutineState>();
    let mut book = state.book();
    let mut next = book.clone();
    let answer = edit(&mut next)?;
    let mut saved = next.clone();
    saved.programs.retain(|p| !p.removed);
    prefs::save_json(&state.file, &saved).map_err(|_| "disco")?;
    *book = next;
    Ok(answer)
}

/// Só o site, e só com a Makima desbloqueada.
fn require_open(window: &WebviewWindow) -> Result<(), &'static str> {
    require_site(window).map_err(|_| "origem")?;
    if lock::is_locked(window.app_handle()) {
        return Err("bloqueado");
    }
    Ok(())
}

/// Resposta de `routines_get`.
#[derive(Serialize)]
pub struct RoutineBook {
    programs: Vec<ProgramView>,
    routines: Option<Vec<Routine>>,
}

/// Lista programas e rotinas.
#[tauri::command]
pub async fn routines_get(window: WebviewWindow) -> Result<RoutineBook, &'static str> {
    require_open(&window)?;
    let state = window.state::<RoutineState>();
    let book = state.book();
    let active = book.programs.iter().filter(|p| !p.removed);
    Ok(RoutineBook {
        programs: active.map(Into::into).collect(),
        routines: book.routines.clone(),
    })
}

/// Guarda a lista inteira de rotinas.
#[tauri::command]
pub async fn routines_save(
    window: WebviewWindow,
    routines: Vec<Routine>,
) -> Result<(), &'static str> {
    require_open(&window)?;
    change(window.app_handle(), |book| {
        if !book.accepts(&routines) {
            return Err("invalida");
        }
        book.routines = Some(routines);
        Ok(())
    })
}

/// Mostra a janela de escolha do Windows e cadastra o programa. `None` = a pessoa desistiu.
#[tauri::command]
pub async fn program_add(window: WebviewWindow) -> Result<Option<ProgramView>, &'static str> {
    require_open(&window)?;
    let Some(path) = choose(&window).await? else {
        return Ok(None);
    };
    change(window.app_handle(), |book| book.add(path)).map(Some)
}

/// Tira um programa do cadastro. O programa em si não muda.
#[tauri::command]
pub async fn program_remove(window: WebviewWindow, id: u32) -> Result<(), &'static str> {
    mark(&window, id, true)
}

/// Desfaz a retirada.
#[tauri::command]
pub async fn program_restore(window: WebviewWindow, id: u32) -> Result<(), &'static str> {
    mark(&window, id, false)
}

fn mark(window: &WebviewWindow, id: u32, removed: bool) -> Result<(), &'static str> {
    require_open(window)?;
    change(window.app_handle(), |book| {
        let program = book.programs.iter_mut().find(|p| p.id == id);
        program.ok_or("sumiu")?.removed = removed;
        Ok(())
    })
}

/// Abre um programa cadastrado. O site manda só o número: nem caminho, nem argumento.
#[tauri::command]
pub async fn program_open(window: WebviewWindow, id: u32) -> Result<(), &'static str> {
    require_open(&window)?;
    let path = {
        let state = window.state::<RoutineState>();
        let book = state.book();
        book.program(id).ok_or("sumiu")?.path.clone()
    };
    start(&path)
}

fn start(path: &Path) -> Result<(), &'static str> {
    if !path.is_file() {
        return Err("sumiu");
    }
    tauri_plugin_opener::open_path(path, None::<&str>).map_err(|_| "programa")
}

/// Janela "Abrir" do Windows, começando nos atalhos do menu Iniciar.
#[cfg(windows)]
async fn choose(window: &WebviewWindow) -> Result<Option<PathBuf>, &'static str> {
    use ::windows::core::w;
    use ::windows::Win32::Foundation::{ERROR_CANCELLED, HWND};
    use ::windows::Win32::System::Com::{
        CoCreateInstance, CoInitializeEx, CoTaskMemFree, CoUninitialize, CLSCTX_INPROC_SERVER,
        COINIT_APARTMENTTHREADED,
    };
    use ::windows::Win32::UI::Shell::Common::COMDLG_FILTERSPEC;
    use ::windows::Win32::UI::Shell::{
        FOLDERID_CommonPrograms, FileOpenDialog, IFileOpenDialog, IShellItem, SHGetKnownFolderItem,
        FOS_FILEMUSTEXIST, FOS_FORCEFILESYSTEM, FOS_NODEREFERENCELINKS, KF_FLAG_DEFAULT,
        SIGDN_FILESYSPATH,
    };

    /// Mostra a janela e espera a escolha.
    fn ask(owner: isize) -> ::windows::core::Result<Option<PathBuf>> {
        // SAFETY: esta linha de execução iniciou o COM em `run`, e os objetos acabam antes de ele fechar.
        unsafe {
            let dialog: IFileOpenDialog =
                CoCreateInstance(&FileOpenDialog, None, CLSCTX_INPROC_SERVER)?;
            dialog.SetTitle(w!("Escolha o programa"))?;
            dialog.SetFileTypes(&[COMDLG_FILTERSPEC {
                pszName: w!("Programas"),
                pszSpec: w!("*.exe;*.lnk"),
            }])?;
            // O atalho fica como atalho: vários programas só abrem certo com os dados que ele guarda
            let options = FOS_FILEMUSTEXIST | FOS_FORCEFILESYSTEM | FOS_NODEREFERENCELINKS;
            dialog.SetOptions(options)?;
            let menu =
                SHGetKnownFolderItem::<IShellItem>(&FOLDERID_CommonPrograms, KF_FLAG_DEFAULT, None);
            if let Ok(menu) = menu {
                dialog.SetDefaultFolder(&menu)?;
            }
            if let Err(e) = dialog.Show(Some(HWND(owner as _))) {
                let canceled = e.code() == ERROR_CANCELLED.to_hresult();
                return if canceled { Ok(None) } else { Err(e) };
            }
            let name = dialog.GetResult()?.GetDisplayName(SIGDN_FILESYSPATH)?;
            let path = name.to_string();
            CoTaskMemFree(Some(name.0 as _));
            Ok(path.ok().map(PathBuf::from))
        }
    }

    fn run(owner: isize) -> Result<Option<PathBuf>, &'static str> {
        // SAFETY: a linha é só nossa; cada início com sucesso tem o seu fim.
        unsafe { CoInitializeEx(None, COINIT_APARTMENTTHREADED).ok() }.map_err(|_| "programa")?;
        let answer = ask(owner).map_err(|_| "programa");
        unsafe { CoUninitialize() };
        answer
    }

    let owner = window.hwnd().map_err(|_| "programa")?.0 as isize;
    let (tell, answer) = tokio::sync::oneshot::channel();
    // Uma linha nova e só dela: a janela de escolha exige um modo do Windows que as outras não usam
    std::thread::spawn(move || {
        let _ = tell.send(run(owner));
    });
    answer.await.map_err(|_| "programa")?
}

/// Fora do Windows não há cadastro: só serve para compilar.
#[cfg(not(windows))]
async fn choose(_window: &WebviewWindow) -> Result<Option<PathBuf>, &'static str> {
    Err("programa")
}

#[cfg(test)]
mod tests {
    use super::*;

    fn routine(step: &str) -> Vec<Routine> {
        serde_json::from_str(&format!(r#"[{{"id":"a","name":"A","steps":[{step}]}}]"#)).unwrap()
    }

    #[test]
    fn so_programa_escolhido_no_windows_entra_na_rotina() {
        let mut book = Book::default();
        assert!(book.add("/x/apagar.bat".into()).is_err());
        assert!(!book.accepts(&routine(r#"{"kind":"program","id":0}"#)));
        let id = book.add("/x/Editor.EXE".into()).unwrap().id;
        assert!(book.accepts(&routine(r#"{"kind":"program","id":0}"#)));
        assert_eq!(book.add("/x/Editor.EXE".into()).unwrap().id, id);
        // Removido não abre; o número dele não passa para outro programa
        book.programs[0].removed = true;
        assert!(book.program(id).is_none());
        assert_ne!(book.add("/x/Outro.lnk".into()).unwrap().id, id);
        // Tela de fora da Makima não entra
        let screen = |path: &str| {
            routine(&format!(
                r#"{{"kind":"screen","path":"{path}","label":"x"}}"#
            ))
        };
        assert!(book.accepts(&screen("/kaguya#hoje")));
        assert!(!book.accepts(&screen("//evil.com")));
        // O site recebe o nome, nunca o caminho
        let seen = serde_json::to_string(&ProgramView::from(&book.programs[1])).unwrap();
        assert_eq!(seen, r#"{"id":1,"name":"Outro"}"#);
    }
}
