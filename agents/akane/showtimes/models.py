"""Formato padrão de uma sessão de cinema, igual para qualquer fonte de dados."""

import hashlib                     # Gera o id curto e estável da sessão
from dataclasses import dataclass  # Classe simples só para guardar dados


# frozen=True: depois de criada a sessão não muda, o que a deixa segura para guardar em cache e comparar.
@dataclass(frozen=True)
class Sessao:
    """Uma sessão de cinema (um filme, num cinema, num dia e horário).

    Attributes:
        cinema: Nome do cinema.
        cinema_id: Id do cinema na fonte (ex.: "409" na Ingresso.com).
        filme: Título de exibição do filme.
        filme_original: Título original (ajuda a casar com o TMDB), ou "".
        ano: Ano de lançamento, ou None.
        data: Data REAL da sessão (`AAAA-MM-DD`) — sessão de madrugada cai no dia seguinte.
        horario: Horário real `HH:MM`.
        sala: Nome da sala.
        idioma_formato: Ex.: "Legendado · 3D · IMAX".
        link_compra: Link do checkout.
        disponivel: False quando a sessão está lotada/bloqueada.
        preco: Preço do ingresso inteiro, ou None.
        fonte: Qual fonte trouxe a sessão (ex.: "ingresso").
    """

    cinema: str
    cinema_id: str
    filme: str
    filme_original: str
    ano: int | None
    data: str
    horario: str
    sala: str
    idioma_formato: str
    link_compra: str
    # Campos com valor padrão vêm por último (regra do dataclass): só os obrigatórios ficam antes.
    disponivel: bool = True
    preco: float | None = None
    fonte: str = "ingresso"

    @property
    def sessao_ref(self) -> str:
        """Id curto e estável da sessão (mesma sessão → mesmo id em qualquer busca).

        Example:
            >>> s = Sessao("Cine", "1", "Filme", "", None, "2026-12-15", "20:00", "Sala 1", "", "")
            >>> len(s.sessao_ref)
            12
        """
        # O id é calculado só com o que identifica a sessão (fonte, cinema, dia, hora, sala), não com o preço nem a lotação: assim ele não muda entre buscas.
        bruto = "|".join([self.fonte, self.cinema_id, self.data, self.horario, self.sala])
        # sha1 aqui é só para gerar um identificador curto (não é segurança); 12 caracteres bastam contra colisão neste volume.
        return hashlib.sha1(bruto.encode("utf-8")).hexdigest()[:12]

    def para_dict(self) -> dict:
        """Converter para o JSON enxuto devolvido pelas tools, rota e CLI."""
        return {
            "cinema": self.cinema,
            "filme": self.filme,
            "data": self.data,
            "horario": self.horario,
            "sala": self.sala,
            "idioma_formato": self.idioma_formato,
            "link_compra": self.link_compra,
            "disponivel": self.disponivel,
            "preco": self.preco,
            "sessao_ref": self.sessao_ref,
        }
