from dataclasses import dataclass, field
from typing import Dict, List, Any, Optional
from models.productos import PRODUCTOS, get_producto_por_id, obtener_categorias
import math
from gestor_repartos import gestor_repartos


STATE_IDLE = "IDLE"
STATE_MAIN_MENU = "MAIN_MENU"
STATE_RUTA = "RUTA"
STATE_PEDIDO = "PEDIDO"


WAITING_NONE = None
WAITING_RUTA_ORIGEN = "RUTA_ORIGEN"
WAITING_RUTA_DESTINO = "RUTA_DESTINO"
WAITING_RUTA_ALGORITMO = "RUTA_ALGORITMO"

# Pedido
WAITING_PEDIDO_PRODUCTO = "PEDIDO_PRODUCTO"
WAITING_PEDIDO_FILTRO = "PEDIDO_FILTRO"
WAITING_PEDIDO_CANTIDAD = "PEDIDO_CANTIDAD"
WAITING_PEDIDO_CONFIRMAR = "PEDIDO_CONFIRMAR"
WAITING_PEDIDO_UBICACION = "PEDIDO_UBICACION"

# Repartidor
WAITING_REPARTIDOR_MARCAR = "REPARTIDOR_MARCAR"


LUGARES_SALTO: Dict[str, tuple[float, float]] = {
    "centro": (-31.3833, -57.9667),
    "plaza artigas": (-31.3825, -57.9658),
    "hospital": (-31.3891, -57.9554),
    "hospital regional": (-31.3891, -57.9554),
    "terminal": (-31.3878, -57.9640),
    "terminal de omnibus": (-31.3878, -57.9640),
    "costanera sur": (-31.3795, -57.9525),
    "shopping": (-31.3715, -57.9580),
    "shopping salto": (-31.3715, -57.9580),
}


# ====================== SESIÓN POR USUARIO ======================
@dataclass
class ChatSession:
    """
    Representa el estado de conversación de un usuario.
    Se guarda en un diccionario en ChatBot.sessions indexado por wa_id.
    """

    state: str = STATE_IDLE
    waiting_for: Optional[str] = WAITING_NONE
    data: Dict[str, Any] = field(default_factory=dict)


