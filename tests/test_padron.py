# coding=utf-8
"""Tests del padron: lo que entra al alta de clientes y la consulta de CAE.

Que se prueba y que no
-----------------------
Que el cliente que se arma desde el padron lleva documento y condicion
fiscal validos, y que la consulta de CAE valida antes de llamar y avisa
con el error de ARCA. Sin red: el padron y el servicio se reemplazan por
dobles. Lo que dicen los dobles es lo que diria AFIP.
"""

import os
import sys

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


class _Padron(object):
    """Lo que AFIP diria, sin red."""

    errores = []

    def __init__(self, tipo_doc=80, denominacion="EMPRESA S.A.",
                 direccion="CALLE 123", localidad="POSADAS",
                 cuit="30-12345678-9", dni=0):
        self.tipo_doc = tipo_doc
        self.denominacion = denominacion
        self.direccion = direccion
        self.localidad = localidad
        self.cuit = cuit
        self.dni = dni

    def ConsultarPersona(self, cuit=""):
        return True


def _padron_con(monkeypatch, **datos):
    import controladores.ConsultaPadronAfip as MOD

    monkeypatch.setattr(MOD, "PadronAfip", lambda: _Padron(**datos))


# -- AgregaCliente ---------------------------------------------------------------

def test_un_cuit_queda_ri_con_su_documento(qt, base, sin_modales,
                                           monkeypatch):
    from modelos.Clientes import Cliente
    from modelos.Tipodoc import Tipodoc

    Tipodoc.create(codigo=80, tipo="0", nombre="CUIT")
    _padron_con(monkeypatch)

    from controladores.ConsultaPadronAfip import ConsultaPadronAfipController

    controller = ConsultaPadronAfipController()
    controller.view.textCUIT.setText("30-12345678-9")
    controller.onClickAgregaCliente()

    cliente = Cliente.get(Cliente.cuit == "30-12345678-9")
    assert cliente.tipodocu_id == 80
    assert cliente.tiporesp_id == 2
    assert cliente.domicilio == "CALLE 123"
    controller.view.Cerrar()


def test_un_dni_queda_consumidor_final(qt, base, sin_modales, monkeypatch):
    """Antes quedaba con tiporesp 0, que no existe en ninguna tabla."""
    from modelos.Clientes import Cliente
    from modelos.Tipodoc import Tipodoc

    Tipodoc.create(codigo=96, tipo="2", nombre="D.N.I.")
    _padron_con(monkeypatch, tipo_doc=96, cuit="", dni=33444555)

    from controladores.ConsultaPadronAfip import ConsultaPadronAfipController

    controller = ConsultaPadronAfipController()
    controller.view.textCUIT.setText("33444555")
    controller.onClickAgregaCliente()

    cliente = Cliente.get(Cliente.dni == 33444555)
    assert cliente.tipodocu_id == 96
    assert cliente.tiporesp_id == 3
    controller.view.Cerrar()


def test_un_documento_que_no_esta_cae_en_cero(qt, base, sin_modales,
                                              monkeypatch):
    from modelos.Clientes import Cliente

    _padron_con(monkeypatch, tipo_doc=99)

    from controladores.ConsultaPadronAfip import ConsultaPadronAfipController

    controller = ConsultaPadronAfipController()
    controller.view.textCUIT.setText("99-12345678-9")
    controller.onClickAgregaCliente()

    cliente = Cliente.get(Cliente.nombre == "EMPRESA S.A.")
    assert cliente.tipodocu_id == 0
    controller.view.Cerrar()


def test_el_domicilio_largo_se_recorta(qt, base, sin_modales, monkeypatch):
    """Una vez y con el largo del domicilio: en MySQL entraba cortado con
    error 1406."""
    from modelos.Clientes import Cliente

    _padron_con(monkeypatch, direccion="X" * 300)

    from controladores.ConsultaPadronAfip import ConsultaPadronAfipController

    controller = ConsultaPadronAfipController()
    controller.view.textCUIT.setText("30-12345678-9")
    controller.onClickAgregaCliente()

    assert Cliente.get(
        Cliente.cuit == "30-12345678-9").domicilio == "X" * 100
    controller.view.Cerrar()


def test_con_error_de_afip_no_se_guarda_nada(qt, base, sin_modales,
                                             monkeypatch):
    import controladores.ConsultaPadronAfip as MOD
    from modelos.Clientes import Cliente

    class _Roto(object):
        errores = ["timeout"]

        def ConsultarPersona(self, cuit=""):
            return False

    monkeypatch.setattr(MOD, "PadronAfip", lambda: _Roto())

    from controladores.ConsultaPadronAfip import ConsultaPadronAfipController

    controller = ConsultaPadronAfipController()
    controller.view.textCUIT.setText("30-12345678-9")
    controller.onClickAgregaCliente()

    assert Cliente.select().count() == 1  # el consumidor final del seed
    assert sin_modales
    controller.view.Cerrar()


# -- ConsultaCAE ------------------------------------------------------------------

def test_consultar_sin_numero_avisa_y_no_llama(qt, sin_modales, monkeypatch):
    """Sin pto y numero, ARCA devuelve un error generico que no dice que
    campo falta."""
    import controladores.ConsultaCAE as MOD

    def _reventar(*a, **k):
        raise AssertionError("llamo a ARCA sin numero")

    monkeypatch.setattr(MOD, "FEv1", _reventar)

    from controladores.ConsultaCAE import ConsultaCAEController

    controller = ConsultaCAEController()
    controller.view.layoutFactura.lineEditPtoVta.setText("")
    controller.view.layoutFactura.lineEditNumero.setText("")
    controller.ConsultaCAE()

    assert sin_modales
    controller.view.Cerrar()


def test_consultar_inexistente_avisa_con_el_error(qt, sin_modales,
                                                  monkeypatch):
    """`fe` siempre es truthy: el `else` viejo era inalcanzable y el
    inexistente reventaba con KeyError en lugar de avisar."""
    import controladores.ConsultaCAE as MOD

    class _SinNada(object):
        ErrMsg = "El comprobante no existe"
        Excepcion = ""
        factura = {}

        def ConsultarCAE(self, **kwargs):
            return False

    monkeypatch.setattr(MOD, "FEv1", lambda: _SinNada())

    from controladores.ConsultaCAE import ConsultaCAEController

    controller = ConsultaCAEController()
    controller.view.layoutFactura.lineEditPtoVta.setText("0001")
    controller.view.layoutFactura.lineEditNumero.setText("00000001")
    controller.ConsultaCAE()

    assert any("no existe" in mensaje for _t, mensaje in sin_modales)
    controller.view.Cerrar()
