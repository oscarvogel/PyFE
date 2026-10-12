# coding=utf-8
"""Rendir un comprobante emitido con CAEA (informarlo a ARCA).

Que es rendir y por que existe esta pantalla
--------------------------------------------
Emitir con CAEA es facturar sin pedir permiso, con una autorizacion
anticipada. ARCA lo permite pero exige informar cada comprobante despues
(`FECAEARegInformativo`): el que no se informa queda como no emitido. Esta
pantalla toma un comprobante GUARDADO (el que salio cuando ARCA estaba
caido) y lo informa con el CAEA con el que se emitio.

De donde sale cada dato: todo del comprobante guardado, nada a mano. El
operador solo dice CUAL (tipo y numero) y CON QUE CAEA: los importes, el
cliente y las alicuotas son los que quedaron guardados, porque informar
otros numeros seria declarar algo distinto de lo que se cobro.
"""

from controladores.ControladorBase import ControladorBase
from controladores.FE import FEv1
from libs import Constantes, Ventanas
from libs.Utiles import (FechaMysql, LeerIni, inicializar_y_capturar_excepciones)
from libs.instalacion import cuit_emisor
from modelos.Articulos import Articulo
from modelos.Cabfact import Cabfact
from modelos.Detfact import Detfact
from vistas.RindeCAEAIndividual import RindeCAEAIndividualView

# Concepto ante ARCA. Son los mismos numeros que FEv1.PRODUCTOS/SERVICIOS/
# PRODUCTOYSERVICIOS, escritos aca para no atar la rendicion a la clase del
# servicio (en los tests va un doble).
CONCEPTO_PRODUCTOS = 1
CONCEPTO_SERVICIOS = 2
CONCEPTO_AMBOS = 3