class ChatBot:

    def __init__(self) -> None:

        self.sessions: Dict[str, ChatSession] = {}

    # --------- Gestión de sesiones ---------
    def _get_session(self, user_id: str) -> ChatSession:

        if user_id not in self.sessions:
            self.sessions[user_id] = ChatSession()
        return self.sessions[user_id]

    # --------- API pública ---------
    def handle_message(self, user_id: str, text: str) -> List[Any]:
        # Flujo si es CLIENTE o el de REPARTIDOR.

        session = self._get_session(user_id)

        session.data.setdefault("wa_id", user_id)

        from gestor_repartos import gestor_repartos

        repartidor = gestor_repartos.obtener_repartidor_por_wa(user_id)

        if repartidor:
            return self._handle_repartidor(session, repartidor, text)

        
        text = text or ""
        raw = text.strip()
        lower = raw.lower()

        if not raw:
            return ["No recibí ningún mensaje de texto. Probá de nuevo."]

        if lower in (
            "/start",
            "hola",
            "buenas",
            "buenos dias",
            "buen día",
            "buenas tardes",
            "buenas noches",
        ):

            # Reset de la sesión
            session.state = STATE_IDLE
            session.waiting_for = WAITING_NONE
            session.data.clear()

            return [
                "👋 ¡Hola! Soy el bot del obligatorio de Algoritmos y Estructuras de Datos.",
                "Usá el comando */ayuda* para ver las opciones disponibles.",
            ]

        if lower == "/reset":

            session.state = STATE_IDLE
            session.waiting_for = WAITING_NONE
            session.data.clear()

            return [
                "🔄 Conversación reiniciada.",
                "Mandá /ayuda para ver el menú de opciones.",
            ]

        if lower == "/ayuda":

            return self._handle_ayuda(session)

        if lower == "/lista_demo":

            return [
                {
                    "kind": "interactive_list",
                    "header": "Ejemplo de Título",
                    "body": "Cuerpo de la lista de prueba.",
                    "footer": "Pie de lista demo",
                    "button": "Menú",
                    "sections": [
                        {
                            "title": "Productos",
                            "rows": [
                                {
                                    "id": "prod_1",
                                    "title": "Hamburguesa",
                                    "description": "Con cheddar",
                                },
                                {
                                    "id": "prod_2",
                                    "title": "Pizza",
                                    "description": "Con piña",
                                },
                            ],
                        },
                        {
                            "title": "Opciones",
                            "rows": [
                                {
                                    "id": "ver_mas",
                                    "title": "Ver más productos",
                                    "description": "Muestra los siguientes 5",
                                },
                                {
                                    "id": "filtrar",
                                    "title": "Filtrar",
                                    "description": "Filtrar por categoría",
                                },
                            ],
                        },
                    ],
                }
            ]

        if lower == "/carrito":

            carrito = session.data.get("carrito", [])
            if not carrito:
                return [
                    "Tu carrito está vacío 🧺",
                    "Elegí la opción *2* en /ayuda para empezar un pedido.",
                ]
            # --------- Enrutado según el estado del cliente ---------
            return self._formatear_resumen_carrito(carrito)

        if session.state == STATE_IDLE:
            return [
                "No entendí el mensaje 🤔",
                "Mandá */ayuda* para ver las opciones disponibles.",
            ]

        if session.state == STATE_MAIN_MENU:
            return self._handle_main_menu(session, lower)

        if session.state == STATE_RUTA:
            return self._handle_opcion_ruta(session, raw, lower)

        if session.state == STATE_PEDIDO:
            return self._handle_pedido(session, raw, lower)

        session.state = STATE_IDLE
        session.waiting_for = WAITING_NONE
        session.data.clear()

        return [
            "Se produjo un pequeño error en la conversación 😅",
            "Mandá /ayuda para empezar de nuevo.",
        ]

    # ====================== MENÚ PRINCIPAL ======================
    def _handle_ayuda(self, session: ChatSession) -> List[str]:

        session.state = STATE_MAIN_MENU
        session.waiting_for = WAITING_NONE
        session.data.clear()

        return [
            "📋 *Menú de opciones*",
            "",
            "1️⃣ Calcular ruta de delivery (Dijkstra / A*).",
            "2️⃣ Realizar pedido (listar productos).",
            "",
            "Respondé con el *número* de la opción (por ejemplo: 1).",
        ]

    def _handle_main_menu(self, session: ChatSession, lower: str) -> List[Any]:

        # Opción 1 -> Ruta
        if lower == "1":
            session.state = STATE_RUTA
            session.waiting_for = WAITING_RUTA_ORIGEN
            session.data.clear()

            return [
                "🛵 Vamos a calcular la *ruta de delivery*.",
                "Escribí el *origen* (ejemplo: plaza artigas, terminal, hospital, centro, shopping).",
            ]

        # Opción 2 -> Pedido
        if lower == "2":

            session.state = STATE_PEDIDO
            session.waiting_for = WAITING_PEDIDO_PRODUCTO
            session.data.clear()

            session.data["pedido_pagina"] = 0
            session.data["pedido_filtro"] = "Todos"
            session.data["pedido_orden"] = "asc"

            return self._mostrar_lista_productos(session)

        return [
            "No entendí la opción seleccionada 😅",
            "Respondé *1* o *2*, o mandá /ayuda para ver el menú de opciones.",
        ]

    # ====================== OPCIÓN 1: RUTA ======================
    def _handle_opcion_ruta(
        self, session: ChatSession, raw: str, lower: str
    ) -> List[str]:

        # ---------- Paso 1: ORIGEN ----------
        if session.waiting_for == WAITING_RUTA_ORIGEN:
            origen_nombre = lower.strip()

            if origen_nombre not in LUGARES_SALTO:
                return [
                    "⚠️ No reconocí ese origen.",
                    "Probá con: plaza artigas, terminal, hospital, centro, shopping, costanera sur.",
                ]

            session.data["origen_nombre"] = origen_nombre
            session.waiting_for = WAITING_RUTA_DESTINO

            return [
                f"✅ Origen registrado: *{origen_nombre}*.",
                "Ahora escribí el *destino* (mismos lugares posibles).",
            ]

        # ---------- Paso 2: DESTINO ----------
        if session.waiting_for == WAITING_RUTA_DESTINO:
            destino_nombre = lower.strip()
            origen_nombre = session.data.get("origen_nombre")

            if destino_nombre not in LUGARES_SALTO:
                return [
                    "⚠️ No reconocí ese destino.",
                    "Probá con: plaza artigas, terminal, hospital, centro, shopping, costanera sur.",
                ]

            if destino_nombre == origen_nombre:
                return [
                    "⚠️ El origen y el destino no pueden ser iguales.",
                    "Ingresá un destino distinto, por favor.",
                ]

            session.data["destino_nombre"] = destino_nombre
            session.waiting_for = WAITING_RUTA_ALGORITMO

            return [
                f"✅ Destino registrado: *{destino_nombre}*.",
                "",
                "¿Qué algoritmo querés usar para calcular la ruta?",
                "1️⃣ Dijkstra",
                "2️⃣ A* (A estrella)",
                "",
                "Respondé *1* o *2*.",
            ]

        # ---------- Paso 3: ELECCIÓN DE ALGORITMO ----------
        if session.waiting_for == WAITING_RUTA_ALGORITMO:
            origen_nombre = session.data.get("origen_nombre")
            destino_nombre = session.data.get("destino_nombre")

            if not origen_nombre or not destino_nombre:

                session.state = STATE_MAIN_MENU
                session.waiting_for = WAITING_NONE
                session.data.clear()

                return [
                    "Se perdió el origen o el destino en la conversación 😕.",
                    "Mandá /ayuda y volvé a elegir la opción 1.",
                ]

            if lower == "1":
                algoritmo = "Dijkstra"
                usar_dijkstra = True
            elif lower == "2":
                algoritmo = "A*"
                usar_dijkstra = False
            else:
                return [
                    "No entendí el algoritmo 😅.",
                    "Respondé *1* para Dijkstra o *2* para A*.",
                ]

            try:
                # Importamos solo si hace falta, para no romper la app si hay problemas con OSMnx
                from coordenadas_gifs import (
                    dijkstra_gif,
                    a_star_gif,
                    reconstruct_path_gif,
                    create_gif,
                    G,
                )
                import osmnx as ox
            except Exception as e:
                session.state = STATE_MAIN_MENU
                session.waiting_for = WAITING_NONE
                session.data.clear()

                return [
                    "❌ Error interno al cargar el módulo de rutas.",
                    f"Detalle técnico: {e}",
                ]

            orig_coord = LUGARES_SALTO[origen_nombre]
            dest_coord = LUGARES_SALTO[destino_nombre]

            try:

                origen_nodo = ox.distance.nearest_nodes(G, orig_coord[1], orig_coord[0])
                destino_nodo = ox.distance.nearest_nodes(
                    G, dest_coord[1], dest_coord[0]
                )
            except Exception as e:
                session.state = STATE_MAIN_MENU
                session.waiting_for = WAITING_NONE
                session.data.clear()

                return [
                    "❌ Error al buscar nodos en el mapa de Salto.",
                    f"Detalle técnico: {e}",
                ]

            try:

                if usar_dijkstra:
                    dijkstra_gif(origen_nodo, destino_nodo)
                    ok = reconstruct_path_gif(origen_nodo, destino_nodo, "Dijkstra")
                    algoritmo = "Dijkstra"
                    if ok:
                        create_gif("Dijkstra")
                    algoritmo = "Dijkstra"
                else:
                    a_star_gif(origen_nodo, destino_nodo)
                    ok = reconstruct_path_gif(origen_nodo, destino_nodo, "A_Star")
                    if ok:
                        create_gif("A_Star")
                    algoritmo = "A*"

                if not ok:
                    mensaje = [
                        f"⚠️ No se pudo reconstruir el camino con {algoritmo}.",
                        "Revisá si el grafo tiene conexión entre esos puntos.",
                    ]
                else:
                    mensaje = [
                        f"✅ Ruta calculada con *{algoritmo}* correctamente.",
                        "📍 El recorrido óptimo fue procesado.",
                        "ℹ️ El GIF animado se genera localmente para visualización.",
                    ]

            except Exception as e:
                mensaje = [
                    f"❌ Ocurrió un error al ejecutar {algoritmo}.",
                    f"Detalle técnico: {e}",
                ]

            session.state = STATE_IDLE
            session.waiting_for = WAITING_NONE
            session.data.clear()

            mensaje.append("")
            mensaje.append("Si querés hacer otra consulta, mandá */ayuda*.")

            return mensaje

        session.state = STATE_IDLE
        session.waiting_for = WAITING_NONE
        session.data.clear()

        return [
            "Se perdió el flujo de la ruta 😅.",
            "Mandá /ayuda y elegí la opción 1 para reintentar.",
        ]

    # ====================== OPCIÓN 2: PEDIDO ======================
    def _formatear_resumen_carrito(self, carrito):
        """
        Devuelve una lista de líneas de texto con el resumen del carrito.
        Se usa tanto en /carrito como en confirmación.
        """
        if not carrito:
            return ["Tu carrito está vacío 🧺"]

        lineas = ["🧺 *Carrito actual:*", ""]
        total = 0

        for item in carrito:
            sub = item["cantidad"] * item["precio_unitario"]
            total += sub
            lineas.append(f"- {item['cantidad']} x {item['nombre']} = ${sub:.0f}")

        lineas.append("")
        lineas.append(f"💰 *Total:* ${total:.0f}")
        return lineas

    def _get_productos_filtrados(self, session: ChatSession):
        """
        Devuelve la lista de productos aplicando:
        - filtro por categoría (pedido_filtro)
        - orden por precio asc/desc (pedido_orden)
        """
        filtro = session.data.get("pedido_filtro", "Todos")
        orden = session.data.get("pedido_orden", "asc")
        productos = PRODUCTOS

        # Filtrar por categoría
        if filtro and filtro != "Todos":
            productos = [p for p in productos if p.categoria == filtro]

        # Ordenar por precio
        reverse = orden == "desc"
        productos = sorted(productos, key=lambda p: p.precio, reverse=reverse)

        return productos

    def _mostrar_lista_productos(self, session: ChatSession):
        """
        Muestra hasta 5 productos por página, con:
        - Filtro por categoría
        - Orden por precio asc/desc (toggle)
        - Opciones: ver más, filtrar, ordenar, finalizar, volver al menú
        """

        pagina = session.data.get("pedido_pagina", 0)
        PAGE_SIZE = 5

        productos = self._get_productos_filtrados(session)
        total_items = len(productos)
        total_paginas = max(1, math.ceil(total_items / PAGE_SIZE))

        # Normalizamos página
        if pagina < 0:
            pagina = 0
        if pagina > total_paginas - 1:
            pagina = total_paginas - 1
        session.data["pedido_pagina"] = pagina

        start = pagina * PAGE_SIZE
        end = start + PAGE_SIZE
        productos_pagina = productos[start:end]

        # Sección de productos
        rows_productos = []
        for p in productos_pagina:

            title_text = p.nombre
            if len(title_text) > 24:
                title_text = title_text[:23] + "…"

            # Sección de opciones
            rows_productos.append(
                {
                    "id": p.id,
                    "title": title_text,
                    "description": f"${p.precio:.0f} · {p.categoria}",
                }
            )

        rows_opciones = []

        # Ver más
        if pagina < total_paginas - 1:
            rows_opciones.append(
                {
                    "id": "opt_ver_mas",
                    "title": "Siguientes productos",
                    "description": "Ver los próximos 5 productos",
                }
            )

        # Filtro por categoría
        rows_opciones.append(
            {
                "id": "opt_filtrar",
                "title": "Filtrar por categoría",
                "description": "Ver solo una categoría",
            }
        )

        # Orden por precio
        orden_actual = session.data.get("pedido_orden", "asc")
        desc_opcion = "Descendente" if orden_actual == "asc" else "Ascendente"

        rows_opciones.append(
            {
                "id": "opt_ordenar",
                "title": "Ordenar por precio",
                "description": f"Cambiar a {desc_opcion}",
            }
        )

        # Finalizar pedido
        rows_opciones.append(
            {
                "id": "opt_finalizar",
                "title": "Finalizar pedido",
                "description": "Ver resumen y confirmar compra",
            }
        )

        # Volver al menú principal
        rows_opciones.append(
            {
                "id": "opt_volver_menu",
                "title": "Volver al menú",
                "description": "Cancelar pedido y volver al menú principal",
            }
        )

        sections = []
        if rows_productos:
            sections.append({"title": "Productos", "rows": rows_productos})
        if rows_opciones:
            sections.append({"title": "Opciones", "rows": rows_opciones})

        filtro_actual = session.data.get("pedido_filtro", "Todos")
        orden_texto = "Ascendente" if orden_actual == "asc" else "Descendente"
        body_text = (
            f"Página {pagina + 1}/{total_paginas} · "
            f"Filtro: {filtro_actual} · Orden: {orden_texto}"
        )

        return [
            {
                "kind": "interactive_list",
                "header": "Menú de productos",
                "body": body_text,
                "footer": "Elegí un producto o una opción.",
                "button": "Ver opciones",
                "sections": sections,
            }
        ]

    def _mostrar_lista_categorias(self, session: ChatSession) -> List[Any]:

        categorias = obtener_categorias()

        rows = []
        for cat in categorias:
            cat_id = "cat_" + cat.lower().replace(" ", "_")
            rows.append(
                {
                    "id": cat_id,
                    "title": cat,
                    "description": "Filtrar por esta categoría",
                }
            )

        return [
            {
                "kind": "interactive_list",
                "header": "Filtrar productos",
                "body": "Elegí una categoría para aplicar el filtro.",
                "footer": "La opción 'Todos' quita el filtro.",
                "button": "Categorías",
                "sections": [
                    {
                        "title": "Categorías",
                        "rows": rows,
                    }
                ],
            }
        ]

    def _handle_pedido(self, session: ChatSession, raw: str, lower: str):
        """
           Flujo de pedido:
           - WAITING_PEDIDO_PRODUCTO: lista de productos y opciones
           - WAITING_PEDIDO_FILTRO: lista de categorías
           - WAITING_PEDIDO_CANTIDAD: pedir cantidad del producto elegido
        - WAITING_PEDIDO_CONFIRMAR: preguntar si sigue agregando o confirma
        """

        # LISTA DE PRODUCTOS / OPCIONES
        if session.waiting_for == WAITING_PEDIDO_PRODUCTO:

            # Ver más productos
            if lower == "opt_ver_mas":
                session.data["pedido_pagina"] = session.data.get("pedido_pagina", 0) + 1
                return self._mostrar_lista_productos(session)

            # Finalizar pedido → ver resumen
            if lower == "opt_finalizar":
                return self._mostrar_resumen_carrito(session)

            # Cambiar filtro por categoría
            if lower == "opt_filtrar":
                session.waiting_for = WAITING_PEDIDO_FILTRO
                return self._mostrar_lista_categorias(session)

            # Cambiar orden por precio
            if lower == "opt_ordenar":
                orden_actual = session.data.get("pedido_orden", "asc")
                session.data["pedido_orden"] = (
                    "desc" if orden_actual == "asc" else "asc"
                )
                session.data["pedido_pagina"] = 0
                return self._mostrar_lista_productos(session)

            if lower == "opt_volver_menu":

                session.state = STATE_MAIN_MENU
                session.waiting_for = WAITING_NONE
                session.data.clear()
                return [
                    "↩️ Volviste al *menú principal*.",
                ] + self._handle_ayuda(session)

            producto = get_producto_por_id(raw) or get_producto_por_id(lower)
            if producto is None:
                return [
                    "No reconocí esa opción 😅",
                    "Usá la lista interactiva para elegir un producto o una opción.",
                ] + self._mostrar_lista_productos(session)

            session.data["producto_actual_id"] = producto.id
            session.waiting_for = WAITING_PEDIDO_CANTIDAD

            return [
                f"🛒 Elegiste: *{producto.nombre}* (${producto.precio:.0f}).",
                "¿Cuántas unidades querés? (ingresá un número entero, por ejemplo: 1, 2, 3)",
            ]

        if session.waiting_for == WAITING_PEDIDO_CANTIDAD:
            prod_id = session.data.get("producto_actual_id")
            producto = get_producto_por_id(prod_id) if prod_id else None

            if producto is None:

                session.waiting_for = WAITING_PEDIDO_PRODUCTO
                return [
                    "Se perdió el producto seleccionado 😅",
                    "Volvemos al listado de productos.",
                ] + self._mostrar_lista_productos(session)

            try:
                cantidad = int(raw)
            except ValueError:
                return [
                    "Necesito que me indiques una cantidad en números 🙏",
                    "Por ejemplo: 1, 2, 3...",
                ]

            if cantidad <= 0:
                return [
                    "La cantidad debe ser un número entero positivo 🙂",
                    "Por ejemplo: 1, 2, 3...",
                ]

            # Agregamos al carrito (lista de diccionarios)
            carrito = session.data.get("carrito", [])
            carrito.append(
                {
                    "producto_id": producto.id,
                    "nombre": producto.nombre,
                    "cantidad": cantidad,
                    "precio_unitario": producto.precio,
                }
            )
            session.data["carrito"] = carrito

            session.data.pop("producto_actual_id", None)

            subtotal = cantidad * producto.precio
            total = sum(item["cantidad"] * item["precio_unitario"] for item in carrito)

            session.waiting_for = WAITING_PEDIDO_CONFIRMAR

            return [
                f"✅ Se agregaron *{cantidad} x {producto.nombre}* al carrito (subtotal: ${subtotal:.0f}).",
                f"🧾 Total parcial del pedido: ${total:.0f}.",
                "",
                "¿Qué querés hacer ahora?️",
                "1️⃣ Agregar otro producto",
                "2️⃣ Confirmar pedido",
                "3️⃣ Ver carrito / editar",
            ]

        if session.waiting_for == WAITING_PEDIDO_CONFIRMAR:
            carrito = session.data.get("carrito", [])

            # 1️⃣ Seguir agregando productos
            if lower == "1":
                session.waiting_for = WAITING_PEDIDO_PRODUCTO
                return [
                    "Perfecto, seguimos agregando productos 👍",
                ] + self._mostrar_lista_productos(session)

                # 2️⃣ Confirmar pedido
            if lower == "2":
                if not carrito:

                    session.waiting_for = WAITING_PEDIDO_PRODUCTO
                    return [
                        "Todavía no tenés productos en el carrito 😅",
                        "Elegí alguno de la lista.",
                    ] + self._mostrar_lista_productos(session)

                session.waiting_for = WAITING_PEDIDO_UBICACION

                instrucciones_ubicacion = [
                    "",
                    "📍 Antes de confirmar necesito tu *ubicación aproximada* en Salto.",
                    "Escribí uno de estos lugares (tal cual):",
                    "- centro",
                    "- plaza artigas",
                    "- hospital",
                    "- terminal",
                    "- costanera sur",
                    "- shopping",
                ]

                return (
                    self._formatear_resumen_carrito(carrito) + instrucciones_ubicacion
                )

            # 3️⃣ Ver carrito / editar
            if lower == "3"  or lower in ("ver carrito", "carrito"):
                if not carrito:
                    return [
                        "Tu carrito todavía está vacío 🧺",
                        "Podés agregar productos desde el menú.",
                    ] + self._mostrar_lista_productos(session)

                lineas = self._formatear_resumen_carrito(carrito)
                lineas.append("")
                lineas.append(
                    "Si querés eliminar el último producto, escribí *eliminar*."
                )
                lineas.append("Si querés vaciar el carrito, escribí *vaciar*.")
                lineas.append(
                    "Si querés seguir, respondé *1* para agregar otro producto o *2* para confirmar."
                )
                return lineas

            # Eliminar último producto del carrito
            if lower.startswith("eliminar"):
                if carrito:
                    carrito.pop()
                    session.data["carrito"] = carrito
                    resp = ["Se eliminó el último producto del carrito ✅"]

                    if carrito:
                        resp += self._formatear_resumen_carrito(carrito)
                    else:
                        resp.append("El carrito quedó vacío 🧺")

                    resp.append("")
                    resp.append(
                        "Respondé *1* para agregar otro producto o *2* para confirmar (si hay productos)."
                    )
                    return resp
                else:
                    return [
                        "El carrito ya está vacío 😅",
                        "Respondé *1* para agregar un producto.",
                    ]

            # Vaciar carrito
            if lower.startswith("vaciar"):
                if carrito:
                    session.data["carrito"] = []
                    return [
                        "Vacié el carrito ✅",
                        "Respondé *1* para agregar productos de nuevo.",
                    ]
                else:
                    return [
                        "El carrito ya estaba vacío 🙂",
                        "Respondé *1* para agregar productos.",
                    ]

            return [
                "No entendí esa opción 😅",
                "Respondé *1* para agregar otro producto, *2* para confirmar el pedido o *3* para ver/editar el carrito.",
            ]

            # UBICACIÓN DEL CLIENTE
        if session.waiting_for == WAITING_PEDIDO_UBICACION:
            carrito = session.data.get("carrito", [])
            if not carrito:
                # Se perdió el carrito → reset
                session.state = STATE_MAIN_MENU
                session.waiting_for = WAITING_NONE
                session.data.clear()
                return [
                    "Se perdió la información del carrito 😕",
                    "Mandá /ayuda para empezar de nuevo.",
                ]

            lugar_nombre = lower.strip()

            if lugar_nombre not in LUGARES_SALTO:

                return [
                    "⚠️ No reconocí ese lugar.",
                    "Escribí uno de estos lugares (todo en minúsculas):",
                    "- centro",
                    "- plaza artigas",
                    "- hospital",
                    "- terminal",
                    "- costanera sur",
                    "- shopping",
                ]

            # Convertimos lugar en coordenadas
            lat, lon = LUGARES_SALTO[lugar_nombre]
            wa_id = session.data.get("wa_id", "")

            # Registramos el Pedido en el Gestor de Repartos
            pedido = gestor_repartos.crear_y_registrar_pedido_desde_carrito(
                wa_id_cliente=wa_id,
                carrito=carrito,
                lat=lat,
                lon=lon,
            )

            lineas = [
                f"📍 Ubicación registrada: *{lugar_nombre}*.",
                f"🔐 Código de entrega: *{pedido.codigo_confirmacion}* "
                "(mostralo al repartidor cuando llegue).",
                "",
                "✅ Pedido confirmado. ¡Gracias por tu compra! 🙌",
                "Si querés hacer otro pedido, mandá */ayuda*.",
            ]

            session.state = STATE_IDLE
            session.waiting_for = WAITING_NONE
            session.data.clear()

            return lineas

        # LISTA DE CATEGORÍAS (FILTRO)
        if session.waiting_for == WAITING_PEDIDO_FILTRO:

            if lower.startswith("cat_"):
                categorias = obtener_categorias()
                seleccion = None
                for cat in categorias:
                    cat_id = "cat_" + cat.lower().replace(" ", "_")
                    if cat_id == lower:
                        seleccion = cat
                        break

                if seleccion is None:

                    session.waiting_for = WAITING_PEDIDO_PRODUCTO
                    return [
                        "No reconocí esa categoría 😅",
                        "Volvemos al listado de productos.",
                    ] + self._mostrar_lista_productos(session)

                session.data["pedido_filtro"] = seleccion
                session.data["pedido_pagina"] = 0
                session.waiting_for = WAITING_PEDIDO_PRODUCTO
                return self._mostrar_lista_productos(session)

            session.waiting_for = WAITING_PEDIDO_PRODUCTO
            return [
                "No reconocí esa categoría 😅",
                "Volvemos al listado de productos.",
            ] + self._mostrar_lista_productos(session)

            # FALLBACK
        session.state = STATE_MAIN_MENU
        session.waiting_for = WAITING_NONE
        session.data.clear()
        return [
            "Se perdió el flujo de pedido 😅",
            "Mandá /ayuda y volvé a elegir la opción 2.",
        ]

    def _mostrar_resumen_carrito(self, session: ChatSession):

        carrito = session.data.get("carrito", [])

        if not carrito:
            return [
                "🧺 Tu carrito está vacío.",
                "Agregá productos antes de finalizar.",
            ] + self._mostrar_lista_productos(session)

        mensaje = ["🧾 *Resumen del pedido:*", ""]

        total = 0
        for item in carrito:
            subtotal = item["cantidad"] * item["precio_unitario"]
            total += subtotal
            mensaje.append(f"{item['nombre']} x{item['cantidad']} → ${subtotal:.0f}")

        mensaje.append("")
        mensaje.append(f"💰 Total: ${total:.0f}")
        mensaje.append("")
        mensaje.append("¿Qué querés hacer ahora?")
        mensaje.append("1️⃣ Agregar otro producto")
        mensaje.append("2️⃣ Confirmar pedido")
        mensaje.append("3️⃣ Ver carrito / editar")

        session.waiting_for = WAITING_PEDIDO_CONFIRMAR
        return mensaje

    # ====================== MODO REPARTIDOR ======================
    def _handle_repartidor(
        self,
        session: ChatSession,
        repartidor,
        text: str,
    ) -> List[str]:
        """
        Flujo del modo repartidor.

        Menú:
          1 -> Ver tanda actual
          2 -> Marcar pedido como entregado
          3 -> Ver estado general
        """

        lower = (text or "").strip().lower()

        # ---------- MODO "MARCAR PEDIDO" (esperando número) ----------
        if session.waiting_for == WAITING_REPARTIDOR_MARCAR and lower not in (
            "/start",
            "hola",
            "menu",
        ):
            tanda = repartidor.tanda_actual
            if not tanda:

                session.waiting_for = None
                return [
                    "📭 Ya no tenés una tanda activa.",
                    "",
                    "👷 *Menú repartidor*",
                    "1️⃣ Ver mi tanda actual",
                    "2️⃣ Marcar pedido como entregado",
                    "3️⃣ Estado general",
                ]

            # Filtramos solo pedidos no entregados
            pedidos_pendientes = [p for p in tanda.pedidos if p.estado != "entregado"]

            if not pedidos_pendientes:
                session.waiting_for = None
                return [
                    "📭 No quedan pedidos pendientes en tu tanda.",
                    "",
                    "👷 *Menú repartidor*",
                    "1️⃣ Ver mi tanda actual",
                    "2️⃣ Marcar pedido como entregado",
                    "3️⃣ Estado general",
                ]

            if lower in ("0", "salir", "cancelar"):
                session.waiting_for = None
                return [
                    "↩️ Saliste del modo *marcar pedido*.",
                    "",
                    "👷 *Menú repartidor*",
                    "1️⃣ Ver mi tanda actual",
                    "2️⃣ Marcar pedido como entregado",
                    "3️⃣ Estado general",
                ]

            # Interpretar número de pedido dentro de la tanda
            try:
                indice = int(lower)
            except ValueError:
                return [
                    "Necesito un *número* válido (1, 2, 3...).",
                    "O mandá *0* para volver al menú.",
                ]

            if indice < 1 or indice > len(pedidos_pendientes):
                return [
                    f"El número debe estar entre 1 y {len(pedidos_pendientes)}.",
                    "Probá de nuevo o mandá *0* para volver al menú.",
                ]

            pedido = pedidos_pendientes[indice - 1]

            # Avisamos al GestorRepartos como pedido entregado
            ok = gestor_repartos.marcar_pedido_entregado(
                wa_id_repartidor=repartidor.wa_id,
                pedido_id=pedido.id,
            )

            if not ok:
                session.waiting_for = None
                return [
                    "❌ No se pudo marcar ese pedido como entregado.",
                    "Probá de nuevo más tarde.",
                    "",
                    "👷 *Menú repartidor*",
                    "1️⃣ Ver mi tanda actual",
                    "2️⃣ Marcar pedido como entregado",
                    "3️⃣ Estado general",
                ]

            msg = [
                f"✅ Pedido {pedido.id} marcado como *entregado*.",
                f"Cliente: {pedido.wa_id_cliente}",
                f"Importe: ${pedido.total}",
            ]

            # Guardamos el id de la tanda actual
            tanda_anterior_id = tanda.id
            tanda_actual = repartidor.tanda_actual

            if tanda_actual is None:
                session.waiting_for = None
                msg += [
                    "",
                    f"🎉 Entregaste todos los pedidos de la tanda {tanda_anterior_id}.",
                    "Por ahora no hay más tandas, quedaste *disponible*.",
                    "",
                    "👷 *Menú repartidor*",
                    "1️⃣ Ver mi tanda actual",
                    "2️⃣ Marcar pedido como entregado",
                    "3️⃣ Estado general",
                ]
                return msg

            # Caso 2: cambió/nueva de tanda
            if tanda_actual.id != tanda_anterior_id:
                pedidos_pendientes_nueva = [
                    p for p in tanda_actual.pedidos if p.estado != "entregado"
                ]

                msg += [
                    "",
                    f"🎉 Terminaste la tanda {tanda_anterior_id}.",
                    f"📦 Se te asignó una nueva tanda *{tanda_actual.id}* "
                    f"con {len(pedidos_pendientes_nueva)} pedidos.",
                    "",
                    "📋 Pedidos de tu nueva tanda:",
                ]

                for i, p in enumerate(pedidos_pendientes_nueva, start=1):
                    msg.append(f"{i}. Pedido {p.id} - ${p.total} - {p.wa_id_cliente}")

                msg += [
                    "",
                    "Escribí el número de un pedido para marcarlo como entregado,",
                    "o mandá *0* para volver al menú.",
                ]
                session.waiting_for = WAITING_REPARTIDOR_MARCAR
                return msg

            pedidos_pendientes_restantes = [
                p for p in tanda_actual.pedidos if p.estado != "entregado"
            ]

            if not pedidos_pendientes_restantes:

                session.waiting_for = None
                msg += [
                    "",
                    "🎉 Entregaste todos los pedidos de esta tanda.",
                    "Si hay otra tanda en espera, se te asignará automáticamente.",
                    "",
                    "👷 *Menú repartidor*",
                    "1️⃣ Ver mi tanda actual",
                    "2️⃣ Marcar pedido como entregado",
                    "3️⃣ Estado general",
                ]
                return msg

            msg += [
                "",
                "📋 Pedidos pendientes en esta tanda:",
            ]

            for i, p in enumerate(pedidos_pendientes_restantes, start=1):
                msg.append(f"{i}. Pedido {p.id} - ${p.total} - {p.wa_id_cliente}")

            msg += [
                "",
                "Escribí otro número para marcar otro pedido, o *0* para volver al menú.",
            ]

            session.waiting_for = WAITING_REPARTIDOR_MARCAR
            return msg

        # COMANDOS GLOBALES DEL REPARTIDOR
        if lower in ("/start", "hola", "menu"):
            session.waiting_for = None
            return [
                "👷 *Modo repartidor*",
                "",
                "1️⃣ Ver mi tanda actual",
                "2️⃣ Marcar pedido como entregado",
                "3️⃣ Estado general",
                "",
                "Respondé con una opción.",
            ]

        # OPCIÓN 1: VER TANDA ACTUAL
        if lower == "1":
            tanda = repartidor.tanda_actual
            if not tanda:
                return ["📭 No tenés ninguna tanda asignada por ahora."]

            pedidos_pendientes = [p for p in tanda.pedidos if p.estado != "entregado"]
            entregados = [p for p in tanda.pedidos if p.estado == "entregado"]

            lineas = [
                f"📦 Tanda asignada: {tanda.id}",
                f"Zona: {tanda.zona}",
                f"Total pedidos: {len(tanda.pedidos)}",
                f"Pendientes: {len(pedidos_pendientes)} · Entregados: {len(entregados)}",
                "",
                "📋 Pedidos pendientes:",
            ]

            if pedidos_pendientes:
                for i, pedido in enumerate(pedidos_pendientes, start=1):
                    lineas.append(
                        f"{i}. Pedido {pedido.id} - ${pedido.total} - {pedido.wa_id_cliente}"
                    )
            else:
                lineas.append("No hay pedidos pendientes en esta tanda.")

            lineas += [
                "",
                "Para marcar un pedido como entregado, elegí la opción *2* del menú.",
            ]

            session.waiting_for = None
            return lineas

        # OPCIÓN 2: ENTRAR EN MODO MARCAR
        if lower == "2":
            tanda = repartidor.tanda_actual
            if not tanda:
                session.waiting_for = None
                return [
                    "📭 No tenés ninguna tanda asignada por ahora.",
                    "Cuando el sistema te asigne una, podés volver a esta opción.",
                ]

            pedidos_pendientes = [p for p in tanda.pedidos if p.estado != "entregado"]
            if not pedidos_pendientes:
                session.waiting_for = None
                return [
                    "No hay pedidos pendientes para marcar como entregados.",
                    "Cuando tengas pedidos pendientes en tu tanda, volvé a probar.",
                ]

            lineas = [
                "✅ Estás en el *modo marcar pedido*.",
                "",
                "📋 Pedidos pendientes:",
            ]

            for i, pedido in enumerate(pedidos_pendientes, start=1):
                lineas.append(
                    f"{i}. Pedido {pedido.id} - ${pedido.total} - {pedido.wa_id_cliente}"
                )

            lineas += [
                "",
                "Escribí el *número* del pedido que querés marcar como entregado.",
                "O mandá *0* para cancelar y volver al menú.",
            ]

            session.waiting_for = WAITING_REPARTIDOR_MARCAR
            return lineas

        # OPCIÓN 3: ESTADO GENERAL
        if lower == "3":
            return [
                f"🚚 Estado: {repartidor.estado}",
                f"Pedidos entregados: {repartidor.pedidos_entregados}",
            ]

        # FALLBACK MODO REPARTIDOR
        return [
            "No entendí esa opción en modo repartidor 😅",
            "",
            "👷 *Menú repartidor*",
            "1️⃣ Ver mi tanda actual",
            "2️⃣ Marcar pedido como entregado",
            "3️⃣ Estado general",
        ]


# Instancia global para que main.py pueda hacer:
# from chat import bot
bot = ChatBot()
