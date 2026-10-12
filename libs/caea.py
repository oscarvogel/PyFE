# coding=utf-8
"""El estado del CAEA: vigencia, pendientes de rendir y el aviso de arranque.

Que hay aca y que no
--------------------
La cuenta (que CAEA esta vigente, si sirve para emitir hoy, que
comprobantes siguen sin rendir) y el texto del aviso. No hay Qt: el
arranque lo llama y muestra lo que esto devuelve, que es lo que hace que
se pueda probar sin ventana.

Optativo por empresa
---------------------
El modulo CAEA es opt-in: `activo()` mira `ParamSist.CAEA_ACTIVO`, que va
en la base y por lo tanto viaja con la empresa. Apagado (el default), no
hay avisos ni pantallas: el menu pregunta si habilitarlo antes de abrir.
La columna `cabfact.caea` existe igual pero no se escribe nunca, igual
que cualquier columna de un modulo que no se usa.

Que es "pendiente de rendir"
----------------------------
Un comprobante fiscal (no proforma) sin CAE y sin CAEA atado. Sin CAE
porque el autorizado ya esta; sin CAEA porque el rendido lo ata. Lo que
queda son los emitidos sin autorizacion, que son justamente los que
salieron con CAEA (o los que hay que mirar igual).
"""

from datetime import date

from modelos.Cabfact import Cabfact
from modelos.ParametrosSistema import ParamSist

# Dias antes del vencimiento en que se avisa. El CAEA es quincenal: avisar
# con 3 dias da tiempo a pedir el de la quincena que viene sin correr.
DIAS_AVISO_VENCIMIENTO = 3


def activo():
    """Esta empresa usa CAEA."""
    try:
        return (ParamSist.ObtenerParametro("CAEA_ACTIVO") or "").strip().upper() == "S"
    except Exception:
        return False


def habilitar():
    """Opt-in: a partir de aca la empresa usa CAEA."""
    ParamSist.GuardarParametro("CAEA_ACTIVO", "S")


def vigencia():
    """El CAEA guardado como vigente, o None si nunca se pidio uno."""
    try:
        numero = (ParamSist.ObtenerParametro("CAEA_VIGENTE") or "").strip()
    except Exception:
        return None
    if not numero:
        return None
    try:
        desde = ParamSist.ObtenerParametro("CAEA_DESDE")
        hasta = ParamSist.ObtenerParametro("CAEA_HASTA")
        tope = ParamSist.ObtenerParametro("CAEA_TOPE")
    except Exception:
        return None
    return {"numero": numero, "desde": desde or "", "hasta": hasta or "",
            "tope": tope or ""}


def _fecha(texto):
    """'20261001' a date, o None si no es una fecha."""
    from datetime import datetime

    try:
        return datetime.strptime(str(texto or "").strip(), "%Y%m%d").date()
    except (ValueError, TypeError):
        return None


def vigente_para_emitir(hoy=None):
    """(numero, hasta) usables para emitir hoy, o None.

    Activo, con CAEA guardado y hoy dentro de la vigencia. Sin esto,
    ofrecer CAEA seria ofrecer un numero vencido que ARCA rechaza igual,
    con el agravante de que el operador ya decidio facturar con el.
    """
    if not activo():
        return None
    vigente = vigencia()
    if not vigente:
        return None
    hoy = hoy or date.today()
    desde = _fecha(vigente.get("desde"))
    hasta = _fecha(vigente.get("hasta"))
    if desde is None or hasta is None:
        return None
    if not (desde <= hoy <= hasta):
        return None
    return vigente["numero"], vigente["hasta"]


def estado_vigencia(vigente, hoy=None):
    """En que esta el CAEA: sin_pedir, vigente, por_vencer o vencido.

    `vigente` es lo que devuelve `vigencia()` (o None) y `hoy` la fecha,
    que va por parametro para poder probar los bordes sin esperarlos.
    """
    hoy = hoy or date.today()
    if not vigente:
        return "sin_pedir", None
    hasta = _fecha(vigente.get("hasta"))
    if hasta is None:
        # Guardado a mano o version vieja: sin fecha no se puede decir si
        # vence, asi que se lo trata como vigente sin pronostico.
        return "vigente", None
    dias = (hasta - hoy).days
    if dias < 0:
        return "vencido", dias
    if dias <= DIAS_AVISO_VENCIMIENTO:
        return "por_vencer", dias
    return "vigente", dias


def pendientes():
    """Los comprobantes posiblemente pendientes de rendir.

    Fiscales sin CAE y sin CAEA atado, los mas nuevos primero. El operador
    decide cuales fueron con CAEA: esta lista es de candidatos, no una
    condena. Al rendir, el comprobante ata su CAEA y sale de la lista.
    """
    try:
        consulta = (Cabfact.select()
                    .where((Cabfact.tipocomp != 92)
                           & (Cabfact.cae == "")
                           & (Cabfact.caea == ""))
                    .order_by(Cabfact.fecha.desc(),
                              Cabfact.idcabfact.desc()))
        return list(consulta)
    except Exception:
        return []


def aviso(hoy=None):
    """El texto para el arranque, o None si no hay nada que decir.

    Nunca levanta: si la base no responde, el arranque sigue. Un aviso que
    impide abrir la app es peor que no avisar.
    """
    try:
        if not activo():
            return None
        vigente = vigencia()
        estado, dias = estado_vigencia(vigente, hoy or date.today())
        lineas = []
        if estado == "sin_pedir":
            cuenta = len(pendientes())
            if not cuenta:
                return None
            lineas.append(
                "Esta empresa usa CAEA pero no hay ninguno vigente.")
        elif estado == "por_vencer":
            lineas.append(
                "El CAEA {} vence el {}: pedí el de la quincena que "
                "viene.".format(vigente["numero"], vigente["hasta"]))
        elif estado == "vencido":
            lineas.append(
                "El CAEA {} venció el {}.".format(vigente["numero"],
                                                  vigente["hasta"]))
        cuenta = len(pendientes())
        if cuenta:
            tope = (vigente or {}).get("tope") or ""
            lineas.append(
                "{} comprobante(s) posiblemente pendientes de rendir{}.".format(
                    cuenta,
                    " (tope {})".format(tope) if tope else ""))
        if not lineas:
            return None
        lineas.append("ARCA/AFIP → Obtiene CAEA y Rinde CAEA individual.")
        return "\n\n".join(lineas)
    except Exception:
        return None
