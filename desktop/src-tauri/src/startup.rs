//! Abertura: confere se a Makima responde antes de trocar a tela local pelo site.
//!
//! Sem essa conferência, uma queda de internet mostraria a página de erro do Windows ou uma tela
//! branca. Aqui a pessoa vê uma explicação e o botão "Tentar novamente".

use crate::bridge::{is_local, SITE};
use crate::diagnostics::record;
use crate::{auth, character, imports, prefs, tray, widgets};
use serde::Serialize;
use std::time::Duration;
use tauri::{Manager, Url, WebviewWindow};

/// Tempo máximo de espera pela resposta.
const TIMEOUT: Duration = Duration::from_secs(10);

/// Por que não deu para abrir. A tela local escolhe o texto pelo `code`.
#[derive(Debug, PartialEq, Serialize)]
pub struct Failure {
    /// `sem-conexao`, `demorou` ou `servidor`.
    code: &'static str,
    /// Código HTTP, quando o servidor chegou a responder.
    status: Option<u16>,
}

impl Failure {
    fn new(code: &'static str, status: Option<u16>) -> Self {
        Self { code, status }
    }
}

/// Pergunta ao servidor se ele está de pé. `base` só muda nos testes.
async fn probe(base: &str, timeout: Duration) -> Result<(), Failure> {
    let client = reqwest::Client::builder()
        .timeout(timeout)
        // Rede de hotel ou café costuma desviar para uma página própria: isso não é a Makima.
        .redirect(reqwest::redirect::Policy::none())
        .build()
        .map_err(|_| Failure::new("sem-conexao", None))?;

    let response = client
        .get(format!("{base}api/healthz"))
        .send()
        .await
        .map_err(|e| {
            Failure::new(
                if e.is_timeout() {
                    "demorou"
                } else {
                    "sem-conexao"
                },
                None,
            )
        })?;

    let status = response.status();
    let body: Option<serde_json::Value> = response.json().await.ok();
    // Conferir o conteúdo evita confundir a Makima com outra página que respondeu "ok".
    if status.is_success() && body.is_some_and(|b| b["status"] == "ok") {
        Ok(())
    } else {
        Err(Failure::new("servidor", Some(status.as_u16())))
    }
}

/// Tenta abrir a Makima. Chamado pela tela local ao abrir e em "Tentar novamente".
#[tauri::command]
pub async fn connect(window: WebviewWindow) -> Result<(), Failure> {
    // Só a tela local pode pedir; o site não tem motivo para isso.
    if !window.url().is_ok_and(|url| is_local(&url)) {
        return Err(Failure::new("sem-conexao", None));
    }
    let app = window.app_handle();
    if let Err(failure) = probe(SITE, TIMEOUT).await {
        record(app, failure.code, failure.status);
        return Err(failure);
    }
    record(app, "conectado", None);
    // Renova a sessão antes de mostrar o site. Se falhar, o site abre mesmo assim: o cookie de antes
    // pode ainda valer e, se não valer, aparece a tela de login.
    match auth::resume(&window).await {
        Ok(true) => record(app, "sessao-renovada", None),
        Ok(false) => record(app, "sem-sessao", None),
        Err(_) => record(app, "sessao-nao-renovada", None),
    }
    tray::refresh(app);
    let site: Url = SITE.parse().expect("endereço da Makima inválido");
    let first = imports::first_screen(app).unwrap_or_else(|| prefs::current(app).open_at);
    let site = site.join(&first).unwrap_or(site);
    window.navigate(site).map_err(|_| {
        record(app, "janela", None);
        Failure::new("servidor", None)
    })?;
    imports::deliver(app);
    widgets::open_all(app);
    character::refresh(app);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::{Read, Write};
    use std::net::TcpListener;

    /// Abre um servidor de mentira que responde uma vez e devolve o endereço dele.
    fn server(answer: &'static str) -> String {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let base = format!("http://{}/", listener.local_addr().unwrap());
        std::thread::spawn(move || {
            let (mut stream, _) = listener.accept().unwrap();
            let _ = stream.read(&mut [0; 1024]);
            if answer.is_empty() {
                std::thread::sleep(Duration::from_secs(2)); // servidor que nunca responde
            }
            let _ = stream.write_all(answer.as_bytes());
        });
        base
    }

    fn run(base: &str) -> Result<(), Failure> {
        tauri::async_runtime::block_on(probe(base, Duration::from_millis(500)))
    }

    #[test]
    fn makima_de_pe() {
        let ok = "HTTP/1.1 200 OK\r\nContent-Length: 15\r\n\r\n{\"status\":\"ok\"}";
        assert_eq!(run(&server(ok)), Ok(()));
    }

    #[test]
    fn cada_falha_tem_seu_motivo() {
        let down = "HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n";
        assert_eq!(run(&server(down)), Err(Failure::new("servidor", Some(503))));

        let other_page = "HTTP/1.1 200 OK\r\nContent-Length: 13\r\n\r\n<h1>Wifi</h1>";
        assert_eq!(
            run(&server(other_page)),
            Err(Failure::new("servidor", Some(200)))
        );

        let detour = "HTTP/1.1 302 Found\r\nLocation: http://x/\r\nContent-Length: 0\r\n\r\n";
        assert_eq!(
            run(&server(detour)),
            Err(Failure::new("servidor", Some(302)))
        );

        assert_eq!(run(&server("")), Err(Failure::new("demorou", None)));

        // Porta que acabou de ser liberada: ninguém atende
        let free = TcpListener::bind("127.0.0.1:0")
            .unwrap()
            .local_addr()
            .unwrap();
        // O Windows insiste uns 2 segundos antes de desistir da porta. Por isso aqui vale o tempo do
        // programa de verdade, e não o meio segundo dos outros casos.
        assert_eq!(
            tauri::async_runtime::block_on(probe(&format!("http://{free}/"), TIMEOUT)),
            Err(Failure::new("sem-conexao", None))
        );
    }
}
