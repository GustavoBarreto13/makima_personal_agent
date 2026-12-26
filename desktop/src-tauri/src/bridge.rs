//! Ponte entre o site e o Windows: quem pode pedir e o que pode pedir.
//!
//! São duas travas. A primeira fica em `capabilities/`, conferida pelo Tauri. A segunda fica aqui:
//! mesmo que a primeira seja afrouxada sem querer, o comando recusa outro endereço.
//! Contrato: `specs/093-makima-desktop/contracts/bridge.md`.

use serde::Serialize;
use tauri::{Manager, Url, WebviewWindow};

/// Endereço da Makima publicada. É o mesmo de `webapp/frontend/.env.android`.
pub const SITE: &str = "https://makima.gusstavo42-labs.com/";

/// Para onde um link deve ir.
#[derive(Debug, PartialEq)]
pub enum Destination {
    /// Continua na janela do programa.
    Inside,
    /// Abre no navegador padrão, sem acesso à ponte.
    Browser,
    /// Não abre (por exemplo, `file:` ou o endereço de outro programa).
    Blocked,
}

/// Diz se o endereço é exatamente o da Makima: mesmo protocolo, domínio e porta.
///
/// Comparar a origem inteira evita sósias como `makima.gusstavo42-labs.com.outro.com`.
pub fn is_site(url: &Url) -> bool {
    let site: Url = SITE.parse().expect("endereço da Makima inválido");
    // Usuário ou senha no endereço é truque comum de página falsa.
    url.origin() == site.origin() && url.username().is_empty() && url.password().is_none()
}

/// Diz se é uma tela que vem dentro do próprio programa.
///
/// O Windows usa `http://tauri.localhost`; os outros sistemas usam `tauri://localhost`.
pub fn is_local(url: &Url) -> bool {
    match url.scheme() {
        "tauri" => url.host_str() == Some("localhost"),
        "http" | "https" => url.host_str() == Some("tauri.localhost") && url.port().is_none(),
        _ => false,
    }
}

/// Recusa o pedido se a janela não estiver mostrando a Makima.
pub fn require_site(window: &WebviewWindow) -> Result<(), &'static str> {
    match window.url() {
        Ok(url) if is_site(&url) => Ok(()),
        _ => Err("Esta página não pode usar os recursos do programa."),
    }
}

/// Decide para onde vai um link.
pub fn classify(url: &Url) -> Destination {
    if is_site(url) || is_local(url) {
        return Destination::Inside;
    }
    match url.scheme() {
        "http" | "https" | "mailto" => Destination::Browser,
        _ => Destination::Blocked,
    }
}

/// Resposta de `desktop_info`.
#[derive(Serialize)]
pub struct DesktopInfo {
    /// Versão do programa instalado.
    version: String,
    /// Recursos que ESTA versão sabe usar. O site decide a tela por esta lista.
    features: Vec<&'static str>,
}

/// Informa ao site a versão do programa e os recursos disponíveis.
#[tauri::command]
pub async fn desktop_info(window: WebviewWindow) -> Result<DesktopInfo, String> {
    let url = window
        .url()
        .map_err(|_| "Janela indisponível.".to_string())?;
    if !is_site(&url) && !is_local(&url) {
        return Err("Esta página não pode usar os recursos do programa.".into());
    }
    Ok(DesktopInfo {
        version: window.package_info().version.to_string(),
        // Cada história acrescenta o seu nome quando ficar pronta.
        features: vec![
            "login", "lock", "windows", "tray", "updates", "notices", "quick", "mini", "imports",
            "widgets", "voice", "routines", "glass",
        ],
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Atalho dos testes: texto → destino.
    fn go(text: &str) -> Destination {
        classify(&text.parse().unwrap())
    }

    #[test]
    fn makima_fica_na_janela() {
        assert_eq!(
            go("https://makima.gusstavo42-labs.com/nami#cartoes"),
            Destination::Inside
        );
        assert_eq!(go("http://tauri.localhost/index.html"), Destination::Inside);
        assert_eq!(go("tauri://localhost/index.html"), Destination::Inside);
    }

    #[test]
    fn sosias_nao_ganham_a_ponte() {
        for text in [
            "http://makima.gusstavo42-labs.com/",       // sem criptografia
            "https://makima.gusstavo42-labs.com:8443/", // outra porta
            "https://makima.gusstavo42-labs.com.evil.com/", // domínio parecido
            "https://evil.com/makima.gusstavo42-labs.com",
            "https://outro.gusstavo42-labs.com/",
            "https://x@makima.gusstavo42-labs.com/",
            "http://tauri.localhost:9000/",
        ] {
            assert_eq!(go(text), Destination::Browser, "{text}");
        }
    }

    #[test]
    fn enderecos_perigosos_nao_abrem() {
        for text in [
            "file:///C:/Windows/system32/calc.exe",
            "ms-settings:",
            "javascript:alert(1)",
        ] {
            assert_eq!(go(text), Destination::Blocked, "{text}");
        }
    }

    #[test]
    fn permissao_do_site_usa_o_mesmo_endereco() {
        // Os dois lugares precisam andar juntos; este teste avisa se só um mudar.
        let file: serde_json::Value =
            serde_json::from_str(include_str!("../capabilities/site.json")).unwrap();
        assert_eq!(
            file["remote"]["urls"],
            serde_json::json!([format!("{SITE}*")])
        );
        assert_eq!(file["local"], false);
    }
}
