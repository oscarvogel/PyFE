# coding=utf-8
"""Tests de los avisos de CAEA: vigencia, pendientes y opt-in por empresa.

Que se prueba y que no
-----------------------
Que apagado no dice nada (el modulo es optativo), que la vigencia avisa
antes de vencer y que rendir saca al comprobante de pendientes. La logica
vive en `libs/caea.py` sin Qt: Main solo muestra lo que esto devuelve.

Por que apagado es el default
-----------------------------
La empresa que no pide CAEA nunca no tiene nada que rendir ni que pedir:
un aviso al arrancar seria ruido para siempre, y ruido que sale siempre
se deja de mirar.
"""

import os
import sys
from datetime import date, timedelta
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
    """Base en memoria mas ParamSist, que ayuda_stock no ata."""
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


def _vigente(numero="12345678901234", desde=None, hasta=None, tope=""):
    from libs import caea
    from modelos.ParametrosSistema import ParamSist

    hoy = date.today()
    ParamSist.GuardarParametro("CAEA_ACTIVO", "S")
    ParamSist.GuardarParametro("CAEA_VIGENTE", numero)
    ParamSist.GuardarParametro(
        "CAEA_DESDE", desde or (hoy - timedelta(days=1)).strftime("%Y%m%d"))
    ParamSist.GuardarParametro(
        "CAEA_HASTA", hasta or (hoy + timedelta(days=30)).strftime("%Y%m%d"))
    ParamSist.GuardarParametro("CAEA_TOPE", tope)
    return caea.vigencia()


def _comprobante(**cambios):
    from modelos.Cabfact import Cabfact

    campos = dict(tipocomp=6, cliente=1, fecha=date.today(),
                  numero="0001-00000001", nombre="C", domicilio="S/N",
                  total=100)
    campos.update(cambios)
    return Cabfact.create(**campos)


# -- Opt-in ----------------------------------------------------------------------

def test_apagado_no_avisa_aunque_haya_pendientes(base):
    from libs import caea

    _comprobante()

    assert caea.activo() is False
    assert caea.aviso() is None


def test_habilitar_prende_los_avisos(base):
    from libs import caea

    assert caea.activo() is False
    caea.habilitar()
    assert caea.activo() is True


def test_vigente_para_emitir_solo_en_ventana(base):
    from libs import caea

    hoy = date.today()
    _vigente()
    numero, _hasta = caea.vigente_para_emitir(hoy)
    assert numero == "12345678901234"

    assert caea.vigente_para_emitir(
        hoy + timedelta(days=60)) is None
    assert caea.vigente_para_emitir(
        hoy - timedelta(days=60)) is None


def test_vigente_para_emitir_apagado_es_none(base):
    from libs import caea

    _vigente()
    from modelos.ParametrosSistema import ParamSist
    ParamSist.GuardarParametro("CAEA_ACTIVO", "N")

    assert caea.vigente_para_emitir() is None


# -- Vigencia -----------------------------------------------------------------------

def test_sin_pedir_y_sin_pendientes_no_hay_nada_que_decir(base):
    from libs import caea
    from modelos.ParametrosSistema import ParamSist

    ParamSist.GuardarParametro("CAEA_ACTIVO", "S")

    assert caea.aviso() is None


def test_vigente_no_avisa(base):
    from libs import caea

    _vigente()

    assert caea.aviso() is None


def test_por_vencer_avisa_con_la_fecha(base):
    from libs import caea

    hoy = date.today()
    _vigente(hasta=(hoy + timedelta(days=2)).strftime("%Y%m%d"))

    texto = caea.aviso()

    assert texto is not None and "vence" in texto


def test_vencido_avisa(base):
    from libs import caea

    hoy = date.today()
    _vigente(hasta=(hoy - timedelta(days=1)).strftime("%Y%m%d"))

    texto = caea.aviso()

    assert texto is not None and "venció" in texto


