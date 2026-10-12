# coding=utf-8
import os

from controladores.ControladorBase import ControladorBase
from controladores.PadronAfip import PadronAfip
from libs import Ventanas
from libs.Utiles import LeerIni, inicializar_y_capturar_excepciones
from modelos.Clientes import Cliente
from modelos.Localidades import Localidad
from modelos.Tipodoc import Tipodoc
from vistas.ConsultaPadronAFIP import ConsultaPadronAFIPView

class ConsultaPadronAfipController(ControladorBase):

    def __init__(self):
        super(ConsultaPadronAfipController, self).__init__()
        self.view = ConsultaPadronAFIPView()
        self.conectarWidgets()

    def conectarWidgets(self):
        self.view.btnCerrar.clicked.connect(self.view.Cerrar)
        self.view.btnConsulta.clicked.connect(self.onClickConsulta)
        self.view.btnImprimir.clicked.connect(self.onClickImprimir)
        self.view.btnAgregaCliente.clicked.connect(self.onClickAgregaCliente)

    def onClickConsulta(self):

        padron = PadronAfip()
        ok = padron.ConsultarPersona(cuit=str(self.view.textCUIT.text()).replace("-", ""))
        self.view.gridDatos.setRowCount(0)
        if padron.errores:
            error = padron.LeerError()
            item = ["Error", error]
            self.view.gridDatos.AgregaItem(item)
            Ventanas.showAlert(LeerIni("nombre_sistema"), "Error al leer informacion en la AFIP")
        else:
            item = ["Denominacion", padron.denominacion]
            self.view.gridDatos.AgregaItem(item)
            item = ["Tipo", "{} {} {}".format(padron.tipo_persona, padron.tipo_doc, padron.dni)]
            self.view.gridDatos.AgregaItem(item)
            item = ["Estado", padron.estado]
            self.view.gridDatos.AgregaItem(item)
            item = ["Direccion", padron.direccion]
            self.view.gridDatos.AgregaItem(item)
            item = ["Localidad", padron.localidad]
            self.view.gridDatos.AgregaItem(item)
            item = ["Provincia", padron.provincia]
            self.view.gridDatos.AgregaItem(item)
            item = ["Codigo Postal", padron.cod_postal]
            self.view.gridDatos.AgregaItem(item)
            item = ["Monotributo", padron.monotributo, padron.actividad_monotributo]
            self.view.gridDatos.AgregaItem(item)
            item = ["Categoria Monotributo", padron.actividad_monotributo]
            self.view.gridDatos.AgregaItem(item)
            item = ["Retiene IVA", padron.imp_iva]
            self.view.gridDatos.AgregaItem(item)
            item = ["Empleador", padron.empleador]
            self.view.gridDatos.AgregaItem(item)

    def onClickImprimir(self):
        padron = PadronAfip()
        cuit = str(self.view.textCUIT.text()).replace("-", "")
        if not os.path.isdir("tmp"):
            os.mkdir("tmp")
        filename = "tmp/constancia{}.pdf".format(cuit)
        padron.DescargarConstancia(cuit=cuit, filename=filename)

    @inicializar_y_capturar_excepciones
    def onClickAgregaCliente(self, *args, **kwargs):
        padron = PadronAfip()
        if 'cuit' in kwargs:
            ok = padron.ConsultarPersona(cuit=str(kwargs['cuit']).replace("-", ""))
        else:
            ok = padron.ConsultarPersona(cuit=str(self.view.textCUIT.text()).replace("-", ""))
        if padron.errores:
            Ventanas.showAlert(LeerIni("nombre_sistema"), "Error al leer informacion en la AFIP")
        else:
            cliente = Cliente()
            cliente.nombre = (padron.denominacion or "")[:Cliente.nombre.max_length]
            # Una sola vez y con el largo del domicilio, no del nombre: antes
            # se cargaba dos veces (la segunda pisaba a la primera sin
            # truncar, y en MySQL eso es un error 1406).
            cliente.domicilio = (padron.direccion or "")[:Cliente.domicilio.max_length]
            try:
                localidad = Localidad().select().where(Localidad.nombre.contains(padron.localidad)).get()
            except Localidad.DoesNotExist:
                localidad = Localidad.get_or_none(Localidad.idlocalidad == 1)
            if localidad is None:
                Ventanas.showAlert(LeerIni("nombre_sistema"),
                                   "No se encontró la localidad y no hay ninguna cargada. "
                                   "Cargá las localidades antes de importar clientes.")
                return padron.errores
            cliente.localidad = localidad
            cliente.cuit = padron.cuit or ""
            try:
                cliente.dni = int(padron.dni or 0)
            except (TypeError, ValueError):
                cliente.dni = 0
            # El documento es el que dice el padron, si esta en el catalogo.
            # La condicion fiscal NO sale del documento: un CUIT puede ser
            # RI, monotributo o exento. Con CUIT se asume RI y con DNI
            # consumidor final, que es lo mas comun, y la pantalla ya avisa
            # que hay que verificar los datos. Antes el DNI quedaba con
            # tiporesp 0, que no existe en ninguna tabla.
            try:
                codigo_doc = int(padron.tipo_doc)
            except (TypeError, ValueError):
                codigo_doc = None
            if codigo_doc is not None and Tipodoc.get_or_none(Tipodoc.codigo == codigo_doc) is not None:
                cliente.tipodocu = codigo_doc
            else:
                cliente.tipodocu = 0
            cliente.tiporesp = 2 if str(padron.tipo_doc) == "80" else 3
            cliente.formapago = 1
            cliente.percepcion = 1
            cliente.save()
            if not 'cuit' in kwargs:
                Ventanas.showAlert(LeerIni("nombre_sistema"), "Verifique si los datos cargados son los correctos")
        return padron.errores
