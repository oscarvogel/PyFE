# coding=utf-8
"""Los controladores de stock: consultar, ajustar y auditar.

La logica esta en libs/stock.py. Aca esta lo que es de pantalla: que columnas
se ven, que mensaje se tira y a quien se le avisa. Un controlador que calcula
stock es un controlador que no se puede probar sin base y sin Qt.
"""

import xlsxwriter
from PyQt5.QtWidgets import QApplication

from controladores.ControladorBase import ControladorBase
from libs import Ventanas, stock
from libs.Grillas import _a_numero_texto
from libs.Utiles import (AbrirArchivo, GuardarArchivo, LeerIni,
                         inicializar_y_capturar_excepciones)
from modelos.Articulos import Articulo
from modelos.CabFacProv import CabFactProv
from modelos.Cabfact import Cabfact
from modelos.MovStock import MovStock
from modelos.Remitos import Remito
from vistas.Stock import (AjustesStockView, ConteoStockView,
                            MovimientosStockView, StockView)


# Que dice la columna 'Estado'. Sin esto habria que leer el numero y compararlo
# con el minimo de cabeza, y con el stock en negativo eso no se lee de un
# vistazo: -3 y 3 se ven casi igual.
SIN_STOCK = "Sin stock"
NEGATIVO = "Negativo"
FALTA = "Falta"
OK = "OK"
SIN_CONTROLAR = "Sin controlar"

COLUMNAS_EXCEL = ("Codigo", "Producto", "Unidad", "Stock", "Minimo", "Estado")
ANCHOS_EXCEL = (10, 32, 10, 14, 12, 14)

# Las de la lista de reposicion: igual que el Excel de stock pero con
# "Faltan" en vez de "Estado". "Falta" no dice cuanto pedir; "faltan 115"
# si.
COLUMNAS_REPOSICION = ("Codigo", "Producto", "Unidad", "Stock", "Minimo",
                       "Faltan")
ANCHOS_REPOSICION = (10, 32, 10, 14, 12, 14)


def filas_reposicion():
    """Lo que hay que reponer, del mas faltante al menos, para la grilla.

    Es `stock.faltantes()` en formato de fila de 6 columnas, con el Estado
    que muestra la pantalla. Va en funcion y no adentro del controlador
    para poder probarla sin Qt: la grilla y el Excel usan la misma.
    """
    filas = []
    for f in stock.faltantes():
        a = f["articulo"]
        filas.append([a.idarticulo, a.nombre, a.unidad_id,
                      str(f["stock"]), str(f["minimo"]),
                      estado_de(a, f["stock"])])
    return filas


def texto_vacio_reposicion():
    """Por que la reposicion no muestra nada, en palabras del operador.

    "No hay faltantes" son tres situaciones distintas y el cartel unico no
    decia cual: nadie controla stock, nadie tiene minimo cargado, o esta
    todo bien. Sin esto, con 700 productos controlados y ningun minimo, la
    pantalla sale vacia y parece rota cuando lo que falta es cargar minimos.
    """
    controlados = Articulo.select().where(
        Articulo.controlastock == True).count()  # noqa: E712
    if not controlados:
        return ("Ningún producto controla stock todavía.\n\n"
                "Usá «Marcar productos» para activarlo.")
    con_minimo = Articulo.select().where(
        (Articulo.controlastock == True)  # noqa: E712
        & (Articulo.stockminimo > 0)).count()
    if not con_minimo:
        return ("Ningún producto tiene stock mínimo cargado.\n\n"
                "La reposición se calcula contra el mínimo: "
                "cargalo en Productos, de a uno o con Importar.")
    return ("No hay productos por debajo del mínimo.\n\n"
            "Todo lo controlado está en stock.")


def diferencia_conteo(esperado, contado):
    """Lo que hay que ajustar: contado menos esperado, con signo.

    Va en funcion y no adentro del controlador para poder probarla sin Qt.
    Positiva sobra (entra), negativa falta (sale): el mismo signo con el que
    se guarda el movimiento, asi el que graba no tiene que negar nada.
    """
    from decimal import Decimal
    return Decimal(str(contado)) - Decimal(str(esperado))


