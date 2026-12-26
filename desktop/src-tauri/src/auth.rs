//! Entrar e sair da conta.
//!
//! O Google recusa login dentro da janela de um programa. Por isso o login acontece no navegador
//! padrão, que devolve um código a um endereço que só existe neste computador (`127.0.0.1`).
//! O código sozinho não serve: a troca exige um segredo que nunca saiu daqui (técnica "PKCE").
//! Contrato: `specs/093-makima-desktop/contracts/auth.md`.

use crate::bridge::{require_site, SITE};
use crate::diagnostics::record;
use crate::{character, imports, notices, tray, vault, vault::VaultError, widgets, windows, MAIN};
use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::sync::Mutex;
use std::time::Duration;
use tauri::webview::cookie::{time, time::OffsetDateTime, Cookie, SameSite};
use tauri::{AppHandle, Manager, State, Url, WebviewWindow};
use tauri_plugin_opener::OpenerExt;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::{TcpListener, TcpStream};
use tokio::sync::{mpsc, oneshot};

/// Tempo para terminar o login no navegador (o servidor usa o mesmo limite).
const LOGIN_TIMEOUT: Duration = Duration::from_secs(5 * 60);
/// Tempo máximo de cada pedido ao servidor.
const REQUEST_TIMEOUT: Duration = Duration::from_secs(15);
/// Um pedido de navegador maior que isto não é o retorno do login.
const MAX_REQUEST: usize = 8 * 1024;
/// Nome do cookie de sessão do site.
pub const COOKIE: &str = "makima_session";

/// O que o programa lembra enquanto está aberto.
#[derive(Default)]
pub struct AuthState {
    /// Login em andamento. Descartar este valor cancela a espera.
    attempt: Mutex<Option<oneshot::Sender<()>>>,
    /// Um uso do token por vez: usar duas vezes o mesmo faz o servidor desconectar o aparelho.
    token_in_use: tokio::sync::Mutex<()>,
}

impl AuthState {
    /// Troca o login em andamento; o anterior, se existir, é cancelado.
    pub fn replace_attempt(&self, next: Option<oneshot::Sender<()>>) {
        *self.attempt.lock().unwrap_or_else(|e| e.into_inner()) = next;
    }
}

/// Por que não deu certo. O site escolhe o texto pelo `code`.
#[derive(Debug, PartialEq, Serialize)]
pub struct AuthError {
    code: &'static str,
}

pub const fn fail(code: &'static str) -> AuthError {
    AuthError { code }
}

/// Pedido vindo de uma página que não é a Makima.
impl From<&'static str> for AuthError {
    fn from(_: &'static str) -> Self {
        fail("programa")
    }
}

impl From<VaultError> for AuthError {
    fn from(_: VaultError) -> Self {
        fail("cofre")
    }
}

/// Resposta do servidor ao entrar e ao renovar.
#[derive(Deserialize)]
struct Tokens {
    access_token: String,
    refresh_token: String,
}

#[derive(Deserialize)]
struct SessionAnswer {
    cookie: SessionCookie,
}

#[derive(Deserialize)]
struct SessionCookie {
    name: String,
    value: String,
    max_age: i64,
}

/// Texto aleatório de 43 caracteres, impossível de adivinhar.
fn random_text() -> Result<String, AuthError> {
    let mut bytes = [0u8; 32];
    getrandom::fill(&mut bytes).map_err(|_| fail("programa"))?;
    Ok(URL_SAFE_NO_PAD.encode(bytes))
}

/// Resumo do segredo. É só isto que passa pelo navegador.
fn challenge_for(verifier: &str) -> String {
    URL_SAFE_NO_PAD.encode(Sha256::digest(verifier.as_bytes()))
}

