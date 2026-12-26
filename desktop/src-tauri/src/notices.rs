//! Avisos do Windows ligados à Central de Avisos.
//!
//! O programa pergunta ao servidor de minuto em minuto. Quem decide o que chega é o servidor: canal
//! ligado na Central, foco em andamento e "este aparelho já recebeu". Aqui só se mostra e se age.
//! O Não Perturbe é respeitado pelo próprio Windows.

use crate::bridge::SITE;
use crate::diagnostics::record;
use crate::{auth, lock, prefs, vault, windows, MAIN};
use serde::Deserialize;
use std::sync::Mutex;
use std::time::{Duration, Instant};
use tauri::{AppHandle, Manager};

/// De quanto em quanto tempo o servidor é consultado.
const TICK: Duration = Duration::from_secs(60);
/// Duração do silêncio pedido na bandeja.
const SILENCE: Duration = Duration::from_secs(60 * 60);
/// Mais avisos do que isto de uma vez viram um só.
const GROUP_OVER: usize = 3;

/// Até quando não avisar.
#[derive(Default)]
pub struct NoticeState(Mutex<Option<Instant>>);

/// A pessoa pediu silêncio e ele ainda vale?
pub fn silenced(app: &AppHandle) -> bool {
    let state = app.state::<NoticeState>();
    let until = *state.0.lock().unwrap_or_else(|e| e.into_inner());
    until.is_some_and(|until| Instant::now() < until)
}

/// Liga o silêncio por uma hora, ou desliga se já estiver ligado.
pub fn toggle_silence(app: &AppHandle) {
    let next = (!silenced(app)).then(|| Instant::now() + SILENCE);
    let state = app.state::<NoticeState>();
    *state.0.lock().unwrap_or_else(|e| e.into_inner()) = next;
}

/// Um botão do aviso.
#[derive(Clone, Debug, Deserialize)]
pub struct Action {
    id: String,
    label: String,
}

/// Um aviso entregue a este computador.
#[derive(Clone, Debug, Deserialize)]
pub struct Notice {
    id: i64,
    /// Nome do agente, já pronto para mostrar.
    agent: String,
    title: String,
    text: String,
    /// Destino do clique (`makima://…`). Quem confere o endereço é o site.
    link: String,
    /// Autoriza os botões a agir só neste item.
    token: Option<String>,
    #[serde(default)]
    actions: Vec<Action>,
}

#[derive(Deserialize)]
struct Delivery {
    items: Vec<Notice>,
}

/// Resposta de uma ação feita pelo aviso.
#[derive(Deserialize)]
struct Done {
    message: String,
    undo_token: Option<String>,
    undo_action: Option<String>,
}

/// O que vai aparecer no canto da tela.
#[derive(Clone, Debug, PartialEq)]
struct Toast {
    /// Aviso com o mesmo nome substitui o anterior.
    tag: String,
    title: String,
    text: String,
    link: String,
    /// Texto e pedido de cada botão: (`rótulo`, `ação`, `token`).
    buttons: Vec<(String, String, String)>,
}

/// Escolhe o que mostrar. Bloqueada ou sem permissão, o texto é genérico; bloqueada, sem botões.
fn compose(items: &[Notice], show_text: bool, locked: bool) -> Vec<Toast> {
    if items.len() > GROUP_OVER {
        return vec![Toast {
            tag: "grupo".into(),
            title: "Makima".into(),
            text: format!("{} avisos novos", items.len()),
            link: "makima://avisos".into(),
            buttons: vec![],
        }];
    }
    let toast = |notice: &Notice| {
        let open = show_text && !locked;
        let buttons = notice
            .token
            .as_ref()
            .filter(|_| !locked)
            .map(|token| {
                let button = |a: &Action| (a.label.clone(), a.id.clone(), token.clone());
                notice.actions.iter().map(button).collect()
            })
            .unwrap_or_default();
        Toast {
            tag: notice.id.to_string(),
            title: if open {
                notice.title.clone()
            } else {
                notice.agent.clone()
            },
            text: if open {
                notice.text.clone()
            } else {
                "Você tem um aviso.".into()
            },
            link: notice.link.clone(),
            buttons,
        }
    };
    items.iter().map(toast).collect()
}

/// Cliente que nunca segue desvio, para a sessão não ir parar em outro endereço.
fn client() -> reqwest::Result<reqwest::Client> {
    reqwest::Client::builder()
        .timeout(Duration::from_secs(15))
        .redirect(reqwest::redirect::Policy::none())
        .build()
}