def texto_diferencia(diferencia):
    """La diferencia en palabras del operador, para la vista previa."""
    from decimal import Decimal
    diferencia = Decimal(str(diferencia or 0))
    if diferencia == 0:
        return "Sin diferencia: lo contado es lo que dice el sistema."
    if diferencia > 0:
        return "Sobran {}: el stock va a subir.".format(diferencia)
    return "Faltan {}: el stock va a bajar.".format(abs(diferencia))


def observacion_conteo(esperado, contado, nota=""):
    """Lo que queda escrito en el movimiento del conteo.

    Sin los dos numeros, el movimiento dice "ajuste" y el siguiente que vea
    el faltante no tiene por donde empezar: es la misma regla que la
    observacion obligatoria del ajuste manual, pero aca los numeros los pone
    el sistema y el operador solo agrega contexto.
    """
    from datetime import date
    texto = "Conteo {}: esperado {}, contado {}".format(
        date.today().strftime("%d/%m/%Y"), esperado, contado)
    if (nota or "").strip():
        texto += " - {}".format((nota or "").strip())
    return texto


def estado_de(articulo, cantidad):
    if not stock.controla(articulo):
        return SIN_CONTROLAR
    if cantidad < 0:
        return NEGATIVO
    minimo = articulo.stockminimo
    if minimo and minimo > 0 and cantidad < minimo:
        return FALTA
    if cantidad == 0:
        return SIN_STOCK
    return OK


def _comprobante_de(movimiento):
    """El numero del comprobante que causo el movimiento, o vacio.

    Sin esto, el reporte de movimientos dice "VENTA -3" y no dice de que
    factura: un faltante de 3 no se puede explicar, y el reporte existe
    justamente para eso.
    """
    if movimiento.idcabfact_id:
        cabfact = Cabfact.get_or_none(
            Cabfact.idcabfact == movimiento.idcabfact_id)
        if cabfact:
            return "Factura {}".format(cabfact.numero)
    if movimiento.idremito_id:
        remito = Remito.get_or_none(Remito.idremito == movimiento.idremito_id)
        if remito:
            return "Remito {}".format(remito.numero)
    if movimiento.idpcabecera_id:
        compra = CabFactProv.get_or_none(
            CabFactProv.idpcabfact == movimiento.idpcabecera_id)
        if compra and compra.numero:
            return "Compra {}".format(compra.numero)
        return "Compra {}".format(movimiento.idpcabecera_id)
    return ""