/// Lê a primeira linha do pedido do navegador e diz se é o retorno deste login.
///
/// `None` significa "não é para mim": outro programa ou página bateu nesta porta. Nesse caso a
/// espera continua, para que ninguém consiga derrubar o login de fora.
fn read_callback(request: &str, state: &str) -> Option<Result<String, AuthError>> {
    let mut first_line = request.lines().next()?.split(' ');
    let (method, target) = (first_line.next()?, first_line.next()?);
    if method != "GET" {
        return None;
    }
    let url = Url::parse("http://127.0.0.1").ok()?.join(target).ok()?;
    if url.path() != "/callback" {
        return None;
    }
    let get = |name: &str| {
        url.query_pairs()
            .find(|(key, _)| key == name)
            .map(|(_, value)| value.into_owned())
    };
    if get("state")? != state {
        return None;
    }
    match (get("code"), get("error").as_deref()) {
        (Some(code), None) => Some(Ok(code)),
        (_, Some("cancelled")) => Some(Err(fail("cancelado"))),
        (_, Some("denied")) => Some(Err(fail("negado"))),
        (_, Some("expired")) => Some(Err(fail("expirou"))),
        _ => Some(Err(fail("servidor"))),
    }
}

/// Página curta que a pessoa vê no navegador ao terminar.
fn page(title: &str, text: &str, status: &str) -> String {
    let body = format!(
        "<!doctype html><html lang=\"pt-BR\"><meta charset=\"utf-8\"><title>Makima</title>\
         <style>:root{{color-scheme:light dark}}body{{font:16px/1.5 system-ui,sans-serif;\
         display:grid;place-items:center;min-height:90vh;text-align:center}}</style>\
         <main><h1>{title}</h1><p>{text}</p></main></html>"
    );
    format!(
        "HTTP/1.1 {status}\r\nContent-Type: text/html; charset=utf-8\r\nContent-Length: {}\r\n\
         Cache-Control: no-store\r\nReferrer-Policy: no-referrer\r\nConnection: close\r\n\r\n{body}",
        body.len()
    )
}

/// Atende uma conexão: responde ao navegador e entrega o resultado, se for o deste login.
async fn answer(
    mut stream: TcpStream,
    state: String,
    done: mpsc::Sender<Result<String, AuthError>>,
) {
    let mut request = Vec::new();
    let mut chunk = [0u8; 1024];
    // Lê até o fim do cabeçalho, sem aceitar um pedido gigante
    while request.len() < MAX_REQUEST && !request.windows(4).any(|w| w == b"\r\n\r\n") {
        match stream.read(&mut chunk).await {
            Ok(n) if n > 0 => request.extend_from_slice(&chunk[..n]),
            _ => return, // o navegador desistiu desta conexão
        }
    }
    let outcome = read_callback(&String::from_utf8_lossy(&request), &state);
    let html = match &outcome {
        Some(Ok(_)) => page(
            "Pronto",
            "Pode fechar esta aba e voltar para a Makima.",
            "200 OK",
        ),
        Some(Err(_)) => page(
            "O login não foi concluído",
            "Volte para a Makima para tentar de novo.",
            "200 OK",
        ),
        None => page(
            "Nada por aqui",
            "Este endereço não vale mais.",
            "404 Not Found",
        ),
    };
    let _ = stream.write_all(html.as_bytes()).await;
    let _ = stream.shutdown().await;
    if let Some(outcome) = outcome {
        let _ = done.send(outcome).await;
    }
}

/// Espera o navegador voltar com o código. A porta fecha quando esta função termina.
async fn wait_for_code(
    listener: TcpListener,
    state: &str,
    cancelled: oneshot::Receiver<()>,
    limit: Duration,
) -> Result<String, AuthError> {
    let (done, mut result) = mpsc::channel(1);
    let serve = async {
        loop {
            // Navegadores abrem conexões extras e não mandam nada nelas. Atender cada uma em
            // separado evita que uma conexão muda atrase o login.
            if let Ok((stream, _)) = listener.accept().await {
                let task = answer(stream, state.to_owned(), done.clone());
                tauri::async_runtime::spawn(tokio::time::timeout(Duration::from_secs(10), task));
            } else {
                tokio::time::sleep(Duration::from_millis(100)).await;
            }
        }
    };
    tokio::select! {
        outcome = result.recv() => outcome.unwrap_or(Err(fail("programa"))),
        // Diferente de "cancelado", que vem do navegador: aqui a pessoa desistiu, e não é erro
        _ = cancelled => Err(fail("desistiu")),
        _ = tokio::time::sleep(limit) => Err(fail("expirou")),
        () = serve => Err(fail("programa")),
    }
}

