def test_diagnostico_afip_informa_configuracion_incompleta(tmp_path):
    from controladores.DiagnosticoAfip import DiagnosticoAfip

    def leer_ini(clave=None, key=None, carpeta=""):
        valores = {
            ("param", "homo"): "N",
            ("WSFEv1", "cuit"): "20233472035",
            ("WSAA", "cert_prod"): "",
            ("WSAA", "privatekey_prod"): "",
            ("WSAA", "url_prod"): "https://wsaa.afip.gov.ar/ws/services/LoginCms",
            ("WSFEv1", "url_prod"): "https://servicios1.afip.gov.ar/wsfev1/service.asmx?WSDL",
        }
        return valores.get((key or "param", clave), "")

    pasos = DiagnosticoAfip(leer_ini=leer_ini).ejecutar()

    assert pasos[0].nombre == "Configuracion"
    assert pasos[0].ok is False
    assert "cert_prod" in pasos[0].detalle
    assert "privatekey_prod" in pasos[0].detalle


def test_diagnostico_afip_ejecuta_wsaa_conexion_y_dummy(tmp_path):
    from controladores.DiagnosticoAfip import DiagnosticoAfip

    cert = tmp_path / "cert.crt"
    key_file = tmp_path / "cert.key"
    cert.write_text("cert")
    key_file.write_text("key")

    def leer_ini(clave=None, key=None, carpeta=""):
        valores = {
            ("param", "homo"): "N",
            ("WSFEv1", "cuit"): "20233472035",
            ("WSAA", "cert_prod"): str(cert),
            ("WSAA", "privatekey_prod"): str(key_file),
            ("WSAA", "url_prod"): "https://wsaa.afip.gov.ar/ws/services/LoginCms",
            ("WSFEv1", "url_prod"): "https://servicios1.afip.gov.ar/wsfev1/service.asmx?WSDL",
            ("WSFEv1", "cacert"): "conf/afip_ca_info.crt",
        }
        return valores.get((key or "param", clave), "")

    class FEv1Doble:
        def Autenticar(self):
            return "<ta />"

        def SetTicketAcceso(self, ta_string):
            self.ta_string = ta_string

        def Conectar(self, cache, wsdl=None, cacert=None):
            self.wsdl = wsdl
            self.cacert = cacert
            return True

        def Dummy(self):
            self.AppServerStatus = "OK"
            self.DbServerStatus = "OK"
            self.AuthServerStatus = "OK"

    instancias = []

    def fe_factory():
        fe = FEv1Doble()
        instancias.append(fe)
        return fe

    diagnostico = DiagnosticoAfip(fe_factory=fe_factory, leer_ini=leer_ini)
    pasos = diagnostico.ejecutar()

    assert [paso.nombre for paso in pasos] == [
        "Configuracion",
        "WSAA",
        "WSFE conexion",
        "WSFE Dummy",
    ]
    assert all(paso.ok for paso in pasos)
    assert instancias[0].cacert is None
    assert "AFIP/ARCA esta respondiendo correctamente" in diagnostico.formatear(pasos)


# -- Pre-vuelo de la emision ----------------------------------------------------

def _doble_dummy(app="OK", db="OK", auth="OK", conectar=True, dummy=True):
    """Un FE falso con los servidores en el estado pedido."""
    class FEv1Doble:
        def Conectar(self, cache, wsdl=None, cacert=None):
            if not conectar:
                self.ErrMsg = "no hay conexion"
                return False
            return True

        def Dummy(self):
            if not dummy:
                raise ConnectionError("ARCA no responde")
            self.AppServerStatus = app
            self.DbServerStatus = db
            self.AuthServerStatus = auth
            return True

    return FEv1Doble


def test_servidores_ok_cuando_los_tres_responden():
    from controladores.DiagnosticoAfip import DiagnosticoAfip

    ok, detalle = DiagnosticoAfip(
        fe_factory=_doble_dummy(), leer_ini=lambda *a, **k: "S").servidores_ok()

    assert ok is True
    assert "AppServer: OK" in detalle


def test_servidores_caidos_si_uno_no_esta_en_ok():
    """Con la base caida el CAE no sale: un OK parcial es caido."""
    from controladores.DiagnosticoAfip import DiagnosticoAfip

    ok, detalle = DiagnosticoAfip(
        fe_factory=_doble_dummy(db="ERROR"),
        leer_ini=lambda *a, **k: "S").servidores_ok()

    assert ok is False
    assert "DbServer: ERROR" in detalle


def test_servidores_caidos_si_no_conecta():
    from controladores.DiagnosticoAfip import DiagnosticoAfip

    ok, detalle = DiagnosticoAfip(
        fe_factory=_doble_dummy(conectar=False),
        leer_ini=lambda *a, **k: "S").servidores_ok()

    assert ok is False
    assert detalle, "sin detalle el operador no sabe que mirar"


def test_servidores_caidos_si_el_dummy_revienta():
    from controladores.DiagnosticoAfip import DiagnosticoAfip

    ok, detalle = DiagnosticoAfip(
        fe_factory=_doble_dummy(dummy=False),
        leer_ini=lambda *a, **k: "S").servidores_ok()

    assert ok is False
    assert detalle


def test_servidores_caidos_si_no_hay_cliente():
    from controladores.DiagnosticoAfip import DiagnosticoAfip

    def _romper():
        raise RuntimeError("sin red")

    ok, detalle = DiagnosticoAfip(
        fe_factory=_romper, leer_ini=lambda *a, **k: "S").servidores_ok()

    assert ok is False
    assert detalle


# -- El pre-vuelo frena la emision -------------------------------------------------

def test_autorizar_no_pide_numero_si_arca_no_responde(monkeypatch):
    """Con ARCA caido, fallar antes con "no responde".

    Sin pre-vuelo, la emision pedia numero, intentaba autenticar y el error
    que llegaba era de autenticacion: el operador terminaba regenerando un
    certificado que estaba bien. Ademas pedir numero con ARCA caido devuelve
    el siguiente en 1, que es un numero que no es.
    """
    import pytest

    import controladores.Facturas as F
    from controladores.Facturas import FacturaController

    class _PreVueloCaido:
        def servidores_ok(self):
            return False, "AppServer: ERROR | DbServer: OK | AuthServer: OK"

    monkeypatch.setattr(F, "DiagnosticoAfip",
                        lambda *a, **k: _PreVueloCaido())

    controller = FacturaController.__new__(FacturaController)
    controller.ObtieneNumeroFacturaSinVista = lambda datos: pytest.fail(
        "pidio numero con ARCA caido")

    avisos = []
    ok, aviso = controller._autorizar({}, avisar=avisos.append)

    assert ok is False
    assert "ARCA no está respondiendo" in aviso["error"]
    assert "Diagnóstico" in aviso["error"]
    assert avisos == ["Verificando que ARCA responda"]