def test_estado_bordes_sin_hoy_magico():
    from libs.caea import estado_vigencia

    hoy = date(2026, 10, 12)
    assert estado_vigencia(None, hoy)[0] == "sin_pedir"
    assert estado_vigencia({"hasta": "20261101"}, hoy)[0] == "vigente"
    assert estado_vigencia({"hasta": "20261015"}, hoy)[0] == "por_vencer"
    assert estado_vigencia({"hasta": "20261011"}, hoy)[0] == "vencido"
    assert estado_vigencia({"hasta": "cualquiera"}, hoy)[0] == "vigente"


# -- Pendientes -----------------------------------------------------------------------

def test_pendientes_son_los_sin_cae_ni_caea(base):
    from libs import caea
    from modelos.ParametrosSistema import ParamSist

    ParamSist.GuardarParametro("CAEA_ACTIVO", "S")
    fiscal = _comprobante(numero="0001-00000001")
    _comprobante(numero="0001-00000002", cae="123")
    _comprobante(numero="0001-00000003", caea="123")
    _comprobante(numero="0001-00000004", tipocomp=92)

    pendientes = caea.pendientes()

    assert [c.idcabfact for c in pendientes] == [fiscal.idcabfact]
    assert "pendientes de rendir" in (caea.aviso() or "")


def test_rendir_saca_de_pendientes(qt, base, monkeypatch):
    """Rendir ata el CAEA al comprobante: a partir de ahi no se lo reclama
    mas. Sin esto, cada arranque repetiria los mismos rendidos."""
    import controladores.RindeCAEAIndividual as MOD
    from libs import caea
    from modelos.Cabfact import Cabfact
    from modelos.Detfact import Detfact

    _vigente()
    cab = _comprobante(tipocomp=11)
    Detfact.create(
        idcabfact=cab.idcabfact, idarticulo=1, cantidad=2, unidad="UN",
        costo=40, precio=50, tipoiva="01", montoiva=Decimal("21"),
        montodgr=0, montomuni=0, descuento=0, descad="GASOLINA",
        detalle="GASOLINA")
    assert len(caea.pendientes()) == 1

    class _Fe(object):
        ErrMsg = ""
        Excepcion = ""
        Resultado = "A"
        Obs = ""
        CAEA = ""

        def Autenticar(self, *a, **k):
            return "<ta/>"

        def SetTicketAcceso(self, ta_string=""):
            pass

        def Conectar(self, *a, **k):
            return True

        def CrearFactura(self, *a, **k):
            return True

        def AgregarIva(self, *a, **k):
            pass

        def CAEARegInformativo(self):
            self.CAEA = "12345678901234"
            return self.CAEA

    monkeypatch.setattr(MOD, "FEv1", lambda: _Fe())
    monkeypatch.setattr("libs.Ventanas.showAlert", lambda *a, **k: None)

    controller = MOD.RindeCAEAIndividualController()
    controller.view.cboTipoComp.setIndex(11)
    controller.view.layoutFactura.lineEditPtoVta.setText("1")
    controller.view.layoutFactura.lineEditNumero.setText("1")
    controller.view.textCAEA.setText("12345678901234")
    controller.RindeCAEA()

    assert Cabfact.get_by_id(cab.idcabfact).caea == "12345678901234"
    assert caea.pendientes() == []
    controller.view.Cerrar()


# -- Emitir con CAEA ------------------------------------------------------------------

def _datos_caea():
    return {
        "concepto": "PRODUCTOS", "tipo_doc": 80, "documento": "20233472035",
        "tipo_cbte": 6, "punto_vta": 1, "cbt_desde": 45,
        "imp_total": "121.00", "imp_tot_conc": "0.00", "imp_neto": "100.00",
        "imp_iva": "21.00", "imp_trib": "0", "imp_op_ex": "0.00",
        "fecha_cbte": "20261012", "fecha_venc_pago": "",
        "fecha_serv_desde": "", "fecha_serv_hasta": "",
        "moneda_id": "PES", "moneda_ctz": "1.000",
        "es_ri": False, "netos": {}, "asociado_pto": "", "asociado_nro": "",
        "tiene_asociado": False, "cbu": "", "alias": "",
        "percepcion_detalle": "", "percepcion_alicuota": 0,
        "cuit": "20233472035",
        "caea": "12345678901234", "caea_hasta": "20261015",
    }