/// Faz um pedido POST ao servidor. `None` = o servidor recusou a credencial (401 ou 403).
async fn post(
    path: &str,
    body: serde_json::Value,
    bearer: Option<&str>,
) -> Result<Option<reqwest::Response>, AuthError> {
    let client = reqwest::Client::builder()
        .timeout(REQUEST_TIMEOUT)
        // Um desvio levaria a credencial para outro endereço
        .redirect(reqwest::redirect::Policy::none())
        .build()
        .map_err(|_| fail("programa"))?;
    let mut request = client.post(format!("{SITE}{path}")).json(&body);
    if let Some(token) = bearer {
        request = request.bearer_auth(token);
    }
    let response = request.send().await.map_err(|_| fail("sem-conexao"))?;
    match response.status().as_u16() {
        200 => Ok(Some(response)),
        401 | 403 => Ok(None),
        _ => Err(fail("servidor")),
    }
}

/// Lê a resposta JSON no formato esperado.
async fn json<T: serde::de::DeserializeOwned>(response: reqwest::Response) -> Result<T, AuthError> {
    response.json().await.map_err(|_| fail("servidor"))
}

/// Guarda o token novo e põe na janela o cookie de sessão deste aparelho.
async fn start_session(window: &WebviewWindow, tokens: Tokens) -> Result<(), AuthError> {
    // Primeiro o cofre: o servidor já aposentou o token anterior
    if let Err(error) = vault::save(&tokens.refresh_token) {
        // Sem cofre o aparelho ficaria conectado e sem dono; melhor desconectar
        let body = serde_json::json!({ "refresh_token": tokens.refresh_token });
        let _ = post("auth/mobile/logout", body, None).await;
        return Err(error.into());
    }
    let answer = post(
        "auth/desktop/session",
        serde_json::json!({}),
        Some(&tokens.access_token),
    )
    .await?
    .ok_or(fail("negado"))?;
    let SessionAnswer { cookie } = json(answer).await?;
    window
        .set_cookie(session_cookie(cookie))
        .map_err(|_| fail("programa"))
}

/// Monta o cookie: a página não consegue lê-lo, e ele só viaja por conexão protegida.
fn session_cookie(cookie: SessionCookie) -> Cookie<'static> {
    let site: Url = SITE.parse().expect("endereço da Makima inválido");
    Cookie::build((cookie.name, cookie.value))
        .domain(site.host_str().unwrap_or_default().to_owned())
        .path("/")
        .secure(true)
        .http_only(true)
        .same_site(SameSite::Lax)
        // Sem data de validade, o cookie sumiria ao fechar o programa
        .expires(OffsetDateTime::now_utc() + time::Duration::seconds(cookie.max_age))
        .build()
}

/// Sessão da janela, para o programa consultar o servidor em nome dela.
pub fn session_value(window: &WebviewWindow) -> Option<String> {
    let cookies = window.cookies_for_url(SITE.parse().ok()?).ok()?;
    let session = cookies.into_iter().find(|c| c.name() == COOKIE)?;
    Some(session.value().to_owned())
}

/// Tira da janela o cookie de sessão. Se já não existe, não há o que fazer.
fn drop_cookie(window: &WebviewWindow) {
    let site: Url = SITE.parse().expect("endereço da Makima inválido");
    for cookie in window.cookies_for_url(site).unwrap_or_default() {
        if cookie.name() == COOKIE {
            let _ = window.delete_cookie(cookie);
        }
    }
}

/// Renova a sessão com o token do cofre. `false` = é preciso entrar pelo navegador.
///
/// Chamado ao abrir o programa. Usar o programa mantém a conexão; 90 dias sem abrir a encerram.
pub async fn resume(window: &WebviewWindow) -> Result<bool, AuthError> {
    let state: State<AuthState> = window.state();
    let _only_one = state.token_in_use.lock().await;
    let Some(token) = vault::load()? else {
        return Ok(false);
    };
    let body = serde_json::json!({ "refresh_token": token });
    match post("auth/mobile/refresh", body, None).await? {
        Some(answer) => {
            start_session(window, json(answer).await?).await?;
            Ok(true)
        }
        None => {
            // Desconectado em outro aparelho, ou parado há mais de 90 dias
            vault::clear()?;
            drop_cookie(window);
            Ok(false)
        }
    }
}

