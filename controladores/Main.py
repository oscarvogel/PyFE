# coding=utf-8
"""Controlador principal: arma la base y maneja la navegacion.

Como funciona la navegacion
---------------------------
La vista (vistas/Main.py) declara SECCIONES, una lista de acciones con su
clave. Este controlador tiene que tener un destino para cada clave, en
DESTINOS. La vista avisa una clave y el controller abre lo que corresponda.

Eso sustituye al patron anterior, donde cada boton abria un QMenu pegado a la
posicion del cursor y comparaba el QAction devuelto con una cadena de if/elif.
Con el mapa:

  * agregar una accion es agregar una linea en la vista y otra aca
  * una accion sin destino es un error visible, y hay un test que la busca
  * las acciones de Compras, que estaban escritas pero no conectadas a nada,
    quedan expuestas al usuario

Nota: el codigo de la base (CreaTablas, Migraciones, respaldo) no cambio. Lo
que cambio es como se llega a cada pantalla.
"""

import logging
import os
import traceback
from shutil import copyfile

import peewee
import pymysql
from PyQt5.QtWidgets import QApplication

from controladores.ABMCategoriasMonotributo import ABMCategoriaMonoController
from controladores.ABMFormasPago import ABMFormasPagoController
from controladores.ABMGrupos import ABMGruposController
from controladores.ABMImpuestos import ABMImpuestoController
from controladores.ABMParametrosSistema import ABMParamSistController
from controladores.ConfiguracionCorreo import ConfiguracionCorreoController
from controladores.ABMTipoDocumentos import ABMTipoDocumentoController
from controladores.ABMTipoResponsable import ABMTipoResponsableController
from controladores.Articulos import ArticulosController
from controladores.CargaFacturasProveedor import CargaFacturaProveedorController
from controladores.CentroCostos import CentroCostoController
from controladores.Clientes import ClientesController
from controladores.Configuracion import ConfiguracionController
from controladores.DisenoComprobante import DisenoComprobanteController
from controladores.ConstatacionComprobantes import ConstatacionComprobantesController
from controladores.ConsultaCAE import ConsultaCAEController
from controladores.ConsultaCtaCte import ConsultaCtaCteController
from controladores.ConsultaPadronAfip import ConsultaPadronAfipController
from controladores.ControladorBase import ControladorBase
from controladores.DiagnosticoAfip import (DiagnosticoAfip,
                                         ETAPAS_DIAGNOSTICO)
from controladores.EmiteRecibo import EmiteReciboController
from controladores.EnvioEmail import EnvioEmailController
from controladores.Facturas import FacturaController
from controladores.FirmaCorreoElectronico import FirmaCorreoElectronicoController
from controladores.GeneraCertificados import GeneraCertificadosController
from controladores.ImportacionAFIP import ImportaAFIPController
from controladores.ImportarArticulos import ImportarArticulosController
from controladores.InformeRecategorizacionMonotributo import InfRecMonotributoController
from controladores.InformeVentasPorGrupo import InformeVentasPorGrupoController
from controladores.IVACompras import IVAComprasController
from controladores.IVAVentas import IVAVentasController
from controladores.Localidades import LocalidadesController
from controladores.MigracionBaseDatos import MigracionBaseDatos
from controladores.ObtieneCAEA import ObtieneCAEAController
from controladores.Presupuestos import PresupuestosController
from controladores.Proveedores import ProveedoresController
from controladores.RG3685Compras import RG3685ComprasController
from controladores.RG3685Ventas import RG3685VentasController
from controladores.ReImprimeFactura import ReImprimeFacturaController
from controladores.ReImprimeRemito import ReImprimeRemitoController
from controladores.Remitos import RemitoController
from controladores.Stock import (AjustesStockController, ConteoStockController,
                                 MovimientosStockController,
                                 ReposicionController, StockController)
from controladores.RindeCAEAIndividual import RindeCAEAIndividualController
from controladores.TipoComprobantes import TipoComprobantesController
from controladores.Resguardo import ResguardoController
from controladores.VentaSimple import VentaSimpleController
from libs import Ventanas
from libs.Utiles import (FechaMysql, GrabarIni, LeerIni,
                         inicializar_y_capturar_excepciones)
from modelos.Clientes import FichaCliente
from modelos.ModeloBase import ModeloBase
from modelos.ParametrosSistema import ParamSist
from vistas.Main import MainView


