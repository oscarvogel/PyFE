# coding=utf-8
"""Tests de los libros fiscales: lo que se exporta tiene que cerrar.

Que se prueba y que no
-----------------------
La clasificacion por alicuota (nada se pierde en silencio), el codigo de
alicuota de AFIP (10.5 no es 10) y el resumen por grupo (valores, no
formatos). Los Excel se generan de verdad contra la base en memoria y se
leen con openpyxl: un libro que no abre o no suma es el que el contador
rechaza.

Por que 10.5 es el caso que importa
-----------------------------------
`int(10.5)` es 10 y la tabla de AFIP no tiene 10: la forma anterior de
resolver el codigo reventaba con KeyError justo en la alicuota mas comun.
El codigo se compara por valor y la tasa que no esta tabulada avisa con
el numero en el mensaje.
"""

import os
import sys
from datetime import date
from decimal import Decimal

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if RAIZ not in sys.path:
    sys.path.insert(0, RAIZ)


@pytest.fixture
def qt():
    from PyQt5.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


@pytest.fixture
def base():
    """Base en memoria. Ver tests/ayuda_stock.py."""
    from ayuda_stock import base_memoria

    with base_memoria() as memoria:
        yield memoria


@pytest.fixture
def sin_modales(monkeypatch):
    """Los avisos son modales y en un test bloquearian: se capturan."""
    avisos = []
    monkeypatch.setattr(
        "libs.Ventanas.showAlert",
        lambda titulo, mensaje, *a, **k: avisos.append((titulo, mensaje)))
    monkeypatch.setattr("libs.Ventanas.showConfirmation",
                        lambda *a, **k: True)
    return avisos


# -- Codigo de alicuota ----------------------------------------------------------

def test_codigo_alicuota_compara_por_valor():
    from controladores.RG3685Compras import codigo_alicuota

    assert codigo_alicuota(21) == "0005"
    assert codigo_alicuota(Decimal("10.5")) == "0004"
    assert codigo_alicuota(10.5) == "0004"
    assert codigo_alicuota("10.5") == "0004"
    assert codigo_alicuota(Decimal("2.5")) == "0009"
    assert codigo_alicuota(27) == "0006"
    assert codigo_alicuota(0) == "0003"


def test_codigo_alicuota_avisa_con_el_numero():
    from controladores.RG3685Compras import codigo_alicuota

    with pytest.raises(ValueError, match="13"):
        codigo_alicuota(13)
    with pytest.raises(ValueError):
        codigo_alicuota("muchas")


# -- IVA Compras: nada se pierde ---------------------------------------------------

def test_clasifica_netos_separa_y_no_pierde():
    """Las tasas sin columna propia van a otras, no al vacio."""
    from controladores.IVACompras import clasifica_netos

    class _Det(object):
        def __init__(self, iva, neto):
            self.iva = iva
            self.neto = neto

    neto21, neto105, neto27, otras, monotributo = clasifica_netos([
        _Det(21, 100), _Det(Decimal("10.5"), 200), _Det(27, 300),
        _Det(Decimal("2.5"), 40), _Det(5, 50),
    ])

    assert (neto21, neto105, neto27) == (100, 200, 300)
    assert otras == 90
    assert monotributo == 0


def test_clasifica_netos_marca_monotributo_solo_en_c():
    from controladores.IVACompras import clasifica_netos

    class _Det(object):
        def __init__(self, iva, neto):
            self.iva = iva
            self.neto = neto

    assert clasifica_netos([_Det(0, 70)], es_monotributo=True)[4] == 70
    assert clasifica_netos([_Det(0, 70)], es_monotributo=False)[3] == 70


# -- RG 3685 Compras de verdad ------------------------------------------------------

def _compra_prov(periodo, numero="000100000001", ivas=(Decimal("10.5"),)):
    """Una factura de proveedor con esos ivas, en ese periodo."""
    from modelos.CabFacProv import CabFactProv
    from modelos.DetFactProv import DetFactProv

    cab = CabFactProv.create(
        fecha=date(2026, 1, 5), fechaem=date(2026, 1, 5), idproveedor=1,
        tipocomp=6, numero=numero, periodo=periodo, neto=100, iva=10.5)
    for iva in ivas:
        DetFactProv.create(
            idpcabecera=cab.idpcabfact, idctrocosto=1, iva=iva, neto=100,
            detalle="merca", cantidad=1)
    return cab


