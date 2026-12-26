//! Voz: ouve só enquanto o botão está pressionado e devolve o texto para a pessoa revisar.
//!
//! Quem transcreve é o Windows, pelo serviço da Microsoft. O áudio nunca é gravado aqui, e nada é
//! enviado à Makima: o texto só cai no campo do Chat.

use crate::bridge::require_site;
use crate::{lock, prefs};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;
use std::time::Duration;
use tauri::{AppHandle, Manager, WebviewWindow, WindowEvent};

/// Se o "soltar" se perder, o microfone desliga sozinho.
const LONGEST: Duration = Duration::from_secs(60);

/// Fala em andamento, se houver.
#[derive(Default)]
pub struct VoiceState {
    talk: Mutex<Option<system::Talk>>,
    /// Muda a cada apertar, soltar ou cancelar. Diz se a pessoa soltou antes de o microfone ligar.
    turn: AtomicU64,
}

impl VoiceState {
    /// Encerra a vez atual e entrega a fala que estava aberta.
    fn finish(&self) -> Option<system::Talk> {
        self.turn.fetch_add(1, Ordering::SeqCst);
        self.talk.lock().unwrap_or_else(|e| e.into_inner()).take()
    }

    /// Guarda a fala que acabou de ligar. Devolve-a se a pessoa já soltou, para ser desligada.
    fn keep(&self, turn: u64, talk: system::Talk) -> Result<(), system::Talk> {
        let mut slot = self.talk.lock().unwrap_or_else(|e| e.into_inner());
        if self.turn.load(Ordering::SeqCst) != turn {
            return Err(talk);
        }
        *slot = Some(talk);
        Ok(())
    }
}

/// Liga o microfone, se a pessoa ligou a voz em Preferências.
#[tauri::command]
pub async fn voice_start(window: WebviewWindow) -> Result<(), &'static str> {
    require_site(&window).map_err(|_| "desligada")?;
    let app = window.app_handle().clone();
    if !prefs::current(&app).voice || lock::is_locked(&app) {
        return Err("desligada");
    }
    // Uma fala esquecida nunca fica aberta por baixo da nova
    hush(&app);
    let turn = app
        .state::<VoiceState>()
        .turn
        .fetch_add(1, Ordering::SeqCst)
        + 1;
    // Ligar espera pelo Windows; numa linha separada, a janela não congela
    let started = tauri::async_runtime::spawn_blocking(system::start).await;
    let talk = started.map_err(|_| "programa")??;
    if let Err(late) = app.state::<VoiceState>().keep(turn, talk) {
        let _ = tauri::async_runtime::spawn_blocking(move || late.cancel()).await;
        return Err("curto");
    }
    tauri::async_runtime::spawn(async move {
        tokio::time::sleep(LONGEST).await;
        if app.state::<VoiceState>().turn.load(Ordering::SeqCst) == turn {
            hush(&app);
        }
    });
    Ok(())
}

/// Desliga o microfone e devolve o que foi dito.
#[tauri::command]
pub async fn voice_stop(window: WebviewWindow) -> Result<String, &'static str> {
    require_site(&window).map_err(|_| "desligada")?;
    let Some(talk) = window.state::<VoiceState>().finish() else {
        return Ok(String::new());
    };
    tauri::async_runtime::spawn_blocking(move || talk.stop())
        .await
        .map_err(|_| "programa")
}

/// Desliga o microfone e joga fora o que foi dito.
#[tauri::command]
pub async fn voice_cancel(window: WebviewWindow) -> Result<(), &'static str> {
    require_site(&window).map_err(|_| "desligada")?;
    hush(window.app_handle());
    Ok(())
}

/// Desliga o microfone agora, sem esperar resposta: bloqueio, limite de tempo ou preferência desligada.
pub fn hush(app: &AppHandle) {
    if let Some(talk) = app.state::<VoiceState>().finish() {
        tauri::async_runtime::spawn_blocking(move || talk.cancel());
    }
}

/// Fechar uma janela no meio da fala também desliga o microfone.
pub fn on_window_event(app: &AppHandle, event: &WindowEvent) {
    if matches!(event, WindowEvent::Destroyed) {
        hush(app);
    }
}

#[cfg(windows)]
mod system {
    use ::windows::core::{Error, HSTRING};
    use ::windows::Foundation::TypedEventHandler;
    use ::windows::Globalization::Language;
    use ::windows::Media::SpeechRecognition::{
        SpeechContinuousRecognitionResultGeneratedEventArgs as Said,
        SpeechContinuousRecognitionSession as Session, SpeechRecognitionResultStatus as Status,
        SpeechRecognitionScenario, SpeechRecognitionTopicConstraint, SpeechRecognizer,
    };
    use std::sync::{Arc, Mutex};

