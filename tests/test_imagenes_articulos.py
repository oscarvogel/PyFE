# coding=utf-8
"""Tests de las fotos de los productos (solo archivos, sin Qt ni base).

Que se prueba y que no
-----------------------
Que la foto se achica, que queda en JPEG con el nombre del id, que la ruta
guardada es relativa y que lo que falta (archivo roto, foto borrada) no
revienta. La base no se toca: `articulos.imagen` es un texto y lo que se
prueba aca es el archivo al que apunta.
"""

import os
import sys

import pytest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _ruta in (RAIZ, os.path.dirname(os.path.abspath(__file__))):
    if _ruta not in sys.path:
        sys.path.insert(0, _ruta)


@pytest.fixture
def carpeta(tmp_path, monkeypatch):
    """La carpeta de datos apunta a un temporal y se olvida al salir."""
    monkeypatch.setenv("PYFE_CARPETA_DATOS", str(tmp_path))
    from libs import rutas
    rutas.limpiar_cache()
    yield tmp_path
    rutas.limpiar_cache()


def _foto_grande(destino, ancho=1600, alto=1200):
    from PIL import Image
    Image.new("RGB", (ancho, alto), (200, 30, 30)).save(destino, "JPEG")


def test_guarda_achicada_con_el_nombre_del_id(carpeta):
    from libs import imagenes_articulos as fotos

    origen = str(carpeta / "camara.jpg")
    _foto_grande(origen)

    relativa = fotos.guardar(42, origen)

    assert relativa == os.path.join("imagenes", "articulos", "42.jpg")
    destino = carpeta / "imagenes" / "articulos" / "42.jpg"
    assert destino.is_file()
    from PIL import Image
    with Image.open(str(destino)) as guardada:
        assert max(guardada.size) <= 800
        assert guardada.format == "JPEG"


def test_una_foto_chica_no_se_agranda(carpeta):
    """Agrandar pixela: si ya es chica, queda como esta."""
    from PIL import Image

    from libs import imagenes_articulos as fotos

    origen = str(carpeta / "chica.png")
    Image.new("RGB", (100, 60), (30, 200, 30)).save(origen, "PNG")
    fotos.guardar(7, origen)

    with Image.open(
            str(carpeta / "imagenes" / "articulos" / "7.jpg")) as guardada:
        assert guardada.size == (100, 60)


def test_el_png_queda_en_jpeg_sin_transparencia(carpeta):
    from PIL import Image

    from libs import imagenes_articulos as fotos

    origen = str(carpeta / "logo.png")
    Image.new("RGBA", (400, 400), (0, 0, 0, 0)).save(origen, "PNG")
    fotos.guardar(9, origen)

    with Image.open(
            str(carpeta / "imagenes" / "articulos" / "9.jpg")) as guardada:
        assert guardada.format == "JPEG"
        assert guardada.mode == "RGB"


def test_guardar_dos_veces_pisa_sin_duplicar(carpeta):
    from libs import imagenes_articulos as fotos

    origen = str(carpeta / "camara.jpg")
    _foto_grande(origen)

    assert fotos.guardar(42, origen) == fotos.guardar(42, origen)
    archivos = list((carpeta / "imagenes" / "articulos").iterdir())
    assert len(archivos) == 1


def test_ruta_de_devuelve_none_si_no_hay_foto(carpeta):
    from libs import imagenes_articulos as fotos

    assert fotos.ruta_de(None) is None
    assert fotos.ruta_de("") is None

    class _Articulo:
        imagen = ""

    assert fotos.ruta_de(_Articulo()) is None


def test_quitar_borra_y_no_falla_si_no_hay(carpeta):
    from libs import imagenes_articulos as fotos

    origen = str(carpeta / "camara.jpg")
    _foto_grande(origen)
    fotos.guardar(42, origen)

    fotos.quitar(42)
    assert fotos.ruta_absoluta(
        fotos.nombre_relativo(42)) is None
    # Y de nuevo no pasa nada.
    fotos.quitar(42)


def test_origen_inexistente_avisa(tmp_path):
    import pytest

    from libs import imagenes_articulos as fotos

    with pytest.raises(ValueError):
        fotos.guardar(1, str(tmp_path / "no-existe.jpg"))
