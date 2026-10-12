# coding=utf-8
"""Solo las notas de credito/debito guardan comprobante asociado.

Que se prueba y que no
-----------------------
Que `GrabaFE` escriba en `cpbterel` para una NC y no para una factura
comun. Antes se decidia con `str.find('credito')`, que devuelve -1 (truthy)
cuando NO encuentra: todas las facturas guardaban asociado. Se decide por
codigo (ver `lleva_asociado`), y este test es el que lo fija.

Por que el controlador entero
-----------------------------
Como en test_stock_en_factura.py: `GrabaFE` lee la grilla y veinte
controles, asi que se lo prueba por la puerta que usa la app, sin ARCA y
sin imprimir.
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
    """Catalogo propio en memoria. Ver tests/ayuda_stock.py."""
    from ayuda_stock import base_memoria

    with base_memoria() as memoria:
        yield memoria


@pytest.fixture
def sin_modales(monkeypatch):
    avisos = []
    monkeypatch.setattr(
        "libs.Ventanas.showAlert",
        lambda titulo, mensaje, *a, **k: avisos.append((titulo, mensaje)))
    monkeypatch.setattr("libs.Ventanas.showConfirmation",
                        lambda *a, **k: True)
    return avisos


@pytest.fixture
def fabrica(qt, base, monkeypatch):
    """Arma un FacturaController real listo para guardar, sin ARCA ni PDFs.

    Igual que el `emisor` de test_stock_en_factura.py, pero con el tipo de
    comprobante que se pida: para probar NC hay que emitir NC.
    """
    monkeypatch.setattr(sys, "argv", [sys.argv[0]])
    abiertos = []

    def _arma(tipo_cpte=6):
        from controladores.Facturas import FacturaController
        from controladores.venta_simple_totales import RenglonVenta
        from libs import stock

        c = FacturaController()
        c.view.show()
        qt.processEvents()

        monkeypatch.setattr("controladores.Facturas.db", base)
        monkeypatch.setattr(c, "ImprimeFactura", lambda *a, **k: True)
        monkeypatch.setattr(c.view.layoutFactura, "AssignNumero",
                            lambda: None)
        monkeypatch.setattr(c.view.layoutFactura, "numero",
                            "0001-00000001")
        monkeypatch.setattr(
            FacturaController, "ObtieneNumeroFactura",
            lambda self: (setattr(self, "tipo_cpte", tipo_cpte),
                          self.view.layoutFactura.lineEditNumero.setText(
                              "00000001")))

        class _Percepcion(object):
            porcentaje = 0

        class _Tiporesp(object):
            idtiporesp = 1

        class _Cliente(object):
            idcliente = 1
            tiporesp = _Tiporesp()
            percepcion = _Percepcion()

        c.cliente = _Cliente()
        c.tipo_cpte = tipo_cpte
        c.concepto = "1"
        c.netos = {21: 100.0, 10.5: 0}
        c.idremito = None

        stock.registra_inventario_inicial(1, 10)
        c.cargar_venta_simple(
            cliente_id=None,
            renglones=[RenglonVenta(
                codigo="1", detalle="GASOLINA", cantidad=Decimal("2"),
                precio_unitario=Decimal("100"), iva=Decimal("21"))],
            forma_pago_id=None)
        # El comprobante asociado de la NC (pto 1, numero 45).
        c.view.layoutCpbteRelacionado.lineEditPtoVta.setText("0001")
        c.view.layoutCpbteRelacionado.lineEditNumero.setText("00000045")
        c.view.layoutCpbteRelacionado.AssignNumero()
        abiertos.append(c)
        return c

    yield _arma
    for c in abiertos:
        c.view.Cerrar()


# -- Por codigo, no por texto ---------------------------------------------------

def test_lleva_asociado_solo_en_nc_y_nd():
    from modelos.Tipocomprobantes import lleva_asociado

    for codigo in (1, 6, 11, 201, 42, 92):
        assert lleva_asociado(codigo) is False, \
            "el {} no lleva asociado".format(codigo)
    for codigo in (2, 3, 7, 8, 12, 13):
        assert lleva_asociado(codigo) is True, \
            "el {} tendria que llevar asociado".format(codigo)


def test_lleva_asociado_no_revienta_con_basura():
    from modelos.Tipocomprobantes import lleva_asociado

    assert lleva_asociado(None) is False
    assert lleva_asociado("6") is False
    assert lleva_asociado("13") is True
    assert lleva_asociado("FACTURA B") is False


# -- Lo que se guarda ------------------------------------------------------------

def test_la_factura_comun_no_guarda_asociado(fabrica):
    """El bug: con `find('credito')` daba -1 (truthy) y TODAS guardaban."""
    from modelos.CpbteRelacionado import CpbteRel

    assert fabrica(6).GrabaFE() is True

    assert CpbteRel.select().count() == 0, \
        "una factura comun dejo fila en cpbterel"


def test_la_nota_de_credito_guarda_su_asociado(fabrica):
    """La NC si: con pto, numero y tipo del comprobante original."""
    from modelos.CpbteRelacionado import CpbteRel

    assert fabrica(8).GrabaFE() is True

    relacionados = list(CpbteRel.select())
    assert len(relacionados) == 1
    # Pto + numero como lo arma el campo (sin guion, igual que la factura).
    assert relacionados[0].numero == "000100000045"
    # Cliente consumidor final: la NC B asocia una factura B (codigo 6).
    assert relacionados[0].idtipocpbte_id == 6


def test_la_nota_de_debito_tambien_guarda_asociado(fabrica):
    """La ND estaba doblemente excluida: el `if` solo nombraba credito."""
    from modelos.CpbteRelacionado import CpbteRel

    assert fabrica(7).GrabaFE() is True

    assert CpbteRel.select().count() == 1