class StockController(ControladorBase):

    def __init__(self):
        super(StockController, self).__init__()
        self._viendo_reposicion = False
        # Candado de la edicion del minimo (ver onMinimoEditado): sin esto,
        # restaurar o recargar la grilla desde el handler lo vuelve a llamar.
        self._editando_minimo = False
        self.view = StockView()
        self.conectarWidgets()
        self.CargaStock()

    def conectarWidgets(self):
        self.view.btnCerrar.clicked.connect(self.view.Cerrar)
        self.view.btnAjustar.clicked.connect(self.Ajustar)
        self.view.btnMovimientos.clicked.connect(self.VerMovimientos)
        self.view.btnMarcar.clicked.connect(self.MarcarProductos)
        self.view.btnReposicion.clicked.connect(self.VerReposicion)
        self.view.btnExcel.clicked.connect(self.onClickExcel)
        self.view.txtBuscar.textChanged.connect(self.CargaStock)
        self.view.chkSoloFaltantes.stateChanged.connect(self.CargaStock)
        self.view.chkIncluirSinControlar.stateChanged.connect(self.CargaStock)
        self.view.gridDatos.doubleClicked.connect(self.Ajustar)
        self.view.gridDatos.cellChanged.connect(self.onMinimoEditado)

    def CargaStock(self, *args, **kwargs):
        solo_faltantes = self.view.chkSoloFaltantes.isChecked()
        incluir_sin_controlar = self.view.chkIncluirSinControlar.isChecked()
        busqueda = self.view.txtBuscar.text().strip().lower()

        # Si se estaba mirando la reposicion, cualquier filtro o busqueda
        # vuelve a la vista completa: la grilla ya no muestra la lista de
        # compras y el Excel tampoco tiene que exportarla.
        self._viendo_reposicion = False
        self.view.gridDatos.textoVacio = self.view.textoVacioStock

        # controlados=False trae tambien los productos sin marcar, y el
        # filtro los saca si la casilla esta sin tildar: asi el operador
        # decide si los ve, en vez de que desaparezcan sin aviso.
        stocks = stock.stock_de_todos(controlados=False)

        filas = []
        for a in Articulo.select().order_by(Articulo.nombre):
            if not stock.controla(a) and not incluir_sin_controlar:
                continue
            cantidad = stocks.get(a.idarticulo, stock.CERO)
            estado = estado_de(a, cantidad)
            if solo_faltantes and estado not in (FALTA, NEGATIVO, SIN_STOCK):
                continue
            if busqueda and busqueda not in (a.nombre or "").lower():
                continue
            filas.append([a.idarticulo, a.nombre, a.unidad_id,
                          str(cantidad), str(a.stockminimo), estado])

        self.view.Mostrar(filas)

    def _columna_grilla(self, nombre):
        """El indice de la columna con ese encabezado, o None."""
        grilla = self.view.gridDatos
        for c in range(grilla.columnCount()):
            item = grilla.horizontalHeaderItem(c)
            if item is not None and item.text() == nombre:
                return c
        return None

    def onMinimoEditado(self, fila, col):
        """Guarda el minimo editado en la grilla, validandolo.

        Sin esto, el minimo solo se cambia entrando de a un producto al ABM,
        y cargar 700 minimos es un trabajo que no se hace nunca. La
        confirmacion es la grilla misma: la columna Estado se recalcula y el
        cambio se ve en el acto, sin un modal por cada fila.
        """
        if self._editando_minimo:
            return
        if fila < 0 or fila >= self.view.gridDatos.rowCount():
            return
        if col != self._columna_grilla("Minimo"):
            return

        try:
            idarticulo = int(str(self.view.gridDatos.ObtenerItem(
                fila=fila, col="Codigo")))
        except (TypeError, ValueError):
            return
        articulo = Articulo.get_or_none(
            Articulo.idarticulo == idarticulo)
        if articulo is None:
            return

        celda = self.view.gridDatos.item(fila, col)
        texto = celda.text().strip() if celda is not None else ""
        try:
            valor = _a_numero_texto(texto) if texto else None
        except (ValueError, TypeError):
            valor = None
        if valor is None or valor < 0:
            # No se escribe nada y la celda vuelve a lo que dice la base:
            # un minimo roto no puede quedar a la vista como si valiera.
            self._restaura_minimo(fila, col, articulo)
            Ventanas.showAlert(
                "Stock", "El mínimo tiene que ser un número mayor o igual "
                         "que cero.")
            return

        from decimal import Decimal
        articulo.stockminimo = Decimal(str(valor)).quantize(
            Decimal("0.0001"))
        articulo.save()

        # Se recarga la vista que se estaba mirando: el Estado de la fila
        # cambio y, en reposicion, la fila hasta puede salir de la lista.
        self._editando_minimo = True
        try:
            if self._viendo_reposicion:
                self.VerReposicion()
            else:
                self.CargaStock()
        finally:
            self._editando_minimo = False

    def _restaura_minimo(self, fila, col, articulo):
        """Devuelve la celda a lo que dice la base, sin disparar el handler."""
        self._editando_minimo = True
        try:
            celda = self.view.gridDatos.item(fila, col)
            if celda is not None:
                celda.setText(str(articulo.stockminimo))
        finally:
            self._editando_minimo = False

    @inicializar_y_capturar_excepciones
    def Ajustar(self, *args, **kwargs):
        idarticulo = self.view.ProductoElegido()
        if idarticulo:
            try:
                idarticulo = int(idarticulo)
            except (TypeError, ValueError):
                idarticulo = None

        ventana = AjustesStockController(producto_id=idarticulo)
        ventana.view.exec_()
        # Al volver, el stock cambio: si no se recarga, la pantalla queda
        # mostrando el numero viejo y el operador Cree que no se grabo.
        self.CargaStock()

    @inicializar_y_capturar_excepciones
    def VerMovimientos(self, *args, **kwargs):
        idarticulo = self.view.ProductoElegido()
        try:
            idarticulo = int(idarticulo) if idarticulo else None
        except (TypeError, ValueError):
            idarticulo = None
        ventana = MovimientosStockController(producto_id=idarticulo)
        ventana.view.exec_()

    @inicializar_y_capturar_excepciones
    def MarcarProductos(self, *args, **kwargs):
        """Marca como controlados los productos que faltan, previa confirmacion.

        Es un cambio de comportamiento de TODOS esos productos de una vez, asi
        que avisa y dice cuantos son. Marcar de a uno obliga a entrar veinte
        veces al ABM de Productos, y el que se saltea uno se da cuenta semanas
        despues, cuando el stock de ese producto no baja nunca.

        Solo productos, nunca servicios. Marcar un servicio lo manda a
        negativo con la primera venta, y ese error no aparece hasta que el
        reporte de Stock esta lleno de mercaderia que no existe. Los servicios
        que faltan se cuentan aparte y se dicen al final, para que el operador
        sepa que el boton no los toco y no se le ocurra Marque de nuevo.
        """
        pendientes = stock.sin_controlar(incluir_servicios=False)
        if not pendientes:
            if stock.sin_controlar(solo_servicios=True):
                Ventanas.showAlert(
                    "Stock",
                    "Todos los productos ya controlan stock.\n\n"
                    "Los servicios no se controlan: no son mercadería.")
            else:
                Ventanas.showAlert(
                    "Stock", "Todos los productos ya controlan stock")
            return

        servicios = stock.sin_controlar(solo_servicios=True)

        if not Ventanas.showConfirmation(
                "Marcar productos",
                "Se va a controlar el stock de {} producto/s.\n\n"
                "A partir de ahora cada venta de esos productos descuenta "
                "stock.".format(len(pendientes)),
                textoOk="Marcar", textoCancelar="Cancelar"):
            return

        marcados = stock.marcar_como_controlados()
        self.CargaStock()

        if servicios:
            Ventanas.showAlert(
                "Stock",
                "Se marcaron {} producto/s.\n\n"
                "Los {} servicio/s quedaron sin tocar: no son mercadería y no "
                "se controlan. Si alguno sí se quiere controlar, marcalo en "
                "Productos.".format(marcados, len(servicios)))

    @inicializar_y_capturar_excepciones
    def VerReposicion(self, *args, **kwargs):
        """Muestra lo que hay que reponer, del mas faltante al menos.

        Es `stock.faltantes()` en la grilla: la unica pantalla que lo llama.
        No es lo mismo que tildar "Solo faltantes", que filtra por Estado en
        orden de nombre e incluye el "Sin stock" con minimo en 0 (que no es
        un faltante: 0 significa "no pediste nada").

        Sin faltantes no hay modal: se muestra la grilla vacia con su
        mensaje. Un alerta modal aca bloquearia la apertura desde el menu,
        y el test del menu no podria abrir la pantalla.
        """
        filas = filas_reposicion()
        self._viendo_reposicion = True
        if not filas:
            self.view.gridDatos.textoVacio = texto_vacio_reposicion()
            self.view.Mostrar([])
            return
        self.view.gridDatos.textoVacio = self.view.textoVacioStock
        self.view.Mostrar(filas)

    @inicializar_y_capturar_excepciones
    def onClickExcel(self, *args, **kwargs):
        if self._viendo_reposicion:
            self.onClickExcelReposicion()
            return
        archivo = GuardarArchivo(filter="*.XLSX", directory="excel/",
                                 filename="stock")
        if not archivo:
            return

        stocks = stock.stock_de_todos(controlados=False)
        libro = xlsxwriter.Workbook(str(archivo))
        try:
            hoja = libro.add_worksheet()
            for col, (titulo, ancho) in enumerate(zip(COLUMNAS_EXCEL,
                                                      ANCHOS_EXCEL)):
                hoja.write(0, col, titulo)
                hoja.set_column(col, col, ancho)

            fila = 1
            articulos = list(Articulo.select().order_by(Articulo.nombre))
            for n, a in enumerate(articulos, 1):
                # La barra de progreso no se ve mientras exporta una lista
                # corta, pero con 5.000 productos el 'no responde' es real.
                if n % 200 == 0:
                    QApplication.processEvents()
                cantidad = stocks.get(a.idarticulo, stock.CERO)
                hoja.write(fila, 0, a.idarticulo)
                hoja.write(fila, 1, a.nombre)
                hoja.write(fila, 2, a.unidad_id)
                hoja.write(fila, 3, float(cantidad))
                hoja.write(fila, 4, float(a.stockminimo or 0))
                hoja.write(fila, 5, estado_de(a, cantidad))
                fila += 1
        finally:
            libro.close()

        AbrirArchivo(str(archivo))

    @inicializar_y_capturar_excepciones
    def onClickExcelReposicion(self, *args, **kwargs):
        """Exporta la lista de compras: lo que falta, con cuanto falta.

        Exporta lo mismo que muestra VerReposicion y en el mismo orden, no
        la grilla visible: si el Excel y la pantalla tuvieran contenidos
        distintos, el que concilia con el archivo no tendria por que
        sospechar nada.
        """
        archivo = GuardarArchivo(filter="*.XLSX", directory="excel/",
                                 filename="reposicion")
        if not archivo:
            return

        libro = xlsxwriter.Workbook(str(archivo))
        try:
            hoja = libro.add_worksheet()
            for col, (titulo, ancho) in enumerate(zip(COLUMNAS_REPOSICION,
                                                      ANCHOS_REPOSICION)):
                hoja.write(0, col, titulo)
                hoja.set_column(col, col, ancho)

            fila = 1
            for n, f in enumerate(stock.faltantes(), 1):
                if n % 200 == 0:
                    QApplication.processEvents()
                a = f["articulo"]
                hoja.write(fila, 0, a.idarticulo)
                hoja.write(fila, 1, a.nombre)
                hoja.write(fila, 2, a.unidad_id)
                hoja.write(fila, 3, float(f["stock"]))
                hoja.write(fila, 4, float(f["minimo"]))
                hoja.write(fila, 5, float(f["faltante"]))
                fila += 1
        finally:
            libro.close()

        AbrirArchivo(str(archivo))


