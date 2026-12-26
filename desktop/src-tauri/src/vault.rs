//! Cofre: guarda o token que mantém o programa conectado.
//!
//! No Windows ele fica no Gerenciador de Credenciais, protegido pela conta do Windows, e nunca num
//! arquivo do programa. Nos outros sistemas, usados só para desenvolver, vive apenas na memória.

/// O cofre do Windows recusou guardar, ler ou apagar.
#[derive(Debug)]
pub struct VaultError;

#[cfg(windows)]
mod store {
    use super::VaultError;
    use keyring::{Entry, Error};

    fn entry() -> Result<Entry, VaultError> {
        Entry::new("Makima Desktop", "sessao").map_err(|_| VaultError)
    }

    pub fn load() -> Result<Option<String>, VaultError> {
        match entry()?.get_password() {
            Ok(text) => Ok(Some(text)),
            Err(Error::NoEntry) => Ok(None), // nunca entrou, ou já saiu
            Err(_) => Err(VaultError),
        }
    }

    pub fn save(text: &str) -> Result<(), VaultError> {
        entry()?.set_password(text).map_err(|_| VaultError)
    }

    pub fn clear() -> Result<(), VaultError> {
        match entry()?.delete_credential() {
            Ok(()) | Err(Error::NoEntry) => Ok(()),
            Err(_) => Err(VaultError),
        }
    }
}

#[cfg(not(windows))]
mod store {
    use super::VaultError;
    use std::sync::Mutex;

    static MEMORY: Mutex<Option<String>> = Mutex::new(None);

    pub fn load() -> Result<Option<String>, VaultError> {
        Ok(MEMORY.lock().map_err(|_| VaultError)?.clone())
    }

    pub fn save(text: &str) -> Result<(), VaultError> {
        *MEMORY.lock().map_err(|_| VaultError)? = Some(text.into());
        Ok(())
    }

    pub fn clear() -> Result<(), VaultError> {
        *MEMORY.lock().map_err(|_| VaultError)? = None;
        Ok(())
    }
}

pub use store::{clear, load, save};
