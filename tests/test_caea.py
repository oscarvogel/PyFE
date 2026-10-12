# coding=utf-8
"""Tests del CAEA: pedirlo y rendir lo emitido con el.

Que se prueba y que no
-----------------------
Que el CAEA pedido queda guardado como vigente y que rendir arma el
informativo con los datos del comprobante guardado (no los que se tipean:
informar otros numeros seria declarar algo distinto de lo cobrado). Sin
red: el servicio se reemplaza por un doble.

Por que el CAEA se guarda en parametros
---------------------------------------
Es un solo valor vigente: el anterior deja de servir en cuanto hay uno
nuevo. Una tabla con historial seria guardar datos que nunca se miran.
"""

import os
import sys
from datetime import date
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
    """Base en memoria mas ParamSist, que ayuda_stock no ata.

    Hace falta porque la pantalla muestra el vigente guardado al abrir:
    sin esto, abrirla en un test lee (y escribe) la base de verdad.
    """
    from ayuda_stock import base_memoria
    from modelos.ParametrosSistema import ParamSist

    with base_memoria() as memoria:
        anterior = ParamSist._meta.database
        ParamSist.bind(memoria)
        memoria.create_tables([ParamSist], safe=True)
        try:
            yield memoria
        finally:
            ParamSist.bind(anterior)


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


class _FeCaea(object):
    """El servicio, con CAEA 123 y vigencia de quincena."""

    ErrMsg = ""
    Excepcion = ""
    Resultado = "A"
    Obs = ""
    CAEA = ""

    def __init__(self):
        self.creadas = []
        self.ivas = []

    def Autenticar(self, *a, **k):
        return "<ta/>"

    def SetTicketAcceso(self, ta_string=""):
        pass

    def Conectar(self, *a, **k):
        return True

    def CAEASolicitar(self, periodo, orden):
        self.CAEA = "12345678901234"
        self.FchVigDesde = "20261001"
        self.FchVigHasta = "20261015"
        self.FchTopeInf = "20261017"
        return self.CAEA

    def CrearFactura(self, *args, **kwargs):
        self.creadas.append((args, kwargs))
        return True

    def AgregarIva(self, codigo, neto, impuesto):
        self.ivas.append((codigo, neto, impuesto))

    def CAEARegInformativo(self):
        self.CAEA = "12345678901234"
        return self.CAEA

    def CAEAConsultar(self, periodo, orden):
        self.CAEA = "12345678901234"
        self.FchVigDesde = "20261001"
        self.FchVigHasta = "20261015"
        self.FchTopeInf = "20261017"
        return self.CAEA


# -- Obtener ---------------------------------------------------------------------

def test_obtiene_caea_lo_deja_vigente(qt, base, sin_modales, monkeypatch):
    import controladores.ObtieneCAEA as MOD
    from controladores.ObtieneCAEA import ObtieneCAEAController
    from modelos.ParametrosSistema import ParamSist

    fe = _FeCaea()
    monkeypatch.setattr(MOD, "FEv1", lambda: fe)

    controller = ObtieneCAEAController()
    assert "Sin CAEA" in controller.view.lblVigente.text()
    controller.view.textOrden.setText("1")
    controller.ObtenerCAEA()

    assert ParamSist.ObtenerParametro("CAEA_VIGENTE") == "12345678901234"
    assert ParamSist.ObtenerParametro("CAEA_HASTA") == "20261015"
    assert "12345678901234" in controller.view.lblVigente.text()
    assert any("12345678901234" in mensaje
               for _t, mensaje in sin_modales)
    controller.view.Cerrar()


def test_consultar_emitidos_muestra_sin_guardar(qt, base, sin_modales,
                                               monkeypatch):
    """Consultar no guarda: es para ver los que se pidieron de otro lado."""
    import controladores.ObtieneCAEA as MOD
    from controladores.ObtieneCAEA import ObtieneCAEAController
    from modelos.ParametrosSistema import ParamSist

    fe = _FeCaea()
    monkeypatch.setattr(MOD, "FEv1", lambda: fe)

    controller = ObtieneCAEAController()
    controller.view.textOrden.setText("1")
    controller.ConsultarEmitidos()

    assert ParamSist.ObtenerParametro("CAEA_VIGENTE") == ""
    assert any("12345678901234" in mensaje
               for _t, mensaje in sin_modales)
    controller.view.Cerrar()


def test_consultar_sin_nada_avisa(qt, base, sin_modales, monkeypatch):
    import controladores.ObtieneCAEA as MOD
    from controladores.ObtieneCAEA import ObtieneCAEAController

    class _Vacio(_FeCaea):
        def CAEAConsultar(self, periodo, orden):
            self.Excepcion = "no hay"
            return ""

    monkeypatch.setattr(MOD, "FEv1", lambda: _Vacio())

    controller = ObtieneCAEAController()
    controller.view.textOrden.setText("1")
    controller.ConsultarEmitidos()

    assert sin_modales
    controller.view.Cerrar()