class ReposicionController(StockController):
    """La lista de compras, directo desde el menu.

    Es el Stock con la vista de reposicion ya aplicada: existe para que el
    menu tenga una entrada propia ("Reposición") que el buscador encuentre.
    Sin esto, la reposicion seria solo un boton adentro de Stock y buscar
    "rep" en el lateral no daria nada.
    """

    def __init__(self):
        super(ReposicionController, self).__init__()
        self.VerReposicion()


class AjustesStockController(ControladorBase):
    """Contar y corregir el stock de un producto.

    Es un controlador y no un boton en la vista porque tiene reglas que
    aplicar: la observacion es obligatoria y la cantidad no puede ser cero. Si
    estuvieran en la vista, el boton de Grabar estaria guardando movimientos
    sin explicacion, que es justo lo que hace impossible entender un faltante
    despues.
    """

    def __init__(self, producto_id=None, producto_observacion=None):
        super(AjustesStockController, self).__init__()
        self.view = AjustesStockView()
        self.conectarWidgets()
        if producto_id:
            self.CargaProducto(producto_id, producto_observacion)

    def conectarWidgets(self):
        self.view.btnCerrar.clicked.connect(self.view.Cerrar)
        self.view.btnGrabar.clicked.connect(self.Grabar)
        self.view.txtCantidad.textChanged.connect(self.previsualiza)
        self.view.txtProducto.textChanged.connect(self.alCambiarProducto)

    def alCambiarProducto(self, *args, **kwargs):
        """Si el operador escribe un codigo a mano, el stock actual y el
        nombre se recalculan. Si no, el formulario muestra el stock de otro
        producto y el ajuste se guarda sobre el que se creia."""
        texto = self.view.txtProducto.text().strip()
        if not texto.isdigit():
            return
        articulo = Articulo.get_or_none(Articulo.idarticulo == int(texto))
        if articulo is not None:
            self.view.lblNombre.setText(articulo.nombre or "")
            self.view.txtStockActual.setText(str(stock.stock_de(articulo)))
        self.previsualiza()

    def CargaProducto(self, idarticulo, nombre=None):
        articulo = Articulo.get_or_none(Articulo.idarticulo == idarticulo)
        if articulo is None:
            return
        self.view.txtProducto.setText(str(idarticulo))
        self.view.lblNombre.setText(nombre or articulo.nombre or "")
        actual = stock.stock_de(articulo)
        self.view.txtStockActual.setText(str(actual))
        self.previsualiza()

    def previsualiza(self, *args, **kwargs):
        """Muestra cuanto va a quedar, antes de grabar.

        Un ajuste es un numero que se suma o se resta a otro, y de cabeza es
        dificil saber si el signo quedo bien. Verlo evita el ajuste al reves.
        """
        actual = self._stock_actual()
        cantidad = self._cantidad()
        if cantidad is None:
            self.view.lblResultado.setText("")
            return
        self.view.lblResultado.setText(
            "El stock quedaría en {}".format(actual + cantidad))

    def _stock_actual(self):
        texto = self.view.txtStockActual.text().strip()
        try:
            from decimal import Decimal
            return Decimal(texto or 0)
        except Exception:
            return stock.CERO

    def _cantidad(self):
        texto = self.view.txtCantidad.text().strip()
        if not texto:
            return None
        try:
            from decimal import Decimal, InvalidOperation
            return Decimal(texto)
        except (InvalidOperation, ValueError):
            return None

    @inicializar_y_capturar_excepciones
    def Grabar(self, *args, **kwargs):
        idarticulo = self.view.txtProducto.text().strip()
        if not idarticulo.isdigit():
            Ventanas.showAlert("Stock", "Elegí un producto")
            return

        articulo = Articulo.get_or_none(Articulo.idarticulo == int(idarticulo))
        if articulo is None:
            Ventanas.showAlert("Stock", "El producto no existe")
            return
        if not stock.controla(articulo):
            Ventanas.showAlert(
                "Stock",
                "«{}» no tiene el control de stock activado.\n\n"
                "Activalo en Productos si querés que sus ventas lo "
                "descuenten.".format(articulo.nombre))
            return

        cantidad = self._cantidad()
        if cantidad is None:
            Ventanas.showAlert("Stock", "La cantidad tiene que ser un número")
            return
        if cantidad == 0:
            Ventanas.showAlert("Stock", "La cantidad no puede ser cero")
            return

        # Sin observacion no se puede arreglar despues. Un movimiento que
        # dice "ajuste" y nada mas no dice si fue un conteo, una rotura o una
        # carga mal hecha, y el siguiente que vea el faltante no tiene por
        # donde empezar.
        observacion = self.view.txtObservacion.text().strip()
        if not observacion:
            Ventanas.showAlert(
                "Stock",
                "Contá por qué se ajusta.\n\nSin eso, un faltante más "
                "adelante no tiene explicación.")
            return

        movimiento = stock.registra_ajuste(articulo.idarticulo, cantidad,
                                          observacion=observacion)
        if movimiento is None:
            Ventanas.showAlert("Stock", "No se pudo grabar el ajuste")
            return

        Ventanas.showAlert(
            "Stock",
            "«{}» quedó en {}".format(articulo.nombre,
                                      stock.stock_de(articulo.idarticulo)))
        self.view.Cerrar()


