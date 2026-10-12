# coding=utf-8
from PyQt5.QtWidgets import QVBoxLayout, QHBoxLayout

from libs.Botones import Boton, BotonCerrarFormulario
from libs.EntradaTexto import EntradaTexto
from libs.Etiquetas import EtiquetaTitulo, Etiqueta
from libs.Spinner import Periodo
from libs.Utiles import imagen, icono
from vistas.VistaBase import VistaBase


class ObtieneCAEAView(VistaBase):

    def __init__(self, *args, **kwargs):

        super().__init__(*args, **kwargs)
        self.setupUi(self)

    def setupUi(self, Form):
        self.setWindowTitle("Obtiene CAEA")
        layoutPpal = QVBoxLayout(Form)
        lblTitulo = EtiquetaTitulo(texto=self.windowTitle())
        layoutPpal.addWidget(lblTitulo)

        layoutLinea1 = QHBoxLayout()
        self.layoutPeriodo = Periodo(texto="Periodo")
        layoutLinea1.addLayout(self.layoutPeriodo)
        lblOrden = Etiqueta(texto="Orden")
        self.textOrden = EntradaTexto()
        layoutLinea1.addWidget(lblOrden)
        layoutLinea1.addWidget(self.textOrden)
        layoutPpal.addLayout(layoutLinea1)

        layoutBotones = QHBoxLayout()
        self.btnObtener = Boton(texto="Obtener CAEA", imagen=icono('productos'), estilo='primario')
        self.btnConsultar = Boton(texto="Consultar emitidos", imagen=icono('buscar'),
                                  tooltip="Ver qué CAEA dio ARCA para ese período y orden, sin guardarlo")
        self.btnCerrar = BotonCerrarFormulario()
        layoutBotones.addWidget(self.btnObtener)
        layoutBotones.addWidget(self.btnConsultar)
        layoutBotones.addWidget(self.btnCerrar)
        layoutPpal.addLayout(layoutBotones)

        # El vigente guardado, a la vista: si no se ve, el numero vive solo
        # en parametros y hay que acordarselo de memoria para rendir.
        self.lblVigente = Etiqueta(texto="")
        self.lblVigente.setWordWrap(True)
        layoutPpal.addWidget(self.lblVigente)