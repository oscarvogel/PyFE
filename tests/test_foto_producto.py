# coding=utf-8
"""Tests de la foto del producto en las pantallas: ABM, venta y selector.

Que se prueba y que no
-----------------------
Que la foto elegida en Productos se guarda con el articulo y se vuelve a
mostrar al editarlo, que la venta muestra la del ultimo agregado y que el
selector la trae en miniatura. El archivo en si (resize, JPEG, rutas) esta
en tests/test_imagenes_articulos.py, que no necesita ni Qt ni base.

La carpeta de datos apunta a un temporal: una foto de prueba no puede
quedar en la carpeta de desarrollo, y mucho menos en la del usuario.
"""

import os
import sys

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _ruta in (RAIZ, os.path.dirname(os.path.abspath(__file__))):
    if _ruta not in sys.path:
        sys.path.insert(0, _ruta)


@pytest.fixture
def qt():
    from PyQt5.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def base():
    """Base en memoria. Ver tests/ayuda_stock.py."""
    from ayuda_stock import base_memoria

    with base_memoria() as memoria:
        yield memoria


@pytest.fixture
def datos(tmp_path, monkeypatch):
    """Fotos y base apuntando a temporales."""
    monkeypatch.setenv("PYFE_CARPETA_DATOS", str(tmp_path / "datos"))
    from libs import rutas
    rutas.limpiar_cache()
    yield tmp_path
    rutas.limpiar_cache()


@pytest.fixture
def sin_modales(monkeypatch):
    """Los avisos son modales y en un test bloquearian: se capturan."""
    avisos = []
    monkeypatch.setattr(
        "libs.Ventanas.showAlert",
        lambda titulo, mensaje, *a, **k: avisos.append((titulo, mensaje)))
    monkeypatch.setattr("libs.Ventanas.showConfirmation",
                        lambda *a, **k: True)
    return avisos


def _png(destino, color=(200, 30, 30)):
    from PIL import Image
    Image.new("RGB", (400, 300), color).save(str(destino), "PNG")
    return str(destino)


def _con_foto(datos, idarticulo=1):
    """Le pone foto al articulo, como si se hubiera cargado en el ABM."""
    from libs import imagenes_articulos as fotos
    from modelos.Articulos import Articulo

    articulo = Articulo.get_by_id(idarticulo)
    articulo.imagen = fotos.guardar(
        idarticulo, _png(datos / "foto.png"))
    articulo.save()
    return Articulo.get_by_id(idarticulo)


# -- ABM de Productos -----------------------------------------------------------

def _vista_productos():
    from vistas.Articulos import ArticulosView

    return ArticulosView()


def _rellena_alta(view):
    view.Agrega()
    view.controles["nombre"].setText("CON FOTO")
    view.controles["nombreticket"].setText("CON FOTO")
    view.controles["costo"].setText("100")
    view.controles["incre1"].setText("0")
    view.controles["preciopub"].setText("150")
    view.controles["provppal"].setText("1")


def test_la_ficha_muestra_sin_foto_al_abrir(qt, base):
    view = _vista_productos()

    assert view.lblFoto.text() == "Sin foto"
    assert view.lblFoto.pixmap() is None or view.lblFoto.pixmap().isNull()


def test_elegir_foto_la_muestra_y_guardar_la_deja_en_el_articulo(
        qt, base, datos, sin_modales, monkeypatch):
    import vistas.Articulos as _vista_articulos
    from modelos.Articulos import Articulo

    monkeypatch.setattr(_vista_articulos, "openFileNameDialog",
                        lambda *a, **k: _png(datos / "elegida.png"))

    view = _vista_productos()
    _rellena_alta(view)
    view.elegir_foto()

    assert not view.lblFoto.pixmap().isNull()

    view.btnAceptarClicked()
    articulo = Articulo.get(Articulo.nombre == "CON FOTO")

    assert articulo.imagen.endswith(".jpg")
    from libs import imagenes_articulos as fotos
    assert fotos.ruta_de(articulo) is not None


def test_editar_muestra_la_foto_guardada(qt, base, datos):
    articulo = _con_foto(datos)

    view = _vista_productos()
    view.controles["idarticulo"].setText(str(articulo.idarticulo))
    view.PostModifica()

    assert not view.lblFoto.pixmap().isNull()


