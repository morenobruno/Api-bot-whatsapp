from __future__ import annotations

from collections import deque
from dataclasses import asdict
from datetime import datetime, timedelta
from typing import Deque, Dict, List

import uuid
import random
import string

from models.pedidos import Pedido
from models.zona import Zona
from models.tanda_pedidos import TandaPedidos
from models.repartidor import Repartidor


# Coordenadas del restaurante
RESTAURANTE_LAT = -31.3833
RESTAURANTE_LON = -57.9667


class GestorRepartos:
    """
    Gestor central de la Opción 3:

    - Registra pedidos confirmados.
    - Los clasifica en zonas (NO / NE / SO / SE).
    - Mantiene una cola de pedidos por zona.
    - Forma tandas (2 pedidos o 45 min).
    - Mantiene una cola de tandas sin repartidor.
    - Registra repartidores y les asigna tandas.
    """

    def __init__(self) -> None:
        # PEDIDOS

        # Diccionario global de pedidos por id
        self.pedidos: Dict[str, Pedido] = {}

        # Cola de pedidos por zona
        self.cola_por_zona: Dict[Zona, Deque[Pedido]] = {
            Zona.NO: deque(),
            Zona.NE: deque(),
            Zona.SO: deque(),
            Zona.SE: deque(),
        }

        # TANDAS

        self.tandas: Dict[str, TandaPedidos] = {}

        self.cola_tandas_sin_repartidor: Deque[TandaPedidos] = deque()

        # REPARTIDORES

        self.repartidores_por_id: Dict[str, Repartidor] = {}

        self.repartidores_por_wa: Dict[str, Repartidor] = {}

    #  CÁLCULO DE ZONA

    def calcular_zona(self, lat: float, lon: float) -> Zona:
        """
        Clasifica un punto (lat, lon) en una de las 4 zonas.
        Latitudes y longitudes negativas (Uruguay).
        """
        es_norte = lat > RESTAURANTE_LAT
        es_este = lon > RESTAURANTE_LON

        if es_norte and not es_este:
            return Zona.NO
        elif es_norte and es_este:
            return Zona.NE
        elif not es_norte and not es_este:
            return Zona.SO
        else:
            return Zona.SE

    #  REGISTRO DE PEDIDOS

    def registrar_pedido(self, pedido: Pedido) -> None:
        """
        Recibe un Pedido ya armado, calcula (o corrige) la zona
        y lo encola en la cola correspondiente. Luego verifica
        si corresponde formar una tanda en esa zona.
        """

        zona = self.calcular_zona(pedido.lat, pedido.lon)
        pedido.zona = zona.value

        # Encolamos el pedido en la cola por zona
        self.cola_por_zona[zona].append(pedido)

        print(
            f"[GESTOR] Pedido {pedido.id} registrado en zona {zona.value}. "
            f"Total cola zona {zona.value}: {len(self.cola_por_zona[zona])}"
        )

        self._chequear_formar_tanda(zona)

    # ---------- GENERADORES DE IDS Y CÓDIGOS ----------
    def _generar_id_pedido(self) -> str:

        return "P-" + uuid.uuid4().hex[:8].upper()

    def _generar_id_tanda(self) -> str:

        return "T-" + uuid.uuid4().hex[:6].upper()

    def _generar_id_repartidor(self) -> str:

        return "R-" + uuid.uuid4().hex[:6].upper()

    def _generar_codigo_confirmacion(self, length: int = 6) -> str:
        """
        Genera un código para que el cliente
        se lo muestre al repartidor al recibir el pedido.
        """
        chars = string.ascii_uppercase + string.digits
        return "".join(random.choices(chars, k=length))

    def _chequear_formar_tanda(self, zona: Zona) -> None:
        """
        Revisa la cola de la zona indicada y, si se cumple alguna condición,
        forma una TandaPedidos:

        - Si la cola tiene 7 o más pedidos → toma hasta 7 y arma una tanda.
        - Si el primer pedido lleva >= 45 minutos esperando → arma la tanda
          con los pedidos que haya (hasta 7).
        """
        cola = self.cola_por_zona[zona]
        if not cola:
            return

        ahora = datetime.utcnow()
        formar = False

        # Cantidad de pedidos por tanda
        if len(cola) >= 2:
            formar = True
        else:
            # O espera de 45minutos
            primero = cola[0]
            if ahora - primero.ts_confirmado >= timedelta(minutes=45):
                formar = True

        if not formar:
            return

        pedidos_tanda: List[Pedido] = []
        while cola and len(pedidos_tanda) < 7:
            pedidos_tanda.append(cola.popleft())

        zona_str = zona.value
        tanda_id = self._generar_id_tanda()

        tanda = TandaPedidos(
            id=tanda_id,
            zona=zona_str,
            pedidos=pedidos_tanda,
        )

        self.tandas[tanda_id] = tanda

        self.cola_tandas_sin_repartidor.append(tanda)

        print(
            f"[GESTOR] Tanda {tanda_id} creada en zona {zona_str} "
            f"con {len(pedidos_tanda)} pedidos. "
            f"Tandas en espera: {len(self.cola_tandas_sin_repartidor)}"
        )

        self._asignar_tanda_a_repartidor_disponible()

    #  REPARTIDORES: REGISTRO Y ASIGNACIÓN DE TANDAS

    def registrar_repartidor(self, nombre: str, wa_id: str) -> Repartidor:
        """
        Crea un nuevo repartidor y lo deja en estado 'disponible'.
        Si hay tandas en espera, intenta asignarle una.
        """

        if wa_id in self.repartidores_por_wa:
            rep = self.repartidores_por_wa[wa_id]
            print(f"[GESTOR] Repartidor ya existente: {rep}")
            return rep

        rep_id = self._generar_id_repartidor()
        repartidor = Repartidor(id=rep_id, nombre=nombre, wa_id=wa_id)

        self.repartidores_por_id[rep_id] = repartidor
        self.repartidores_por_wa[wa_id] = repartidor

        print(f"[GESTOR] Repartidor registrado: {repartidor}")

        self._asignar_tanda_a_repartidor_disponible(repartidor_especifico=repartidor)

        return repartidor

    def obtener_repartidor_por_wa(self, wa_id: str) -> Repartidor | None:
        """
        Devuelve el repartidor asociado a ese número de WhatsApp (wa_id),
        o None si no está registrado.
        """
        return self.repartidores_por_wa.get(wa_id)

    def _asignar_tanda_a_repartidor_disponible(
        self,
        repartidor_especifico: Repartidor | None = None,
    ) -> None:
        """
        Si hay tandas en espera y repartidores disponibles, les asigna
        la primera tanda de la cola.

        - Si 'repartidor_especifico' viene, intenta primero con ese.
        - Si no, recorre todos los repartidores buscando uno disponible.
        """
        if not self.cola_tandas_sin_repartidor:
            return

        candidatos: List[Repartidor] = []
        if repartidor_especifico is not None:

            candidatos.append(repartidor_especifico)
        else:

            candidatos = [
                r for r in self.repartidores_por_id.values() if r.estado == "disponible"
            ]

        if not candidatos:
            return

        for repartidor in candidatos:
            if not self.cola_tandas_sin_repartidor:
                break

            if repartidor.estado != "disponible":
                continue

            tanda = self.cola_tandas_sin_repartidor.popleft()

            repartidor.tanda_actual = tanda
            repartidor.estado = "repartiendo"
            tanda.repartidor_id = repartidor.id

            for p in tanda.pedidos:
                p.estado = "en_reparto"

            print(
                f"[GESTOR] Tanda {tanda.id} asignada a repartidor {repartidor.id} "
                f"({repartidor.nombre})."
            )

    #  ENTREGA DE PEDIDOS Y CICLO DE TANDAS

    def marcar_pedido_entregado(
        self,
        wa_id_repartidor: str,
        pedido_id: str,
    ) -> bool:
        """
        Marca un pedido como 'entregado' dentro de la tanda_actual
        del repartidor que tiene este wa_id.

        Si al hacerlo todos los pedidos de la tanda quedan entregados,
        se finaliza la tanda y, si hay otra en espera, se le asigna automáticamente.
        """

        repartidor = self.repartidores_por_wa.get(wa_id_repartidor)
        if repartidor is None:
            print(f"[GESTOR] Repartidor con wa_id {wa_id_repartidor} no encontrado.")
            return False

        tanda = repartidor.tanda_actual
        if tanda is None:
            print(f"[GESTOR] Repartidor {repartidor.id} no tiene tanda actual.")
            return False

        pedido_obj: Pedido | None = None
        for p in tanda.pedidos:
            if p.id == pedido_id:
                pedido_obj = p
                break

        if pedido_obj is None:
            print(
                f"[GESTOR] Pedido {pedido_id} no encontrado en tanda {tanda.id} "
                f"del repartidor {repartidor.id}."
            )
            return False

        pedido_obj.estado = "entregado"
        repartidor.pedidos_entregados += 1

        todos_entregados = all(p.estado == "entregado" for p in tanda.pedidos)

        if todos_entregados:

            self._finalizar_tanda(repartidor, tanda)

        return True

    def _finalizar_tanda(self, repartidor: Repartidor, tanda: TandaPedidos) -> None:
        """
        Finaliza la tanda actual del repartidor:
        - Le saca la tanda_actual.
        - Si hay otra tanda en cola, se la asigna.
        - Si no, deja al repartidor en estado 'disponible'.
        """
        print(
            f"[GESTOR] Tanda {tanda.id} finalizada por repartidor "
            f"{repartidor.id} ({repartidor.nombre})."
        )

        repartidor.tanda_actual = None

        if self.cola_tandas_sin_repartidor:

            siguiente_tanda = self.cola_tandas_sin_repartidor.popleft()
            repartidor.tanda_actual = siguiente_tanda
            repartidor.estado = "repartiendo"
            siguiente_tanda.repartidor_id = repartidor.id

            for p in siguiente_tanda.pedidos:
                p.estado = "en_reparto"

            print(
                f"[GESTOR] Nueva tanda {siguiente_tanda.id} asignada a repartidor "
                f"{repartidor.id} ({repartidor.nombre})."
            )
        else:

            repartidor.estado = "disponible"
            print(
                f"[GESTOR] Repartidor {repartidor.id} ({repartidor.nombre}) "
                f"queda disponible sin tandas asignadas."
            )

    #  HELPERS PARA CREAR PEDIDO DESDE EL CARRITO

    def crear_y_registrar_pedido_desde_carrito(
        self,
        wa_id_cliente: str,
        carrito: List[Dict],
        lat: float,
        lon: float,
    ) -> Pedido:
        """
        Convierte el carrito actual de un cliente en un Pedido,
        lo registra en el sistema y lo encola por zona.
        """
        # Calculamos total en base a los items del carrito
        total = sum(item["cantidad"] * item["precio_unitario"] for item in carrito)

        zona = self.calcular_zona(lat, lon)

        pedido_id = self._generar_id_pedido()
        codigo = self._generar_codigo_confirmacion()

        # Creamos el objeto Pedido
        pedido = Pedido(
            id=pedido_id,
            wa_id_cliente=wa_id_cliente,
            items=carrito,
            total=total,
            lat=lat,
            lon=lon,
            zona=zona.value,
            codigo_confirmacion=codigo,
        )

        self.registrar_pedido(pedido)
        print(f"[GESTOR] Pedido creado: {asdict(pedido)}")

        return pedido


gestor_repartos = GestorRepartos()