/// Busca os avisos novos. Usa a sessão da janela, então não gasta o token do cofre.
async fn fetch(app: &AppHandle) -> Option<Vec<Notice>> {
    let main = app.get_webview_window(MAIN)?;
    let session = auth::session_value(&main)?;
    let response = client()
        .ok()?
        .post(format!("{SITE}api/notifications/desktop"))
        .header("Cookie", format!("{}={session}", auth::COOKIE))
        .send()
        .await
        .ok()?;
    match response.status().as_u16() {
        200 => response.json::<Delivery>().await.ok().map(|d| d.items),
        401 => {
            // A sessão venceu com o programa aberto: renova, e a próxima volta já funciona
            let _ = auth::resume(&main).await;
            None
        }
        _ => None,
    }
}

/// Começa a consultar o servidor. Desligado, silenciado ou sem conta, não pergunta nada.
pub fn watch(app: &AppHandle) {
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        loop {
            tokio::time::sleep(TICK).await;
            let prefs = prefs::current(&app);
            if !prefs.notices || silenced(&app) || !matches!(vault::load(), Ok(Some(_))) {
                continue;
            }
            let items = fetch(&app).await.unwrap_or_default();
            for toast in compose(&items, prefs.notices_text, lock::is_locked(&app)) {
                show(&app, toast);
            }
        }
    });
}

/// Reage ao clique. `None` = clicou no aviso, e não num botão.
#[cfg_attr(not(windows), allow(dead_code))]
fn clicked(app: &AppHandle, toast: &Toast, button: Option<usize>) {
    let Some((_, action, token)) = button.and_then(|i| toast.buttons.get(i)).cloned() else {
        windows::show_makima(app);
        if !lock::is_locked(app) {
            if let Some(main) = app.get_webview_window(MAIN) {
                windows::go_to(&main, &toast.link);
            }
        }
        return;
    };
    let (app, tag, link) = (app.clone(), toast.tag.clone(), toast.link.clone());
    tauri::async_runtime::spawn(async move {
        // O servidor confere o estado do item: repetir um toque não faz a ação duas vezes
        let (text, buttons) = match act(&action, &token).await {
            Ok(done) => {
                let undo = done.undo_action.zip(done.undo_token);
                let undo = undo.map(|(action, token)| ("Desfazer".to_string(), action, token));
                (done.message, undo.into_iter().collect())
            }
            Err(message) => {
                record(&app, "acao-do-aviso-falhou", None);
                (message, vec![])
            }
        };
        let title = "Makima".into();
        show(
            &app,
            Toast {
                tag,
                title,
                text,
                link,
                buttons,
            },
        );
    });
}

/// Pede ao servidor a ação de um botão. O erro já vem pronto para mostrar.
async fn act(action: &str, token: &str) -> Result<Done, String> {
    let offline = "Sem conexão. Nada foi feito.".to_string();
    let response = client()
        .map_err(|_| offline.clone())?
        .post(format!("{SITE}api/push/action"))
        .json(&serde_json::json!({ "token": token, "action": action }))
        .send()
        .await
        .map_err(|_| offline)?;
    let ok = response.status().is_success();
    let body: serde_json::Value = response.json().await.unwrap_or_default();
    if ok {
        serde_json::from_value(body).map_err(|_| "Confira na Makima.".into())
    } else {
        let detail = body["detail"].as_str();
        Err(detail
            .unwrap_or("Não deu certo. Confira na Makima.")
            .to_string())
    }
}

/// Nomes de aviso e de grupo usados no Windows.
#[cfg(windows)]
const GROUP: &str = "makima";

/// Mostra o aviso no Windows.
#[cfg(windows)]
fn show(app: &AppHandle, toast: Toast) {
    if native::show(app, toast).is_err() {
        record(app, "aviso-nao-mostrado", None);
    }
}

/// Tira os avisos da central do Windows ao sair da conta.
#[cfg(windows)]
pub fn clear(app: &AppHandle) {
    native::clear(app);
}

#[cfg(windows)]
mod native {
    use super::{clicked, Toast, GROUP};
    use ::windows::core::{Interface, HSTRING};
    use ::windows::Data::Xml::Dom::{XmlDocument, XmlElement};
    use ::windows::Foundation::TypedEventHandler;
    use ::windows::UI::Notifications::{
        ToastActivatedEventArgs, ToastNotification, ToastNotificationManager,
    };
    use std::sync::Mutex;
    use tauri::AppHandle;

    /// Avisos recentes. Se forem descartados, o Windows deixa de informar o clique.
    static KEEP: Mutex<Vec<ToastNotification>> = Mutex::new(Vec::new());
    const KEEP_MAX: usize = 20;