def test_quitar_foto_borra_el_archivo_y_el_dato(
        qt, base, datos, sin_modales):
    import os

    from libs import imagenes_articulos as fotos
    from modelos.Articulos import Articulo

    articulo = _con_foto(datos)
    ruta = fotos.ruta_de(articulo)
    assert ruta is not None

    view = _vista_productos()
    view.tipo = "M"
    for campo, valor in (("idarticulo", str(articulo.idarticulo)),
                         ("nombre", articulo.nombre),
                         ("nombreticket", articulo.nombreticket or ""),
                         ("codbarra", articulo.codbarra or ""),
                         ("costo", "80"),
                         ("incre1", "0"),
                         ("preciopub", "100"),
                         ("concepto", "1")):
        view.controles[campo].setText(valor)
    view.controles["provppal"].setText("1")
    view.quitar_foto()
    view.btnAceptarClicked()

    assert Articulo.get_by_id(articulo.idarticulo).imagen == ""
    assert not os.path.exists(ruta)


# -- Venta ----------------------------------------------------------------------

def test_la_venta_muestra_la_foto_de_lo_ultimo_agregado(
        qt, base, datos, sin_modales):
    from controladores.VentaSimple import VentaSimpleController
    from modelos.Articulos import Articulo

    articulo = Articulo.get_by_id(1)
    articulo.codbarra = "7791234567890"
    articulo.save()
    _con_foto(datos, articulo.idarticulo)

    controller = VentaSimpleController()
    controller.view.show()

    def _reventar(self, articulo, cantidad):
        raise AssertionError("el exacto no abre dialogo")

    controller.solicitar_cantidad_y_precio = _reventar.__get__(
        controller, VentaSimpleController)
    controller.view.textArticulo.setText("7791234567890")
    controller.agregar_articulo()

    assert not controller.view.lblFoto.pixmap().isNull()
    controller.view.Cerrar()


def test_la_venta_no_muestra_nada_si_no_hay_foto(qt, base, datos):
    from vistas.VentaSimple import VentaSimpleView

    view = VentaSimpleView()

    view.mostrar_foto(None)

    assert view.lblFoto.pixmap() is None or view.lblFoto.pixmap().isNull()


def test_la_foto_sigue_a_la_fila_elegida(qt, base, datos, sin_modales):
    """Navegar la grilla muestra cada producto: con foto la foto, sin foto
    nada. Y al borrar el ultimo renglon no queda la foto del que se fue."""
    from controladores.VentaSimple import VentaSimpleController
    from modelos.Articulos import Articulo

    primero = Articulo.get_by_id(1)
    primero.codbarra = "7791234567890"
    primero.save()
    _con_foto(datos, primero.idarticulo)
    segundo = Articulo.get_by_id(2)
    segundo.codbarra = "0002"
    segundo.save()

    controller = VentaSimpleController()
    controller.view.show()

    def _reventar(self, articulo, cantidad):
        raise AssertionError("el exacto no abre dialogo")

    controller.solicitar_cantidad_y_precio = _reventar.__get__(
        controller, VentaSimpleController)
    for codigo in ("7791234567890", "0002"):
        controller.view.textArticulo.setText(codigo)
        controller.agregar_articulo()
    assert controller.view.gridVenta.rowCount() == 2

    controller.view.gridVenta.setCurrentCell(1, 0)
    assert controller.view.lblFoto.pixmap() is None \
        or controller.view.lblFoto.pixmap().isNull()
    assert controller.view.lblNombreFoto.text() == ""

    controller.view.gridVenta.setCurrentCell(0, 0)
    assert not controller.view.lblFoto.pixmap().isNull()
    assert controller.view.lblNombreFoto.text() == primero.nombre

    controller.borrar_renglon()
    controller.borrar_renglon()
    assert controller.view.gridVenta.rowCount() == 0
    assert controller.view.lblFoto.pixmap() is None \
        or controller.view.lblFoto.pixmap().isNull()
    controller.view.Cerrar()


# -- Selector -------------------------------------------------------------------

def test_el_selector_trae_miniatura_solo_donde_hay_foto(
        qt, base, datos):
    from vistas.VentaSimple import (
        COL_FOTO, VentaSimpleSeleccionArticuloDialog)
    from modelos.Articulos import Articulo

    _con_foto(datos, 1)
    con_foto = Articulo.get_by_id(1)
    sin_foto = Articulo.get_by_id(2)

    dialogo = VentaSimpleSeleccionArticuloDialog(
        lambda texto: ([con_foto, sin_foto], 2), busqueda="x")

    assert dialogo.listaArticulos.columnCount() == 5
    assert dialogo.listaArticulos.item(0, COL_FOTO).icon() is not None \
        and not dialogo.listaArticulos.item(0, COL_FOTO).icon().isNull()
    assert dialogo.listaArticulos.item(1, COL_FOTO).icon().isNull()
    assert dialogo.listaArticulos.rowHeight(0) > \
        dialogo.listaArticulos.rowHeight(1)
    dialogo.close()
