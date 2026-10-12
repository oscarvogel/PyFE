# coding=utf-8
"""Los presupuestos guardados: facturarlos, reimprimirlos o borrarlos.

La logica de guardar vive en la venta rapida (`guardar_presupuesto`): es
ahi donde estan los renglones. Aca esta lo que es de lista: que se ve, que
se abre y que se borra.
"""

from controladores.ControladorBase import ControladorBase
from libs import Ventanas
from libs.Utiles import inicializar_y_capturar_excepciones
from modelos.Cabfact import Cabfact
from modelos.Detfact import Detfact
from vistas.Presupuestos import PresupuestosView

# La proforma: no va a ARCA, no mueve stock y no tiene CAE.
TIPO_PROFORMA = 92


class PresupuestosController(ControladorBase):

    def __init__(self):
        super(PresupuestosController, self).__init__()
        self.view = PresupuestosView()
        self.conectarWidgets()
        self.CargaPresupuestos()

    def conectarWidgets(self):
        self.view.btnCerrar.clicked.connect(self.view.Cerrar)
        self.view.btnFacturar.clicked.connect(self.Facturar)
        self.view.btnImprimir.clicked.connect(self.Imprimir)
        self.view.btnBorrar.clicked.connect(self.Borrar)
        self.view.desdeFecha.dateChanged.connect(self.CargaPresupuestos)

    def CargaPresupuestos(self, *args, **kwargs):
        desde = self.view.desdeFecha.date().toPyDate()
        filas = []
        consulta = Cabfact.select().where(
            (Cabfact.tipocomp == TIPO_PROFORMA)
            & (Cabfact.fecha >= desde)).order_by(Cabfact.fecha.desc(),
                                                 Cabfact.idcabfact.desc())
        for cab in consulta:
            filas.append([cab.fecha, cab.numero, cab.nombre,
                          str(cab.total), cab.idcabfact])
        self.view.Mostrar(filas)

    @inicializar_y_capturar_excepciones
    def Facturar(self, *args, **kwargs):
        """Abre la emision con los renglones del presupuesto.

        Igual que el boton Facturar del remito: la mercaderia todavia no
        salio (la proforma no descuenta), asi que la factura que sale de
        aca SI descuenta stock. El operador revisa el importe antes de
        mandarlo a ARCA.
        """
        from controladores.Facturas import FacturaController
        from controladores.venta_simple_totales import RenglonVenta

        idcabfact = self.view.PresupuestoElegido()
        if not idcabfact:
            return
        cab = Cabfact.get_or_none(Cabfact.idcabfact == idcabfact)
        if cab is None:
            return

        renglones = []
        for det in Detfact.select().where(
                Detfact.idcabfact == idcabfact):
            renglones.append(RenglonVenta(
                codigo=str(det.idarticulo_id),
                detalle=det.detalle or det.descad,
                cantidad=det.cantidad,
                precio_unitario=det.precio,
                iva=det.tipoiva.iva if det.tipoiva else 21,
            ))
        if not renglones:
            Ventanas.showAlert(
                "Presupuestos", "El presupuesto no tiene renglones.")
            return

        factura = FacturaController()
        factura.cargar_venta_simple(
            cliente_id=cab.cliente.idcliente,
            renglones=renglones,
            forma_pago_id=cab.formapago.idformapago,
        )
        factura.exec_()
        self.view.Cerrar()

    @inicializar_y_capturar_excepciones
    def Imprimir(self, *args, **kwargs):
        from controladores.Facturas import FacturaController

        idcabfact = self.view.PresupuestoElegido()
        if not idcabfact:
            return
        FacturaController().ImprimeFactura(idcabecera=idcabfact)

    @inicializar_y_capturar_excepciones
    def Borrar(self, *args, **kwargs):
        idcabfact = self.view.PresupuestoElegido()
        if not idcabfact:
            return
        if not Ventanas.showConfirmation(
                "Borrar presupuesto",
                "Se va a borrar el presupuesto y sus renglones.\n\n"
                "No tocó stock ni ARCA, así que no hay nada que devolver.",
                textoOk="Borrar", textoCancelar="Cancelar"):
            return
        Detfact.delete().where(
            Detfact.idcabfact == idcabfact).execute()
        Cabfact.delete().where(
            Cabfact.idcabfact == idcabfact).execute()
        self.CargaPresupuestos()
