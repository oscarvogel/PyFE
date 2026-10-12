# coding=utf-8
"""Importacion de articulos desde el Excel del proveedor.

Que hay aca y que no
--------------------
Aca esta toda la importacion menos la pantalla: leer el Excel, calcular el
precio, resolver los catalogos (grupo, unidad) y escribir el articulo. No
importa Qt ni PyQt5, y eso es a proposito: la parte que decide si un costo de
10142 con ganancia 1.4 tiene que dejar un precio de 14198.80 se puede probar
sin QApplication, que es la unica forma de saber que anda.

La pantalla esta en `vistas/ImportarArticulos.py` y no hace mas que juntar los
datos que se piden aca.

El formato del archivo
----------------------
El archivo trae estos titulos, en cualquier orden, con espacios de mas y con
acentos o sin ellos:

    CODIGO DE BARRA | NOMBRE1 | Nombre2 | Nombre3 | Nombre4 |
    GRUPO | PROVEEDOR | COSTO | GANANCIA | IVA | MINIMO

`NOMBRE1..NOMBRE4` son partes de un mismo nombre, no cuatro nombres: el
proveedor exporta el nombre partido en columnas y hay que volver a pegarlo.

`MINIMO` es opcional: si la fila trae un numero, ese es el stock minimo del
articulo; si viene vacia o no hay columna, vale el "Stock minimo" de la
pantalla. Un minimo en 0 no es un faltante ("no pediste nada"), asi que una
planilla sin la columna deja el catalogo igual que antes.

Por que GANANCIA es un multiplicador
------------------------------------
Porque es como vienen las listas de precios: si el costo es 10142 y la
ganancia 1.4, el precio al publico es 14198.80. Es un factor, no un
porcentaje. No es una regla que se pueda deducir del archivo: esta escrita aca
y en el dialogo porque es una decision del operador, y cambiarla tiene que ser
cambiar una linea.

Por que el IVA 0 del archivo no es "exento"
-------------------------------------------
El 0 de la columna IVA no significa alicuota cero. Significa "no me digas vos,
dejame el que eligio el operador": un Excel de proveedor con la columna IVA en
cero en todas las filas no esta opinando sobre el impuesto, esta esperando que
lo carguen. Si se tomara como exento, el resultado seria un catalogo entero con
el impuesto equivocado y nadie se enteraria hasta ver la factura.

Por que se actualiza lo que ya existe
-------------------------------------
Una lista de precios se recarga, no se duplica. Si el articulo ya esta, se le
cambian costo, precio y proveedor y se cuenta como actualizado. Buscar por
codigo de barra es lo primero: es el unico identificador que el proveedor y el
sistema comparten de verdad. Cuando no hay codigo se cae al nombre normalizado,
porque un nombre escrito de otra forma es el mismo producto.

Y si no cambio nada, no se escribe: una recarga de la misma lista tiene que
decir "400 ya estaban igual", no "400 actualizados", o el operador deja de
mirar el resumen.
"""

import os
import unicodedata
from decimal import Decimal, InvalidOperation

from openpyxl import load_workbook

from libs.ganancia import precio_desde_incre1
from modelos.Articulos import Articulo
from modelos.Grupos import Grupo
from modelos.ModeloBase import _a_bit
from modelos.Proveedores import Proveedor
from modelos.Tipoiva import Tipoiva
from modelos.Unidades import Unidad

# Un articulo sin codigo de barras no se puede cobrar con lector. Para eso esta
# el prefijo en el codigo que se genera: que se vea que es interno y que nadie
# lo escanee en el mostrador pensando que es el EAN del producto.
PREFIJO_CODBARRA_INTERNO = "INT"


class ErrorImportacion(Exception):
    """El archivo no se puede importar. El mensaje va para el operador."""


class FilaInvalida(Exception):
    """Una fila del Excel no tiene lo minimo para ser un articulo."""

    def __init__(self, motivo, numero=None):
        self.numero = numero
        self.motivo = motivo
        super().__init__(motivo)


class Resultado:
    """Que paso con la importacion. Lo lee el resumen de la pantalla."""

    def __init__(self):
        self.creados = []
        self.actualizados = []
        self.sin_cambios = []
        self.filas_con_error = []       # [(numero de fila, motivo), ...]
        self.grupos_creados = []
        # Los proveedores que aparecen en el archivo, en el orden en que se
        # leyeron. Antes no se llevaba cuenta: la columna PROVEEDOR se leia y se
        # tiraba, y todos los articulos quedaban con el del desplegable.
        self.proveedores_usados = []
        # Nombres de proveedor del archivo que NO estaban en la base y por lo
        # tanto se importaron con el proveedor por defecto.
        self.proveedores_no_encontrados = []
        # Nombres que se repiten dentro del mismo archivo. Ver
        # `_nombres_repetidos`.
        self.nombres_repetidos = []
        # (nombre, [numeros de fila]) de los de arriba.
        self.detalle_repetidos = []
        # Solo los usa `previsualiza`.
        self.filas = []
        self.escala_ganancia = ""
        self.total_previsualizado = 0
        self.total_filas = 0

    def _sumar_proveedor(self, nombre):
        if nombre and nombre not in self.proveedores_usados:
            self.proveedores_usados.append(nombre)

    @property
    def total_leidas(self):
        return (len(self.creados) + len(self.actualizados)
                + len(self.sin_cambios) + len(self.filas_con_error))

    @property
    def total_importados(self):
        return len(self.creados) + len(self.actualizados)

    def resumen(self):
        """El texto del aviso final."""
        partes = [
            "Se importaron {} articulos: {} nuevos y {} actualizados.".format(
                self.total_importados, len(self.creados), len(self.actualizados)),
        ]
        if self.sin_cambios:
            partes.append("{} ya estaban igual y quedaron como estaban.".format(
                len(self.sin_cambios)))
        if self.grupos_creados:
            partes.append("Grupos creados: {}.".format(
                ", ".join(self.grupos_creados)))
        if len(self.proveedores_usados) > 1:
            partes.append("Proveedores del archivo: {}.".format(
                ", ".join(self.proveedores_usados)))
        if self.proveedores_no_encontrados:
            partes.append(
                "ATENCION: {} proveedor(es) del archivo no estaban cargados y "
                "sus articulos entraron con el proveedor elegido: {}.".format(
                    len(self.proveedores_no_encontrados),
                    ", ".join(self.proveedores_no_encontrados)))
        if self.nombres_repetidos:
            detalle = "; ".join(
                "{} (filas {})".format(nombre, ", ".join(str(n) for n in filas))
                for nombre, filas in self.detalle_repetidos[:5])
            partes.append(
                "{} nombre(s) se repiten en el archivo y no hay codigo de "
                "barras para distinguirlos, asi que el ultimo costo pisa al "
                "anterior: {}. Abri la planilla y mira si son el mismo "
                "producto.".format(len(self.nombres_repetidos), detalle))
        if self.filas_con_error:
            partes.append("{} filas no se importaron (la primera: fila {}, {}).".format(
                len(self.filas_con_error),
                self.filas_con_error[0][0], self.filas_con_error[0][1]))
        return " ".join(partes)


