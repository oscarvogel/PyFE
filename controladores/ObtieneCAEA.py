# coding=utf-8
"""Pedir un CAEA a ARCA y dejarlo guardado como vigente.

Que es y para que sirve
------------------------
El CAEA es la autorizacion anticipada para cuando ARCA no responde: se
pide con el servicio andando y se usa para emitir cuando esta caido. Sin
esta pantalla, el dia que ARCA se cae no hay nada vigente que usar y la
caja para igual.

Donde queda: `ParamSist` (`CAEA_VIGENTE`, `CAEA_DESDE`, `CAEA_HASTA`,
`CAEA_TOPE`). En parametros y no en una tabla porque es un solo valor
vigente: el anterior deja de servir en cuanto hay uno nuevo.
"""

from controladores.ControladorBase import ControladorBase
from controladores.FE import FEv1
from libs import Ventanas
from libs.Utiles import LeerIni, inicializar_y_capturar_excepciones
from libs.instalacion import cuit_emisor
from modelos.ParametrosSistema import ParamSist
from vistas.ObtieneCAEA import ObtieneCAEAView


class ObtieneCAEAController(ControladorBase):

    def __init__(self):
        super(ObtieneCAEAController, self).__init__()
        self.view = ObtieneCAEAView()
        self.conectarWidgets()
        self.mostrar_vigente()

    def conectarWidgets(self):
        self.view.btnCerrar.clicked.connect(self.view.Cerrar)
        self.view.btnObtener.clicked.connect(self.ObtenerCAEA)
        self.view.btnConsultar.clicked.connect(self.ConsultarEmitidos)

    def mostrar_vigente(self):
        """El CAEA guardado, en palabras. Vacio si nunca se pidio uno."""
        from libs import caea as avisos_caea

        vigente = avisos_caea.vigencia()
        if not vigente:
            self.view.lblVigente.setText("Sin CAEA vigente guardado.")
            return
        self.view.lblVigente.setText(
            "Vigente: {} (desde {} hasta {}, tope {}).".format(
                vigente["numero"], vigente["desde"], vigente["hasta"],
                vigente["tope"]))

    def _periodo_y_orden(self):
        """(periodo, orden) de la pantalla, o (None, None) avisando."""
        # El periodo se arma aca y no se usa `cPeriodo` del widget: ese
        # sale de `Spinner.text()`, que devuelve el float del valor, y da
        # "2026.010.0" en vez de "202601". Para ARCA el periodo es AAAAMM
        # posta, asi que se formatea a mano desde los dos numeros.
        try:
            anio = int(self.view.layoutPeriodo.lineEditAnio.value())
            mes = int(self.view.layoutPeriodo.lineEditMes.value())
        except (TypeError, ValueError):
            anio, mes = 0, 0
        periodo = "{}{:02d}".format(anio, mes)
        try:
            orden = int(str(self.view.textOrden.text()).strip() or 1)
        except (TypeError, ValueError):
            orden = 0
        if anio < 2000 or mes < 1 or mes > 12 or orden not in (1, 2):
            Ventanas.showAlert(
                "CAEA",
                "Período con formato AAAAMM y orden 1 o 2.\n\n"
                "El CAEA es quincenal: orden 1 es la primera quincena del "
                "mes y 2 la segunda.")
            return None, None
        return periodo, orden

    def _autenticar(self):
        """El cliente listo, o None (avisando)."""
        fe = FEv1()
        fe.SilenciarError = True
        ta = fe.Autenticar()
        if not ta:
            Ventanas.showAlert(
                "CAEA",
                "ARCA no devolvió ticket de acceso. Corra Diagnóstico "
                "desde Configuración.")
            return None
        fe.SetTicketAcceso(ta_string=ta)
        fe.Cuit = cuit_emisor()
        if LeerIni(clave="homo") == "S":
            fe.Conectar()
        else:
            fe.Conectar("", LeerIni(clave="url_prod", key="WSFEv1"),
                        cacert=None)
        return fe

    @inicializar_y_capturar_excepciones
    def ConsultarEmitidos(self, *args, **kwargs):
        """Que CAEA dio ARCA para ese periodo y orden, sin guardar nada.

        Es de consulta: sirve para ver los que se pidieron de otro lado
        (otra instalacion, la web de ARCA) y para verificar el vigente.
        """
        periodo_orden = self._periodo_y_orden()
        if periodo_orden == (None, None):
            return
        periodo, orden = periodo_orden

        fe = self._autenticar()
        if fe is None:
            return

        caea = fe.CAEAConsultar(periodo=periodo, orden=orden)
        if not caea:
            Ventanas.showAlert(
                "CAEA",
                "ARCA no informa CAEA para ese período y orden.{}".format(
                    "\n\n{}".format(fe.Excepcion or fe.ErrMsg or "").rstrip()
                    if (fe.Excepcion or fe.ErrMsg) else ""))
            return

        Ventanas.showAlert(
            "CAEA",
            "CAEA {} vigente desde {} hasta {}.\n\n"
            "Infórmelo antes del {}.".format(
                caea, getattr(fe, "FchVigDesde", ""),
                getattr(fe, "FchVigHasta", ""),
                getattr(fe, "FchTopeInf", "")))

    @inicializar_y_capturar_excepciones
    def ObtenerCAEA(self, *args, **kwargs):
        periodo_orden = self._periodo_y_orden()
        if periodo_orden == (None, None):
            return
        periodo, orden = periodo_orden

        fe = self._autenticar()
        if fe is None:
            return

        caea = fe.CAEASolicitar(periodo=periodo, orden=orden)
        if not caea:
            Ventanas.showAlert(
                "CAEA",
                "ARCA no devolvió CAEA.{}".format(
                    "\n\n{}".format(fe.Excepcion or fe.ErrMsg or "").rstrip()
                    if (fe.Excepcion or fe.ErrMsg) else ""))
            return

        ParamSist.GuardarParametro("CAEA_VIGENTE", str(caea))
        ParamSist.GuardarParametro("CAEA_PERIODO", periodo)
        ParamSist.GuardarParametro("CAEA_ORDEN", str(orden))
        ParamSist.GuardarParametro("CAEA_DESDE",
                                   str(getattr(fe, "FchVigDesde", "")))
        ParamSist.GuardarParametro("CAEA_HASTA",
                                   str(getattr(fe, "FchVigHasta", "")))
        ParamSist.GuardarParametro("CAEA_TOPE",
                                   str(getattr(fe, "FchTopeInf", "")))
        self.mostrar_vigente()

        Ventanas.showAlert(
            "CAEA",
            "CAEA {} vigente desde {} hasta {}.\n\n"
            "Infórmelo antes del {}.".format(
                caea, getattr(fe, "FchVigDesde", ""),
                getattr(fe, "FchVigHasta", ""),
                getattr(fe, "FchTopeInf", "")))