class Main(ControladorBase):

    def __init__(self):
        super(Main, self).__init__()
        if LeerIni("base") == "sqlite":
            # pongo todo en un try para que en caso de que no exista aun la
            # base de datos continue de todas formas
            try:
                copyfile("sistema.db", "sistema-res.db")
            except Exception:
                pass
        self.view = MainView()
        self.view.initUi()
        self.model = ModeloBase()
        self.model.getDb()
        if not LeerIni("ultima_copia"):
            GrabarIni(clave='ultima_copia', key='param', valor='00000000')
        ult = LeerIni("ultima_copia")
        if LeerIni("base") == "sqlite":
            if ult < FechaMysql():
                resguardo = ResguardoController()
                resguardo.Cargar("sistema-res.db")
                resguardo.Cargar("sistema.ini")
                GrabarIni(clave='ultima_copia', key='param', valor=FechaMysql())
        self.CreaTablas()
        self.Migraciones()
        self.AvisarPendientesDeInstalacion()
        self.AvisarCAEA()
        self.conectarWidgets()
        self.initUi()

    def chequearActualizaciones(self):
        """Pregunta a vogel-releases si hay una version nueva.

        NO se llama desde __init__. Lo llama `main.py` una vez que la ventana
        esta en pantalla, y en un build de produccion.

        Que no sea el constructor importa: construir `Main()` dispara la red
        y puede abrir un dialogo, asi que cualquier test que arme el
        controlador (tests/test_componentes.py, por ejemplo) se comeria una
        descarga de verdad y se quedaria esperando. El chequeo de version es
        del arranque de la aplicacion, no de armar sus piezas.
        """
        from controladores.Actualizador import ActualizadorController

        try:
            controlador = ActualizadorController()
            if not controlador.habilitado():
                return None
            return controlador.chequear_al_arranque(parent=self.view)
        except Exception as e:
            print("No se pudo chequear actualizaciones: {}".format(
                type(e).__name__))
            return None

    def AvisarPendientesDeInstalacion(self):
        """Dice que falta para poder emitir, si falta algo.

        Va aca y no en el asistente de primer arranque porque el chequeo mira
        la base recien sembrada, y cuando corre el asistente todavia no hay
        conexion: la base se arma despues, en este import.

        Solo avisa si hay algo pendiente. Una vez que el usuario cargo los
        certificados y corrigio lo que faltaba, no vuelve a molestar.
        """
        from libs import Ventanas
        from libs.listo_para_facturar import (chequear_instalacion, formatear,
                                              pendientes)

        try:
            pasos = chequear_instalacion()
        except Exception as e:
            # El chequeo no puede ser la razon por la que la app no arranca.
            print("No se pudo revisar la instalacion: {}".format(type(e).__name__))
            return

        if not pendientes(pasos):
            return

        Ventanas.showAlert(
            LeerIni('nombre_sistema'),
            "Todavia falta para poder emitir:\n\n{}".format(formatear(pasos)))

    def _caea_habilitado(self):
        """Opt-in del modulo CAEA, por empresa.

        Apagado es el default: la empresa que no usa CAEA no ve las
        pantallas y el modulo queda separado y sin uso. La primera vez se
        ofrece habilitarlo ahi mismo, sin ir a otra pantalla.
        """
        from libs import Ventanas
        from libs import caea as avisos_caea

        try:
            if avisos_caea.activo():
                return True
        except Exception:
            print("No se pudo leer si CAEA esta habilitado")
            return False
        if Ventanas.showConfirmation(
                "CAEA",
                "Esta empresa no usa CAEA.\n\n"
                "El CAEA es la autorización anticipada para facturar cuando "
                "ARCA no responde. Si la empresa no lo pide nunca, no hace "
                "falta habilitar nada.\n\n¿Habilitar el módulo CAEA?",
                textoOk="Habilitar", textoCancelar="Ahora no"):
            avisos_caea.habilitar()
            return True
        return False

    def AvisarCAEA(self):
        """Avisa lo del CAEA al arrancar, si hay algo que decir.

        Igual que AvisarPendientesDeInstalacion: solo molesta cuando hay
        algo pendiente, y nunca puede impedir que la app abra.
        """
        from libs import Ventanas
        from libs import caea as avisos_caea

        try:
            texto = avisos_caea.aviso()
        except Exception as e:
            print("No se pudo revisar el CAEA: {}".format(type(e).__name__))
            return
        if texto:
            Ventanas.showAlert(LeerIni('nombre_sistema'), texto)

    def initUi(self):
        """La vista lee sola la configuracion del encabezado y la barra de estado.

        Aca solo se refresca, para que quede al dia si algo cambio desde la
        ultima vez que se abrio la ventana.
        """
        self.view.refrescar_datos()

    def conectarWidgets(self):
        self.view.navegar.connect(self.onNavegar)

    # -- Navegacion --------------------------------------------------------
    def onNavegar(self, clave):
        """Abre la pantalla de la clave. Si no hay destino, lo dice."""
        destino = self.DESTINOS().get(clave)
        if destino is None:
            # No deberia pasar: hay un test que revisa que todas las claves de
            # la vista tengan destino. Si aparece, se ve en vez de fallar en
            # silencio con un AttributeError.
            Ventanas.showAlert("Sistema",
                               "La acción '{}' todavía no tiene destino.".format(clave))
            return
        if clave in ("obtiene-caea", "rinde-caea") \
                and not self._caea_habilitado():
            return
        self.view.marcar_activo(clave)
        try:
            destino()
        except Exception as e:
            # Esto corre dentro de un slot de Qt. Si algo falla al construir o
            # abrir una pantalla, la excepcion se pierde: el ejecutable esta
            # compilado con -w (sin consola), asi que no se ve por ningun lado
            # y el usuario solo ve que "no pasa nada" al hacer clic. Se muestra
            # y se loguea.
            self.Traceback = traceback.format_exc()
            logging.error("No se pudo abrir %r: %s", clave, e)
            logging.error(self.Traceback)
            Ventanas.showAlert(
                "Sistema",
                "No se pudo abrir '{}'.\n\n{}: {}".format(clave, type(e).__name__, e))

    def _abrir(self, controlador, usar_exec=True):
        """Instancia un controlador y abre su ventana.

        Un mismo constructor se comporta distinto segun el tipo de pantalla:
        unos son QDialog (se abren con exec_) y otros QWidget (se muestran con
        show()). El metodo se llama distinto segun el caso, asi que se centraliza
        la decision en un helper con un nombre explicito por pantalla.
        """
        ventana = controlador()
        if usar_exec:
            ventana.exec_()
        else:
            ventana.view.exec_()
        return ventana

    def DESTINOS(self):
        """Mapa clave -> accion. Se arma por metodo porque usa self."""
        return {
            # -- Facturacion
            "nueva-venta": lambda: self._abrir(VentaSimpleController),
            "presupuestos": lambda: self._abrir(PresupuestosController,
                                                usar_exec=False),
            "comprobantes": lambda: self._abrir(FacturaController),
            "remitos": lambda: self._abrir(RemitoController, usar_exec=False),
            "recibos": lambda: self._abrir(EmiteReciboController),
            "reimprimir-factura": lambda: self._abrir(ReImprimeFacturaController),
            "reimprimir-remito": lambda: self._abrir(ReImprimeRemitoController),

            # -- Compras: los cinco estaban escritos y no conectados a nada
            "proveedores": lambda: self._abrir(ProveedoresController, usar_exec=False),
            "centro-costos": lambda: self._abrir(CentroCostoController),
            "carga-facturas": lambda: self._abrir(CargaFacturaProveedorController,
                                                 usar_exec=False),
            "iva-compras": lambda: self._abrir(IVAComprasController, usar_exec=False),
            "rg3685-compras": lambda: self._abrir(RG3685ComprasController),

            # -- Fiscal
            "iva-ventas": lambda: self._abrir(IVAVentasController),
            "rg3685-ventas": lambda: self._abrir(RG3685VentasController),
            "importar": lambda: self._abrir(ImportaAFIPController),

            # -- Clientes
            "clientes": lambda: self._abrir(ClientesController),
            "cuenta-corriente": lambda: self._abrir(ConsultaCtaCteController),
            "enviar-email": lambda: self._abrir(EnvioEmailController),

            # -- Stock
            # Stock primero: es la pantalla que se abre todos los dias, y
            # productos van juntos. Los ajustes y los movimientos son de a
            # ratos, asi que van despues.
            "stock": lambda: self._abrir(StockController, usar_exec=False),
            "reposicion": lambda: self._abrir(ReposicionController,
                                              usar_exec=False),
            "productos": lambda: self._abrir(ArticulosController, usar_exec=False),
            "importar-articulos": lambda: self._abrir(ImportarArticulosController),
            "ajustes-stock": lambda: self._abrir(AjustesStockController),
            "conteo-stock": lambda: self._abrir(ConteoStockController),
            "movimientos-stock": lambda: self._abrir(MovimientosStockController),
            "grupos": lambda: self._abrir(ABMGruposController),
            "impuestos": lambda: self._abrir(ABMImpuestoController),
            "informe-ventas-grupo": lambda: self._abrir(InformeVentasPorGrupoController,
                                                        usar_exec=False),

            # -- ARCA / AFIP
            "diagnostico": self.diagnostico_arca,
            "consulta-cuit": lambda: self._abrir(ConsultaPadronAfipController,
                                                 usar_exec=False),
            "constatacion": lambda: self._abrir(ConstatacionComprobantesController,
                                               usar_exec=False),
            "consulta-cae": lambda: self._abrir(ConsultaCAEController),
            "obtiene-caea": lambda: self._abrir(ObtieneCAEAController),
            "rinde-caea": lambda: self._abrir(RindeCAEAIndividualController),

            # -- Monotributo
            "categorias-mono": lambda: self._abrir(ABMCategoriaMonoController),
            "informe-recategorizacion": lambda: self._abrir(InfRecMonotributoController),

            # -- Catalogos
            "localidades": lambda: self._abrir(LocalidadesController),
            "tipo-comprobantes": lambda: self._abrir(TipoComprobantesController,
                                                     usar_exec=False),
            "tipo-documentos": lambda: self._abrir(ABMTipoDocumentoController),
            "tipo-responsable": lambda: self._abrir(ABMTipoResponsableController),
            "formas-pago": lambda: self._abrir(ABMFormasPagoController),

            # -- Configuracion
            "configuracion": lambda: self._abrir(ConfiguracionController,
                                                usar_exec=False),
            "diseno-comprobante": lambda: self._abrir(
                DisenoComprobanteController, usar_exec=False),
            "parametros": lambda: self._abrir(ABMParamSistController),
            "correo-reportes": lambda: self._abrir(ConfiguracionCorreoController),
            "firma-email": lambda: self._abrir(FirmaCorreoElectronicoController),
            "certificados": lambda: self._abrir(GeneraCertificadosController),
        }

    def diagnostico_arca(self):
        diagnostico = DiagnosticoAfip()
        with Ventanas.Progreso("Probando la conexión con ARCA",
                               ETAPAS_DIAGNOSTICO) as barra:
            resultado = diagnostico.ejecutar(al_avanzar=barra.avanzar)

        if diagnostico.que_hacer(resultado):
            Ventanas.showError(LeerIni("nombre_sistema"),
                               diagnostico.titulo(resultado),
                               que_hacer=diagnostico.que_hacer(resultado),
                               detalle=diagnostico.formatear(resultado))
        else:
            Ventanas.showAlert(LeerIni("nombre_sistema"),
                               "{}\n\n{}".format(diagnostico.titulo(resultado),
                                                 diagnostico.formatear(resultado)))

    # -- Base de datos -----------------------------------------------------
    @inicializar_y_capturar_excepciones
    def CreaTablas(self, *args, **kwargs):
        if LeerIni("base") == "mysql":  # en caso de que sea mysql y no este creada la base la crea
            basedatos = LeerIni("basedatos")
            user = LeerIni("usuario")
            # El resolver entiende las tres formas de guardar el secreto
            # (dpapi:v1:, fernet:v1: y el esquema viejo), asi que aca no se
            # descifra a mano y no se rompe cuando el valor ya migro.
            from libs.secretos import resolver_password_base
            password = resolver_password_base()
            if not password:
                print("No se pudo obtener el password de la base, no se crea.")
                return
            host = LeerIni("host")
            conn = pymysql.connect(host=host, user=user, password=password)
            conn.cursor().execute('CREATE DATABASE IF NOT EXISTS {}'.format(basedatos))
            conn.close()

        try:
            ParamSist.create_table(safe=True)
        except peewee.InternalError:
            Ventanas.showAlert("Sistema", "Verifique que la base de datos este creada en {}".format(
                LeerIni("host")
            ))

        try:
            FichaCliente.create_table()
        except peewee.InternalError:
            Ventanas.showAlert("Sistema", "Verifique que la base de datos este creada en {}".format(
                LeerIni("host")
            ))

    def Migraciones(self):
        migracion = MigracionBaseDatos()
        migracion.Migrar()
