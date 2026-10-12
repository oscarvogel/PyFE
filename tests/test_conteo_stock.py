# coding=utf-8
"""Tests del conteo ciclico: lo contado contra lo que dice el sistema.

Que se prueba y que no
-----------------------
La cuenta (contado menos esperado) y que el movimiento que se escribe sea el
de la diferencia, con los dos numeros en la observacion. Todo lo demas (que
la pantalla abra, que el F2 elija) esta en test_stock_ui.py.

Por que la diferencia va con signo
----------------------------------
Porque es lo que hace que el conteo no necesite un "entra o sale": si sobran
3, el ajuste es +3; si faltan 2, es -2. Un conteo que pidiera el signo seria
el ajuste con otro nombre, y el operador tendria que negar de cabeza, que es
justo el error que este dialogo existe para evitar.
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


# -- La cuenta, sin Qt ni base -------------------------------------------------

def test_la_diferencia_es_lo_contado_menos_lo_esperado():
    from controladores.Stock import diferencia_conteo

    assert diferencia_conteo(10, 13) == Decimal("3")
    assert diferencia_conteo(10, 8) == Decimal("-2")
    assert diferencia_conteo(10, 10) == Decimal("0")


def test_la_diferencia_se_lee_en_palabras():
    from controladores.Stock import texto_diferencia

    assert "Sobran" in texto_diferencia(Decimal("3"))
    assert "Faltan" in texto_diferencia(Decimal("-2"))
    assert "Sin diferencia" in texto_diferencia(Decimal("0"))


def test_la_observacion_lleva_los_dos_numeros():
    """Sin esperado y contado, el movimiento no explica nada despues."""
    from controladores.Stock import observacion_conteo

    texto = observacion_conteo(Decimal("10"), Decimal("8"), "derrame")

    assert "10" in texto and "8" in texto and "derrame" in texto


def test_la_observacion_funciona_sin_nota():
    """La nota es opcional: los numeros los pone el sistema igual."""
    from controladores.Stock import observacion_conteo

    texto = observacion_conteo(Decimal("10"), Decimal("10"))

    assert "10" in texto


# -- El controlador, contra la base en memoria ---------------------------------

def test_contar_de_mas_escribe_un_ajuste_que_entra(qt, base, sin_modales):
    """Habia 10, hay 13: el movimiento es +3, no -3."""
    from controladores.Stock import ConteoStockController
    from libs import stock
    from modelos.MovStock import MovStock

    stock.registra_inventario_inicial(1, 10)

    controller = ConteoStockController()
    controller.CargaProducto(1)
    controller.view.txtContado.setText("13")
    controller.Grabar()

    assert stock.stock_de(1) == Decimal("13")
    movimiento = MovStock.get(MovStock.origen == "AJUSTE")
    assert movimiento.cantidad == Decimal("3")
    assert "10" in movimiento.observacion and "13" in movimiento.observacion
    controller.view.Cerrar()


def test_contar_de_menos_escribe_un_ajuste_que_sale(qt, base, sin_modales):
    """Habia 10, hay 8: el movimiento es -2."""
    from controladores.Stock import ConteoStockController
    from libs import stock
    from modelos.MovStock import MovStock

    stock.registra_inventario_inicial(1, 10)

    controller = ConteoStockController()
    controller.CargaProducto(1)
    controller.view.txtContado.setText("8")
    controller.Grabar()

    assert stock.stock_de(1) == Decimal("8")
    movimiento = MovStock.get(MovStock.origen == "AJUSTE")
    assert movimiento.cantidad == Decimal("-2")
    controller.view.Cerrar()


def test_contar_justo_no_escribe_nada(qt, base, sin_modales):
    """Sin diferencia no hay movimiento: un ajuste en cero no dice nada y
    ensucia el historico con renglones que no explican ningun cambio."""
    from controladores.Stock import ConteoStockController
    from libs import stock
    from modelos.MovStock import MovStock

    stock.registra_inventario_inicial(1, 10)

    controller = ConteoStockController()
    controller.CargaProducto(1)
    controller.view.txtContado.setText("10")
    controller.Grabar()

    assert MovStock.select().where(
        MovStock.origen == "AJUSTE").count() == 0
    assert any("está bien" in mensaje for _t, mensaje in sin_modales)
    controller.view.Cerrar()


def test_lo_contado_no_puede_ser_negativo(qt, base, sin_modales):
    """No hay menos que nada en un estante: es un tipeo, no un conteo."""
    from controladores.Stock import ConteoStockController
    from libs import stock
    from modelos.MovStock import MovStock

    stock.registra_inventario_inicial(1, 10)

    controller = ConteoStockController()
    controller.CargaProducto(1)
    controller.view.txtContado.setText("-2")
    controller.Grabar()

    assert MovStock.select().where(
        MovStock.origen == "AJUSTE").count() == 0
    assert stock.stock_de(1) == Decimal("10")
    controller.view.Cerrar()


def test_un_producto_sin_control_no_se_cuenta(qt, base, sin_modales):
    """El 2 es MANTENIMIENTO: no controla stock y no hay esperado que valga."""
    from controladores.Stock import ConteoStockController
    from libs import stock
    from modelos.MovStock import MovStock

    controller = ConteoStockController()
    controller.CargaProducto(2)
    controller.view.txtContado.setText("5")
    controller.Grabar()

    assert MovStock.select().count() == 0
    assert stock.stock_de(2) == stock.CERO
    controller.view.Cerrar()


def test_la_vista_previa_muestra_la_diferencia_en_palabras(
        qt, base, sin_modales):
    """El numero con signo solo lo lee el que lo escribio: la previa dice
    "sobran" o "faltan" antes de grabar."""
    from controladores.Stock import ConteoStockController
    from libs import stock

    stock.registra_inventario_inicial(1, 10)

    controller = ConteoStockController()
    controller.CargaProducto(1)
    controller.view.txtContado.setText("7")

    assert "Faltan" in controller.view.lblDiferencia.text()
    controller.view.Cerrar()
