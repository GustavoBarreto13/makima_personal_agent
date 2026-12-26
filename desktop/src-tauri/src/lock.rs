//! Bloqueio: esconde a Makima até a pessoa se identificar.
//!
//! A janela da Makima é escondida, não fechada, e uma janela local ocupa o lugar dela. Por isso nada
//! do que estava aberto ou sendo escrito se perde. O bloqueio protege de quem usa o mesmo computador;
//! não substitui a senha do Windows.

use crate::auth::{self, fail, AuthError, AuthState};
use crate::diagnostics::record;
use crate::hello::{self, Outcome};
use crate::prefs::{self, Prefs};
use crate::{bridge::require_site, character, imports, tray, vault, voice, widgets, windows, MAIN};
use serde::Serialize;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;
use std::time::{Duration, SystemTime};
use tauri::{AppHandle, Manager, WebviewUrl, WebviewWindow, WebviewWindowBuilder, WindowEvent};

/// Nome interno da janela de bloqueio.
pub const LOCK: &str = "lock";
/// De quanto em quanto tempo o programa confere a inatividade.
const TICK: Duration = Duration::from_secs(5);
/// Se uma pausa de 5 segundos durou mais que isto, o computador esteve suspenso.
const SUSPENDED: Duration = Duration::from_secs(60);

/// A Makima está escondida agora?
#[derive(Default)]
pub struct LockState {
    locked: AtomicBool,
    /// Janelas que estavam à vista ao bloquear, para voltar só com elas.
    shown: Mutex<Vec<String>>,
}

pub fn is_locked(app: &AppHandle) -> bool {
    app.state::<LockState>().locked.load(Ordering::SeqCst)
}

/// O bloqueio está ligado e há uma conta para proteger?
///
/// Depois de sair da conta não há o que esconder, e bloquear prenderia a próxima pessoa. Se o cofre
/// não responder, supõe que há conta.
fn applies(app: &AppHandle) -> bool {
    prefs::current(app).lock_enabled && !matches!(vault::load(), Ok(None))
}

/// Decide, ao abrir o programa, se ele já começa bloqueado. Sem isto, bastaria reabrir para entrar.
pub fn start(app: &AppHandle) -> bool {
    let locked = applies(app);
    let state = app.state::<LockState>();
    state.locked.store(locked, Ordering::SeqCst);
    *state.shown.lock().unwrap_or_else(|e| e.into_inner()) = vec![MAIN.into()];
    locked
}

/// Fica na mesa o tempo todo, mesmo com a Makima fechada na bandeja?
fn is_ambient(label: &str) -> bool {
    widgets::is_widget(label) || label == character::CHARACTER
}

/// Esconde tudo e mostra a tela de bloqueio. Não faz nada se estiver desligado ou já bloqueado.
pub fn lock(app: &AppHandle, reason: &'static str) {
    let state = app.state::<LockState>();
    if !applies(app) || state.locked.swap(true, Ordering::SeqCst) {
        return;
    }
    let main = app.get_webview_window(MAIN);
    let minimized = main
        .as_ref()
        .is_some_and(|w| w.is_minimized().unwrap_or(false));
    voice::hush(app);
    // Esconder vem primeiro: ao suspender, o Windows dá pouco tempo
    let mut shown = Vec::new();
    for (label, window) in app.webview_windows() {
        if label != LOCK && window.is_visible().unwrap_or(true) {
            let _ = window.hide();
            shown.push(label);
        }
    }
    // Widgets e personagem não contam como "Makima aberta"
    let in_tray = shown.iter().all(|l| is_ambient(l));
    *state.shown.lock().unwrap_or_else(|e| e.into_inner()) = shown;
    record(app, reason, None);
    tray::refresh(app);
    // Recolhida na bandeja, não há nada na tela para cobrir
    if !in_tray {
        ask_identity(app, minimized);
    }
}

/// Mostra a tela de bloqueio.
pub fn ask_identity(app: &AppHandle, minimized: bool) {
    // Criar janela dentro de um evento de outra janela trava o Windows; por isso vai à parte.
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        if open_window(&app, minimized).is_err() {
            // Sem a tela de bloqueio não haveria como voltar. Fechar mantém os dados protegidos.
            record(&app, "bloqueio-sem-janela", None);
            app.exit(1);
        }
    });
}