def _rg_compras(qt, monkeypatch, tmp_path, periodo):
    from controladores.RG3685Compras import RG3685ComprasController

    controller = RG3685ComprasController()
    controller.view.periodo.cPeriodo = periodo
    rutas = [str(tmp_path / "cbte.txt"), str(tmp_path / "alic.txt")]
    monkeypatch.setattr("controladores.RG3685Compras.GuardarArchivo",
                        lambda *a, **k: rutas.pop(0))
    return controller, tmp_path / "cbte.txt", tmp_path / "alic.txt"


def test_rg_compras_con_10_5_no_revienta(qt, base, sin_modales, monkeypatch,
                                         tmp_path):
    """El caso que rompia: `int(10.5)` es 10 y la tabla no tiene 10."""
    periodo = "202601"
    _compra_prov(periodo)
    controller, cbte, alic = _rg_compras(qt, monkeypatch, tmp_path,
                                         periodo)

    controller.Procesar()

    assert "0004" in alic.read_text(), \
        "la alicuota 10.5 tiene que salir como 0004"
    controller.view.Cerrar()


def test_rg_compras_avisa_la_tasa_rara_y_no_genera(qt, base, sin_modales,
                                                  monkeypatch, tmp_path):
    """Un CITI a medias es peor que no generarlo: AFIP lo rechaza entero."""
    periodo = "202601"
    _compra_prov(periodo, ivas=(Decimal("13"),))
    controller, cbte, alic = _rg_compras(qt, monkeypatch, tmp_path,
                                         periodo)

    controller.Procesar()

    assert not cbte.exists() and not alic.exists()
    assert any("13" in mensaje for _t, mensaje in sin_modales)
    controller.view.Cerrar()


def test_rg_compras_cancelar_no_revienta(qt, base, monkeypatch, tmp_path):
    """Cancelar el dialogo de archivo no es un error: no pasa nada."""
    from controladores.RG3685Compras import RG3685ComprasController

    controller = RG3685ComprasController()
    monkeypatch.setattr("controladores.RG3685Compras.GuardarArchivo",
                        lambda *a, **k: None)

    controller.Procesar()  # antes: TypeError en open(None)

    controller.view.Cerrar()


# -- Informe por grupo: valores, no formatos ----------------------------------------

def test_informe_por_grupo_escribe_el_resumen(qt, base, monkeypatch,
                                              tmp_path, sin_modales):
    """El resumen sumaba el DGR como formato de celda y pisaba la fila en
    RI: el Excel salia con el resumen roto o vacio."""
    from openpyxl import load_workbook

    from modelos.Articulos import Articulo
    from modelos.Cabfact import Cabfact
    from modelos.Detfact import Detfact

    cab = Cabfact.create(
        tipocomp=6, cliente=1, fecha=date(2026, 1, 5), numero="0001-00000001",
        nombre="CONSUMIDOR FINAL", domicilio="S/N",
        neto=100, iva=21, total=121, tipoiva=1, cajero=1, formapago=1,
        cuotapago=1)
    Detfact.create(
        idcabfact=cab.idcabfact, idarticulo=1, cantidad=2, unidad="UN",
        costo=40, precio=50, tipoiva="01", montoiva=21, montodgr=3,
        montomuni=0, descuento=0)

    from controladores.InformeVentasPorGrupo import (
        InformeVentasPorGrupoController)

    controller = InformeVentasPorGrupoController()
    controller.view.textDesdeFecha.setFecha(date(2026, 1, 1))
    controller.view.textHastaFecha.setFecha(date(2026, 1, 31))
    # Forzar responsable inscripto: el bug estaba en esa rama (el DGR iba
    # como formato de celda y la fila se pisaba). La maquina de desarrollo
    # es monotributo y por defecto ejercita la otra.
    monkeypatch.setattr("controladores.InformeVentasPorGrupo.LeerIni",
                        lambda *a, **k: 1)
    archivo = str(tmp_path / "grupos.xlsx")
    monkeypatch.setattr(
        "controladores.InformeVentasPorGrupo.GuardarArchivo",
        lambda *a, **k: archivo)
    monkeypatch.setattr("controladores.InformeVentasPorGrupo.AbrirArchivo",
                        lambda *a, **k: True)

    controller.onClickExcel(mostrar=False)

    libro = load_workbook(archivo, data_only=False)
    hoja = libro.active
    textos = " ".join(
        str(celda.value) for fila in hoja.iter_rows() for celda in fila)
    assert "VARIOS" in textos
    # 100 de mercaderia + 21 de IVA + 3 de DGR: con el bug, el 3 iba como
    # formato de celda y el resumen decia 121 (o reventaba).
    assert "124" in textos
    controller.view.Cerrar()
