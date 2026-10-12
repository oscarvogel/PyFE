# coding=utf-8
"""La lista de presupuestos: facturarlos, reimprimirlos o borrarlos.

Un presupuesto es una proforma (tipo 92) guardada desde la venta rapida:
no fue a ARCA, no movio stock y no tiene CAE. Esta pantalla es donde
vuelven a la vida: se factura (abre la emision con los renglones), se
reimprime para entregar o se borra si no prospero.
"""

from PyQt5.QtWidgets import QHBoxLayout, QVBoxLayout

from libs.Botones import Boton, BotonCerrarFormulario
from libs.Etiquetas import Etiqueta, EtiquetaTitulo
from libs.Fechas import Fecha, inicio_del_anio
from libs.Grillas import Grilla
from libs.Utiles import icono
from vistas.VistaBase import VistaBase


class PresupuestosView(VistaBase):

    def __init__(self, *args, **kwargs):
        VistaBase.__init__(self, *args, **kwargs)
        self.initUi()

    def initUi(self):
        self.setWindowTitle("Presupuestos")
        self.layoutPpal = QVBoxLayout(self)
        self.layoutPpal.addWidget(EtiquetaTitulo(texto=self.windowTitle()))

        filtros = QHBoxLayout()
        filtros.addWidget(Etiqueta(texto="Desde"))
        self.desdeFecha = Fecha()
        self.desdeFecha.setFecha(inicio_del_anio())
        filtros.addWidget(self.desdeFecha)
        filtros.addStretch(1)
        self.layoutPpal.addLayout(filtros)

        self.gridDatos = Grilla()
        self.gridDatos.enabled = True
        self.gridDatos.ArmaCabeceras(cabeceras=[
            'Fecha', 'Numero', 'Cliente', 'Total', '_idcabecera',
        ])
        # El id va en la fila y no a la vista: hace falta para facturar,
        # reimprimir y borrar, y una columna de numeros internos no le
        # sirve a nadie.
        self.gridDatos.columnasOcultas = [4]
        self.gridDatos.OcultaColumnas()
        self.gridDatos.textoVacio = "No hay presupuestos en ese período."
        self.layoutPpal.addWidget(self.gridDatos)

        layoutBotones = QHBoxLayout()
        self.btnFacturar = Boton(texto="Facturar", imagen=icono('guardar'),
                                 estilo='primario',
                                 tooltip="Abrir la emisión con estos renglones")
        self.btnImprimir = Boton(texto="Imprimir", imagen=icono('imprimir'))
        self.btnBorrar = Boton(texto="Borrar", imagen=icono('borrar'),
                               estilo='peligro')
        self.btnCerrar = BotonCerrarFormulario()
        layoutBotones.addWidget(self.btnFacturar)
        layoutBotones.addWidget(self.btnImprimir)
        layoutBotones.addWidget(self.btnBorrar)
        layoutBotones.addWidget(self.btnCerrar)
        self.layoutPpal.addLayout(layoutBotones)

    def Mostrar(self, filas):
        self.gridDatos.setRowCount(0)
        with self.gridDatos.carga_en_lote():
            for fila in filas:
                self.gridDatos.AgregaItem(fila)

    def PresupuestoElegido(self):
        """El idcabfact de la fila elegida, o None."""
        if self.gridDatos.currentRow() < 0:
            return None
        return self.gridDatos.ObtenerItem(
            fila=self.gridDatos.currentRow(), col='_idcabecera')