def test_obtiene_caea_sin_respuesta_no_guarda_nada(
        qt, base, sin_modales, monkeypatch):
    import controladores.ObtieneCAEA as MOD
    from controladores.ObtieneCAEA import ObtieneCAEAController
    from modelos.ParametrosSistema import ParamSist

    class _Mudo(_FeCaea):
        def CAEASolicitar(self, periodo, orden):
            self.Excepcion = "timeout"
            return ""

    monkeypatch.setattr(MOD, "FEv1", lambda: _Mudo())

    controller = ObtieneCAEAController()
    controller.view.textOrden.setText("1")
    controller.ObtenerCAEA()

    assert ParamSist.ObtenerParametro("CAEA_VIGENTE") == ""
    assert sin_modales
    controller.view.Cerrar()


def test_obtiene_caea_valida_periodo_y_orden(qt, base, sin_modales,
                                             monkeypatch):
    """El CAEA es quincenal: orden 3 no existe y no se pide."""
    import controladores.ObtieneCAEA as MOD
    from controladores.ObtieneCAEA import ObtieneCAEAController

    def _reventar(*a, **k):
        raise AssertionError("pidio CAEA con orden invalido")

    monkeypatch.setattr(MOD, "FEv1", _reventar)

    controller = ObtieneCAEAController()
    controller.view.textOrden.setText("3")
    controller.ObtenerCAEA()

    assert sin_modales
    controller.view.Cerrar()


# -- Rendir ------------------------------------------------------------------------

def _factura_guardada():
    """Una factura C guardada como si hubiera salido con CAEA.

    Tipo 11 y no 6: la vista arma el combo segun el `cat_iva` de la
    maquina, y en desarrollo es monotributo (combo C). El circuito es el
    mismo con cualquier tipo.
    """
    from modelos.Cabfact import Cabfact
    from modelos.Detfact import Detfact

    cab = Cabfact.create(
        tipocomp=11, cliente=1, fecha=date(2026, 10, 5),
        numero="0001-00000001", nombre="CONSUMIDOR FINAL", domicilio="S/N",
        neto=Decimal("100"), netoa=0, netob=0, iva=Decimal("21"),
        total=Decimal("121"), tipoiva=1, cajero=1, formapago=1, cuotapago=1,
        concepto="1", desde=date(2026, 10, 5), hasta=date(2026, 10, 5))
    Detfact.create(
        idcabfact=cab.idcabfact, idarticulo=1, cantidad=2, unidad="UN",
        costo=40, precio=50, tipoiva="01", montoiva=Decimal("21"),
        montodgr=0, montomuni=0, descuento=0, descad="GASOLINA",
        detalle="GASOLINA")
    return cab


def _rinde_con(fe, qt):
    from controladores.RindeCAEAIndividual import (
        RindeCAEAIndividualController)

    controller = RindeCAEAIndividualController()
    controller.view.cboTipoComp.setIndex(11)
    controller.view.layoutFactura.lineEditPtoVta.setText("1")
    controller.view.layoutFactura.lineEditNumero.setText("1")
    controller.view.textCAEA.setText("12345678901234")
    return controller


def test_rinde_informa_con_lo_guardado(qt, base, sin_modales, monkeypatch):
    """Los importes salen de la factura guardada, no del teclado: la vista
    ni siquiera tiene campos para importes."""
    import controladores.RindeCAEAIndividual as MOD

    cab = _factura_guardada()
    fe = _FeCaea()
    monkeypatch.setattr(MOD, "FEv1", lambda: fe)

    controller = _rinde_con(fe, qt)
    controller.RindeCAEA()

    assert len(fe.creadas) == 1
    args, kwargs = fe.creadas[0]
    # CrearFactura(concepto, tipo_doc, nro, tipo, pto, desde, hasta,
    # total, ..., caea=..., condicion_iva_receptor_id=...).
    assert args[3] == 11 and args[4] == 1 and args[5] == 1
    assert args[7] == float(cab.total)
    assert kwargs.get("caea") == "12345678901234"
    assert fe.ivas, "sin detalle de IVA no hay informativo que valga"
    assert any("informado" in mensaje.lower()
               for _t, mensaje in sin_modales)
    controller.view.Cerrar()


