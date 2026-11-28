"""Verifica el contraste WCAG 2.x de los pares de color del sistema de diseño.

Uso: python scripts/contraste.py   (sale con código 1 si algún par de texto no llega a AA)
"""

import sys

PALETA = {
    "tinta": "#01161b",
    "petroleo-950": "#031f25",
    "petroleo-900": "#062f38",
    "petroleo-800": "#0b4250",
    "petroleo-700": "#12586a",
    "hueso": "#f4f1e8",
    "niebla": "#a8cbd2",
    "amarillo": "#ffe500",
    "coral": "#ffa596",
    # Vidrio: mezclas resultantes (se calculan con mezclar() más abajo y se fijan aquí para la prueba)
    "vidrio-claro": "#114f5e",  # mezclar("#0b4250", .55, mezclar("#2a8fa6", .5, "#062f38")): panel sobre el resplandor más intenso
    "vidrio-hover": "#30646f",  # mezclar("#f4f1e8", .14, vidrio-claro): botón secundario en hover
    "borde-campo": "#5e7e84",  # niebla al 55 % sobre petróleo 950
}
# (texto, fondo, mínimo) · 4.5 = texto normal AA · 3 = texto grande / componentes
PARES = [
    ("hueso", "petroleo-900", 4.5),
    ("hueso", "petroleo-800", 4.5),
    ("hueso", "petroleo-700", 4.5),
    ("hueso", "tinta", 4.5),
    ("hueso", "petroleo-950", 4.5),
    ("niebla", "petroleo-900", 4.5),
    ("niebla", "petroleo-800", 4.5),
    ("niebla", "tinta", 4.5),
    ("tinta", "amarillo", 4.5),
    ("tinta", "hueso", 4.5),
    ("amarillo", "petroleo-900", 4.5),
    ("amarillo", "petroleo-800", 4.5),
    ("amarillo", "tinta", 4.5),
    ("niebla", "petroleo-950", 3.0),  # borde de campos de formulario (componente)
    # Vidrio (glassmorphism): texto sobre la mezcla más clara posible del panel con el fondo
    ("hueso", "vidrio-claro", 4.5),
    ("niebla", "vidrio-claro", 4.5),
    ("amarillo", "vidrio-claro", 4.5),
    ("hueso", "vidrio-hover", 4.5),
    ("borde-campo", "petroleo-950", 3.0),  # borde translúcido de los campos
    # Coral: solo acciones destructivas
    ("coral", "petroleo-800", 4.5),
    ("coral", "vidrio-claro", 4.5),
    ("tinta", "coral", 4.5),
]


def mezclar(frente: str, alfa: float, fondo: str) -> str:
    """Color resultante de pintar `frente` con opacidad `alfa` sobre `fondo` (para recalcular los de vidrio)."""
    a = [int(frente[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(fondo[i : i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(alfa * x + (1 - alfa) * y):02x}" for x, y in zip(a, b, strict=True))


def luminancia(hexa: str) -> float:
    canales = [int(hexa[i : i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in canales]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contraste(a: str, b: str) -> float:
    la, lb = sorted((luminancia(a), luminancia(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def main() -> int:
    fallos = 0
    for texto, fondo, minimo in PARES:
        r = contraste(PALETA[texto], PALETA[fondo])
        ok = r >= minimo
        fallos += not ok
        print(f"{'OK ' if ok else 'FALLA'} {texto:>13} sobre {fondo:<13} {r:5.2f}:1 (mín. {minimo})")
    return 1 if fallos else 0


if __name__ == "__main__":
    sys.exit(main())