/// Cria a janela de bloqueio no mesmo lugar e tamanho da Makima.
pub fn open_window(app: &AppHandle, minimized: bool) -> tauri::Result<()> {
    let lock = WebviewWindowBuilder::new(app, LOCK, WebviewUrl::App("lock.html".into()))
        .title("Makima")
        .inner_size(1280.0, 820.0)
        .min_inner_size(400.0, 560.0)
        // Bloquear por inatividade não pode roubar o teclado de outro programa
        .focused(false)
        .visible(false)
        .on_navigation(crate::bridge::is_local)
        .build()?;
    if let Some(main) = app.get_webview_window(MAIN) {
        // Minimizada, a janela informa uma posição fora da tela
        if !minimized {
            if let (Ok(place), Ok(size)) = (main.outer_position(), main.inner_size()) {
                let _ = lock.set_position(place);
                let _ = lock.set_size(size);
            }
            if main.is_maximized().unwrap_or(false) {
                let _ = lock.maximize();
            }
        }
    }
    lock.show()?;
    if minimized {
        let _ = lock.minimize();
    }
    Ok(())
}

/// Inclui uma janela entre as que voltam depois da identificação.
pub fn show_later(app: &AppHandle, label: &str) {
    let state = app.state::<LockState>();
    let mut shown = state.shown.lock().unwrap_or_else(|e| e.into_inner());
    if !shown.iter().any(|l| l == label) {
        shown.push(label.into());
    }
}

/// Mostra a Makima de novo, do jeito que estava.
fn release(app: &AppHandle) {
    let state = app.state::<LockState>();
    state.locked.store(false, Ordering::SeqCst);
    let mut shown = std::mem::take(&mut *state.shown.lock().unwrap_or_else(|e| e.into_inner()));
    // Estava na bandeja, e a pessoa acabou de pedir para abrir
    if shown.iter().all(|l| is_ambient(l)) {
        shown.push(MAIN.into());
    }
    for window in shown.iter().filter_map(|l| app.get_webview_window(l)) {
        let _ = window.show();
        let _ = window.unminimize();
    }
    if let Some(main) = app.get_webview_window(MAIN) {
        let _ = main.set_focus();
    }
    if let Some(lock) = app.get_webview_window(LOCK) {
        let _ = lock.destroy();
    }
    tray::refresh(app);
    record(app, "desbloqueado", None);
    imports::deliver(app);
    widgets::open_all(app);
    character::refresh(app);
}

/// Bloqueia ao minimizar, se a pessoa pediu.
pub fn on_window_event(app: &AppHandle, label: &str, event: &WindowEvent) {
    match event {
        WindowEvent::Resized(_) if label == MAIN && prefs::current(app).lock_on_minimize => {
            let main = app.get_webview_window(MAIN);
            if main.is_some_and(|w| w.is_minimized().unwrap_or(false)) {
                lock(app, "bloqueado-minimizar");
            }
        }
        _ => {}
    }
}

/// O tempo parado já passou do limite escolhido?
fn idle_expired(prefs: &Prefs, idle: Duration) -> bool {
    prefs.lock_idle_minutes > 0 && idle >= Duration::from_secs(prefs.lock_idle_minutes * 60)
}

/// Há quanto tempo ninguém usa o teclado ou o mouse, em qualquer programa.
#[cfg(windows)]
fn idle_time() -> Duration {
    use ::windows::Win32::System::SystemInformation::GetTickCount;
    use ::windows::Win32::UI::Input::KeyboardAndMouse::{GetLastInputInfo, LASTINPUTINFO};
    let mut info = LASTINPUTINFO {
        cbSize: std::mem::size_of::<LASTINPUTINFO>() as u32,
        dwTime: 0,
    };
    // SAFETY: `info` existe durante a chamada e informa o próprio tamanho, como o Windows exige.
    let known = unsafe { GetLastInputInfo(&mut info) }.as_bool();
    if !known {
        return Duration::ZERO;
    }
    // O contador do Windows volta a zero a cada 49 dias; `wrapping_sub` continua certo na virada
    let now = unsafe { GetTickCount() };
    Duration::from_millis(now.wrapping_sub(info.dwTime).into())
}

#[cfg(not(windows))]
fn idle_time() -> Duration {
    Duration::ZERO
}