def test_rinde_rechazado_avisa_con_lo_que_dijo_arca(
        qt, base, sin_modales, monkeypatch):
    import controladores.RindeCAEAIndividual as MOD

    _factura_guardada()

    class _Rechazo(_FeCaea):
        Resultado = "R"
        Obs = "comprobante duplicado"

        def CAEARegInformativo(self):
            self.CAEA = ""
            return ""

    monkeypatch.setattr(MOD, "FEv1", lambda: _Rechazo())

    controller = _rinde_con(None, qt)
    controller.RindeCAEA()

    assert any("duplicado" in mensaje for _t, mensaje in sin_modales)
    controller.view.Cerrar()


def test_rinde_sin_comprobante_guardado_no_llama(qt, base, sin_modales,
                                                 monkeypatch):
    """Sin factura guardada no hay nada que informar."""
    import controladores.RindeCAEAIndividual as MOD

    def _reventar(*a, **k):
        raise AssertionError("llamo a ARCA sin comprobante")

    monkeypatch.setattr(MOD, "FEv1", _reventar)

    controller = _rinde_con(None, qt)
    controller.view.layoutFactura.lineEditNumero.setText("99999999")
    controller.RindeCAEA()

    assert sin_modales
    controller.view.Cerrar()


# -- Rendir pendientes (lote) -------------------------------------------------------

def _tres_pendientes():
    """Tres facturas B sin CAE ni CAEA, con un renglon cada una."""
    from datetime import date
    from decimal import Decimal

    from modelos.Cabfact import Cabfact
    from modelos.Detfact import Detfact

    for n in (1, 2, 3):
        cab = Cabfact.create(
            tipocomp=6, cliente=1, fecha=date(2026, 10, 5),
            numero="0001-{:08d}".format(n), nombre="C", domicilio="S/N",
            neto=Decimal("100"), netoa=0, netob=0, iva=Decimal("21"),
            total=Decimal("121"), tipoiva=1, cajero=1, formapago=1,
            cuotapago=1, concepto="1", desde=date(2026, 10, 5),
            hasta=date(2026, 10, 5))
        Detfact.create(
            idcabfact=cab.idcabfact, idarticulo=1, cantidad=2, unidad="UN",
            costo=40, precio=50, tipoiva="01", montoiva=Decimal("21"),
            montodgr=0, montomuni=0, descuento=0, descad="GASOLINA",
            detalle="GASOLINA")


class _FeLote(_FeCaea):
    """Un auth para todo el lote; el segundo comprobante lo rechaza ARCA."""

    def __init__(self):
        super(_FeLote, self).__init__()
        self.autenticaciones = 0
        self.informados = []

    def Autenticar(self, *a, **k):
        self.autenticaciones += 1
        return "<ta/>"

    def CAEARegInformativo(self):
        self.informados.append(True)
        if len(self.informados) == 2:
            self.Resultado = "R"
            self.Obs = "duplicado"
            self.CAEA = ""
            return ""
        self.Resultado = "A"
        self.Obs = ""
        self.CAEA = "12345678901234"
        return self.CAEA


def test_rendir_pendientes_usa_un_auth_e_informa_uno_por_uno(
        qt, base, monkeypatch):
    """150 comprobantes no se rinden de a uno a mano: una auth, un loop y
    un resumen. El que falla sigue pendiente con su motivo."""
    import controladores.RindeCAEAIndividual as MOD
    from libs import caea
    from modelos.Cabfact import Cabfact

    _tres_pendientes()
    fe = _FeLote()
    monkeypatch.setattr(MOD, "FEv1", lambda: fe)
    avisos = []
    monkeypatch.setattr("libs.Ventanas.showAlert",
                        lambda t, m, *a, **k: avisos.append((t, m)))
    monkeypatch.setattr("libs.Ventanas.showConfirmation",
                        lambda *a, **k: True)

    from controladores.RindeCAEAIndividual import (
        RindeCAEAIndividualController)

    controller = RindeCAEAIndividualController()
    controller.view.textCAEA.setText("12345678901234")
    controller.RendirPendientes()

    assert fe.autenticaciones == 1, \
        "se autentico mas de una vez en el lote"
    informados = Cabfact.select().where(Cabfact.caea != "")
    assert informados.count() == 2
    assert len(caea.pendientes()) == 1
    assert any("Informados: 2" in m for _t, m in avisos)
    assert any("duplicado" in m for _t, m in avisos)
    controller.view.Cerrar()


