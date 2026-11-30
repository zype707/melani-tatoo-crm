"""Convertidores de URL propios."""

from .idioma import IDIOMAS


class IdiomaConverter:
    """``<idioma:idioma>`` → «es» o «en» (las páginas públicas fijas: /es/reserva/, /en/catalogo/…)."""

    regex = "|".join(IDIOMAS)

    def to_python(self, valor: str) -> str:
        return valor

    def to_url(self, valor: str) -> str:
        return valor