class RindeCAEAIndividualController(ControladorBase):

    def __init__(self):
        super(RindeCAEAIndividualController, self).__init__()
        self.view = RindeCAEAIndividualView()
        self.conectarWidgets()

    def conectarWidgets(self):
        self.view.btnCerrar.clicked.connect(self.view.Cerrar)
        self.view.btnConsultar.clicked.connect(self.RindeCAEA)
        self.view.btnRendirPendientes.clicked.connect(self.RendirPendientes)
        self.view.btnUsarVigente.clicked.connect(self.UsarVigente)

    @inicializar_y_capturar_excepciones
    def UsarVigente(self, *args, **kwargs):
        """Trae al campo el CAEA guardado como vigente.

        Es lo que evita tipear 14 digitos de memoria: el numero ya esta
        guardado desde que se pidio, y tipearlo a mano es como salen los
        rendidos contra el CAEA equivocado.
        """
        from libs import caea as avisos_caea

        vigente = avisos_caea.vigencia()
        if not vigente:
            Ventanas.showAlert(
                "Rinde CAEA",
                "No hay CAEA vigente guardado.\n\n"
                "Pedilo en ARCA/AFIP → Obtiene CAEA.")
            return
        self.view.textCAEA.setText(vigente["numero"])

    @inicializar_y_capturar_excepciones
    def RindeCAEA(self, *args, **kwargs):
        try:
            tipo_cbte = int(self.view.cboTipoComp.text())
        except (TypeError, ValueError):
            tipo_cbte = 0
        pto = str(self.view.layoutFactura.lineEditPtoVta.text()).strip()
        nro = str(self.view.layoutFactura.lineEditNumero.text()).strip()
        caea = str(self.view.textCAEA.text()).strip()
        if not tipo_cbte or not pto.isdigit() or not nro.isdigit() \
                or not caea.isdigit():
            Ventanas.showAlert(
                "Rinde CAEA",
                "Tipo, punto de venta, número y CAEA tienen que ser "
                "números.")
            return

        cab = Cabfact.get_or_none(
            (Cabfact.tipocomp == tipo_cbte)
            & (Cabfact.numero == "{}-{}".format(pto.zfill(4),
                                               nro.zfill(8))))
        if cab is None:
            Ventanas.showAlert(
                "Rinde CAEA",
                "No hay un comprobante guardado con ese tipo y número.\n\n"
                "Solo se rinde lo que se emitió con CAEA y quedó guardado.")
            return

        if not self._informa(cab, caea, tipo_cbte):
            return
        # El vinculo: a partir de aca este comprobante sale de los
        # pendientes de rendir.
        cab.caea = caea
        cab.save()
        Ventanas.showAlert("Rinde CAEA", self._mensaje_informado())

    @inicializar_y_capturar_excepciones
    def RendirPendientes(self, *args, **kwargs):
        """Rinde todos los pendientes con el CAEA del campo, de una vez.

        Informa de a uno (el servicio es individual) pero con una sola
        autenticacion y sin tipear 150 numeros. Al final dice cuantos
        entraron y cuales no, con el motivo de cada uno: los que fallan
        siguen pendientes y se reintentan cuando se corrija la causa.
        """
        from libs import caea as avisos_caea

        caea = str(self.view.textCAEA.text()).strip()
        if not caea.isdigit():
            Ventanas.showAlert(
                "Rinde CAEA",
                "Escribí el CAEA con el que se emitieron.")
            return

        pendientes = avisos_caea.pendientes()
        if not pendientes:
            Ventanas.showAlert(
                "Rinde CAEA", "No hay comprobantes pendientes de rendir.")
            return

        if not Ventanas.showConfirmation(
                "Rendir pendientes",
                "Se van a informar {} comprobante(s) con el CAEA {}.\n\n"
                "¿Seguís?".format(len(pendientes), caea),
                textoOk="Rendir", textoCancelar="Cancelar"):
            return

        fe = self._conectar()
        if fe is None:
            return

        from PyQt5.QtWidgets import QApplication

        informados, fallidos = [], []
        self.view.avance.setVisible(True)
        try:
            total = len(pendientes)
            for n, cab in enumerate(pendientes, 1):
                self.view.avance.actualizar(n / total * 100)
                QApplication.processEvents()
                ok, mensaje = self._informar_uno(
                    cab, caea, cab.tipocomp.codigo, fe)
                if ok:
                    cab.caea = caea
                    cab.save()
                    informados.append(cab.numero)
                else:
                    fallidos.append((cab.numero, mensaje))
        finally:
            self.view.avance.setVisible(False)

        resumen = "Informados: {}.".format(len(informados))
        if fallidos:
            detalle = "\n".join(
                "  {}: {}".format(numero, motivo or "sin motivo")
                for numero, motivo in fallidos[:10])
            if len(fallidos) > 10:
                detalle += "\n  ... y {} más".format(len(fallidos) - 10)
            resumen += "\n\nNo entraron {}:\n{}".format(len(fallidos),
                                                       detalle)
        Ventanas.showAlert("Rinde CAEA", resumen)

    def _conectar(self):
        """El cliente autenticado, o None (avisando). Una sola vez."""
        fe = FEv1()
        fe.SilenciarError = True
        ta = fe.Autenticar()
        if not ta:
            Ventanas.showAlert(
                "Rinde CAEA",
                "ARCA no devolvió ticket de acceso. Corra Diagnóstico "
                "desde Configuración.")
            return None
        fe.SetTicketAcceso(ta_string=ta)
        fe.Cuit = cuit_emisor()
        if LeerIni(clave="homo") == "S":
            fe.Conectar()
        else:
            fe.Conectar("", LeerIni(clave="url_prod", key="WSFEv1"),
                        cacert=None)
        return fe

    def _informar_uno(self, cab, caea, tipo_cbte, fe):
        """Informa UN comprobante con un cliente ya conectado.

        Devuelve (True, "") o (False, motivo), sin mostrar nada: en lote
        un modal por comprobante es 150 modales. El que llama junta los
        motivos y muestra uno solo al final.
        """
        datos, motivo = self._datos_rendicion(cab, tipo_cbte)
        if datos is None:
            return False, motivo
        fe.CrearFactura(
            datos["concepto"], datos["tipo_doc"], datos["nro_doc"],
            datos["tipo_cbte"], datos["punto_vta"], datos["cbt_desde"],
            datos["cbt_hasta"], datos["imp_total"], datos["imp_tot_conc"],
            datos["imp_neto"], datos["imp_iva"], datos["imp_trib"],
            datos["imp_op_ex"], datos["fecha_cbte"],
            datos["fecha_venc_pago"], datos["fecha_serv_desde"],
            datos["fecha_serv_hasta"], datos["moneda_id"],
            datos["moneda_ctz"], caea=caea,
            condicion_iva_receptor_id=datos["condicion_iva_receptor_id"])
        for codigo_alicuota, neto, impuesto in datos["alicuotas"]:
            fe.AgregarIva(codigo_alicuota, neto, impuesto)

        informado = fe.CAEARegInformativo()
        if not informado or fe.Resultado == "R":
            motivo = str(fe.Obs or fe.ErrMsg or "").strip()
            return False, motivo
        self._ultimo_fe = fe
        return True, ""

    def _informa(self, cab, caea, tipo_cbte):
        """Informa el comprobante guardado. Devuelve True si ARCA lo tomo.

        Es el camino individual: conecta, informa uno y avisa. El lote usa
        `_conectar` + `_informar_uno` para no autenticar 150 veces.
        """
        fe = self._conectar()
        if fe is None:
            return False
        ok, motivo = self._informar_uno(cab, caea, tipo_cbte, fe)
        if not ok:
            Ventanas.showAlert(
                "Rinde CAEA",
                "ARCA no tomó el comprobante.{}".format(
                    "\n\n{}".format(motivo).rstrip() if motivo else ""))
            return False
        return True

    def _mensaje_informado(self):
        fe = getattr(self, "_ultimo_fe", None)
        return "Comprobante informado con CAEA {}.".format(
            getattr(fe, "CAEA", "") if fe is not None else "")

    def _datos_rendicion(self, cab, tipo_cbte):
        """Lo guardado, en el formato que pide el informativo.

        `tipo_cbte` viene de la vista y no del comprobante: es el mismo
        numero, pero leerlo de la fila evita un viaje a `tip_comp` por un
        dato que ya se tiene.

        Devuelve (datos, "") o (None, motivo), sin mostrar nada: en lote
        un modal por comprobante son 150 modales. Informar a medias es
        peor que no informar.
        """
        from decimal import Decimal, InvalidOperation

        detalles = list(Detfact.select().where(
            Detfact.idcabfact == cab.idcabfact))
        if not detalles:
            return None, "el comprobante no tiene renglones"

        conceptos = {getattr(det.idarticulo, "concepto", "1")
                     for det in detalles}
        if conceptos == {"2"}:
            concepto = CONCEPTO_SERVICIOS
        elif conceptos == {"1"}:
            concepto = CONCEPTO_PRODUCTOS
        else:
            concepto = CONCEPTO_AMBOS

        # Neto por alicuota, saliendo del IVA guardado y no del precio: el
        # precio del renglon lleva el IVA adentro en algunos tipos y
        # reconstruirlo desde ahi redondea distinto segun el tipo.
        grupos = {}
        for det in detalles:
            try:
                tasa = Decimal(str(det.tipoiva.iva if det.tipoiva else 0))
            except (InvalidOperation, ValueError, TypeError, AttributeError):
                tasa = Decimal("0")
            grupos.setdefault(tasa, [Decimal("0"), Decimal("0")])
            try:
                grupos[tasa][1] += Decimal(str(det.montoiva or 0))
            except (InvalidOperation, ValueError, TypeError):
                pass
            if tasa == 0:
                try:
                    grupos[tasa][0] += Decimal(str(det.precio or 0)) \
                        * Decimal(str(det.cantidad or 0))
                except (InvalidOperation, ValueError, TypeError):
                    pass

        alicuotas = []
        for tasa, (neto, impuesto) in sorted(grupos.items()):
            if tasa == 0:
                continue
            try:
                neto = (impuesto * 100 / tasa).quantize(Decimal("0.01"))
            except (InvalidOperation, ValueError, ZeroDivisionError):
                return None, "no se pudo calcular el neto de la alícuota {}".format(tasa)
            try:
                codigo = None
                for tabulada, candidato in (
                        Constantes.ALICUOTA_AFIP.items()):
                    if Decimal(str(tabulada)) == tasa:
                        codigo = candidato
                        break
                if codigo is None:
                    raise KeyError(tasa)
            except KeyError:
                return None, "la alícuota {} no está en la tabla de ARCA".format(tasa)
            alicuotas.append((codigo, float(neto), float(impuesto)))

        # El redondeo de dividir puede dejar centavos afuera: van al grupo
        # mas grande, para que el detalle sume EXACTO al neto guardado.
        total_detalle = sum((Decimal(str(neto)) for _, neto, _ in alicuotas),
                            Decimal("0"))
        neto_cab = Decimal(str(cab.neto or 0))
        resto_neto_cero = sum(
            (neto for tasa, (neto, _) in grupos.items() if tasa == 0),
            Decimal("0"))
        diferencia = neto_cab - resto_neto_cero - total_detalle
        if diferencia != 0 and alicuotas:
            alicuotas.sort(key=lambda fila: fila[1], reverse=True)
            codigo, neto, impuesto = alicuotas[0]
            alicuotas[0] = (codigo, round(neto + float(diferencia), 2),
                            impuesto)

        if cab.cliente.tiporesp.idtiporesp != 3:
            tipo_doc, nro_doc = 80, str(cab.cliente.cuit or "").replace(
                "-", "")
        else:
            tipo_doc = 96
            nro_doc = str(cab.cliente.dni or "")
        numero = str(cab.numero or "")
        if "-" in numero:
            pto, nro = numero.split("-", 1)
        else:
            pto, nro = numero[:4], numero[4:]
        fecha_cbte = FechaMysql(cab.fecha)
        if concepto in (CONCEPTO_SERVICIOS, CONCEPTO_AMBOS):
            serv_desde = FechaMysql(cab.desde)
            serv_hasta = FechaMysql(cab.hasta)
            venc_pago = fecha_cbte
        else:
            serv_desde = serv_hasta = ""
            venc_pago = ""

        datos = {
            "concepto": concepto,
            "tipo_doc": tipo_doc,
            "nro_doc": nro_doc,
            "tipo_cbte": tipo_cbte,
            "punto_vta": int(pto or 0),
            "cbt_desde": int(nro or 0),
            "cbt_hasta": int(nro or 0),
            "imp_total": float(cab.total or 0),
            "imp_tot_conc": 0.0,
            "imp_neto": float(cab.neto or 0),
            "imp_iva": float(cab.iva or 0),
            "imp_trib": float(cab.percepciondgr or 0),
            "imp_op_ex": 0.0,
            "fecha_cbte": fecha_cbte,
            "fecha_venc_pago": venc_pago,
            "fecha_serv_desde": serv_desde,
            "fecha_serv_hasta": serv_hasta,
            "moneda_id": "PES",
            "moneda_ctz": "1.000",
            "condicion_iva_receptor_id":
                cab.cliente.tiporesp.condicion_iva_receptor_id,
            "alicuotas": alicuotas,
        }
        return datos, ""
