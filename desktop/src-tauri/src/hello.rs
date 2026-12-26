//! Windows Hello: confirma quem está no computador por PIN, digital ou rosto.
//!
//! Quem confere é o próprio Windows. O programa só recebe a resposta "é a pessoa" ou "não é".

use tauri::WebviewWindow;

/// Resultado do pedido de identificação.
#[derive(Debug, PartialEq)]
// Fora do Windows só existe `Unavailable`; os outros casos nunca são criados lá.
#[cfg_attr(not(windows), allow(dead_code))]
pub enum Outcome {
    /// O Windows confirmou.
    Verified,
    /// A pessoa fechou o pedido.
    Canceled,
    /// Não confirmou. Traz o código do motivo.
    Failed(&'static str),
    /// Este computador não tem Windows Hello configurado.
    Unavailable,
}

#[cfg(windows)]
mod system {
    use super::Outcome;
    use ::windows::core::{factory, HSTRING};
    use ::windows::Security::Credentials::UI::{
        UserConsentVerificationResult as Answer, UserConsentVerifier,
        UserConsentVerifierAvailability as Availability,
    };
    use ::windows::Win32::Foundation::HWND;
    use ::windows::Win32::System::WinRT::IUserConsentVerifierInterop;
    use windows_future::IAsyncOperation;

    pub fn availability() -> ::windows::core::Result<Availability> {
        UserConsentVerifier::CheckAvailabilityAsync()?.join()
    }

    /// Mostra o pedido do Windows por cima da janela `hwnd` e espera a resposta.
    fn ask(hwnd: isize) -> ::windows::core::Result<Answer> {
        let verifier = factory::<UserConsentVerifier, IUserConsentVerifierInterop>()?;
        let text = HSTRING::from("Confirme que é você para abrir a Makima.");
        // SAFETY: `hwnd` é a janela de bloqueio, que fica aberta até esta função responder.
        let operation: IAsyncOperation<Answer> =
            unsafe { verifier.RequestVerificationForWindowAsync(HWND(hwnd as _), &text)? };
        operation.join()
    }

    pub fn verify(hwnd: isize) -> Outcome {
        match availability() {
            Ok(Availability::Available) => {}
            Ok(Availability::DeviceBusy) => return Outcome::Failed("ocupado"),
            _ => return Outcome::Unavailable,
        }
        match ask(hwnd) {
            Ok(Answer::Verified) => Outcome::Verified,
            Ok(Answer::Canceled) => Outcome::Canceled,
            Ok(Answer::RetriesExhausted) => Outcome::Failed("tentativas"),
            Ok(Answer::DeviceBusy) => Outcome::Failed("ocupado"),
            // Qualquer resposta inesperada mantém bloqueado
            _ => Outcome::Failed("programa"),
        }
    }
}

/// O Windows Hello está configurado neste computador?
#[cfg(windows)]
pub async fn available() -> bool {
    use ::windows::Security::Credentials::UI::UserConsentVerifierAvailability as Availability;
    let answer = tauri::async_runtime::spawn_blocking(system::availability).await;
    matches!(
        answer,
        Ok(Ok(Availability::Available | Availability::DeviceBusy))
    )
}

/// Pede a identificação e espera a resposta.
#[cfg(windows)]
pub async fn verify(window: &WebviewWindow) -> Outcome {
    let Ok(hwnd) = window.hwnd() else {
        return Outcome::Failed("programa");
    };
    let hwnd = hwnd.0 as isize;
    // A espera acontece em outra linha de execução, para a janela não congelar
    tauri::async_runtime::spawn_blocking(move || system::verify(hwnd))
        .await
        .unwrap_or(Outcome::Failed("programa"))
}

#[cfg(not(windows))]
pub async fn available() -> bool {
    false
}

#[cfg(not(windows))]
pub async fn verify(_window: &WebviewWindow) -> Outcome {
    Outcome::Unavailable
}
