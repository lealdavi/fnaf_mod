"""Registro das transformações embutidas na CLI.

Person B deve registrar aqui as transformações reais, por exemplo::

    from fnaf_mod.mod.fnaf4 import Fnaf4Transformation

    register_transformation(Fnaf4Transformation())
"""

from __future__ import annotations


def load_transformations() -> None:
    """Registra as transformações embutidas. Atualmente não há nenhuma."""