class ConteoStockController(ControladorBase):
    """El conteo ciclico de un producto: cuanto hay contra cuanto dice.

    Es un controlador y no un campo mas del ajuste porque la cuenta va al
    reves: aca el operador dice CUANTO HAY y la diferencia la pone el
    sistema. En el ajuste dice cuanto ENTRA O SALE. Si estuvieran en el
    mismo formulario, un contado escrito donde va un delta deja el stock
    en cualquier numero sin que nada avise.
    """

    def __init__(self, producto_id=None):
        super(ConteoStockController, self).__init__()
        self.view = ConteoStockView()
        self.conectarWidgets()
        if producto_id:
            self.CargaProducto(producto_id)

    def conectarWidgets(self):
        self.view.btnCerrar.clicked.connect(self.view.Cerrar)
        self.view.btnGrabar.clicked.connect(self.Grabar)
        self.view.txtContado.textChanged.connect(self.previsualiza)
        self.view.txtProducto.textChanged.connect(self.alCambiarProducto)

    def alCambiarProducto(self, *args, **kwargs):
        """Igual que en el ajuste: si el codigo se escribe a mano, el
        esperado y el nombre se recalculan. Si no, se cuenta un producto
        contra el esperado de otro."""
        texto = self.view.txtProducto.text().strip()
        if not texto.isdigit():
            return
        articulo = Articulo.get_or_none(Articulo.idarticulo == int(texto))
        if articulo is not None:
            self.view.lblNombre.setText(articulo.nombre or "")
            self.view.txtEsperado.setText(str(stock.stock_de(articulo)))
        self.previsualiza()

    def CargaProducto(self, idarticulo, nombre=None):
        articulo = Articulo.get_or_none(Articulo.idarticulo == idarticulo)
        if articulo is None:
            return
        self.view.txtProducto.setText(str(idarticulo))
        self.view.lblNombre.setText(nombre or articulo.nombre or "")
        self.view.txtEsperado.setText(str(stock.stock_de(articulo)))
        self.previsualiza()

    def _esperado(self):
        texto = self.view.txtEsperado.text().strip()
        try:
            from decimal import Decimal
            return Decimal(texto or 0)
        except Exception:
            return stock.CERO

    def _contado(self):
        texto = self.view.txtContado.text().strip()
        if not texto:
            return None
        try:
            from decimal import Decimal, InvalidOperation
            return Decimal(texto)
        except (InvalidOperation, ValueError):
            return None

    def previsualiza(self, *args, **kwargs):
        """Muestra la diferencia antes de grabar, en palabras.

        Un numero con signo solo lo lee el que lo escribio: "sobran 3" se
        entiende sin pensar, "-3" hay que interpretarlo.
        """
        contado = self._contado()
        if contado is None:
            self.view.lblDiferencia.setText("")
            return
        self.view.lblDiferencia.setText(
            texto_diferencia(diferencia_conteo(self._esperado(), contado)))

    @inicializar_y_capturar_excepciones
    def Grabar(self, *args, **kwargs):
        idarticulo = self.view.txtProducto.text().strip()
        if not idarticulo.isdigit():
            Ventanas.showAlert("Stock", "Elegí un producto")
            return

        articulo = Articulo.get_or_none(Articulo.idarticulo == int(idarticulo))
        if articulo is None:
            Ventanas.showAlert("Stock", "El producto no existe")
            return
        if not stock.controla(articulo):
            Ventanas.showAlert(
                "Stock",
                "«{}» no tiene el control de stock activado.\n\n"
                "Activalo en Productos si querés contarlo.".format(
                    articulo.nombre))
            return

        contado = self._contado()
        if contado is None:
            Ventanas.showAlert(
                "Stock", "Lo contado tiene que ser un número")
            return
        if contado < 0:
            Ventanas.showAlert(
                "Stock", "Lo contado no puede ser negativo")
            return

        esperado = stock.stock_de(articulo)
        diferencia = diferencia_conteo(esperado, contado)
        if diferencia == 0:
            # Sin diferencia no hay nada que escribir: un movimiento en cero
            # no lo deja escribir `registra_ajuste` igual, pero el operador
            # tiene que saber que el conteo quedo registrado como correcto y
            # no que se perdio.
            Ventanas.showAlert(
                "Stock",
                "«{}» está bien: lo contado es lo que dice el "
                "sistema.".format(articulo.nombre))
            self.view.Cerrar()
            return

        observacion = observacion_conteo(
            esperado, contado, self.view.txtObservacion.text())
        movimiento = stock.registra_ajuste(articulo.idarticulo, diferencia,
                                           observacion=observacion)
        if movimiento is None:
            Ventanas.showAlert("Stock", "No se pudo grabar el conteo")
            return

        Ventanas.showAlert(
            "Stock",
            "«{}» quedó en {}".format(articulo.nombre,
                                      stock.stock_de(articulo.idarticulo)))
        self.view.Cerrar()


