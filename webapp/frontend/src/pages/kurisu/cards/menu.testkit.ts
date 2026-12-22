// Ajudante dos testes: abre um menu da tela inicial e escolhe um item, como a pessoa faria.
import { fireEvent, screen } from '@testing-library/react'

/** `menu` é o botão que abre ("Mais" ou "Opções de <baralho>"); `item` é a linha escolhida. */
export async function choose(menu: string, item: string) {
  fireEvent.click(await screen.findByRole('button', { name: menu }))
  fireEvent.click(await screen.findByRole('menuitem', { name: item }))
}
