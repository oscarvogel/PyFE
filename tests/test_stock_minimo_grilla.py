# coding=utf-8
"""Tests del minimo editable desde la grilla de Stock.

Que se prueba y que no
-----------------------
Que editar la celda Minimo guarda en la base y recalcula el Estado, y que
un valor roto restaura la celda sin escribir nada. La edicion de las demas
columnas sigue bloqueada: el stock sale de los movimientos y no se escribe
a mano.

Como se edita sin operador
--------------------------
Poner el texto en la celda dispara `cellChanged` de verdad, igual que
tipear: el handler corre por el camino real, no llamandolo a mano.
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


def _fila_de(controller, idarticulo):
    """La fila de la grilla donde esta el articulo, o None."""
    grilla = controller.view.gridDatos
    for fila in range(grilla.rowCount()):
        if str(grilla.ObtenerItem(fila=fila, col="Codigo")) == str(
                idarticulo):
            return fila
    return None


def _columna(controller, nombre):
    grilla = controller.view.gridDatos
    for c in range(grilla.columnCount()):
        if grilla.horizontalHeaderItem(c).text() == nombre:
            return c
    raise AssertionError("no hay columna {}".format(nombre))


def test_solo_la_columna_minimo_se_puede_editar(qt, base):
    """El stock y el estado salen de los movimientos: a mano no se tocan."""
    from PyQt5.QtCore import Qt

    from controladores.Stock import StockController

    controller = StockController()
    grilla = controller.view.gridDatos

    assert grilla.item(0, _columna(controller, "Minimo")).flags() \
        & Qt.ItemIsEditable
    assert not (grilla.item(0, _columna(controller, "Stock")).flags()
                & Qt.ItemIsEditable)
    assert not (grilla.item(0, _columna(controller, "Estado")).flags()
                & Qt.ItemIsEditable)
    controller.view.Cerrar()


def test_editar_el_minimo_lo_guarda_y_recalcula_el_estado(
        qt, base, sin_modales):
    """GASOLINA esta en Falta (0 contra minimo 5): con minimo 0 pasa a
    Sin stock, y se ve en la grilla sin reabrir nada."""
    from controladores.Stock import StockController
    from modelos.Articulos import Articulo

    controller = StockController()
    fila = _fila_de(controller, 1)
    assert controller.view.gridDatos.ObtenerItem(
        fila=fila, col="Estado") == "Falta"

    controller.view.gridDatos.item(
        fila, _columna(controller, "Minimo")).setText("0")

    assert Articulo.get_by_id(1).stockminimo == Decimal("0")
    assert controller.view.gridDatos.ObtenerItem(
        fila=fila, col="Estado") == "Sin stock"
    controller.view.Cerrar()


def test_un_minimo_roto_no_se_guarda_y_la_celda_vuelve(
        qt, base, sin_modales):
    """Un texto que no es numero deja la celda como estaba y avisa."""
    from controladores.Stock import StockController
    from modelos.Articulos import Articulo

    controller = StockController()
    fila = _fila_de(controller, 1)
    col = _columna(controller, "Minimo")

    controller.view.gridDatos.item(fila, col).setText("muchos")

    assert Articulo.get_by_id(1).stockminimo == Decimal("5")
    assert controller.view.gridDatos.item(fila, col).text() == "5"
    assert sin_modales, "tiene que avisar que el minimo no sirve"
    controller.view.Cerrar()


def test_un_minimo_negativo_no_se_guarda(qt, base, sin_modales):
    """No hay minimo bajo cero: es un tipeo, igual que en el conteo y en
    la importacion."""
    from controladores.Stock import StockController
    from modelos.Articulos import Articulo

    controller = StockController()
    fila = _fila_de(controller, 1)
    col = _columna(controller, "Minimo")

    controller.view.gridDatos.item(fila, col).setText("-3")

    assert Articulo.get_by_id(1).stockminimo == Decimal("5")
    controller.view.Cerrar()


def test_editar_otra_columna_no_hace_nada(qt, base, sin_modales):
    """El handler solo mira Minimo: si igual llega otra columna, sale sin
    tocar nada ni avisar."""
    from controladores.Stock import StockController
    from modelos.Articulos import Articulo

    controller = StockController()
    controller.onMinimoEditado(0, _columna(controller, "Stock"))

    assert Articulo.get_by_id(1).stockminimo == Decimal("5")
    assert sin_modales == []
    controller.view.Cerrar()
