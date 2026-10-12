# coding=utf-8
"""Las fotos de los productos: donde se guardan y en que tamano.

Que hay aca y que no
--------------------
Aca esta todo lo que es archivo: la carpeta, el nombre, el resize y la
ruta que se guarda en `articulos.imagen`. No importa Qt: una foto se
copia y se achica igual con o sin ventana, y eso es lo que hace que se
pueda probar sin QApplication.

Por que rutas relativas y no blobs
----------------------------------
La base se respalda entera con cada copia: con las fotos adentro, cada
backup carga con megabytes que no son datos. Una ruta es un VARCHAR de
200 que viaja con la base, y el archivo viaja con la carpeta de datos,
que es lo que ya se respalda junto.

Por que JPEG de 800 px
----------------------
La foto se MIRA en un panel de 120 px y en un selector de 64 px: guardar
el archivo de 4 MB de la camara es guardar peso para no ver nada mas.
800 px de lado mayor alcanzan para ampliar si algun dia hace falta, y
pesan ~100 KB en vez de 4 MB.

El nombre es el id (`<idarticulo>.jpg`) y no el codigo de barras: el
codigo cambia (la importacion lo conserva o lo genera) y el id no. Si el
producto ya tenia foto, se pisa: una sola foto por producto, la ultima
que se cargo.
"""

import os

from PIL import Image

from libs.rutas import carpeta_datos

# Dentro de la carpeta de datos. No en `imagenes/`: eso es de solo lectura
# y vive donde esta el programa, que en la instalada no se puede escribir.
SUBCARPETA = os.path.join("imagenes", "articulos")

# Lado mayor en px. Ver el docstring: mas es peso, no detalle.
LADO_MAXIMO = 800


def carpeta_fotos():
    """La carpeta donde viven las fotos, creada si falta."""
    carpeta = os.path.join(carpeta_datos(), SUBCARPETA)
    os.makedirs(carpeta, exist_ok=True)
    return carpeta


def nombre_relativo(idarticulo):
    """Como queda guardado en `articulos.imagen`."""
    return os.path.join(SUBCARPETA, "{}.jpg".format(int(idarticulo)))


def ruta_absoluta(relativa):
    """La ruta en disco de una ruta guardada, o None si no hay nada."""
    if not (relativa or "").strip():
        return None
    ruta = os.path.join(carpeta_datos(), relativa)
    return ruta if os.path.isfile(ruta) else None


def ruta_de(articulo):
    """La foto de este articulo en disco, o None si no tiene o se perdio.

    Acepta el objeto o el id: los que llaman a veces tienen uno y a veces
    el otro, y obligarlos a resolverlo es un viaje a la base por llamada.
    """
    if articulo is None:
        return None
    relativa = articulo if isinstance(articulo, str) else getattr(
        articulo, "imagen", "")
    return ruta_absoluta(relativa)


def guardar(idarticulo, origen):
    """Copia y achica la foto del producto. Devuelve la ruta relativa.

    `origen` es cualquier imagen que lea Pillow (JPG, PNG, BMP, WEBP...):
    se convierte a RGB y se guarda como JPEG, porque un PNG con
    transparencia en un QLabel con fondo alternado se ve con el Damero
    detras y nadie entiende que es el fondo y que es el producto.
    """
    if not origen or not os.path.isfile(origen):
        raise ValueError(
            "No se encuentra el archivo '{}'.".format(origen))

    with Image.open(origen) as imagen:
        imagen = imagen.convert("RGB")
        imagen.thumbnail((LADO_MAXIMO, LADO_MAXIMO), Image.LANCZOS)
        destino = os.path.join(carpeta_fotos(),
                               "{}.jpg".format(int(idarticulo)))
        # `thumbnail` no agranda: una foto chica queda como esta y no se
        # pixela por agrandarla a 800.
        imagen.save(destino, "JPEG", quality=85)

    return nombre_relativo(idarticulo)


def quitar(idarticulo):
    """Borra la foto del producto, si tiene. No fallar si no hay nada."""
    ruta = ruta_absoluta(nombre_relativo(idarticulo))
    if ruta is not None:
        try:
            os.remove(ruta)
        except OSError:
            pass
