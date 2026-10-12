# coding=utf-8
from peewee import IntegerField, CharField

from libs.ComboBox import Combo
from libs.Validaciones import Validaciones
from modelos.ModeloBase import ModeloBase, BitBooleanField
from vistas.Busqueda import UiBusqueda

CODIGO_RECIBO = 42
FORMA_PAGO = {
    'Contado':1,
    'Cta Cte':2
}

# Notas de credito y de debito, por codigo de ARCA. Son las unicas que
# llevan comprobante asociado: una factura comun con fila en `cpbterel`
# es un dato falso que despues aparece donde no tiene que estar.
NOTAS_CREDITO = (3, 8, 13)
NOTAS_DEBITO = (2, 7, 12)
COMPROBANTES_CON_ASOCIADO = NOTAS_CREDITO + NOTAS_DEBITO


def lleva_asociado(codigo):
    """True si el comprobante es NC/ND y necesita comprobante asociado.

    Se decide por CODIGO y no por el texto del combo: `str.find('credito')`
    devuelve -1 (truthy) cuando no encuentra, asi que preguntar por texto
    daba True para las facturas comunes y les guardaba asociado igual. Y
    '0' (falsy) solo si 'credito' estuviera en la posicion 0, que no pasa
    nunca. Con codigo no hay ambiguedad.
    """
    try:
        return int(codigo) in COMPROBANTES_CON_ASOCIADO
    except (TypeError, ValueError):
        return False

class TipoComprobante(ModeloBase):
    codigo = IntegerField(primary_key=True, column_name='codigo')
    nombre = CharField(max_length=30)
    abreviatura = CharField(max_length=3, column_name='abr')
    lado = CharField(max_length=1, default='')
    exporta = BitBooleanField(default=0)
    ultcomp = IntegerField(default=0)
    letra = CharField(max_length=1, default='')

    class Meta:
        table_name = "tip_comp"

    def SiguienteNumero(self, tipocomp=0):
        tipo = self.get_by_id(tipocomp)
        retorno = tipo.ultcomp + 1
        tipo.ultcomp = retorno
        tipo.save()
        return retorno

class ComboTipoComp(Combo):

    valores = None
    def __init__(self, *args, **kwargs):
        Combo.__init__(self, *args, **kwargs)
        if kwargs['tiporesp'] == 6:
            self.valores = {
                11:'Factura C',
                12:'Nota de debito C',
                13:'Nota de credito C',
                211: 'Factura de Crédito Electrónica MiPyMEs (FCE) C',
            }
            self.CargaDatosValores(self.valores)
        else:
            self.valores = {
                1: 'Factura A',
                2: 'Nota de debito A',
                3: 'Nota de credito A',
                201: 'Factura de Credito Electronica MiPyMEs(FCE) A',
                6: 'Factura B',
                7: 'Nota de debito B',
                8: 'Nota de credito B',
                206: 'Factura de Credito Electronica MiPyMEs(FCE) B',
            }
            self.CargaDatosValores(self.valores)

class Busqueda(UiBusqueda):
    modelo = TipoComprobante #modelo sobre la que se realiza la busqueda
    cOrden = "nombre" #orden de busqueda
    limite = 100 #maximo registros a mostrar
    campos = ["codigo", "nombre"] #campos a mostrar
    campoBusqueda = TipoComprobante.nombre #campo sobre el cual realizar la busqueda
    campoRetorno = TipoComprobante.codigo #campo del cual obtiene el dato para retornar el codigo/valor
    campoRetornoDetalle = TipoComprobante.nombre #campo que retorna el detalle


class Valida(Validaciones):
    modelo = TipoComprobante
    cOrden = TipoComprobante.nombre
    campoRetorno = TipoComprobante.codigo
    campoNombre = TipoComprobante.nombre
    campos = ['codigo', 'nombre']
    largo = 2

    def valida(self):
        if not self.text():
            return

        self.setText(str(self.text()).zfill(self.largo))
        codigo = str(self.text())

        data = None
        try:
            data = self.modelo.select().where(TipoComprobante.codigo == codigo).get()
            if data:
                self.valido = True
                from libs.tema import marcar_estado
                marcar_estado(self, "ok")
                self.cursor = data
                if self.widgetNombre:
                    self.widgetNombre.setText(data.nombre.strip())
            else:
                self.valido = False
                from libs.tema import marcar_estado
                marcar_estado(self, "error")
                #Ventanas.showAlert("Error", "Codigo no encontrado en el sistema")
        except TipoComprobante.DoesNotExist:
            from libs.tema import marcar_estado
            marcar_estado(self, "error")
        return data

class ComboTipoIngreso(Combo):

    def __init__(self, *args, **kwargs):
        Combo.__init__(self, *args, **kwargs)
        self.CargaDatosValores(data={'D': 'Debe', 'H': 'Haber'})