def test_rendir_pendientes_cancelar_no_hace_nada(qt, base, monkeypatch):
    import controladores.RindeCAEAIndividual as MOD
    from libs import caea
    from modelos.Cabfact import Cabfact

    _tres_pendientes()

    def _reventar(*a, **k):
        raise AssertionError("llamo a ARCA cancelando")

    monkeypatch.setattr(MOD, "FEv1", _reventar)
    monkeypatch.setattr("libs.Ventanas.showAlert", lambda *a, **k: None)
    monkeypatch.setattr("libs.Ventanas.showConfirmation",
                        lambda *a, **k: False)

    from controladores.RindeCAEAIndividual import (
        RindeCAEAIndividualController)

    controller = RindeCAEAIndividualController()
    controller.view.textCAEA.setText("12345678901234")
    controller.RendirPendientes()

    assert Cabfact.select().where(Cabfact.caea != "").count() == 0
    assert len(caea.pendientes()) == 3
    controller.view.Cerrar()


def test_rendir_pendientes_sin_pendientes_avisa(qt, base, monkeypatch):
    from libs import caea

    monkeypatch.setattr("libs.Ventanas.showAlert", lambda *a, **k: None)

    from controladores.RindeCAEAIndividual import (
        RindeCAEAIndividualController)

    assert caea.pendientes() == []

    controller = RindeCAEAIndividualController()
    controller.view.textCAEA.setText("12345678901234")
    controller.RendirPendientes()  # avisa y no revienta

    controller.view.Cerrar()


def test_lote_sin_renglones_no_abre_modal_por_item(qt, base, monkeypatch):
    """Un comprobante sin renglones no frena el lote con un modal: sale en
    el resumen con su motivo y los demas siguen."""
    from datetime import date
    from decimal import Decimal

    import controladores.RindeCAEAIndividual as MOD
    from libs import caea
    from modelos.Cabfact import Cabfact
    from modelos.Detfact import Detfact

    bueno = Cabfact.create(
        tipocomp=6, cliente=1, fecha=date(2026, 10, 5),
        numero="0001-00000001", nombre="C", domicilio="S/N",
        neto=Decimal("100"), netoa=0, netob=0, iva=Decimal("21"),
        total=Decimal("121"), tipoiva=1, cajero=1, formapago=1,
        cuotapago=1, concepto="1", desde=date(2026, 10, 5),
        hasta=date(2026, 10, 5))
    Detfact.create(
        idcabfact=bueno.idcabfact, idarticulo=1, cantidad=2, unidad="UN",
        costo=40, precio=50, tipoiva="01", montoiva=Decimal("21"),
        montodgr=0, montomuni=0, descuento=0, descad="GASOLINA",
        detalle="GASOLINA")
    Cabfact.create(
        tipocomp=6, cliente=1, fecha=date(2026, 10, 5),
        numero="0001-00000002", nombre="C", domicilio="S/N",
        neto=Decimal("100"), netoa=0, netob=0, iva=Decimal("21"),
        total=Decimal("121"), tipoiva=1, cajero=1, formapago=1,
        cuotapago=1, concepto="1", desde=date(2026, 10, 5),
        hasta=date(2026, 10, 5))

    fe = _FeCaea()
    monkeypatch.setattr(MOD, "FEv1", lambda: fe)
    avisos = []
    monkeypatch.setattr("libs.Ventanas.showAlert",
                        lambda t, m, *a, **k: avisos.append((t, m)))
    monkeypatch.setattr("libs.Ventanas.showConfirmation",
                        lambda *a, **k: True)

    from controladores.RindeCAEAIndividual import (
        RindeCAEAIndividualController)

    controller = RindeCAEAIndividualController()
    controller.view.textCAEA.setText("12345678901234")
    controller.RendirPendientes()

    assert len(avisos) == 1, \
        "un solo aviso al final, no uno por comprobante: {}".format(avisos)
    assert "Informados: 1" in avisos[0][1]
    assert "renglones" in avisos[0][1]
    assert len(caea.pendientes()) == 1
    controller.view.Cerrar()


def test_usar_vigente_trae_el_guardado_al_campo(qt, base, sin_modales):
    """Nada de tipear 14 digitos de memoria: ya esta guardado desde que se
    pidio, y tipearlo a mano es como salen los rendidos contra otro CAEA."""
    from modelos.ParametrosSistema import ParamSist

    ParamSist.GuardarParametro("CAEA_VIGENTE", "12345678901234")

    from controladores.RindeCAEAIndividual import (
        RindeCAEAIndividualController)

    controller = RindeCAEAIndividualController()
    controller.UsarVigente()

    assert controller.view.textCAEA.text() == "12345678901234"
    controller.view.Cerrar()


def test_usar_vigente_sin_nada_avisa(qt, base, sin_modales):
    from controladores.RindeCAEAIndividual import (
        RindeCAEAIndividualController)

    controller = RindeCAEAIndividualController()
    controller.UsarVigente()

    assert controller.view.textCAEA.text() == ""
    assert sin_modales
    controller.view.Cerrar()