/// Nome do computador, para reconhecê-lo em "aparelhos conectados".
fn device_name() -> String {
    std::env::var("COMPUTERNAME").unwrap_or_else(|_| "Windows".into())
}

/// Abre o navegador e espera a pessoa terminar o login.
async fn browser_login(app: &AppHandle) -> Result<Tokens, AuthError> {
    let (sender, cancelled) = oneshot::channel();
    app.state::<AuthState>().replace_attempt(Some(sender));

    // Porta 0 = o Windows escolhe uma livre. 127.0.0.1 não é visível para outros computadores.
    let listener = TcpListener::bind(("127.0.0.1", 0))
        .await
        .map_err(|_| fail("programa"))?;
    let port = listener.local_addr().map_err(|_| fail("programa"))?.port();
    let (verifier, state) = (random_text()?, random_text()?);

    let mut url: Url = format!("{SITE}auth/desktop/start")
        .parse()
        .map_err(|_| fail("programa"))?;
    url.query_pairs_mut()
        .append_pair("challenge", &challenge_for(&verifier))
        .append_pair("state", &state)
        .append_pair("port", &port.to_string())
        .append_pair("device_name", &device_name());
    app.opener()
        .open_url(url.as_str(), None::<&str>)
        .map_err(|_| fail("navegador"))?;

    let code = wait_for_code(listener, &state, cancelled, LOGIN_TIMEOUT).await?;
    let body = serde_json::json!({ "code": code, "verifier": verifier });
    match post("auth/desktop/token", body, None).await? {
        Some(answer) => json(answer).await,
        None => Err(fail("expirou")),
    }
}

/// Confirma a identidade pelo navegador, para desbloquear sem Windows Hello.
///
/// O servidor só entrega acesso à conta autorizada. O acesso novo substitui o anterior, que é
/// desconectado para não sobrar um aparelho repetido na lista.
pub async fn identify(app: &AppHandle) -> Result<(), AuthError> {
    let tokens = browser_login(app).await?;
    let main = app.get_webview_window(MAIN).ok_or(fail("programa"))?;
    let state: State<AuthState> = app.state();
    let _only_one = state.token_in_use.lock().await;
    let previous = vault::load()?;
    start_session(&main, tokens).await?;
    if let Some(token) = previous {
        let body = serde_json::json!({ "refresh_token": token });
        let _ = post("auth/mobile/logout", body, None).await;
    }
    Ok(())
}

