# coding=utf-8
"""Tests de la venta con pistola de codigo de barras.

Que se prueba y que no
-----------------------
Que un codigo exacto entra directo sin dialogo, y que el "2*" multiplica.
Sin esto, cada escaneo abre el dialogo de cantidad y precio, y con 30
articulos por compra la caja es inviable.

El dialogo que NO se tiene que abrir se reemplaza por uno que revienta: si
el camino rapido lo llamara, el test falla por el motivo correcto y no por
un modal abierto en offscreen.

Por que el match parcial sigue con dialogo
------------------------------------------
Un fragmento que matchea un solo articulo no es el articulo: antes se
agregaba el primero sin preguntar y con dos productos parecidos entraba el
equivocado. El dialogo es la confirmacion de que el producto es el que se
creia, y eso no lo cambia la pistola.
"""

import os
import sys
from decimal import Decimal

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
def sin_modales(monkeypatch):
    """Los avisos son modales y en un test bloquearian: se capturan."""
    avisos = []
    monkeypatch.setattr(
        "libs.Ventanas.showAlert",
        lambda titulo, mensaje, *a, **k: avisos.append((titulo, mensaje)))
    monkeypatch.setattr("libs.Ventanas.showConfirmation",
                        lambda *a, **k: True)
    return avisos


@pytest.fixture
def sin_dialogo(monkeypatch):
    """Si el camino rapido abre el dialogo de cantidad, revienta."""
    from controladores.VentaSimple import VentaSimpleController

    def _reventar(self, articulo, cantidad):
        raise AssertionError(
            "el escaneo exacto no tiene que pedir cantidad y precio")

    monkeypatch.setattr(VentaSimpleController, "solicitar_cantidad_y_precio",
                        _reventar)


def _con_codbarra():
    """GASOLINA con codigo de barras, como si viniera del lector."""
    from modelos.Articulos import Articulo

    articulo = Articulo.get_by_id(1)
    articulo.codbarra = "7791234567890"
    articulo.save()
    return articulo


def _nueva_venta():
    from controladores.VentaSimple import VentaSimpleController

    controller = VentaSimpleController()
    controller.view.show()
    return controller


def _cantidades(controller):
    return [str(controller.view.gridVenta.ObtenerItem(fila=f, col="Cant."))
            for f in range(controller.view.gridVenta.rowCount())]


# -- El "2*" -------------------------------------------------------------------

def test_separa_cantidad_y_codigo():
    from controladores.VentaSimple import VentaSimpleController as V

    assert V._separa_cantidad("2*7791234") == ("7791234", Decimal("2"))
    assert V._separa_cantidad("2*") == (None, Decimal("2"))
    assert V._separa_cantidad("7791234") == ("7791234", None)
    assert V._separa_cantidad(" 2,5 * ABC ") == ("ABC", Decimal("2.5"))
    # Sin numero adelante no es cantidad: se busca tal cual.
    assert V._separa_cantidad("TOMATE*EXTRA") == ("TOMATE*EXTRA", None)


# -- El camino rapido -----------------------------------------------------------

def test_el_escaneo_exacto_entra_sin_dialogo(qt, base, sin_modales,
                                            sin_dialogo):
    _con_codbarra()
    controller = _nueva_venta()

    controller.view.textArticulo.setText("7791234567890")
    controller.agregar_articulo()

    assert controller.view.gridVenta.rowCount() == 1
    assert _cantidades(controller) == ["1"]
    controller.view.Cerrar()


def test_dos_asterisco_multiplica_lo_escaneado(qt, base, sin_modales,
                                               sin_dialogo):
    _con_codbarra()
    controller = _nueva_venta()

    controller.view.textArticulo.setText("2*7791234567890")
    controller.agregar_articulo()

    assert _cantidades(controller) == ["2"]
    controller.view.Cerrar()


def test_dos_asterisco_solo_arma_la_cantidad_y_espera(qt, base, sin_modales,
                                                     sin_dialogo):
    """El operador tipea "2*" y despues escanea: la pistola escribe en el
    mismo campo, asi que el Enter de "2*" solo deja la cantidad armada."""
    _con_codbarra()
    controller = _nueva_venta()

    controller.view.textArticulo.setText("2*")
    controller.agregar_articulo()

    assert controller.view.gridVenta.rowCount() == 0
    assert controller.view.textCantidad.text() == "2"
    assert controller.view.textArticulo.text() == ""

    controller.view.textArticulo.setText("7791234567890")
    controller.agregar_articulo()

    assert _cantidades(controller) == ["2"]
    controller.view.Cerrar()


def test_cero_asterisco_avisa_y_no_agrega(qt, base, sin_modales,
                                          sin_dialogo):
    _con_codbarra()
    controller = _nueva_venta()

    controller.view.textArticulo.setText("0*7791234567890")
    controller.agregar_articulo()

    assert controller.view.gridVenta.rowCount() == 0
    assert sin_modales, "tiene que avisar que la cantidad no sirve"
    controller.view.Cerrar()


def test_el_directo_usa_el_precio_del_catalogo(qt, base, sin_modales,
                                              sin_dialogo):
    from modelos.Articulos import Articulo

    _con_codbarra()
    controller = _nueva_venta()

    controller.view.textArticulo.setText("7791234567890")
    controller.agregar_articulo()

    assert str(controller.view.gridVenta.ObtenerItem(
        fila=0, col="Unitario")) == str(Articulo.get_by_id(1).preciopub)
    controller.view.Cerrar()


# -- Lo que sigue con dialogo ---------------------------------------------------

def test_el_parcial_de_un_solo_match_sigue_con_dialogo(qt, base, sin_modales,
                                                       monkeypatch):
    """Un fragmento no es el producto: el dialogo confirma cual es."""
    from controladores.VentaSimple import VentaSimpleController

    _con_codbarra()
    llamado = []
    monkeypatch.setattr(
        VentaSimpleController, "solicitar_cantidad_y_precio",
        lambda self, articulo, cantidad: llamado.append(True)
        or (Decimal("3"), Decimal("100")))

    controller = _nueva_venta()
    controller.view.textArticulo.setText("9123456")
    controller.agregar_articulo()

    assert llamado, "el parcial tiene que pasar por el dialogo"
    assert _cantidades(controller) == ["3"]
    controller.view.Cerrar()


def test_el_dos_asterisco_llega_al_dialogo_en_el_parcial(
        qt, base, sin_modales, monkeypatch):
    """"2*fragmento" con dialogo usa el 2, no el 1 del campo."""
    from controladores.VentaSimple import VentaSimpleController

    _con_codbarra()
    visto = []
    monkeypatch.setattr(
        VentaSimpleController, "solicitar_cantidad_y_precio",
        lambda self, articulo, cantidad: visto.append(cantidad)
        or (cantidad, Decimal("100")))

    controller = _nueva_venta()
    controller.view.textArticulo.setText("2*9123456")
    controller.agregar_articulo()

    assert visto == [Decimal("2")]
    assert _cantidades(controller) == ["2"]
    controller.view.Cerrar()
