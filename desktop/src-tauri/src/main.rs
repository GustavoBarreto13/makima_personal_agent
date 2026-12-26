//! Ponto de partida do programa. Toda a lógica fica em `lib.rs`.

// Na versão final, impede que o Windows abra uma janela preta de terminal junto com o programa.
#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

fn main() {
    makima_desktop::run();
}
