# coding=utf-8
"""Tests de presupuestos: guardarlos, listarlos, facturarlos e imprimirlos.

Que se prueba y que no
-----------------------
Que el boton de la venta guarda una proforma (92) sin tocar ARCA ni stock,
y que la pantalla la lista, la factura, la reimprime y la borra. El papel
sin CAE tiene que decir PRESUPUESTO: un presupuesto con "Comprobante
autorizado" es un documento falso.

Por que la proforma y no una tabla nueva
----------------------------------------
Ya existe el tipo 92 con lado vacio: no mueve stock, no va a ARCA y no
entra en los libros (exporta en 0). Una tabla paralela seria duplicar
cabecera y renglones para guardar lo mismo.
"""

import os
import sys
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)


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


def _venta_con_renglon(monkeypatch):
    """Venta rapida con 2 GASOLINA de 100, por el camino del operador."""
    from types import SimpleNamespace

    from controladores.VentaSimple import VentaSimpleController

    monkeypatch.setattr(
        VentaSimpleController, "solicitar_cantidad_y_precio",
        lambda self, articulo, cantidad: (Decimal("2"), Decimal("100")))

    controller = VentaSimpleController()
    controller.view.show()
    controller.view.checkConsumidorFinal.setChecked(False)
    controller.cliente = SimpleNamespace(idcliente=1)
    controller.view.textCantidad.setText("2")
    controller.view.textArticulo.setText("1")
    controller.agregar_articulo()
    assert controller.view.gridVenta.rowCount() == 1
    return controller


# -- Guardar ---------------------------------------------------------------------

def test_guardar_presupuesto_guarda_proforma_sin_stock_ni_cae(
        qt, base, sin_modales, monkeypatch):
    """Tipo 92, sin CAE y sin movimientos: es una foto del precio."""
    from modelos.Cabfact import Cabfact
    from modelos.Detfact import Detfact
    from modelos.MovStock import MovStock

    controller = _venta_con_renglon(monkeypatch)
    controller.guardar_presupuesto()

    cab = Cabfact.get()
    assert cab.tipocomp.codigo == 92
    assert cab.cae == ""
    assert cab.total == Decimal("200")
    assert Detfact.select().where(
        Detfact.idcabfact == cab.idcabfact).count() == 1
    assert MovStock.select().count() == 0, \
        "la proforma no mueve stock"
    assert any("Presupuesto" in mensaje for _t, mensaje in sin_modales)
    assert controller.view.gridVenta.rowCount() == 0
    controller.view.Cerrar()


def test_guardar_presupuesto_vacio_avisa_y_no_guarda(
        qt, base, sin_modales):
    from controladores.VentaSimple import VentaSimpleController
    from modelos.Cabfact import Cabfact

    controller = VentaSimpleController()
    controller.view.show()
    controller.guardar_presupuesto()

    assert Cabfact.select().count() == 0
    assert sin_modales
    controller.view.Cerrar()


# -- La pantalla -------------------------------------------------------------------

def _presupuestos(qt):
    from controladores.Presupuestos import PresupuestosController

    controller = PresupuestosController()
    controller.view.show()
    return controller


def test_la_lista_muestra_el_presupuesto(qt, base, sin_modales, monkeypatch):
    controller = _venta_con_renglon(monkeypatch)
    controller.guardar_presupuesto()
    controller.view.Cerrar()

    lista = _presupuestos(qt)

    assert lista.view.gridDatos.rowCount() == 1
    assert "0001-" in str(lista.view.gridDatos.ObtenerItem(
        fila=0, col="Numero"))
    lista.view.Cerrar()


def test_borrar_saca_cabecera_y_renglones(qt, base, sin_modales, monkeypatch):
    from modelos.Cabfact import Cabfact
    from modelos.Detfact import Detfact

    controller = _venta_con_renglon(monkeypatch)
    controller.guardar_presupuesto()
    controller.view.Cerrar()

    lista = _presupuestos(qt)
    lista.view.gridDatos.setCurrentCell(0, 0)
    lista.Borrar()

    assert Cabfact.select().where(Cabfact.tipocomp == 92).count() == 0
    assert Detfact.select().count() == 0
    lista.view.Cerrar()


def test_facturar_abre_la_emision_con_los_renglones(
        qt, base, sin_modales, monkeypatch):
    import controladores.Presupuestos as MOD

    controller = _venta_con_renglon(monkeypatch)
    controller.guardar_presupuesto()
    controller.view.Cerrar()

    abiertas = []

    class _Emision(object):
        def cargar_venta_simple(self, **kwargs):
            abiertas.append(kwargs)

        def exec_(self):
            abiertas.append("exec")

    monkeypatch.setattr("controladores.Facturas.FacturaController",
                        lambda *a, **k: _Emision())

    lista = _presupuestos(qt)
    lista.view.gridDatos.setCurrentCell(0, 0)
    lista.Facturar()

    assert abiertas and abiertas[-1] == "exec"
    assert abiertas[0]["cliente_id"] == 1
    assert len(abiertas[0]["renglones"]) == 1
    assert abiertas[0]["renglones"][0].cantidad == Decimal("2")
    lista.view.Cerrar()


def test_imprimir_pide_el_comprobante_elegido(
        qt, base, sin_modales, monkeypatch):
    import controladores.Presupuestos as MOD  # noqa: F401
    from modelos.Cabfact import Cabfact

    controller = _venta_con_renglon(monkeypatch)
    controller.guardar_presupuesto()
    controller.view.Cerrar()
    idcabfact = Cabfact.get().idcabfact

    pedidos = []

    class _Emision(object):
        def ImprimeFactura(self, idcabecera=None, **kwargs):
            pedidos.append(idcabecera)

    monkeypatch.setattr("controladores.Facturas.FacturaController",
                        lambda *a, **k: _Emision())

    lista = _presupuestos(qt)
    lista.view.gridDatos.setCurrentCell(0, 0)
    lista.Imprimir()

    assert pedidos == [idcabfact]
    lista.view.Cerrar()


# -- El papel ------------------------------------------------------------------------

def test_el_papel_sin_cae_dice_presupuesto(tmp_path):
    """Sin CAE no hay autorizacion que mostrar: el papel lo dice en vez de
    dejar el casillero en blanco (o peor, decir "autorizado")."""
    import re
    import zlib

    from controladores.FacturaHTML import generar_pdf

    datos = {"subtotal": "100,00", "filas_iva": [], "tributos": "",
             "descuento": "", "recargo": "", "total": "100,00",
             "forma_pago": "CONTADO", "cae": "", "cae_vto": "",
             "qr_ruta": "", "credito": ""}
    marca = {"primario": "#0F2A44", "secundario": "#0863C6",
             "acento": "#F4A807", "texto_suave": "#8EA8C3",
             "leyenda": "", "web": ""}
    salida = str(tmp_path / "presupuesto.pdf")
    generar_pdf("<font>detalle</font>__PYFE_CIERRE__", salida,
                datos=datos, marca=marca)

    papel = ""
    crudo = open(salida, "rb").read()
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", crudo, re.S):
        try:
            papel += zlib.decompress(m.group(1)).decode("latin1")
        except Exception:
            continue

    assert "PRESUPUESTO" in papel
    assert "Comprobante autorizado" not in papel