class _FeEmiteCaea(object):
    """ARCA degradado: el Dummy no anda pero el WSFE con CAEA si."""

    ErrMsg = ""
    Obs = ""
    Resultado = "A"
    Vencimiento = ""
    CAE = ""
    PRODUCTOS = 1
    SERVICIOS = 2
    PRODUCTOYSERVICIOS = 3

    def __init__(self):
        self.creadas = []

    def Autenticar(self):
        return "<ta/>"

    def SetTicketAcceso(self, ta_string=""):
        pass

    def Conectar(self, *a, **k):
        return True

    def CrearFactura(self, *args, **kwargs):
        self.creadas.append(kwargs)
        return True

    def AgregarIva(self, *a, **k):
        pass

    def CAESolicitar(self):
        self.CAE = "12345678901234"
        self.EmisionTipo = "CAEA"
        self.Resultado = "A"
        return self.CAE


def _controlador_emisor():
    from types import SimpleNamespace

    from controladores.Facturas import FacturaController

    controller = FacturaController.__new__(FacturaController)
    controller.cliente = SimpleNamespace(
        tiporesp=SimpleNamespace(condicion_iva_receptor_id=5))
    return controller


def test_autorizar_con_caea_no_pide_numero_ni_prevuelo(monkeypatch):
    """Con CAEA no se le pregunta nada a ARCA antes: ni Dummy ni ultimo
    numero. Es lo que no anda."""
    import pytest

    import controladores.Facturas as F

    fe = _FeEmiteCaea()
    monkeypatch.setattr(F, "FEv1", lambda: fe)
    monkeypatch.setattr(
        F, "DiagnosticoAfip",
        lambda *a, **k: pytest.fail("hizo pre-vuelo con CAEA"))

    controller = _controlador_emisor()
    controller.ObtieneNumeroFacturaSinVista = lambda datos: pytest.fail(
        "pidio numero con CAEA")

    ok, aviso = controller._autorizar(_datos_caea(), avisar=lambda *a: None)

    assert ok is True
    assert aviso["cae"] == "12345678901234"
    assert aviso["vencimiento"] == "20261015"
    assert fe.creadas and fe.creadas[0].get("caea") == "12345678901234"
    assert controller._caea_usado == "12345678901234"


def test_siguiente_numero_local_sigue_la_serie(base):
    from controladores.Facturas import siguiente_numero_local

    _comprobante(numero="0001-00000001")
    _comprobante(numero="0001-00000002")
    _comprobante(numero="0002-00000001")

    assert siguiente_numero_local(6, 1) == 3
    assert siguiente_numero_local(6, 2) == 2
    assert siguiente_numero_local(8, 1) == 1
    assert siguiente_numero_local("xx", 1) == 1


def test_ofrecer_caea_devuelve_el_vigente_si_acepta(base, monkeypatch):
    from controladores.Facturas import FacturaController

    _vigente()
    monkeypatch.setattr("libs.Ventanas.showConfirmation",
                        lambda *a, **k: True)

    controller = FacturaController.__new__(FacturaController)
    ofrecido = controller._ofrecer_caea()

    assert ofrecido is not None
    assert ofrecido[0] == "12345678901234"


def test_ofrecer_caea_no_pregunta_sin_vigente(base, monkeypatch):
    import pytest

    from controladores.Facturas import FacturaController

    def _reventar(*a, **k):
        raise AssertionError("pregunto sin CAEA vigente")

    monkeypatch.setattr("libs.Ventanas.showConfirmation", _reventar)

    controller = FacturaController.__new__(FacturaController)

    assert controller._ofrecer_caea() is None


def test_ofrecer_caea_rechazado_no_devuelve_nada(base, monkeypatch):
    from controladores.Facturas import FacturaController

    _vigente()
    monkeypatch.setattr("libs.Ventanas.showConfirmation",
                        lambda *a, **k: False)

    controller = FacturaController.__new__(FacturaController)

    assert controller._ofrecer_caea() is None