/// Pede ao Windows para avisar antes de suspender.
#[cfg(windows)]
fn watch_suspend(app: &AppHandle) {
    use ::windows::Win32::Foundation::HANDLE;
    use ::windows::Win32::System::Power::{
        PowerRegisterSuspendResumeNotification, DEVICE_NOTIFY_SUBSCRIBE_PARAMETERS,
    };
    use ::windows::Win32::UI::WindowsAndMessaging::{DEVICE_NOTIFY_CALLBACK, PBT_APMSUSPEND};
    use std::ffi::c_void;

    unsafe extern "system" fn notice(app: *const c_void, kind: u32, _: *const c_void) -> u32 {
        if kind == PBT_APMSUSPEND {
            // SAFETY: é o `AppHandle` entregue abaixo, que nunca é liberado.
            lock(unsafe { &*app.cast::<AppHandle>() }, "bloqueado-suspender");
        }
        0
    }

    // `leak`: o aviso vale até o programa fechar, então os dois precisam existir até lá
    let app: &'static AppHandle = Box::leak(Box::new(app.clone()));
    let order = Box::leak(Box::new(DEVICE_NOTIFY_SUBSCRIBE_PARAMETERS {
        Callback: Some(notice),
        Context: std::ptr::from_ref(app).cast_mut().cast(),
    }));
    let mut registration = std::ptr::null_mut();
    // SAFETY: `order` e `app` nunca são liberados.
    let result = unsafe {
        PowerRegisterSuspendResumeNotification(
            DEVICE_NOTIFY_CALLBACK,
            HANDLE(std::ptr::from_mut(order).cast()),
            &mut registration,
        )
    };
    if result.is_err() {
        record(app, "sem-aviso-de-suspensao", None); // `watch` ainda percebe ao voltar
    }
}

#[cfg(not(windows))]
fn watch_suspend(_app: &AppHandle) {}

/// Liga a vigia de inatividade, de suspensão e de janelas fora da tela.
pub fn watch(app: &AppHandle) {
    watch_suspend(app);
    let app = app.clone();
    std::thread::spawn(move || loop {
        let before = SystemTime::now();
        std::thread::sleep(TICK);
        // Reserva para o caso de o aviso de suspensão não ter chegado
        if before.elapsed().is_ok_and(|pause| pause > SUSPENDED) {
            lock(&app, "bloqueado-suspender");
        } else if idle_expired(&prefs::current(&app), idle_time()) {
            lock(&app, "bloqueado-inatividade");
        }
        windows::keep_reachable(&app);
        character::refresh(&app);
    });
}

/// Bloqueia agora, a pedido da pessoa.
#[tauri::command]
pub async fn lock_now(window: WebviewWindow) -> Result<(), String> {
    require_site(&window)?;
    let app = window.app_handle();
    if !applies(app) {
        return Err("O bloqueio está desligado.".into());
    }
    lock(app, "bloqueado-botao");
    Ok(())
}

/// Só a janela de bloqueio pode pedir para desbloquear.
fn require_lock(window: &WebviewWindow) -> Result<(), AuthError> {
    if window.label() == LOCK && is_locked(window.app_handle()) {
        Ok(())
    } else {
        Err(fail("programa"))
    }
}

/// O que a tela de bloqueio precisa saber.
#[derive(Serialize)]
pub struct LockInfo {
    hello: bool,
}

/// Diz à tela de bloqueio como a pessoa vai se identificar.
#[tauri::command]
pub async fn lock_info(window: WebviewWindow) -> Result<LockInfo, AuthError> {
    require_lock(&window)?;
    Ok(LockInfo {
        hello: hello::available().await,
    })
}

/// Identifica a pessoa e, se der certo, mostra a Makima.
///
/// O navegador só serve quando não há Windows Hello: muitas vezes o Google já está conectado nele, o
/// que é uma identificação mais fraca.
#[tauri::command]
pub async fn unlock(window: WebviewWindow) -> Result<(), AuthError> {
    require_lock(&window)?;
    let app = window.app_handle();
    match hello::verify(&window).await {
        Outcome::Verified => {}
        Outcome::Canceled => return Err(fail("desistiu")),
        Outcome::Failed(code) => return Err(fail(code)),
        Outcome::Unavailable => auth::identify(app).await?,
    }
    release(app);
    Ok(())
}

/// Desiste da identificação pelo navegador.
#[tauri::command]
pub async fn cancel_unlock(window: WebviewWindow) -> Result<(), AuthError> {
    require_lock(&window)?;
    window.state::<AuthState>().replace_attempt(None);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn inatividade_respeita_o_tempo_escolhido() {
        let minutes = |m: u64| Duration::from_secs(m * 60);
        let mut prefs = Prefs::default(); // 15 minutos
        assert!(!idle_expired(&prefs, minutes(14)));
        assert!(idle_expired(&prefs, minutes(15)));
        prefs.lock_idle_minutes = 0; // "Nunca"
        assert!(!idle_expired(&prefs, minutes(600)));
    }
}