class MovimientosStockController(ControladorBase):
    """De donde sale cada numero de stock.

    Esta pantalla no agrega informacion: es la que permite entender un
    faltante. Sin ella, "faltan 3" no tiene respuesta, y la unica forma de
    averiguarlo es reconstruir a mano lo que paso mirando facturas una por
    una.
    """

    def __init__(self, producto_id=None):
        super(MovimientosStockController, self).__init__()
        self.view = MovimientosStockView()
        self.conectarWidgets()
        if producto_id:
            self.CargaProducto(producto_id)
        else:
            self.Buscar()

    def conectarWidgets(self):
        self.view.btnCerrar.clicked.connect(self.view.Cerrar)
        self.view.btnBuscarProducto.clicked.connect(self.BuscarProducto)
        self.view.btnExcel.clicked.connect(self.onClickExcel)
        self.view.txtProducto.textChanged.connect(self.Buscar)

    def CargaProducto(self, idarticulo, nombre=None):
        """Producto elegido, por el buscador o escribiendo el codigo.

        Los dos argumentos los manda `_buscar_producto` (vistas/Stock.py). El
        nombre es opcional porque desde el buscador se lo pasa y desde
        `__init__` se lo pasa `CargaProducto(idarticulo)` solo, y un metodo que
        acepta uno solo revienta con TypeError cuando se aprieta F2.
        """
        articulo = Articulo.get_or_none(Articulo.idarticulo == idarticulo)
        self.view.txtProducto.setText(str(idarticulo))
        self.view.lblNombreProducto.setText(
            str(nombre) if nombre else (articulo.nombre if articulo else ""))
        self.Buscar()

    def BuscarProducto(self, *args, **kwargs):
        self.view.F2Producto(self.CargaProducto)

    @inicializar_y_capturar_excepciones
    def Buscar(self, *args, **kwargs):
        desde = self.view.desdeFecha.date().toPyDate()
        hasta = self.view.hastaFecha.date().toPyDate()
        producto = self.view.txtProducto.text().strip()

        consulta = MovStock.select().where(
            MovStock.fecha.between(desde, hasta))
        if producto.isdigit():
            consulta = consulta.where(
                MovStock.idarticulo == int(producto))
        consulta = consulta.order_by(MovStock.fecha.desc(),
                                     MovStock.idmovstock.desc())

        filas = []
        for m in consulta:
            filas.append([
                m.fecha, m.idarticulo_id,
                self._nombre(m.idarticulo_id),
                m.origen, str(m.cantidad),
                _comprobante_de(m),
                m.observacion,
                "Si" if m.anula_id else "",
            ])
        self.view.Mostrar(filas)

    def _nombre(self, idarticulo):
        articulo = Articulo.get_or_none(Articulo.idarticulo == idarticulo)
        return articulo.nombre if articulo else ""

    @inicializar_y_capturar_excepciones
    def onClickExcel(self, *args, **kwargs):
        archivo = GuardarArchivo(filter="*.XLSX", directory="excel/",
                                 filename="movimientos de stock")
        if not archivo:
            return

        libro = xlsxwriter.Workbook(str(archivo))
        try:
            hoja = libro.add_worksheet()
            titulos = ("Fecha", "Codigo", "Producto", "Origen", "Cantidad",
                       "Comprobante", "Observacion", "Anulado")
            for col, titulo in enumerate(titulos):
                hoja.write(0, col, titulo)
                hoja.set_column(col, col, 14 if col < 4 else 26)

            fila = 1
            for m in self._consulta():
                hoja.write(fila, 0, str(m.fecha))
                hoja.write(fila, 1, m.idarticulo_id)
                hoja.write(fila, 2, self._nombre(m.idarticulo_id))
                hoja.write(fila, 3, m.origen)
                hoja.write(fila, 4, float(m.cantidad))
                hoja.write(fila, 5, _comprobante_de(m))
                hoja.write(fila, 6, m.observacion)
                hoja.write(fila, 7, "Si" if m.anula_id else "")
                fila += 1
        finally:
            libro.close()

        AbrirArchivo(str(archivo))

    def _consulta(self):
        """La misma consulta que arma la grilla, para el Excel.

        Va en un metodo y no se reescribe: si el Excel y la pantalla tuvieran
        filtros distintos, el archivo exportado seria de otro periodo que el
        que se ve, y el que lo usa para conciliar no tendria por que sospechar
        nada.
        """
        desde = self.view.desdeFecha.date().toPyDate()
        hasta = self.view.hastaFecha.date().toPyDate()
        producto = self.view.txtProducto.text().strip()
        consulta = MovStock.select().where(
            MovStock.fecha.between(desde, hasta))
        if producto.isdigit():
            consulta = consulta.where(MovStock.idarticulo == int(producto))
        return consulta.order_by(MovStock.fecha.desc(),
                                 MovStock.idmovstock.desc())