/// Entra na conta. Quando termina, a janela já está com a sessão.
#[tauri::command]
pub async fn sign_in(window: WebviewWindow) -> Result<(), AuthError> {
    require_site(&window)?;
    let app = window.app_handle();
    let outcome = async {
        // Se este computador ainda está autorizado, não precisa passar pelo Google de novo
        if resume(&window).await? {
            return Ok(());
        }
        let tokens = browser_login(app).await?;
        let state: State<AuthState> = app.state();
        let _only_one = state.token_in_use.lock().await;
        start_session(&window, tokens).await
    }
    .await;
    record(
        app,
        outcome.as_ref().map_or_else(|e| e.code, |()| "entrou"),
        None,
    );
    tray::refresh(app);
    // A pessoa estava no navegador: traz a Makima de volta à frente, a não ser que tenha bloqueado
    if !crate::lock::is_locked(app) {
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
    // Um arquivo pode ter chegado antes de haver conta
    imports::deliver(app);
    widgets::open_all(app);
    character::refresh(app);
    outcome
}

/// Há uma conta aberta neste computador?
pub fn has_account() -> bool {
    matches!(vault::load(), Ok(Some(_)))
}

/// Desiste do login em andamento e fecha a porta.
#[tauri::command]
pub async fn cancel_sign_in(window: WebviewWindow) -> Result<(), AuthError> {
    require_site(&window)?;
    window.state::<AuthState>().replace_attempt(None);
    Ok(())
}

/// Sai da conta: desconecta este computador no servidor e apaga a credencial.
///
/// Sem conexão, nada é apagado e o site oferece tentar de novo. Apagar só aqui deixaria o aparelho
/// autorizado no servidor sem a pessoa saber.
#[tauri::command]
pub async fn sign_out(window: WebviewWindow) -> Result<(), AuthError> {
    require_site(&window)?;
    let state: State<AuthState> = window.state();
    state.replace_attempt(None);
    let _only_one = state.token_in_use.lock().await;
    if let Some(token) = vault::load()? {
        let body = serde_json::json!({ "refresh_token": token });
        post("auth/mobile/logout", body, None).await?;
        vault::clear()?;
    }
    drop_cookie(&window);
    let app = window.app_handle();
    // As outras janelas ainda mostram dados da conta: a principal recarrega no login e o resto fecha
    for other in windows::site_windows(app) {
        if other.label() == window.label() {
            continue;
        }
        if other.label() == MAIN {
            let _ = other.navigate(SITE.parse().expect("endereço da Makima inválido"));
        } else {
            let _ = other.destroy();
        }
    }
    // Avisos antigos também mostram dados da conta
    notices::clear(app);
    imports::forget(app);
    character::refresh(app);
    tray::refresh(app);
    record(app, "saiu", None);
    Ok(())
}

/// Apaga tudo o que a janela guardou no computador. Último passo da saída.
#[tauri::command]
pub async fn clear_local_data(window: WebviewWindow) -> Result<(), AuthError> {
    require_site(&window)?;
    // Com a conta ainda aberta, isto poderia apagar algo que não foi enviado
    if vault::load()?.is_some() {
        return Err(fail("programa"));
    }
    window
        .clear_all_browsing_data()
        .map_err(|_| fail("programa"))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resumo_igual_ao_do_servidor() {
        // Exemplo oficial da RFC 7636, o mesmo do doctest de `desktop_auth.py`
        assert_eq!(
            challenge_for("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"),
            "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM"
        );
    }

    /// Faz um pedido à porta do programa, como um navegador.
    async fn visit(port: u16, target: &str) {
        let mut stream = TcpStream::connect(("127.0.0.1", port)).await.unwrap();
        let request = format!("GET {target} HTTP/1.1\r\nHost: 127.0.0.1\r\n\r\n");
        stream.write_all(request.as_bytes()).await.unwrap();
        let _ = stream.read_to_end(&mut Vec::new()).await;
    }

    #[test]
    fn so_o_retorno_certo_termina_o_login() {
        tauri::async_runtime::block_on(async {
            let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
            let port = listener.local_addr().unwrap().port();
            let (_keep, cancelled) = oneshot::channel();
            let waiting = tauri::async_runtime::spawn(async move {
                wait_for_code(listener, "certo", cancelled, Duration::from_secs(5)).await
            });
            let _silent = TcpStream::connect(("127.0.0.1", port)).await.unwrap();
            visit(port, "/callback?code=falso&state=errado").await;
            visit(port, "/favicon.ico").await;
            visit(port, "/callback?code=bom&state=certo").await;
            assert_eq!(waiting.await.unwrap(), Ok("bom".into()));
            // Um segundo retorno não encontra mais ninguém
            assert!(TcpStream::connect(("127.0.0.1", port)).await.is_err());
        });
    }

    #[test]
    fn cancelar_expirar_e_recusar_encerram_a_espera() {
        tauri::async_runtime::block_on(async {
            let listen = || async { TcpListener::bind("127.0.0.1:0").await.unwrap() };
            let (sender, cancelled) = oneshot::channel();
            drop(sender); // é assim que `cancel_sign_in` cancela
            let long = Duration::from_secs(5);
            let outcome = wait_for_code(listen().await, "s", cancelled, long).await;
            assert_eq!(outcome, Err(fail("desistiu")));

            let (_keep, cancelled) = oneshot::channel();
            let short = Duration::from_millis(20);
            let outcome = wait_for_code(listen().await, "s", cancelled, short).await;
            assert_eq!(outcome, Err(fail("expirou")));
        });
        let denied = "GET /callback?error=denied&state=s HTTP/1.1";
        assert_eq!(read_callback(denied, "s"), Some(Err(fail("negado"))));
    }
}