    /// Identidade do programa. O instalador grava a mesma no atalho do Iniciar, e o Windows exige isso.
    fn identity(app: &AppHandle) -> HSTRING {
        HSTRING::from(&app.config().identifier)
    }

    /// Cria um elemento do desenho do aviso. Pela API, o texto nunca é lido como marcação.
    fn element(
        xml: &XmlDocument,
        parent: &XmlElement,
        name: &str,
        attributes: &[(&str, &str)],
        text: &str,
    ) -> ::windows::core::Result<XmlElement> {
        let element = xml.CreateElement(&HSTRING::from(name))?;
        for (key, value) in attributes {
            element.SetAttribute(&HSTRING::from(*key), &HSTRING::from(*value))?;
        }
        if !text.is_empty() {
            element.SetInnerText(&HSTRING::from(text))?;
        }
        parent.AppendChild(&element)?;
        Ok(element)
    }

    pub fn show(app: &AppHandle, toast: Toast) -> ::windows::core::Result<()> {
        let xml = XmlDocument::new()?;
        let root = xml.CreateElement(&HSTRING::from("toast"))?;
        root.SetAttribute(&HSTRING::from("launch"), &HSTRING::from("open"))?;
        xml.AppendChild(&root)?;
        let visual = element(&xml, &root, "visual", &[], "")?;
        let binding = element(
            &xml,
            &visual,
            "binding",
            &[("template", "ToastGeneric")],
            "",
        )?;
        element(&xml, &binding, "text", &[], &toast.title)?;
        element(&xml, &binding, "text", &[], &toast.text)?;
        if !toast.buttons.is_empty() {
            let actions = element(&xml, &root, "actions", &[], "")?;
            for (index, (label, _, _)) in toast.buttons.iter().enumerate() {
                // Só o número do botão vai para o Windows; o token fica na memória do programa
                let index = index.to_string();
                let attributes = [("content", label.as_str()), ("arguments", index.as_str())];
                element(&xml, &actions, "action", &attributes, "")?;
            }
        }

        let native = ToastNotification::CreateToastNotification(&xml)?;
        native.SetTag(&HSTRING::from(&toast.tag))?;
        native.SetGroup(&HSTRING::from(GROUP))?;
        let handle = app.clone();
        native.Activated(&TypedEventHandler::new(
            move |_, event: ::windows::core::Ref<'_, ::windows::core::IInspectable>| {
                let arguments = event
                    .as_ref()
                    .and_then(|e| e.cast::<ToastActivatedEventArgs>().ok())
                    .and_then(|e| e.Arguments().ok())
                    .map(|a| a.to_string())
                    .unwrap_or_default();
                clicked(&handle, &toast, arguments.parse().ok());
                Ok(())
            },
        ))?;
        ToastNotificationManager::CreateToastNotifierWithId(&identity(app))?.Show(&native)?;

        let mut keep = KEEP.lock().unwrap_or_else(|e| e.into_inner());
        if keep.len() >= KEEP_MAX {
            keep.remove(0);
        }
        keep.push(native);
        Ok(())
    }

    pub fn clear(app: &AppHandle) {
        KEEP.lock().unwrap_or_else(|e| e.into_inner()).clear();
        if let Ok(history) = ToastNotificationManager::History() {
            let _ = history.ClearWithId(&identity(app));
        }
    }
}

#[cfg(not(windows))]
fn show(app: &AppHandle, _toast: Toast) {
    record(app, "aviso-so-no-windows", None);
}

#[cfg(not(windows))]
pub fn clear(_app: &AppHandle) {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn aviso_nao_revela_sem_permissao_nem_age_bloqueado() {
        let notice = Notice {
            id: 7,
            agent: "Nami".into(),
            title: "Conta do dia".into(),
            text: "Pagou a luz? R$ 120".into(),
            link: "makima://nami".into(),
            token: Some("t".into()),
            actions: vec![Action {
                id: "nami_paid".into(),
                label: "Paguei".into(),
            }],
        };
        let one = std::slice::from_ref(&notice);
        let private = &compose(one, false, false)[0];
        assert_eq!(
            (private.title.as_str(), private.text.as_str()),
            ("Nami", "Você tem um aviso.")
        );
        assert_eq!(private.buttons.len(), 1);
        assert_eq!(compose(one, true, false)[0].text, "Pagou a luz? R$ 120");
        // Bloqueada, nem com permissão: o texto e os botões somem
        let locked = &compose(one, true, true)[0];
        assert_eq!(locked.text, "Você tem um aviso.");
        assert!(locked.buttons.is_empty());
        // Muitos de uma vez viram um só
        assert_eq!(compose(&vec![notice; 4], true, false).len(), 1);
    }
}