    /// Fala em andamento: o reconhecedor do Windows e o que ele já entendeu.
    pub struct Talk {
        recognizer: SpeechRecognizer,
        text: Arc<Mutex<Vec<String>>>,
    }

    /// Traduz a recusa do Windows para um código que o site sabe explicar.
    fn reason(e: Error) -> &'static str {
        match e.code().0 as u32 {
            // "Reconhecimento de fala online" desligado em Configurações, Privacidade, Fala
            0x8004_5509 => "politica",
            // Acesso negado: microfone bloqueado nas configurações
            0x8007_0005 => "microfone",
            _ => "programa",
        }
    }

    pub fn start() -> Result<Talk, &'static str> {
        let language = Language::CreateLanguage(&HSTRING::from("pt-BR")).map_err(reason)?;
        let recognizer = SpeechRecognizer::Create(&language).map_err(|_| "idioma")?;
        let text = Arc::new(Mutex::new(Vec::new()));
        let heard = text.clone();
        listen(&recognizer, heard).map_err(reason)??;
        Ok(Talk { recognizer, text })
    }

    /// Prepara o ditado e liga o microfone.
    fn listen(
        recognizer: &SpeechRecognizer,
        heard: Arc<Mutex<Vec<String>>>,
    ) -> ::windows::core::Result<Result<(), &'static str>> {
        let dictation = SpeechRecognitionTopicConstraint::Create(
            SpeechRecognitionScenario::Dictation,
            &HSTRING::from("ditado"),
        )?;
        recognizer.Constraints()?.Append(&dictation)?;
        let ready = recognizer.CompileConstraintsAsync()?.join()?;
        match ready.Status()? {
            Status::Success => {}
            Status::MicrophoneUnavailable => return Ok(Err("microfone")),
            Status::TopicLanguageNotSupported | Status::GrammarLanguageMismatch => {
                return Ok(Err("idioma"))
            }
            _ => return Ok(Err("programa")),
        }
        let session = recognizer.ContinuousRecognitionSession()?;
        session.ResultGenerated(&TypedEventHandler::<Session, Said>::new(move |_, said| {
            if let Some(said) = said.as_ref() {
                let phrase = said.Result()?.Text()?.to_string();
                heard.lock().unwrap_or_else(|e| e.into_inner()).push(phrase);
            }
            Ok(())
        }))?;
        session.StartAsync()?.join()?;
        Ok(Ok(()))
    }

    impl Talk {
        /// Desliga o microfone, espera a última frase e devolve tudo.
        pub fn stop(self) -> String {
            // Se o Windows já parou sozinho pelo silêncio, isto falha, e o texto continua valendo
            let _ = self
                .recognizer
                .ContinuousRecognitionSession()
                .and_then(|s| s.StopAsync())
                .and_then(|wait| wait.join());
            let _ = self.recognizer.Close();
            let text = self.text.lock().unwrap_or_else(|e| e.into_inner());
            text.join(" ").trim().to_owned()
        }

        /// Desliga o microfone e esquece o que ouviu.
        pub fn cancel(self) {
            let _ = self
                .recognizer
                .ContinuousRecognitionSession()
                .and_then(|s| s.CancelAsync())
                .and_then(|wait| wait.join());
            let _ = self.recognizer.Close();
        }
    }
}

/// Fora do Windows não há reconhecedor: só serve para compilar e testar.
#[cfg(not(windows))]
mod system {
    #[derive(Debug, PartialEq)]
    pub struct Talk;

    pub fn start() -> Result<Talk, &'static str> {
        Err("programa")
    }

    impl Talk {
        pub fn stop(self) -> String {
            String::new()
        }
        pub fn cancel(self) {}
    }
}

#[cfg(all(test, not(windows)))]
mod tests {
    use super::*;

    #[test]
    fn soltar_antes_de_ligar_nao_deixa_o_microfone_aberto() {
        let state = VoiceState::default();
        let turn = state.turn.fetch_add(1, Ordering::SeqCst) + 1;
        assert!(state.finish().is_none()); // soltou enquanto o Windows ainda ligava
        assert!(state.keep(turn, system::Talk).is_err());
        assert!(state.talk.lock().unwrap().is_none());
        // No tempo certo, a fala fica guardada e sai uma vez só
        let turn = state.turn.fetch_add(1, Ordering::SeqCst) + 1;
        assert!(state.keep(turn, system::Talk).is_ok());
        assert!(state.finish().is_some() && state.finish().is_none());
    }
}