# -- Lectura del Excel -------------------------------------------------------

def _texto(valor):
    """El valor de una celda como texto limpio, o '' si no hay nada."""
    if valor is None:
        return ""
    return str(valor).strip()


def _normaliza_texto(texto):
    """Sin acentos, en mayusculas y con espacios colapsados.

    Sirve para comparar dos cosas que alguien escribe distinto: "Suplementos" y
    "SUPLEMENTOS" son el mismo grupo, y un nombre de producto con un espacio de
    mas es el mismo producto.
    """
    texto = unicodedata.normalize("NFKD", str(texto or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.upper().split())


def _normaliza_titulo(titulo):
    """'  Nombre2 ' -> 'nombre2'. Para comparar cabeceras sin sorpresas."""
    return _normaliza_texto(titulo).lower()


def _numero(valor, campo):
    """El numero de la celda como Decimal, o None si la celda esta vacia.

    Lo separatir de miles importa y es peligroso por partida doble. En un Excel
    en configuracion regional argentina "10.142" son diez mil ciento cuarenta y
    dos, y `Decimal("10.142")` son diez con mil y cuatro centesimas: el costo
    entra mil veces mas chico y el precio sale con tres ceros de mas. Nadie lo
    va a notar hasta que la factura no cierra.

    La regla es por columna y no general, porque "1.400" es un costo de mil
    cuatrocientos en COSTO y una ganancia de mil cuatrocientos en GANANCIA, y
    las dos cosas tienen que salir bien:

    * COSTO: el punto con exactamente tres digitos despues es de miles. Un
      costo con tres decimales no existe en una lista de precios.
    * GANANCIA: el punto es decimal siempre. "1.4" es una ganancia de 1.4 y
      "1,4" tambien.
    """
    if valor is None:
        return None

    # Una celda numerica de Excel no tiene separador: no hay nada que
    # adivinar y pasar por el camino de texto solo agrega chances de errar.
    if isinstance(valor, (int, float, Decimal)):
        return Decimal(str(valor))

    texto = _texto(valor)
    if not texto:
        return None

    texto = texto.replace(" ", "")
    if "," in texto and "." in texto:
        # El separador decimal es el ULTIMO. En "1.234,56" es la coma; en
        # "1,234.56" es el punto.
        if texto.rfind(",") > texto.rfind("."):
            texto = texto.replace(".", "").replace(",", ".")
        else:
            texto = texto.replace(",", "")
    elif "," in texto:
        texto = texto.replace(",", ".")
    elif "." in texto and campo == "COSTO":
        entero, _, decimal = texto.partition(".")
        if len(decimal) == 3 and entero.lstrip("-").isdigit() and decimal.isdigit():
            texto = entero + decimal      # "10.142" -> 10142

    try:
        return Decimal(texto)
    except (InvalidOperation, ValueError):
        raise FilaInvalida("{} no es un numero: {!r}".format(campo, _texto(valor)))


def _nombre_de_fila(partes):
    """Pega las partes del nombre en una sola cadena.

    'WHEY CUTTER', 'PROTE+QUEMADOR', 'VANILLA'
        -> 'WHEY CUTTER PROTE+QUEMADOR VANILLA'

    Las partes vacias se ignoran y los espacios se colapsan, para que un
    nombre partido con un espacio de mas al final no termine con doble espacio
    ni en el catalogo ni en el ticket.
    """
    return " ".join(" ".join(p for p in (_texto(x) for x in partes) if p).split())


def _cabeceras(hoja):
    """Lee la fila de titulos: devuelve ({titulo normalizado: indice}, filas)."""
    filas = hoja.iter_rows(values_only=True)
    try:
        primera = next(filas)
    except StopIteration:
        raise ErrorImportacion("El archivo esta vacio.")

    mapa = {}
    for indice, titulo in enumerate(primera):
        clave = _normaliza_titulo(titulo)
        if clave and clave not in mapa:
            mapa[clave] = indice
    return mapa, filas


def _columna(mapa, *titulos):
    """El indice de la primera cabecera que exista, o None."""
    for titulo in titulos:
        clave = _normaliza_titulo(titulo)
        if clave in mapa:
            return mapa[clave]
    return None


def leer_filas(archivo):
    """Devuelve [(numero de fila, datos)] del Excel, sin tocar la base.

    El numero de fila es el de Excel (arranca en 2, porque la 1 son los
    titulos) y es el que se muestra en el error: si algo no entra, el operador
    tiene que poder abrir el archivo y buscar esa fila.

    Las filas totalmente vacias se descartan. Un Excel exportado con formato
    de mas arrastra decenas de filas en blanco al final, y sin este filtro el
    resumen contaria articulos que no existen.
    """
    if not archivo or not os.path.exists(archivo):
        raise ErrorImportacion("No se encuentra el archivo '{}'.".format(archivo))

    try:
        libro = load_workbook(archivo, data_only=True, read_only=True)
    except Exception as error:
        raise ErrorImportacion("No se pudo abrir el archivo: {}".format(error))

    try:
        hoja = libro[libro.sheetnames[0]]
        mapa, filas = _cabeceras(hoja)

        # Las columnas se resuelven UNA vez. Buscarlas por cada fila hacia que
        # leer 400 renglones sea 400 veces mas lento por nada.
        col_codigo = _columna(mapa, "CODIGO DE BARRA")
        col_nombre = _columna(mapa, "NOMBRE1")
        col_grupo = _columna(mapa, "GRUPO")
        col_costo = _columna(mapa, "COSTO")
        col_ganancia = _columna(mapa, "GANANCIA")
        col_proveedor = _columna(mapa, "PROVEEDOR")
        col_iva = _columna(mapa, "IVA")
        col_minimo = _columna(mapa, "MINIMO", "STOCK MINIMO", "STOCKMINIMO")
        cols_nombre = [col_nombre,
                       _columna(mapa, "NOMBRE2"),
                       _columna(mapa, "NOMBRE3"),
                       _columna(mapa, "NOMBRE4")]

        if col_nombre is None or col_costo is None:
            faltan = []
            if col_nombre is None:
                faltan.append("NOMBRE1")
            if col_costo is None:
                faltan.append("COSTO")
            raise ErrorImportacion(
                "El archivo no tiene las columnas {}. Revisa que la primera "
                "fila sea la de los titulos.".format(" ni ".join(faltan)))

        registros = []
        for numero, fila in enumerate(filas, start=2):

            def celda(indice):
                if indice is None or indice >= len(fila):
                    return None
                return fila[indice]

            nombre = _nombre_de_fila([celda(i) for i in cols_nombre])
            if not nombre:
                continue        # fila en blanco: no es un articulo

            try:
                registros.append({
                    "numero": numero,
                    "codbarra": _texto(celda(col_codigo)),
                    # `nombre` es CHAR(100) y `nombreticket` CHAR(30): los
                    # nombres de esta lista pasan de cien caracteres y MySQL
                    # cortaria en silencio, dejando dos productos con el
                    # nombre igual.
                    "nombre": nombre[:100],
                    "nombreticket": nombre[:30],
                    "costo": _numero(celda(col_costo), "COSTO"),
                    "ganancia": _numero(celda(col_ganancia), "GANANCIA"),
                    "grupo": _texto(celda(col_grupo)),
                    "proveedor": _texto(celda(col_proveedor)),
                    # La alicuota tal cual viene del archivo. El 0 NO se
                    # resuelve aca: significa "no lo se" y lo decide el
                    # operador (ver _iva_de_la_fila).
                    "iva": _numero(celda(col_iva), "IVA"),
                    # El minimo tal cual viene. None es "la fila no opina" y
                    # lo decide el valor de la pantalla (ver
                    # _minimo_de_la_fila). Un texto que no es numero no se
                    # resuelve aca: la fila se lleva el error con su numero.
                    "minimo": _numero(celda(col_minimo), "MINIMO"),
                })
            except FilaInvalida as error:
                # Un numero ilegible no tira toda la carga: la fila se lleva el
                # error y el operador lo ve en el resumen con su numero.
                registros.append({
                    "numero": numero, "error": error.motivo,
                    "codbarra": "", "nombre": nombre[:100],
                    "nombreticket": nombre[:30],
                    "costo": None, "ganancia": None, "grupo": "", "proveedor": "",
                    "iva": None, "minimo": None,
                })

        if not registros:
            raise ErrorImportacion("El archivo no tiene filas de datos.")
        return registros
    finally:
        libro.close()


# -- Calculo del precio ------------------------------------------------------

# El margen guardado (`articulos.incre1`) es DECIMAL(12,2), asi que a dos
# decimales. Los cuatro decimales del precio los aplica `libs/ganancia.py`,
# que es donde vive la cuenta ahora.
DOS_DECIMALES = Decimal("0.01")
UNO = Decimal("1")
CIEN = Decimal("100")

# Hasta donde un valor de la columna GANANCIA se lee como multiplicador. Por
# arriba se lee como porcentaje. Ver `_porcentaje_de_ganancia`.
GANANCIA_MULTIPLICADOR_MAXIMO = Decimal("5")


def _porcentaje_de_ganancia(ganancia):
    """El margen en PORCENTAJE, venga la ganancia como venga.

    Y aqui esta el bug que aparecio con la planilla de BOTZ: la columna
    GANANCIA no significa lo mismo en todos los proveedores. Medido sobre las
    dos planillas reales:

        ANYWAY: GANANCIA = 1.5  -> es MULTIPLICADOR  -> 50%
        BOTZ:   GANANCIA = 30   -> es PORCENTAJE     -> 30%

    Leerlas las dos como multiplicador daba (30 - 1) x 100 = 2900% y un costo
    de 4700 se iba a 141.000 en vez de 6.110.

    El corte va en 5 porque es donde las dos lecturas dejan de confundirse:
    un multiplicador de 5 es un markup del 400%, que no existe en una lista de
    precios, mientras que un porcentaje de 30 es lo mas comun que hay.

    `incre1` es DECIMAL(12,2), asi que el margen se redondea a dos decimales.
    El precio sale DESPUES de ese redondeo (ver `calcula_precio`), y por eso
    los dos numeros nunca se contradicen.
    """
    valor = Decimal(str(ganancia))
    if valor > GANANCIA_MULTIPLICADOR_MAXIMO:
        return valor.quantize(DOS_DECIMALES)
    return ((valor - UNO) * CIEN).quantize(DOS_DECIMALES)


def escala_ganancia(registros):
    """Como hay que leer la columna GANANCIA de esta planilla.

    Devuelve "porcentaje", "multiplicador" o "mixta". Es lo que la vista previa
    muestra para que el operador vea COMO se leyo su archivo antes de que se
    escriba nada.

    Se decide por la fila que mas margen da, que es la que delata el problema:
    si el archivo es todo multiplicador, el maximo da menos de 5 y no hay nada
    que avisar.
    """
    valores = [Decimal(str(r["ganancia"])) for r in registros
               if r.get("ganancia") is not None
               and Decimal(str(r["ganancia"] or 0)) > 0]
    if not valores:
        return "multiplicador"

    if all(v > GANANCIA_MULTIPLICADOR_MAXIMO for v in valores):
        return "porcentaje"
    if any(v > GANANCIA_MULTIPLICADOR_MAXIMO for v in valores):
        return "mixta"
    return "multiplicador"


def calcula_precio(costo, ganancia):
    """El precio al publico, a partir del MULTIPLICADOR del archivo.

    `ganancia` es el multiplicador (1.5), no un porcentaje: es lo que trae la
    columna GANANCIA de la planilla. La cuenta va por el porcentaje para que el
    precio guardado sea siempre el que sale del margen guardado. Con 1.5 da
    exactamente lo de siempre, 10142 x 1.5 = 15213; con un multiplicador de mas
    de dos decimales el margen se redondea y el precio sigue al margen
    redondeado, no al original.

    Redondear a 4 decimales porque `preciopub` es DECIMAL(12,4): con mas, el
    numero entra y MySQL lo guarda truncado, y el operador ve un precio
    distinto del que se calculo.
    """
    if costo is None:
        raise FilaInvalida("no tiene costo")
    if ganancia is None:
        raise FilaInvalida("no tiene ganancia")

    return precio_desde_incre1(costo, _porcentaje_de_ganancia(ganancia))


# -- Catalogos ---------------------------------------------------------------

def _impuesto_por_defecto():
    """El impuesto que se pone a un grupo nuevo.

    Sin percepcion es el default del modelo (`Grupo.impuesto` default=1) y lo
    que el ABM de grupos usa cuando no se toca el campo. Inventario sin
    percepcion es el caso normal de un producto de reventa, y el grupo se
    corrige despues en la pantalla de Grupos si hace falta.
    """
    return 1


def _resolver_grupo(nombre, cache, creados):
    """El id del grupo, creandolo si hace falta.

    Se busca por nombre normalizado porque el archivo puede traer
    "Suplementos" y la base tener "SUPLEMENTOS": son el mismo grupo, y crear
    un segundo dejaria el catalogo partido en dos.

    El `cache` evita volver a recorrer la tabla por cada fila: los grupos de
    una lista de precios son pocos y se repiten en todas las filas.

    `creados` recibe el nombre de cada grupo nuevo. No es un detalle para el
    resumen: el operador tiene que saber que la pantalla le creo un grupo,
    porque un grupo que se creo solo es un grupo que nadie reviso y que
    despues aparece en un reporte de ventas con un nombre que nadie eligio.
    """
    nombre = (nombre or "").strip() or "SIN GRUPO"
    clave = _normaliza_texto(nombre)
    if clave in cache:
        return cache[clave]

    for grupo in Grupo.select():
        if _normaliza_texto(grupo.nombre) == clave:
            cache[clave] = grupo.idgrupo
            return grupo.idgrupo

    grupo = Grupo.create(nombre=nombre[:30], impuesto=_impuesto_por_defecto())
    cache[clave] = grupo.idgrupo
    if grupo.nombre not in creados:
        creados.append(grupo.nombre)
    return grupo.idgrupo


def filas_sin_ganancia(registros):
    """Cuantas filas van a depender de la ganancia por defecto del operador.

    Vive aca y no en la pantalla a proposito: es la misma disciplina del resto
    del modulo, que no importa Qt para que estas cuentas se puedan probar sin
    QApplication.

    Solo cuenta filas que todavia son importables. Una fila con un dato
    ilegible va a fallar por ese motivo y no por la ganancia, y contarla aca
    seria mentir sobre la causa del error que el operador va a ver despues.
    """
    return [r for r in registros
            if not r.get("error")
            and (r.get("ganancia") is None
                 or Decimal(str(r.get("ganancia") or 0)) <= 0)]


def _nombres_repetidos(registros):
    """Los nombres que aparecen mas de una vez en el mismo archivo.

    Esto no lo invento: salio de la planilla de BOTZ, donde `6308` aparece dos
    veces y no hay codigo de barras en ninguna fila.

    Sin codigo, dos filas con el mismo nombre son el MISMO articulo para
    `_busca_existente`, asi que la segunda actualiza al que la primera creo.
    El resultado no es un error visible: el articulo existe, el costo esta
    bien, y lo que paso es que el costo de una fila se piso con el de otra.
    Peor: en la reimportacion la segunda vuelta actualiza otra vez, y el
    operador tiene que importar hasta que deja de cambiar.
    """
    vistas = {}
    repetidos = []
    for registro in registros:
        nombre = (registro.get("nombre") or "").strip()
        if not nombre:
            continue
        clave = _normaliza_texto(nombre)
        if clave in vistas and nombre not in repetidos:
            repetidos.append(nombre)
        vistas[clave] = True
    return repetidos


def detalle_repetidos(registros, repetidos):
    """(nombre, [numeros de fila]) de los nombres que se repiten.

    Va aparte de `_nombres_repetidos` porque el operador no puede corregir una
    planilla con "6308 aparece dos veces": necesita el numero de fila para abrir
    el Excel y ver las dos. En la de BOTZ, 6308 esta en las filas 59 y 60, con
    costos 29.070 y 2.000, que no son el mismo producto.
    """
    if not repetidos:
        return []
    por_nombre = {}
    for registro in registros:
        nombre = (registro.get("nombre") or "").strip()
        if nombre in repetidos:
            por_nombre.setdefault(nombre, []).append(registro["numero"])
    return [(nombre, por_nombre[nombre]) for nombre in repetidos]


def _codigos_de_iva():
    """(alicuota -> codigo) del catalogo de tipos de IVA, en una sola consulta.

    El archivo trae la alicuota (21, 10.5) y la base guarda el codigo ('01',
    '02'). El 0 NO se mapea: ver `_iva_de_la_fila`.

    Se arma una vez y no por fila: son tres filas de tabla y la lista tiene
    cientos de renglones.
    """
    codigos = {}
    for tipo in Tipoiva.select():
        codigos[Decimal(str(tipo.iva))] = tipo.codigo
    return codigos


def _iva_de_la_fila(iva_fila, iva_dialogo, codigos_iva):
    """El tipo de IVA que le corresponde a este renglon.

    Tres casos, y el tercero es el que decide:

    1. La fila trae una alicuota que esta en el catalogo: se usa esa. Una
       lista de precios con productos al 21 y al 10.5 mezclados respeta la
       diferencia, que es justo para lo que sirve leer la columna.
    2. La fila trae 0 o no trae columna IVA: se usa el del operador. El 0 en
       estas planillas no es "exento", es "no lo se": ningun proveedor escribe
       0 queriendo decir no gravado, lo escribe porque la columna se genero
       sola. Y el catalogo tiene un '50' CONCEP. NO GRAVADOS con alicuota 0,
       asi que confundirlos produciria artículos sin impuesto en una lista de
       mercaderia.
    3. La fila trae una alicuota que NO esta en el catalogo: la fila no entra.
       Adivinar un IVA produce una factura con el impuesto equivocado, y eso
       no se ve hasta que hay que cobrar. Es el mismo criterio que ya se usa
       con el COSTO ilegible.
    """
    if iva_fila is None:
        return iva_dialogo

    alicuota = Decimal(str(iva_fila))
    if alicuota <= 0:
        return iva_dialogo

    codigo = codigos_iva.get(alicuota)
    if codigo is None:
        raise FilaInvalida(
            "el IVA {} del archivo no esta en el catalogo de tipos de IVA"
            .format(alicuota))
    return codigo


def _minimo_de_la_fila(minimo_fila, minimo_dialogo):
    """El stock minimo que le corresponde a este renglon.

    Dos casos, como el IVA pero sin catalogo de por medio:

    1. La fila trae un numero: se usa ese. Una planilla con minimos por
       producto respeta la diferencia, que es justo para lo que sirve leer
       la columna.
    2. La fila viene vacia o no hay columna MINIMO: vale el "Stock minimo"
       de la pantalla. Igual que con el IVA en 0, una celda vacia es "no lo
       se", no "este producto no lleva minimo": escribir 0 ahi sacaria al
       articulo de la reposicion sin que nadie lo haya pedido.

    Un minimo negativo es un error de la fila, como un costo negativo: no
    hay stock minimo que sea menos que nada.
    """
    if minimo_fila is None:
        return minimo_dialogo
    if minimo_fila < 0:
        raise FilaInvalida(
            "el mínimo {} es negativo".format(minimo_fila))
    return minimo_fila


def _resolver_unidad(codigo):
    """La unidad elegida, o 'UN' si esa unidad no existe en la base.

    Un 'UN' en vez de un error: la unidad casi siempre es UN en una lista de
    precios, y frenar toda la carga porque el codigo de la unidad no este
    cargado es una perdida de tiempo para todos.
    """
    codigo = (codigo or "").strip() or "UN"
    existe = Unidad.get_or_none(Unidad.unidad == codigo)
    return existe.unidad if existe else "UN"


# -- Proveedores -------------------------------------------------------------

def _indice_de_proveedores():
    """(nombre normalizado -> id) de los proveedores ya cargados.

    Se arma una vez, como el indice de articulos: recorrer la tabla por cada
    fila de una planilla de 700 renglones es la diferencia entre importar en un
    segundo y en media hora.
    """
    indice = {}
    for proveedor in Proveedor.select():
        indice.setdefault(_normaliza_texto(proveedor.nombre), proveedor.idproveedor)
    return indice


def _resolver_proveedor(nombre_fila, indice, proveedor_por_defecto):
    """(id, nombre) del proveedor que le toca a esta fila.

    La columna PROVEEDOR del archivo manda, y se busca entre los proveedores
    que YA estan cargados, normalizando el nombre: "Nordeste", "NORDESTE " y
    "NOR DESTE" son el mismo. Asi una planilla que mezcla proveedores entra
    con el proveedor de cada fila en vez de con el que se eligio en el
    desplegable para toda la carga.

    NO se crea un proveedor que no exista, a proposito: el nombre viene en
    texto libre de un archivo de otro programa y "NORDESTE S.R.L." al lado de
    un "NORDESTE" ya cargado crearia dos proveedores para el mismo. Cuando el
    nombre no esta, la fila usa el proveedor por defecto y se anota en
    `Resultado.proveedores_no_encontrados`, para que el operador sepa que el
    archivo ine por un proveedor que no quedo registrado.
    """
    nombre = (nombre_fila or "").strip()
    if not nombre:
        return proveedor_por_defecto, ""

    idproveedor = indice.get(_normaliza_texto(nombre))
    if idproveedor is not None:
        return idproveedor, nombre
    return proveedor_por_defecto, nombre


# -- Importacion -------------------------------------------------------------

def _indice_de_existentes():
    """(codigo -> id, nombre normalizado -> id) de lo que ya esta cargado.

    Se arma una vez. Buscar con una consulta por fila es la diferencia entre
    importar 400 articulos en un segundo y en media hora.
    """
    por_codigo = {}
    por_nombre = {}
    for articulo in Articulo.select():
        if articulo.codbarra:
            por_codigo.setdefault(articulo.codbarra, articulo.idarticulo)
        por_nombre.setdefault(_normaliza_texto(articulo.nombre), articulo.idarticulo)
    return por_codigo, por_nombre


def _busca_existente(registro, por_codigo, por_nombre):
    """El id del articulo que este renglon actualiza, o None si es nuevo.

    El codigo manda: si el renglon trae un codigo que NO esta en la base, es un
    producto nuevo aunque se parezca en el nombre a uno viejo con codigo. Un
    codigo de barras no se reasigna solo, y pisar por nombre un articulo que ya
    se cobra con lector es peor que duplicar.
    """
    codigo = registro.get("codbarra")
    if codigo:
        return por_codigo.get(codigo)

    return por_nombre.get(_normaliza_texto(registro["nombre"]))


def _genera_codbarra(nombre, existentes):
    """Un codigo interno para un articulo que vino sin codigo de barras.

    Sale del nombre, que es lo unico estable que hay, y si ya esta ocupado se
    le agrega un numero. El prefijo lo delata como interno.
    """
    base = "{}{}".format(
        PREFIJO_CODBARRA_INTERNO,
        "".join(c for c in _texto(nombre).upper() if c.isalnum())[:18])
    codigo = base or PREFIJO_CODBARRA_INTERNO
    sufijo = 1
    while codigo in existentes:
        sufijo += 1
        codigo = "{}-{}".format(base, sufijo)
    existentes.add(codigo)
    return codigo


def _mismo_que_ya_esta(guardado, campos):
    """True si escribir estos campos no cambiaria nada.

    `guardado` es el renglon del articulo YA EN LA BASE, leido con
    `.dicts()`. No es un objeto `Articulo` y esa diferencia es todo el punto:

    Cuando se lee un modelo con peewee, los campos que son claves foraneas
    devuelven el OBJETO relacionado, no el numero: `articulo.grupo` es un
    `<Grupo: 2>`, `articulo.tipoiva` es un `<Tipoiva: 01>`. Comparar eso con
    el `2` o el `"01"` que uno tiene en la mano dice siempre "cambio", y el
    resultado es que una recarga de la misma lista de precios reporta
    "400 actualizados" y no toca nada. Con `.dicts()` llegan los escalares
    crudos y la comparacion es la que uno cree que esta haciendo.

    Los bits van por `_a_bit`: MySQL devuelve un BIT(1) como b'\\x01', que
    nunca es igual a True con `==`.
    """
    for campo, valor in campos.items():
        if campo == "codbarra":
            continue        # el codigo se genera, no se compara

        actual = guardado.get(campo)

        if campo == "controlastock":
            if _a_bit(actual) != _a_bit(valor):
                return False
        elif campo in ("grupo", "provppal"):
            if int(actual or 0) != int(valor or 0):
                return False
        elif isinstance(actual, Decimal) or isinstance(valor, Decimal):
            try:
                if Decimal(str(actual)) != Decimal(str(valor)):
                    return False
            except (InvalidOperation, TypeError):
                return False
        else:
            if str(actual if actual is not None else "") != str(
                    valor if valor is not None else ""):
                return False
    return True


def importa(archivo, proveedor_id, tipoiva, unidad="UN",
            ganancia_defecto=None, concepto="1", controlastock=True,
            stockminimo=0):
    """Importa el Excel y devuelve un `Resultado`.

    Los parametros son los que se piden en la pantalla:

    * `proveedor_id`: de que proveedor es la lista. Es el que se usa para las
      filas que NO traen proveedor, y para las que traen uno que no esta
      cargado. Cuando la columna PROVEEDOR del archivo trae un nombre que si
      esta en la base, manda esa fila: antes se leia la columna y se tiraba, y
      una planilla con varios proveedores terminaba con todos sus articulos
      atribuidos al que se habia elegido en el desplegable.
    * `tipoiva`: el IVA de respaldo. El de cada renglon sale de la columna IVA
      del archivo cuando trae una alicuota que esta en el catalogo; el 0 (o la
      columna entera ausente) usa este. Ver `_iva_de_la_fila`.
    * `ganancia_defecto`: el PORCENTAJE de ganancia para los renglones que no
      traen una. 30 es 30%, no el multiplicador 1.3: es lo mismo que el campo
      "Ganancia %" del ABM de artículos, y que sean el mismo numero en los dos
      lugares es lo que evita tener que pensar en dos escalas.
      Los que traen ganancia usan la del renglon, convertida a porcentaje: un
      1.5 de la planilla se guarda como 50. Una lista con 1.4 y 1.5 mezclados
      respeta la diferencia, y ademas queda escrito en cada artículo.
    * `unidad`: la unidad de medida de los articulos importados.
    * `controlastock`: si participan del control de stock. Por defecto si: es
      una lista de precios de mercaderia, no un catalogo de servicios.

    `proveedor_id` no tiene default a proposito. Si faltara, los articulos
    quedarian con el proveedor 1, que en una base recien sembrada es "SIN
    PROVEEDOR", y eso es un dato falso que nadie va a corregir.
    """
    if proveedor_id is None:
        raise ErrorImportacion("No se eligio proveedor.")

    registros = leer_filas(archivo)

    resultado = Resultado()
    try:
        stockminimo = Decimal(str(stockminimo or 0))
    except (InvalidOperation, ValueError, TypeError):
        stockminimo = Decimal(0)

    por_codigo, por_nombre = _indice_de_existentes()
    existentes = set(por_codigo)
    cache_grupos = {}
    indice_proveedores = _indice_de_proveedores()
    codigo_unidad = _resolver_unidad(unidad)
    iva_dialogo = str(tipoiva).zfill(2)
    codigos_iva = _codigos_de_iva()
    resultado.nombres_repetidos = _nombres_repetidos(registros)
    resultado.detalle_repetidos = detalle_repetidos(registros,
                                                     resultado.nombres_repetidos)

    for registro in registros:
        numero = registro["numero"]
        try:
            if registro.get("error"):
                raise FilaInvalida(registro["error"], numero)

            nombre = registro["nombre"].strip()
            if not nombre:
                raise FilaInvalida("el nombre quedo vacio", numero)

            costo = registro["costo"]
            if costo is None:
                raise FilaInvalida("no tiene COSTO", numero)
            if costo < 0:
                raise FilaInvalida(
                    "el costo {} es negativo".format(costo), numero)

            ganancia = registro["ganancia"]
            if ganancia is None or ganancia <= 0:
                if ganancia_defecto is None:
                    raise FilaInvalida(
                        "no tiene GANANCIA y no se eligio una por defecto", numero)
                # `ganancia_defecto` ya viene como PORCENTAJE (30 = 30%), no
                # como el multiplicador del archivo. Ver el parametro.
                margen = Decimal(str(ganancia_defecto))
            else:
                margen = _porcentaje_de_ganancia(ganancia)

            iva = _iva_de_la_fila(registro.get("iva"), iva_dialogo, codigos_iva)

            # El minimo sale de la fila, no del valor de la pantalla. Igual
            # que el proveedor y que el IVA: si la planilla trae MINIMO, cada
            # articulo lleva el suyo y el campo de la pantalla queda como
            # respaldo para las filas que vienen vacias.
            minimo = _minimo_de_la_fila(registro.get("minimo"), stockminimo)

            # El proveedor sale de la fila, no del desplegable. Antes se leia
            # la columna PROVEEDOR y se descartaba, y TODOS los articulos
            # quedaban con el proveedor elegido para toda la carga. Con una
            # planilla que mezcla proveedores eso es un catalogo mal atribuido
            # entero.
            prov_fila, nombre_proveedor = _resolver_proveedor(
                registro.get("proveedor"), indice_proveedores, proveedor_id)
            if nombre_proveedor:
                resultado._sumar_proveedor(nombre_proveedor)
                if _normaliza_texto(nombre_proveedor) not in indice_proveedores:
                    if nombre_proveedor not in resultado.proveedores_no_encontrados:
                        resultado.proveedores_no_encontrados.append(nombre_proveedor)

            campos = {
                "nombre": nombre,
                "nombreticket": registro["nombreticket"],
                "costo": costo,
                "preciopub": precio_desde_incre1(costo, margen),
                "incre1": margen,
                "grupo": _resolver_grupo(registro["grupo"], cache_grupos,
                                         resultado.grupos_creados),
                "provppal": prov_fila,
                "tipoiva": iva,
                "unidad": codigo_unidad,
                "concepto": str(concepto),
                "codbarra": registro["codbarra"],
                "controlastock": controlastock,
                "stockminimo": minimo,
            }

            id_articulo = _busca_existente(registro, por_codigo, por_nombre)

            codigo = campos["codbarra"]
            if not codigo and id_articulo is not None:
                # La fila NO trae codigo pero el articulo YA TIENE UNO: se
                # conserva el que hay.
                #
                # Sin esto, una planilla que manda la columna CODIGO DE BARRA
                # vacia (toda la de BOTZ) BORRABA el EAN de los articulos que
                # ya estaban cargados con lector: quedaban con codbarra = '' y
                # dejaban de poder cobrarse escaneando. Perder el EAN es peor
                # que no generarlo.
                codigo = (Articulo.select()
                          .where(Articulo.idarticulo == id_articulo)
                          .dicts().get() or {}).get("codbarra") or ""
                campos["codbarra"] = codigo
            elif not codigo:
                # Fila nueva sin codigo: se le genera uno interno. SOLO en la
                # rama de alta: antes el codigo se generaba siempre, antes de
                # saber si la fila actualizaba o creaba. Con dos filas del
                # mismo nombre en el mismo archivo (que sin codigo de barras
                # son el MISMO producto), la primera creaba `INTIGUALUNO` y la
                # segunda se comia el `INTIGUALUNO-2` para nada.
                codigo = _genera_codbarra(nombre, existentes)
                campos["codbarra"] = codigo

            if id_articulo is None:
                nuevo = Articulo.create(**campos)
                # El id REAL, no `setdefault(clave, None)`: se guardaba None
                # como si el codigo estuviera libre, y `setdefault` no vuelve
                # a poner nada porque la clave ya existe.
                #
                # Por que rompia la reimportacion: una fila SIN codigo genera
                # un codigo interno que se agrega a `existentes`. En la vuelta
                # siguiente ese codigo ya esta ahi, asi que el generador le
                # clava un sufijo y produce OTRO codigo. Como el nombre se
                # busca bien y el articulo se encuentra, la fila lo actualiza y
                # le cambia el codigo. Cada vuelta actualizaba uno mas, y el
                # operador tenia que importar hasta que dejaba de cambiar: "me
                # toque importarla varias veces con errores en el medio".
                por_codigo[codigo] = nuevo.idarticulo
                por_nombre[_normaliza_texto(nombre)] = nuevo.idarticulo
                resultado.creados.append(nombre)
            else:
                # Se relee con .dicts() a proposito: un Articulo tiene los
                # grupos, el proveedor y el IVA como OBJETOS relacionados y la
                # comparacion de "cambio" no podria hacerse. Ver
                # _mismo_que_ya_esta.
                guardado = Articulo.select().where(
                    Articulo.idarticulo == id_articulo).dicts().get()

                if guardado is not None and _mismo_que_ya_esta(guardado, campos):
                    resultado.sin_cambios.append(nombre)
                else:
                    existente = Articulo.get_by_id(id_articulo)
                    for campo, valor in campos.items():
                        setattr(existente, campo, valor)
                    existente.save()
                    resultado.actualizados.append(nombre)

        except FilaInvalida as error:
            resultado.filas_con_error.append(
                (error.numero or numero, error.motivo))
        except Exception as error:
            # Una fila mala no tira las otras 399. Se guarda el motivo y se
            # sigue; el operador lo ve en el resumen con el numero de fila.
            resultado.filas_con_error.append((numero, str(error)))

    return resultado


# -- Vista previa ------------------------------------------------------------

class FilaPrevia:
    """Como va a quedar UNA fila, sin escribirla.

    Es lo que muestra la grilla de la pantalla. Tiene atributos y no un dict
    porque la grilla los lee campo por campo.
    """

    def __init__(self, numero, nombre, codbarra, proveedor, costo, margen,
                  precio, estado, motivo="", minimo=None):
        self.numero = numero
        self.nombre = nombre
        self.codbarra = codbarra
        self.proveedor = proveedor
        self.costo = costo
        self.margen = margen
        self.precio = precio
        self.estado = estado        # "nuevo" | "actualiza" | "error"
        self.motivo = motivo
        self.minimo = minimo


def previsualiza(archivo, proveedor_id, tipoiva, unidad="UN",
                 ganancia_defecto=None, concepto="1", controlastock=True,
                 stockminimo=0, limite=500):
    """Que va a pasar si se importa, SIN escribir nada.

    Por que existe: los dos errores que se encontraron con esto (el 2900% de
    una columna GANANCIA que en realidad traia porcentajes, y el proveedor del
    desplegable aplicado a una planilla de varios) son INVISIBLES en el
    resumen. El resumen dice "69 articulos importados" y los 69 tienen el
    precio mal. Ver el precio en una grilla es lo que los hace visibles.

    `limite` corta la cantidad de filas que se devuelven, no la que se
    calcula: con 15.000 filas de las que 69 tienen datos, armar 15.000
    objetos para pintar 500 seria una forma lenta de no hacer nada.
    """
    if proveedor_id is None:
        raise ErrorImportacion("No se eligio proveedor.")

    registros = leer_filas(archivo)
    resultado = Resultado()
    resultado.nombres_repetidos = _nombres_repetidos(registros)
    resultado.detalle_repetidos = detalle_repetidos(registros,
                                                     resultado.nombres_repetidos)
    resultado.escala_ganancia = escala_ganancia(registros)

    try:
        stockminimo = Decimal(str(stockminimo or 0))
    except (InvalidOperation, ValueError, TypeError):
        stockminimo = Decimal(0)

    por_codigo, por_nombre = _indice_de_existentes()
    cache_grupos = {}
    indice_proveedores = _indice_de_proveedores()
    nombres_proveedor = {p.idproveedor: p.nombre for p in Proveedor.select()}
    codigos_iva = _codigos_de_iva()
    iva_dialogo = str(tipoiva).zfill(2)
    generados = {}
    ocupados = set(por_codigo)

    filas = []
    for registro in registros:
        numero = registro["numero"]
        try:
            if registro.get("error"):
                raise FilaInvalida(registro["error"], numero)

            nombre = registro["nombre"].strip()
            if not nombre:
                raise FilaInvalida("el nombre quedo vacio", numero)

            costo = registro["costo"]
            if costo is None:
                raise FilaInvalida("no tiene COSTO", numero)
            if costo < 0:
                raise FilaInvalida(
                    "el costo {} es negativo".format(costo), numero)

            ganancia = registro["ganancia"]
            if ganancia is None or ganancia <= 0:
                if ganancia_defecto is None:
                    raise FilaInvalida(
                        "no tiene GANANCIA y no se eligio una por defecto", numero)
                margen = Decimal(str(ganancia_defecto))
            else:
                margen = _porcentaje_de_ganancia(ganancia)

            iva = _iva_de_la_fila(registro.get("iva"), iva_dialogo, codigos_iva)

            # Igual que en `importa`: la previa tiene que mostrar lo que se
            # va a escribir, minimo incluido. Si la previa usara el valor de
            # la pantalla y la importacion el de la fila, la grilla mentiria
            # justo en el dato que la hace util.
            minimo = _minimo_de_la_fila(registro.get("minimo"), stockminimo)

            prov_fila, nombre_proveedor = _resolver_proveedor(
                registro.get("proveedor"), indice_proveedores, proveedor_id)
            if nombre_proveedor:
                resultado._sumar_proveedor(nombre_proveedor)
                if _normaliza_texto(nombre_proveedor) not in indice_proveedores:
                    if nombre_proveedor not in resultado.proveedores_no_encontrados:
                        resultado.proveedores_no_encontrados.append(nombre_proveedor)

            id_articulo = _busca_existente(registro, por_codigo, por_nombre)

            codigo = registro["codbarra"]
            if not codigo:
                if id_articulo is None:
                    clave = _normaliza_texto(nombre)
                    if clave not in generados:
                        generados[clave] = _genera_codbarra(nombre, ocupados)
                        ocupados.add(generados[clave])
                    codigo = generados[clave]
                else:
                    codigo = (Articulo.select()
                              .where(Articulo.idarticulo == id_articulo)
                              .dicts().get() or {}).get("codbarra") or ""

            if len(filas) < limite:
                filas.append(FilaPrevia(
                    numero=numero,
                    nombre=nombre,
                    codbarra=codigo,
                    proveedor=nombre_proveedor
                              or nombres_proveedor.get(prov_fila, ""),
                    costo=costo,
                    margen=margen,
                    precio=precio_desde_incre1(costo, margen),
                    estado="nuevo" if id_articulo is None else "actualiza",
                    minimo=minimo,
                ))
            resultado.total_previsualizado += 1

        except FilaInvalida as error:
            resultado.filas_con_error.append(
                (error.numero or numero, error.motivo))
            if len(filas) < limite:
                filas.append(FilaPrevia(
                    numero=numero, nombre=registro.get("nombre", ""),
                    codbarra="", proveedor="", costo=None, margen=None,
                    precio=None, estado="error", motivo=error.motivo,
                    minimo=None))

    resultado.filas = filas
    resultado.total_filas = len(registros)
    return resultado