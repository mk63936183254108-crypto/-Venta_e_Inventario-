#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
============================================================================
 PUNTO DE VENTA E INVENTARIO DE UNA BODEGA
============================================================================
 Universidad Nacional Mayor de San Marcos
 Facultad de Ingenieria de Sistemas e Informatica
 Escuela Profesional de Ingenieria de Sistemas
 Curso   : Programacion de Computadoras I (Plan 2023) - Semestre 2026-2
 Proyecto 3: Punto de Venta e Inventario de una Bodega (Version Python)
============================================================================
"""

from dataclasses import dataclass, field
from datetime import date
import math
import os
import struct
import sys
from typing import Dict, List, Optional, Tuple

# ============================================================================
#  3.1 CONSTANTES
# ============================================================================
MAX_PRODUCTOS = 1000   # Capacidad del archivo directo
CODIGO_BASE = 1000     # Primer codigo valido
CODIGO_MAX = 1999      # Ultimo codigo valido
MAX_ITEMS = 20         # Items distintos por boleta
TASA_IGV = 0.18        # IGV (18 %)
DIAS_ALERTA = 30       # Anticipacion de la alerta de vencimiento (dias)
LONG_DESC = 40         # Longitud fija para descripciones en archivo binario
TAM_BLOQUE = 512       # Tamano de bloque en bytes para copia de respaldo

ESTADO_LIBRE = 0       # Posicion sin producto registrado
ESTADO_ACTIVO = 1      # Producto vigente en el catalogo
ESTADO_BAJA = 2        # Baja logica

ARCH_PRODUCTOS = "productos.dat"
ARCH_VENTAS = "ventas.dat"
ARCH_PROV_A = "proveedorA.dat"
ARCH_PROV_B = "proveedorB.dat"
ARCH_INGRESO = "ingreso.dat"
ARCH_RESPALDO = "productos.bak"

# Formatos binarios de tamano fijo (equivalentes a struct + sizeof en C++)
FMT_PRODUCTO = f"<i{LONG_DESC}sd6i"        # codigo, desc, precio, stock, min, fecha(3i), estado
FMT_ITEM_VENTA = f"<i{LONG_DESC}sidd"      # codProducto, desc, cantidad, precioUnit, subtotal
FMT_ITEM_PROV = f"<i{LONG_DESC}s4i"        # codigo, desc, cantidad, fecha(3i)

SIZE_PRODUCTO = struct.calcsize(FMT_PRODUCTO)          # 76 bytes
SIZE_ITEM_VENTA = struct.calcsize(FMT_ITEM_VENTA)      # 64 bytes
SIZE_ITEM_PROV = struct.calcsize(FMT_ITEM_PROV)        # 60 bytes
SIZE_BOLETA_CABECERA = struct.calcsize("<5i")          # numero, dia, mes, anio, numItems (20 bytes)
SIZE_BOLETA_PIE = struct.calcsize("<3d")               # subtotal, igv, total (24 bytes)
SIZE_BOLETA = SIZE_BOLETA_CABECERA + (MAX_ITEMS * SIZE_ITEM_VENTA) + SIZE_BOLETA_PIE  # 1324 bytes


# ============================================================================
#  3.2 REGISTROS (ESTRUCTURAS DE DATOS)
# ============================================================================
@dataclass
class Fecha:
    """Registro de fecha calendario (dia, mes, anio)."""
    dia: int = 1
    mes: int = 1
    anio: int = 2000


@dataclass
class Producto:
    """Registro de producto almacenado en el archivo directo productos.dat."""
    codigo: int = 0
    descripcion: str = ""
    precio: float = 0.0                               # Precio unitario sin IGV
    stock: int = 0
    stock_minimo: int = 0
    vencimiento: Fecha = field(default_factory=Fecha)  # Lote mas proximo a vencer
    estado: int = ESTADO_LIBRE                        # 0 libre, 1 activo, 2 baja logica


@dataclass
class ItemVenta:
    """Registro de un item dentro del carrito de compras o de una boleta."""
    cod_producto: int = 0
    descripcion: str = ""
    cantidad: int = 0
    precio_unit: float = 0.0
    subtotal: float = 0.0


@dataclass
class Boleta:
    """Registro de comprobante de venta almacenado en ventas.dat."""
    numero: int = 0
    fecha: Fecha = field(default_factory=Fecha)
    num_items: int = 0
    items: List[ItemVenta] = field(default_factory=list)
    subtotal: float = 0.0
    igv: float = 0.0
    total: float = 0.0


@dataclass
class ItemProveedor:
    """Registro de mercaderia remitido por un proveedor."""
    codigo: int = 0
    descripcion: str = ""
    cantidad: int = 0
    vencimiento: Fecha = field(default_factory=Fecha)


@dataclass
class IndiceDesc:
    """Registro de indice en memoria para busqueda binaria por descripcion."""
    descripcion: str = ""
    pos: int = 0


# ============================================================================
#  MODULO DE SERIALIZACION BINARIA DE TAMANO FIJO
# ============================================================================
def empacar_cadena(texto: str, longitud: int = LONG_DESC) -> bytes:
    """
    Codifica una cadena en un arreglo de bytes de tamano fijo.
    @param texto    (E) Cadena de texto a codificar.
    @param longitud (E) Longitud fija del campo en bytes.
    @return Secuencia de bytes rellena con nulos hasta completar longitud.
    """
    raw = texto.encode("latin-1", errors="replace")[: longitud - 1]
    return raw.ljust(longitud, b"\x00")


def desempacar_cadena(raw: bytes) -> str:
    """
    Decodifica un campo de texto binario terminado en byte nulo.
    @param raw (E) Bloque de bytes leido desde archivo binario.
    @return Cadena decodificada sin relleno nulo.
    """
    return raw.split(b"\x00", 1)[0].decode("latin-1", errors="replace")


def empacar_producto(prod: Producto) -> bytes:
    """
    Serializa un registro Producto en exactamente SIZE_PRODUCTO bytes.
    @param prod (E) Registro Producto a empaquetar.
    @return Bloque binario de tamano fijo.
    """
    return struct.pack(
        FMT_PRODUCTO,
        prod.codigo,
        empacar_cadena(prod.descripcion),
        prod.precio,
        prod.stock,
        prod.stock_minimo,
        prod.vencimiento.dia,
        prod.vencimiento.mes,
        prod.vencimiento.anio,
        prod.estado,
    )


def desempacar_producto(data: bytes) -> Producto:
    """
    Reconstruye un registro Producto a partir de un bloque de SIZE_PRODUCTO bytes.
    @param data (E) Bloque binario leido del archivo productos.dat.
    @return Registro Producto reconstruido.
    """
    cod, desc_b, precio, stock, s_min, d, m, a, est = struct.unpack(FMT_PRODUCTO, data)
    return Producto(
        codigo=cod,
        descripcion=desempacar_cadena(desc_b),
        precio=precio,
        stock=stock,
        stock_minimo=s_min,
        vencimiento=Fecha(d, m, a),
        estado=est,
    )


def empacar_item_venta(it: ItemVenta) -> bytes:
    """
    Serializa un registro ItemVenta en exactamente SIZE_ITEM_VENTA bytes.
    @param it (E) Registro ItemVenta a empaquetar.
    @return Bloque binario de tamano fijo.
    """
    return struct.pack(
        FMT_ITEM_VENTA,
        it.cod_producto,
        empacar_cadena(it.descripcion),
        it.cantidad,
        it.precio_unit,
        it.subtotal,
    )


def desempacar_item_venta(data: bytes) -> ItemVenta:
    """
    Reconstruye un registro ItemVenta desde un bloque binario.
    @param data (E) Bloque de SIZE_ITEM_VENTA bytes.
    @return Registro ItemVenta reconstruido.
    """
    cod, desc_b, cant, p_unit, sub = struct.unpack(FMT_ITEM_VENTA, data)
    return ItemVenta(
        cod_producto=cod,
        descripcion=desempacar_cadena(desc_b),
        cantidad=cant,
        precio_unit=p_unit,
        subtotal=sub,
    )


def empacar_boleta(bol: Boleta) -> bytes:
    """
    Serializa un registro Boleta completo (con MAX_ITEMS ranuras fijas).
    @param bol (E) Boleta a serializar.
    @return Bloque binario de SIZE_BOLETA bytes.
    """
    cabecera = struct.pack(
        "<5i",
        bol.numero,
        bol.fecha.dia,
        bol.fecha.mes,
        bol.fecha.anio,
        bol.num_items,
    )
    cuerpo = bytearray()
    for i in range(MAX_ITEMS):
        if i < len(bol.items):
            cuerpo.extend(empacar_item_venta(bol.items[i]))
        else:
            cuerpo.extend(b"\x00" * SIZE_ITEM_VENTA)
    pie = struct.pack("<3d", bol.subtotal, bol.igv, bol.total)
    return cabecera + bytes(cuerpo) + pie


def desempacar_boleta(data: bytes) -> Boleta:
    """
    Reconstruye un registro Boleta a partir de SIZE_BOLETA bytes.
    @param data (E) Bloque binario leido de ventas.dat.
    @return Registro Boleta reconstruido.
    """
    num, d, m, a, num_items = struct.unpack("<5i", data[:SIZE_BOLETA_CABECERA])
    items: List[ItemVenta] = []
    offset = SIZE_BOLETA_CABECERA
    for i in range(MAX_ITEMS):
        bloque = data[offset : offset + SIZE_ITEM_VENTA]
        offset += SIZE_ITEM_VENTA
        if i < num_items:
            items.append(desempacar_item_venta(bloque))
    sub, igv, tot = struct.unpack("<3d", data[offset : offset + SIZE_BOLETA_PIE])
    return Boleta(
        numero=num,
        fecha=Fecha(d, m, a),
        num_items=num_items,
        items=items,
        subtotal=sub,
        igv=igv,
        total=tot,
    )


def empacar_item_proveedor(it: ItemProveedor) -> bytes:
    """
    Serializa un registro ItemProveedor en SIZE_ITEM_PROV bytes.
    @param it (E) ItemProveedor a empaquetar.
    @return Bloque binario de tamano fijo.
    """
    return struct.pack(
        FMT_ITEM_PROV,
        it.codigo,
        empacar_cadena(it.descripcion),
        it.cantidad,
        it.vencimiento.dia,
        it.vencimiento.mes,
        it.vencimiento.anio,
    )


def desempacar_item_proveedor(data: bytes) -> ItemProveedor:
    """
    Reconstruye un registro ItemProveedor a partir de SIZE_ITEM_PROV bytes.
    @param data (E) Bloque binario de archivo de proveedor.
    @return Registro ItemProveedor reconstruido.
    """
    cod, desc_b, cant, d, m, a = struct.unpack(FMT_ITEM_PROV, data)
    return ItemProveedor(
        codigo=cod,
        descripcion=desempacar_cadena(desc_b),
        cantidad=cant,
        vencimiento=Fecha(d, m, a),
    )


# ============================================================================
#  MODULO DE SOPORTE: ENTRADA Y VALIDACION (RNF-02)
# ============================================================================
def leer_linea(mensaje: str = "") -> str:
    """
    Lee una linea desde la entrada estandar controlando fin de flujo (EOF).
    @param mensaje (E) Texto de solicitud mostrado al usuario.
    @return Cadena ingresada por el usuario.
    """
    try:
        return input(mensaje)
    except EOFError:
        print("\nEntrada finalizada. Saliendo del sistema...")
        raise SystemExit(0)


def convertir_entero(texto: str) -> Optional[int]:
    """
    Intenta convertir una cadena a entero valido dentro de rango de 32 bits.
    @param texto (E) Cadena ingresada.
    @return Entero convertido o None si la entrada no es valida.
    """
    t = texto.strip()
    if not t:
        return None
    try:
        v = int(t, 10)
        if v < -2000000000 or v > 2000000000:
            return None
        return v
    except ValueError:
        return None


def convertir_fecha(texto: str) -> Optional[Fecha]:
    """
    Analiza una cadena en formato 'dd mm aaaa', 'dd/mm/aaaa' o 'dd-mm-aaaa'.
    @param texto (E) Texto ingresado por el usuario.
    @return Registro Fecha o None si el formato es invalido.
    """
    limpio = texto.replace("/", " ").replace("-", " ").strip()
    partes = limpio.split()
    if len(partes) != 3:
        return None
    try:
        d, m, a = int(partes[0]), int(partes[1]), int(partes[2])
        if any(v < 0 or v > 100000 for v in (d, m, a)):
            return None
        return Fecha(d, m, a)
    except ValueError:
        return None


def leer_confirmacion(mensaje: str) -> bool:
    """
    Solicita confirmacion binaria S/N validando la respuesta.
    @param mensaje (E) Pregunta de confirmacion.
    @return True si el usuario responde S/s; False si responde N/n.
    """
    while True:
        resp = leer_linea(mensaje).strip().upper()
        if resp == "S":
            return True
        if resp == "N":
            return False
        print("Error: responda S o N.")


def leer_entero_rango(mensaje: str, minimo: int, maximo: int) -> int:
    """
    Lee un numero entero validando tipo y pertenencia al rango [minimo, maximo].
    @param mensaje (E) Indicacion para el usuario.
    @param minimo  (E) Limite inferior permitido.
    @param maximo  (E) Limite superior permitido.
    @return Entero validado dentro del rango.
    """
    while True:
        valor = convertir_entero(leer_linea(mensaje))
        if valor is None:
            print("Error: ingrese un numero entero.")
        elif valor < minimo or valor > maximo:
            print(f"Error: el valor debe estar entre {minimo} y {maximo}.")
        else:
            return valor


def leer_real_positivo(mensaje: str) -> float:
    """
    Lee un numero real positivo aceptando punto o coma decimal.
    @param mensaje (E) Indicacion para el usuario.
    @return Numero real mayor que cero y menor o igual a 1 000 000.
    """
    while True:
        texto = leer_linea(mensaje).strip().replace(",", ".")
        if not texto:
            print("Error: ingrese un numero.")
            continue
        try:
            valor = float(texto)
            if math.isnan(valor) or math.isinf(valor):
                print("Error: ingrese un numero valido.")
            elif valor <= 0:
                print("Error: el valor debe ser mayor que 0.")
            elif valor > 1000000.0:
                print("Error: el valor es demasiado grande.")
            else:
                return valor
        except ValueError:
            print("Error: ingrese un numero valido.")


def leer_cadena(mensaje: str) -> str:
    """
    Lee una cadena no vacia con longitud maxima (LONG_DESC - 1) y la normaliza a mayusculas.
    @param mensaje (E) Indicacion para el usuario.
    @return Cadena recortada y en mayusculas.
    """
    while True:
        texto = leer_linea(mensaje).strip()
        if not texto:
            print("Error: el campo no puede estar vacio.")
        elif len(texto) >= LONG_DESC:
            print(f"Error: maximo {LONG_DESC - 1} caracteres.")
        else:
            return texto.upper()


def es_bisiesto(anio: int) -> bool:
    """
    Determina si un anio es bisiesto segun el calendario gregoriano.
    @param anio (E) Anio a evaluar.
    @return True si el anio es bisiesto, False en caso contrario.
    """
    return (anio % 4 == 0 and anio % 100 != 0) or (anio % 400 == 0)


def es_fecha_valida(f: Fecha) -> bool:
    """
    Verifica si una fecha existe en el calendario (anios 2000 a 2100).
    @param f (E) Registro Fecha a validar.
    @return True si la fecha es real, False en caso contrario.
    """
    dias_mes = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    if f.anio < 2000 or f.anio > 2100:
        return False
    if f.mes < 1 or f.mes > 12:
        return False
    tope = dias_mes[f.mes - 1]
    if f.mes == 2 and es_bisiesto(f.anio):
        tope = 29
    return 1 <= f.dia <= tope


def leer_fecha_valida(mensaje: str) -> Fecha:
    """
    Solicita reiteradamente una fecha hasta que tenga formato y valores reales.
    @param mensaje (E) Indicacion para el usuario.
    @return Registro Fecha validado.
    """
    while True:
        f = convertir_fecha(leer_linea(mensaje))
        if f is None:
            print("Error: use el formato dd mm aaaa (ejemplo: 15 03 2027).")
        elif not es_fecha_valida(f):
            print("Error: fecha inexistente (anio entre 2000 y 2100).")
        else:
            return f


def es_codigo_valido(cod: int) -> bool:
    """
    Comprueba si un codigo pertenece al rango permitido [CODIGO_BASE, CODIGO_MAX].
    @param cod (E) Codigo de producto.
    @return True si es valido, False si esta fuera de rango.
    """
    return CODIGO_BASE <= cod <= CODIGO_MAX


# ============================================================================
#  MODULO DE SOPORTE: FECHAS, CONSOLA Y REDONDEO
# ============================================================================
def obtener_fecha_hoy() -> Fecha:
    """
    Obtiene la fecha actual del sistema operativo.
    @return Registro Fecha correspondiente al dia de hoy.
    """
    hoy = date.today()
    return Fecha(hoy.day, hoy.month, hoy.year)


def dias_acumulados(f: Fecha) -> int:
    """
    Calcula los dias transcurridos desde el 01/01/2000 hasta la fecha f.
    @param f (E) Fecha a convertir en dias acumulados.
    @return Numero entero de dias acumulados.
    """
    acum = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    total = 0
    for a in range(2000, f.anio):
        total += 366 if es_bisiesto(a) else 365
    total += acum[f.mes - 1] + f.dia
    if f.mes > 2 and es_bisiesto(f.anio):
        total += 1
    return total


def comparar_fechas(a: Fecha, b: Fecha) -> int:
    """
    Compara cronologicamente dos fechas.
    @param a (E) Primera fecha.
    @param b (E) Segunda fecha.
    @return -1 si a < b, 1 si a > b, 0 si son iguales.
    """
    if a.anio != b.anio:
        return -1 if a.anio < b.anio else 1
    if a.mes != b.mes:
        return -1 if a.mes < b.mes else 1
    if a.dia != b.dia:
        return -1 if a.dia < b.dia else 1
    return 0


def fechas_iguales(a: Fecha, b: Fecha) -> bool:
    """
    Determina si dos fechas representan exactamente el mismo dia.
    @param a (E) Primera fecha.
    @param b (E) Segunda fecha.
    @return True si ambas fechas coinciden.
    """
    return comparar_fechas(a, b) == 0


def formatear_fecha(f: Fecha) -> str:
    """
    Formatea una fecha como 'dd/mm/aaaa'.
    @param f (E) Registro Fecha.
    @return Cadena formateada con ceros a la izquierda.
    """
    return f"{f.dia:02d}/{f.mes:02d}/{f.anio:04d}"


def limpiar_pantalla() -> None:
    """Limpia la consola cuando se ejecuta en una terminal interactiva."""
    if sys.stdout.isatty():
        os.system("cls" if os.name == "nt" else "clear")


def pausar() -> None:
    """Detiene la ejecucion hasta que el usuario presione ENTER."""
    leer_linea("\nPresione ENTER para continuar...")


def encabezado(titulo: str) -> None:
    """
    Imprime un encabezado estandarizado para menus y pantallas.
    @param titulo (E) Titulo de la seccion.
    """
    print("\n============================================")
    print(f"  {titulo}")
    print("============================================")


def redondear(valor: float) -> float:
    """
    Redondea un importe monetario a 2 decimales (metodo comercial).
    @param valor (E) Importe real sin redondear.
    @return Importe redondeado a 2 cifras decimales.
    """
    return math.floor(valor * 100.0 + 0.5 + 1e-9) / 100.0


# ============================================================================
#  MODULO DE ACCESO DIRECTO A productos.dat
# ============================================================================
def existe_archivo(nombre: str) -> bool:
    """
    Comprueba si un archivo existe en disco.
    @param nombre (E) Ruta o nombre del archivo.
    @return True si el archivo existe y es regular.
    """
    return os.path.isfile(nombre)


def crear_proveedores_de_prueba() -> None:
    """
    Genera proveedorA.dat y proveedorB.dat con datos ficticios ordenados por codigo
    si aun no existen.
    """
    if not existe_archivo(ARCH_PROV_A):
        with open(ARCH_PROV_A, "wb") as fa:
            fa.write(empacar_item_proveedor(ItemProveedor(1001, "ARROZ 1 KG", 10, Fecha(15, 3, 2027))))
            fa.write(empacar_item_proveedor(ItemProveedor(1003, "LECHE 400 G", 8, Fecha(12, 12, 2026))))

    if not existe_archivo(ARCH_PROV_B):
        with open(ARCH_PROV_B, "wb") as fb:
            fb.write(empacar_item_proveedor(ItemProveedor(1002, "ACEITE 1 L", 20, Fecha(30, 6, 2027))))
            fb.write(empacar_item_proveedor(ItemProveedor(1003, "LECHE 400 G", 4, Fecha(15, 3, 2027))))


def crear_archivos_si_no_existen() -> None:
    """
    Inicializa productos.dat con MAX_PRODUCTOS ranuras libres (estado = 0),
    ventas.dat vacio y los archivos de proveedor de prueba si no existen.
    """
    if not existe_archivo(ARCH_PRODUCTOS):
        vacio = empacar_producto(Producto())
        try:
            with open(ARCH_PRODUCTOS, "wb") as arch:
                for _ in range(MAX_PRODUCTOS):
                    arch.write(vacio)
        except OSError:
            print("Error: no se pudo crear productos.dat.")

    if not existe_archivo(ARCH_VENTAS):
        with open(ARCH_VENTAS, "ab"):
            pass

    crear_proveedores_de_prueba()


def posicion_de_codigo(cod: int) -> int:
    """
    Calcula la posicion relativa (0..MAX_PRODUCTOS-1) en productos.dat a partir del codigo.
    @param cod (E) Codigo del producto.
    @return Indice de registro en el archivo directo.
    """
    return cod - CODIGO_BASE


def leer_producto(pos: int) -> Optional[Producto]:
    """
    Lee un producto mediante acceso directo por posicion (seek).
    @param pos (E) Posicion del registro en productos.dat.
    @return Registro Producto leido o None si falla el acceso.
    """
    if pos < 0 or pos >= MAX_PRODUCTOS:
        return None
    try:
        with open(ARCH_PRODUCTOS, "rb") as arch:
            arch.seek(pos * SIZE_PRODUCTO, os.SEEK_SET)
            data = arch.read(SIZE_PRODUCTO)
            if len(data) != SIZE_PRODUCTO:
                return None
            return desempacar_producto(data)
    except OSError:
        return None


def escribir_producto(pos: int, prod: Producto) -> bool:
    """
    Escribe un producto en una posicion exacta de productos.dat (seek).
    @param pos  (E) Posicion del registro en productos.dat.
    @param prod (E) Registro Producto a grabar.
    @return True si la escritura tuvo exito, False en caso contrario.
    """
    if pos < 0 or pos >= MAX_PRODUCTOS:
        return False
    try:
        with open(ARCH_PRODUCTOS, "r+b") as arch:
            arch.seek(pos * SIZE_PRODUCTO, os.SEEK_SET)
            arch.write(empacar_producto(prod))
            arch.flush()
        return True
    except OSError:
        return False


def mostrar_producto(prod: Producto) -> None:
    """
    Muestra en consola todos los campos de un producto.
    @param prod (E) Registro Producto a imprimir.
    """
    print(f"Codigo        : {prod.codigo}")
    print(f"Descripcion   : {prod.descripcion}")
    print(f"Precio (s/IGV): S/ {prod.precio:.2f}")
    print(f"Stock         : {prod.stock}")
    print(f"Stock minimo  : {prod.stock_minimo}")
    print(f"Vencimiento   : {formatear_fecha(prod.vencimiento)}")


# ============================================================================
#  RF-01: CATALOGO DE PRODUCTOS
# ============================================================================
def menu_catalogo() -> None:
    """Submenu de mantenimiento y consulta del catalogo de productos."""
    while True:
        limpiar_pantalla()
        encabezado("MENU CATALOGO")
        print("1. Alta de producto")
        print("2. Modificar producto")
        print("3. Baja logica de producto")
        print("4. Consultar por codigo")
        print("5. Consultar por descripcion")
        print("6. Listar catalogo activo")
        print("0. Volver")
        opcion = leer_entero_rango("Seleccione una opcion: ", 0, 6)

        if opcion == 0:
            break
        elif opcion == 1:
            alta_producto()
        elif opcion == 2:
            modificar_producto()
        elif opcion == 3:
            baja_producto()
        elif opcion == 4:
            consultar_por_codigo()
        elif opcion == 5:
            consultar_por_descripcion()
        elif opcion == 6:
            listar_catalogo()
        pausar()


def alta_producto() -> None:
    """Registra un producto nuevo en una posicion libre o dada de baja."""
    encabezado("ALTA DE PRODUCTO")
    cod = leer_entero_rango(f"Codigo ({CODIGO_BASE}-{CODIGO_MAX}): ", CODIGO_BASE, CODIGO_MAX)
    pos = posicion_de_codigo(cod)
    prod = leer_producto(pos)

    if prod is None:
        print("Error: no se pudo acceder al archivo de productos.")
        return
    if prod.estado == ESTADO_ACTIVO:
        print(f"Error: ya existe un producto activo con el codigo {cod}.")
        return
    if prod.estado == ESTADO_BAJA:
        print(f"Aviso: el codigo {cod} pertenecia a un producto dado de baja ({prod.descripcion}).")
        if not leer_confirmacion("Desea reutilizar este codigo? (S/N): "):
            return

    nuevo = Producto(
        codigo=cod,
        descripcion=leer_cadena(f"Descripcion (max. {LONG_DESC - 1} caracteres): "),
        precio=redondear(leer_real_positivo("Precio unitario sin IGV (S/): ")),
        stock=leer_entero_rango("Stock inicial: ", 0, 100000),
        stock_minimo=leer_entero_rango("Stock minimo: ", 0, 100000),
        vencimiento=leer_fecha_valida("Fecha de vencimiento (dd mm aaaa): "),
        estado=ESTADO_ACTIVO,
    )

    if escribir_producto(pos, nuevo):
        print("\nProducto registrado correctamente.")
    else:
        print("\nError: no se pudo guardar el producto.")


def modificar_producto() -> None:
    """Permite editar los campos de un producto activo existente."""
    encabezado("MODIFICAR PRODUCTO")
    cod = leer_entero_rango(f"Codigo del producto ({CODIGO_BASE}-{CODIGO_MAX}): ", CODIGO_BASE, CODIGO_MAX)
    pos = posicion_de_codigo(cod)
    prod = leer_producto(pos)

    if prod is None or prod.estado != ESTADO_ACTIVO:
        print(f"Error: no existe un producto activo con el codigo {cod}.")
        return

    print("\n--- Datos actuales ---")
    mostrar_producto(prod)

    print("\nCampo a modificar:")
    print("1. Descripcion")
    print("2. Precio (s/IGV)")
    print("3. Stock actual")
    print("4. Stock minimo")
    print("5. Fecha de vencimiento")
    print("0. Cancelar")
    opcion = leer_entero_rango("Seleccione una opcion: ", 0, 5)

    if opcion == 0:
        print("Modificacion cancelada.")
        return
    elif opcion == 1:
        prod.descripcion = leer_cadena("Nueva descripcion: ")
    elif opcion == 2:
        prod.precio = redondear(leer_real_positivo("Nuevo precio sin IGV (S/): "))
    elif opcion == 3:
        prod.stock = leer_entero_rango("Nuevo stock actual: ", 0, 100000)
    elif opcion == 4:
        prod.stock_minimo = leer_entero_rango("Nuevo stock minimo: ", 0, 100000)
    elif opcion == 5:
        prod.vencimiento = leer_fecha_valida("Nueva fecha de vencimiento (dd mm aaaa): ")

    if escribir_producto(pos, prod):
        print("\nProducto actualizado correctamente.")
    else:
        print("\nError: no se pudo actualizar el archivo.")


def baja_producto() -> None:
    """Realiza la baja logica (estado = ESTADO_BAJA) de un producto activo."""
    encabezado("BAJA DE PRODUCTO")
    cod = leer_entero_rango(f"Codigo del producto ({CODIGO_BASE}-{CODIGO_MAX}): ", CODIGO_BASE, CODIGO_MAX)
    pos = posicion_de_codigo(cod)
    prod = leer_producto(pos)

    if prod is None or prod.estado != ESTADO_ACTIVO:
        print(f"Error: no existe un producto activo con el codigo {cod}.")
        return

    print("\n--- Producto seleccionado ---")
    mostrar_producto(prod)

    if leer_confirmacion("\nConfirma dar de baja este producto? (S/N): "):
        prod.estado = ESTADO_BAJA
        if escribir_producto(pos, prod):
            print("Producto dado de baja logicamente.")
        else:
            print("Error: no se pudo actualizar el estado.")
    else:
        print("Operacion cancelada.")


def consultar_por_codigo() -> None:
    """Busca y muestra un producto activo mediante acceso directo por codigo."""
    encabezado("CONSULTAR PRODUCTO POR CODIGO")
    cod = leer_entero_rango(f"Codigo ({CODIGO_BASE}-{CODIGO_MAX}): ", CODIGO_BASE, CODIGO_MAX)
    pos = posicion_de_codigo(cod)
    prod = leer_producto(pos)

    if prod is not None and prod.estado == ESTADO_ACTIVO:
        print()
        mostrar_producto(prod)
    else:
        print(f"No se encontro ningun producto activo con el codigo {cod}.")


def cargar_indice() -> List[IndiceDesc]:
    """
    Carga en memoria un indice (descripcion, pos) de todos los productos activos.
    @return Lista de registros IndiceDesc.
    """
    indice: List[IndiceDesc] = []
    if not existe_archivo(ARCH_PRODUCTOS):
        return indice
    with open(ARCH_PRODUCTOS, "rb") as arch:
        pos = 0
        while len(indice) < MAX_PRODUCTOS:
            data = arch.read(SIZE_PRODUCTO)
            if len(data) != SIZE_PRODUCTO:
                break
            prod = desempacar_producto(data)
            if prod.estado == ESTADO_ACTIVO:
                indice.append(IndiceDesc(prod.descripcion, pos))
            pos += 1
    return indice


def ordenar_indice(indice: List[IndiceDesc]) -> None:
    """
    Ordena alfabeticamente por descripcion el arreglo de indices (Metodo Burbuja).
    @param indice (E/S) Lista de registros IndiceDesc a ordenar in-situ.
    """
    n = len(indice)
    for i in range(n - 1):
        for j in range(n - 1 - i):
            if indice[j].descripcion > indice[j + 1].descripcion:
                indice[j], indice[j + 1] = indice[j + 1], indice[j]


def busqueda_binaria_rec(indice: List[IndiceDesc], izq: int, der: int, clave: str) -> int:
    """
    Busqueda binaria recursiva sobre el indice ordenado por descripcion.
    @param indice (E) Lista ordenada de IndiceDesc.
    @param izq    (E) Indice izquierdo del subarreglo.
    @param der    (E) Indice derecho del subarreglo.
    @param clave  (E) Descripcion exacta buscada.
    @return Posicion en productos.dat si existe; -1 si no se encuentra.
    """
    if izq > der:
        return -1
    mid = izq + (der - izq) // 2
    if clave == indice[mid].descripcion:
        return indice[mid].pos
    if clave < indice[mid].descripcion:
        return busqueda_binaria_rec(indice, izq, mid - 1, clave)
    return busqueda_binaria_rec(indice, mid + 1, der, clave)


def consultar_por_descripcion() -> None:
    """Consulta un producto activo buscando su descripcion en el indice ordenado."""
    encabezado("CONSULTAR PRODUCTO POR DESCRIPCION")
    indice = cargar_indice()
    if not indice:
        print("El catalogo no tiene productos activos.")
        return

    ordenar_indice(indice)
    clave = leer_cadena("Ingrese descripcion a buscar: ")
    pos = busqueda_binaria_rec(indice, 0, len(indice) - 1, clave)

    if pos != -1:
        prod = leer_producto(pos)
        if prod is not None and prod.estado == ESTADO_ACTIVO:
            print()
            mostrar_producto(prod)
            return
    print(f'No se encontro ningun producto activo con la descripcion "{clave}".')


def listar_catalogo() -> None:
    """Lista en tabla todos los productos activos del archivo productos.dat."""
    encabezado("LISTADO DE CATALOGO ACTIVO")
    if not existe_archivo(ARCH_PRODUCTOS):
        print("No se pudo abrir el archivo de productos.")
        return

    print(f"{'COD':<7}{'DESCRIPCION':<{LONG_DESC}}{'P.s/IGV':>10}{'STOCK':>8}{'MIN':>8}   VENCIMIENTO")
    print("-" * 82)
    activos = 0
    with open(ARCH_PRODUCTOS, "rb") as arch:
        while True:
            data = arch.read(SIZE_PRODUCTO)
            if len(data) != SIZE_PRODUCTO:
                break
            prod = desempacar_producto(data)
            if prod.estado == ESTADO_ACTIVO:
                print(
                    f"{prod.codigo:<7}{prod.descripcion:<{LONG_DESC}}"
                    f"{prod.precio:>10.2f}{prod.stock:>8}{prod.stock_minimo:>8}"
                    f"   {formatear_fecha(prod.vencimiento)}"
                )
                activos += 1
    print("-" * 82)
    if activos == 0:
        print("No hay productos activos en el catalogo.")
    else:
        print(f"Total de productos activos: {activos}")


# ============================================================================
#  RF-02, RF-03, RF-04: VENTAS, CARRITO Y BOLETA (INTEGRIDAD RNF-05)
# ============================================================================
def menu_ventas() -> None:
    """Submenu del modulo de ventas."""
    while True:
        limpiar_pantalla()
        encabezado("MENU VENTAS")
        print("1. Registrar nueva venta")
        print("2. Consultar boleta por numero")
        print("0. Volver")
        opcion = leer_entero_rango("Seleccione una opcion: ", 0, 2)

        if opcion == 0:
            break
        elif opcion == 1:
            nueva_venta()
        elif opcion == 2:
            consultar_boleta()
        pausar()


def buscar_en_carrito(carrito: List[ItemVenta], cod: int) -> Optional[ItemVenta]:
    """
    Busca un producto en el carrito recorriendolo mediante iterador/referencia.
    @param carrito (E) Lista de items actualmente en el carrito.
    @param cod     (E) Codigo del producto buscado.
    @return Referencia al ItemVenta encontrado o None si no esta en el carrito.
    """
    puntero = iter(carrito)
    for item in puntero:
        if item.cod_producto == cod:
            return item
    return None


def agregar_al_carrito(carrito: List[ItemVenta], prod: Producto, cant: int) -> None:
    """
    Agrega un producto al carrito o incrementa la cantidad si ya estaba presente.
    @param carrito (E/S) Arreglo dinamico de items del carrito.
    @param prod    (E)   Registro Producto a vender.
    @param cant    (E)   Cantidad de unidades a agregar.
    """
    existente = buscar_en_carrito(carrito, prod.codigo)
    if existente is not None:
        existente.cantidad += cant
        existente.subtotal = redondear(existente.cantidad * existente.precio_unit)
    else:
        carrito.append(
            ItemVenta(
                cod_producto=prod.codigo,
                descripcion=prod.descripcion,
                cantidad=cant,
                precio_unit=prod.precio,
                subtotal=redondear(cant * prod.precio),
            )
        )


def quitar_del_carrito(carrito: List[ItemVenta]) -> None:
    """
    Permite retirar o reducir unidades de un producto del carrito actual.
    @param carrito (E/S) Arreglo de items del carrito.
    """
    if not carrito:
        print("El carrito esta vacio.")
        return
    cod = leer_entero_rango(f"Codigo del producto a quitar ({CODIGO_BASE}-{CODIGO_MAX}): ", CODIGO_BASE, CODIGO_MAX)
    item = buscar_en_carrito(carrito, cod)
    if item is None:
        print("Ese producto no se encuentra en el carrito.")
        return

    if item.cantidad == 1 or leer_confirmacion(f"Tiene {item.cantidad} uds. Desea retirar todas? (S/N): "):
        carrito.remove(item)
        print("Producto retirado del carrito.")
    else:
        quitar = leer_entero_rango(f"Cuantas unidades retirar (1-{item.cantidad - 1}): ", 1, item.cantidad - 1)
        item.cantidad -= quitar
        item.subtotal = redondear(item.cantidad * item.precio_unit)
        print("Cantidad actualizada en el carrito.")


def calcular_totales(carrito: List[ItemVenta], totales_ref: Dict[str, float]) -> None:
    """
    Calcula subtotal, IGV (18 %) y total recorriendo el carrito con iterador
    y devolviendo los importes en un diccionario pasado por referencia.
    @param carrito     (E)   Lista de items en el carrito.
    @param totales_ref (E/S) Diccionario donde se almacenan subtotal, igv y total.
    """
    subtotal = 0.0
    puntero = iter(carrito)
    for item in puntero:
        subtotal = redondear(subtotal + item.subtotal)

    igv = redondear(subtotal * TASA_IGV)
    total = redondear(subtotal + igv)

    totales_ref["subtotal"] = subtotal
    totales_ref["igv"] = igv
    totales_ref["total"] = total


def mostrar_carrito(carrito: List[ItemVenta]) -> None:
    """
    Muestra el detalle actual del carrito de compras y sus importes calculados.
    @param carrito (E) Lista de items en el carrito.
    """
    print("\n--- CARRITO DE COMPRAS ---")
    if not carrito:
        print("(Carrito vacio)")
        return

    print(f"{'COD':<7}{'DESCRIPCION':<{LONG_DESC}}{'CANT':>6}{'P.UNIT':>10}{'SUBTOTAL':>11}")
    print("-" * 74)
    puntero = iter(carrito)
    for item in puntero:
        print(
            f"{item.cod_producto:<7}{item.descripcion:<{LONG_DESC}}"
            f"{item.cantidad:>6}{item.precio_unit:>10.2f}{item.subtotal:>11.2f}"
        )
    print("-" * 74)

    totales: Dict[str, float] = {}
    calcular_totales(carrito, totales)
    print(f"{'Subtotal (s/IGV):':>62} S/ {totales['subtotal']:>8.2f}")
    print(f"{'IGV (18%):':>62} S/ {totales['igv']:>8.2f}")
    print(f"{'TOTAL A PAGAR:':>62} S/ {totales['total']:>8.2f}")


def reponer_stock(carrito: List[ItemVenta]) -> None:
    """
    Repone en productos.dat las unidades de los items indicados (rollback de integridad).
    @param carrito (E) Lista de items cuyo stock debe restituirse.
    """
    for item in iter(carrito):
        pos = posicion_de_codigo(item.cod_producto)
        prod = leer_producto(pos)
        if prod is not None and prod.estado == ESTADO_ACTIVO:
            prod.stock += item.cantidad
            escribir_producto(pos, prod)


def descontar_stock(carrito: List[ItemVenta]) -> bool:
    """
    Descuenta atomicamente del inventario las cantidades del carrito.
    Si falla un producto, revierte los descuentos previos.
    @param carrito (E) Lista de items vendidos.
    @return True si todos los productos fueron descontados; False si fallo alguno.
    """
    descontados: List[ItemVenta] = []
    for item in iter(carrito):
        pos = posicion_de_codigo(item.cod_producto)
        prod = leer_producto(pos)
        if prod is None or prod.estado != ESTADO_ACTIVO or prod.stock < item.cantidad:
            reponer_stock(descontados)
            return False
        prod.stock -= item.cantidad
        if not escribir_producto(pos, prod):
            reponer_stock(descontados)
            return False
        descontados.append(item)
    return True


def siguiente_numero_boleta() -> int:
    """
    Calcula el numero correlativo de la siguiente boleta segun ventas.dat.
    @return Numero entero correlativo (>= 1).
    """
    if not existe_archivo(ARCH_VENTAS):
        return 1
    return (os.path.getsize(ARCH_VENTAS) // SIZE_BOLETA) + 1


def guardar_boleta(bol: Boleta) -> bool:
    """
    Agrega una boleta al final del archivo binario ventas.dat.
    @param bol (E) Registro Boleta a persistir.
    @return True si se guardo correctamente, False en caso de error de E/S.
    """
    try:
        with open(ARCH_VENTAS, "ab") as arch:
            arch.write(empacar_boleta(bol))
            arch.flush()
        return True
    except OSError:
        return False


def emitir_boleta(bol: Boleta) -> None:
    """
    Imprime en pantalla el formato completo de la boleta de venta.
    @param bol (E) Registro Boleta a mostrar.
    """
    print("\n====================================================")
    print("               BOLETA DE VENTA - BODEGA             ")
    print("====================================================")
    print(f"Boleta Nro : {bol.numero:06d}")
    print(f"Fecha      : {formatear_fecha(bol.fecha)}")
    print("----------------------------------------------------")
    print(f"{'COD':<6}{'DESCRIPCION':<24}{'CANT':>5}{'P.U.':>8}{'IMP.':>9}")
    print("----------------------------------------------------")
    for item in bol.items:
        print(
            f"{item.cod_producto:<6}{item.descripcion[:23]:<24}"
            f"{item.cantidad:>5}{item.precio_unit:>8.2f}{item.subtotal:>9.2f}"
        )
    print("----------------------------------------------------")
    print(f"{'Subtotal (sin IGV):':<40} S/ {bol.subtotal:>8.2f}")
    print(f"{'IGV (18%):':<40} S/ {bol.igv:>8.2f}")
    print(f"{'TOTAL:':<40} S/ {bol.total:>8.2f}")
    print("====================================================")
    print("             Gracias por su compra!                 ")
    print("====================================================")


def avisar_stock_bajo(carrito: List[ItemVenta]) -> None:
    """
    Verifica despues de la venta si algun producto vendido quedo bajo el stock minimo.
    @param carrito (E) Items involucrados en la venta recien confirmada.
    """
    alertas: List[Producto] = []
    for item in iter(carrito):
        pos = posicion_de_codigo(item.cod_producto)
        prod = leer_producto(pos)
        if prod is not None and prod.estado == ESTADO_ACTIVO and prod.stock < prod.stock_minimo:
            alertas.append(prod)

    if alertas:
        print("\n[ALERTA: PRODUCTOS BAJO EL STOCK MINIMO]")
        for p in alertas:
            print(f" - {p.codigo} {p.descripcion}: stock actual {p.stock} (minimo: {p.stock_minimo})")


def nueva_venta() -> None:
    """
    Gestiona el flujo completo de una venta con carrito (hasta MAX_ITEMS items),
    validando stock disponible y vigencia, descontando stock y emitiendo boleta.
    """
    carrito: List[ItemVenta] = []
    hoy = obtener_fecha_hoy()

    while True:
        limpiar_pantalla()
        encabezado("REGISTRAR NUEVA VENTA")
        mostrar_carrito(carrito)
        print("\n1. Agregar producto al carrito")
        print("2. Quitar / reducir producto del carrito")
        print("3. Confirmar venta y emitir boleta")
        print("0. Cancelar venta")
        op = leer_entero_rango("Seleccione una opcion: ", 0, 3)

        if op == 0:
            if not carrito or leer_confirmacion("Desea cancelar la venta actual? (S/N): "):
                print("Venta cancelada.")
                return
        elif op == 1:
            cod = leer_entero_rango(f"Codigo del producto ({CODIGO_BASE}-{CODIGO_MAX}): ", CODIGO_BASE, CODIGO_MAX)
            pos = posicion_de_codigo(cod)
            prod = leer_producto(pos)

            if prod is None or prod.estado != ESTADO_ACTIVO:
                print(f"Error: no existe un producto activo con el codigo {cod}.")
                pausar()
                continue

            # Verificar limite de items distintos solo si el producto aun no esta en el carrito
            en_carrito = buscar_en_carrito(carrito, cod)
            if en_carrito is None and len(carrito) >= MAX_ITEMS:
                print(f"Error: la boleta admite maximo {MAX_ITEMS} items distintos.")
                pausar()
                continue

            if prod.precio <= 0:
                print("Error: el producto tiene precio S/ 0.00. Actualicelo en Catalogo antes de vender.")
                pausar()
                continue

            # Validacion de vigencia (evitar vender productos vencidos)
            est_venc = estado_vencimiento(prod.vencimiento, hoy)
            if est_venc < 0:
                print(
                    f"Error: el producto {prod.descripcion} esta VENCIDO "
                    f"({formatear_fecha(prod.vencimiento)}) y no puede venderse."
                )
                pausar()
                continue
            if est_venc > 0:
                dias_rest = dias_acumulados(prod.vencimiento) - dias_acumulados(hoy)
                print(f"Aviso: producto por vencer en {dias_rest} dias ({formatear_fecha(prod.vencimiento)}).")

            ya_en_carrito = en_carrito.cantidad if en_carrito is not None else 0
            disponible = prod.stock - ya_en_carrito
            if disponible <= 0:
                print(f"Error: stock insuficiente (disponible: {prod.stock}, en carrito: {ya_en_carrito}).")
                pausar()
                continue

            print(f"Producto: {prod.descripcion} | Precio s/IGV: S/ {prod.precio:.2f} | Disponible: {disponible}")
            cant = leer_entero_rango(f"Cantidad a vender (1-{disponible}): ", 1, disponible)
            agregar_al_carrito(carrito, prod, cant)
            print("Producto agregado al carrito.")
            pausar()
        elif op == 2:
            quitar_del_carrito(carrito)
            pausar()
        elif op == 3:
            if not carrito:
                print("Error: el carrito esta vacio.")
                pausar()
                continue

            totales: Dict[str, float] = {}
            calcular_totales(carrito, totales)
            if not leer_confirmacion(f"Confirma emitir la boleta por S/ {totales['total']:.2f}? (S/N): "):
                continue

            if not descontar_stock(carrito):
                print("Error: no se pudo descontar el stock (verifique disponibilidad).")
                pausar()
                continue

            boleta = Boleta(
                numero=siguiente_numero_boleta(),
                fecha=hoy,
                num_items=len(carrito),
                items=list(carrito),
                subtotal=totales["subtotal"],
                igv=totales["igv"],
                total=totales["total"],
            )

            if not guardar_boleta(boleta):
                reponer_stock(carrito)
                print("Error: no se pudo guardar la boleta. El stock fue restaurado.")
                return

            emitir_boleta(boleta)
            avisar_stock_bajo(carrito)
            return


def consultar_boleta() -> None:
    """Consulta una boleta almacenada en ventas.dat mediante acceso directo por numero."""
    encabezado("CONSULTAR BOLETA POR NUMERO")
    if not existe_archivo(ARCH_VENTAS):
        print("No hay ventas registradas.")
        return

    total_boletas = os.path.getsize(ARCH_VENTAS) // SIZE_BOLETA
    if total_boletas == 0:
        print("No hay boletas registradas.")
        return

    num = leer_entero_rango(f"Numero de boleta (1-{total_boletas}): ", 1, total_boletas)
    with open(ARCH_VENTAS, "rb") as arch:
        arch.seek((num - 1) * SIZE_BOLETA, os.SEEK_SET)
        data = arch.read(SIZE_BOLETA)
        if len(data) != SIZE_BOLETA:
            print("Error: no se pudo leer la boleta.")
            return
        emitir_boleta(desempacar_boleta(data))


# ============================================================================
#  RF-05: ALERTAS DE STOCK Y VENCIMIENTO
# ============================================================================
def menu_alertas() -> None:
    """Submenu de alertas de inventario."""
    while True:
        limpiar_pantalla()
        encabezado("MENU ALERTAS")
        print("1. Productos bajo el stock minimo")
        print(f"2. Productos vencidos o por vencer (<= {DIAS_ALERTA} dias)")
        print("0. Volver")
        opcion = leer_entero_rango("Seleccione una opcion: ", 0, 2)
        if opcion == 0:
            break
        elif opcion == 1:
            alerta_stock_minimo()
        elif opcion == 2:
            alerta_por_vencer()
        pausar()


def alerta_stock_minimo() -> None:
    """Lista los productos activos cuyo stock actual es menor al stock minimo."""
    encabezado("ALERTA: STOCK BAJO EL MINIMO")
    if not existe_archivo(ARCH_PRODUCTOS):
        print("No se pudo abrir el archivo de productos.")
        return

    encontrados = 0
    with open(ARCH_PRODUCTOS, "rb") as arch:
        while True:
            data = arch.read(SIZE_PRODUCTO)
            if len(data) != SIZE_PRODUCTO:
                break
            prod = desempacar_producto(data)
            if prod.estado == ESTADO_ACTIVO and prod.stock < prod.stock_minimo:
                print(
                    f"{prod.codigo}  {prod.descripcion:<40}"
                    f" Stock: {prod.stock}  Minimo: {prod.stock_minimo}"
                )
                encontrados += 1
    if encontrados == 0:
        print("No hay productos bajo el stock minimo.")


def estado_vencimiento(venc: Fecha, hoy: Fecha) -> int:
    """
    Clasifica la vigencia de un producto respecto a la fecha actual.
    @param venc (E) Fecha de vencimiento del producto.
    @param hoy  (E) Fecha actual.
    @return -1 si esta vencido, 1 si vence en <= DIAS_ALERTA dias, 0 si esta vigente.
    """
    dias = dias_acumulados(venc) - dias_acumulados(hoy)
    if dias < 0:
        return -1
    if dias <= DIAS_ALERTA:
        return 1
    return 0


def alerta_por_vencer() -> None:
    """Lista los productos activos vencidos o proximos a vencer."""
    encabezado("ALERTA: VENCIMIENTOS")
    if not existe_archivo(ARCH_PRODUCTOS):
        print("No se pudo abrir el archivo de productos.")
        return

    hoy = obtener_fecha_hoy()
    encontrados = 0
    with open(ARCH_PRODUCTOS, "rb") as arch:
        while True:
            data = arch.read(SIZE_PRODUCTO)
            if len(data) != SIZE_PRODUCTO:
                break
            prod = desempacar_producto(data)
            if prod.estado == ESTADO_ACTIVO:
                estado = estado_vencimiento(prod.vencimiento, hoy)
                if estado != 0:
                    fecha_txt = formatear_fecha(prod.vencimiento)
                    if estado < 0:
                        etiq = "VENCIDO"
                    else:
                        dias = dias_acumulados(prod.vencimiento) - dias_acumulados(hoy)
                        etiq = f"POR VENCER ({dias} dias)"
                    print(f"{prod.codigo}  {prod.descripcion:<40} Vence: {fecha_txt}  {etiq}")
                    encontrados += 1
    if encontrados == 0:
        print("No hay productos vencidos ni por vencer.")


# ============================================================================
#  RF-06 Y RF-07: REPORTES Y CIERRE DE CAJA
# ============================================================================
def menu_reportes() -> None:
    """Submenu de reportes diarios y cierre de caja."""
    while True:
        limpiar_pantalla()
        encabezado("MENU REPORTES")
        print("1. Reporte de ventas del dia")
        print("2. Cierre de caja")
        print("0. Volver")
        opcion = leer_entero_rango("Seleccione una opcion: ", 0, 2)
        if opcion == 0:
            break
        elif opcion == 1:
            reporte_ventas_dia()
        elif opcion == 2:
            cierre_caja()
        pausar()


def reporte_ventas_dia() -> None:
    """Lista todas las boletas emitidas hoy junto con el total acumulado."""
    encabezado("REPORTE DE VENTAS DEL DIA")
    if not existe_archivo(ARCH_VENTAS):
        print("No se pudo abrir ventas.dat.")
        return

    hoy = obtener_fecha_hoy()
    total_vendido = 0.0
    num_boletas = 0

    print(f"Fecha: {formatear_fecha(hoy)}")
    print(f"{'BOLETA':<10}{'ITEMS':<8}{'TOTAL (S/)':>12}")
    with open(ARCH_VENTAS, "rb") as arch:
        while True:
            data = arch.read(SIZE_BOLETA)
            if len(data) != SIZE_BOLETA:
                break
            bol = desempacar_boleta(data)
            if fechas_iguales(bol.fecha, hoy):
                print(f"{bol.numero:<10}{bol.num_items:<8}{bol.total:>12.2f}")
                total_vendido = redondear(total_vendido + bol.total)
                num_boletas += 1

    if num_boletas == 0:
        print("No hay ventas registradas hoy.")
    else:
        print(f"Boletas: {num_boletas}   Total vendido: S/ {total_vendido:.2f}")


def producto_mas_vendido(vendidos: List[int]) -> Tuple[int, int]:
    """
    Halla la posicion del producto con mayor cantidad de unidades vendidas.
    @param vendidos (E) Arreglo de cantidades acumuladas por posicion.
    @return Tupla (pos_max, cant_max).
    """
    pos_max = 0
    cant_max = 0
    for idx, cant in enumerate(vendidos):
        if cant > cant_max:
            cant_max = cant
            pos_max = idx
    return pos_max, cant_max


def exportar_cierre(hoy: Fecha, total: float, num_boletas: int, desc: str, cant: int) -> None:
    """
    Exporta el resumen del cierre de caja al archivo de texto cierre_AAAAMMDD.txt.
    @param hoy         (E) Fecha del cierre.
    @param total       (E) Monto total vendido en el dia.
    @param num_boletas (E) Cantidad de boletas emitidas.
    @param desc        (E) Descripcion del producto mas vendido.
    @param cant        (E) Unidades vendidas de dicho producto.
    """
    nombre = f"cierre_{hoy.anio:04d}{hoy.mes:02d}{hoy.dia:02d}.txt"
    try:
        with open(nombre, "w", encoding="utf-8") as sal:
            sal.write("CIERRE DE CAJA - BODEGA\n")
            sal.write(f"Fecha: {formatear_fecha(hoy)}\n")
            sal.write(f"Total vendido: S/ {total:.2f}\n")
            sal.write(f"Boletas emitidas: {num_boletas}\n")
            sal.write(f"Producto mas vendido: {desc} ({cant} unidades)\n")
        print(f"Cierre exportado a {nombre}")
    except OSError:
        print(f"Error: no se pudo crear {nombre}.")


def cierre_caja() -> None:
    """
    Calcula el total vendido, numero de boletas y producto mas vendido del dia,
    y exporta el resultado a cierre_AAAAMMDD.txt.
    """
    encabezado("CIERRE DE CAJA")
    if not existe_archivo(ARCH_VENTAS):
        print("No se pudo abrir ventas.dat.")
        return

    hoy = obtener_fecha_hoy()
    vendidos = [0] * MAX_PRODUCTOS
    total_vendido = 0.0
    num_boletas = 0

    with open(ARCH_VENTAS, "rb") as arch:
        while True:
            data = arch.read(SIZE_BOLETA)
            if len(data) != SIZE_BOLETA:
                break
            bol = desempacar_boleta(data)
            if fechas_iguales(bol.fecha, hoy):
                total_vendido = redondear(total_vendido + bol.total)
                num_boletas += 1
                for item in bol.items:
                    idx = posicion_de_codigo(item.cod_producto)
                    if 0 <= idx < MAX_PRODUCTOS:
                        vendidos[idx] += item.cantidad

    print(f"Total vendido: S/ {total_vendido:.2f}   Boletas emitidas: {num_boletas}")
    pos_max, cant_max = producto_mas_vendido(vendidos)
    desc_mas_vendido = "SIN VENTAS"
    if cant_max > 0:
        prod = leer_producto(pos_max)
        if prod is not None:
            desc_mas_vendido = prod.descripcion
    print(f"Producto mas vendido: {desc_mas_vendido} ({cant_max} unidades)")
    exportar_cierre(hoy, total_vendido, num_boletas, desc_mas_vendido, cant_max)


# ============================================================================
#  RF-08 Y RF-09: REPOSICION DE MERCADERIA Y RESPALDO
# ============================================================================
def esta_ordenado(nombre: str) -> bool:
    """
    Verifica si un archivo de proveedor esta ordenado ascendentemente por codigo.
    @param nombre (E) Nombre del archivo binario de proveedor.
    @return True si esta ordenado, False si no existe o esta desordenado.
    """
    if not existe_archivo(nombre):
        return False
    anterior: Optional[ItemProveedor] = None
    with open(nombre, "rb") as arch:
        while True:
            data = arch.read(SIZE_ITEM_PROV)
            if len(data) != SIZE_ITEM_PROV:
                break
            actual = desempacar_item_proveedor(data)
            if anterior is not None and actual.codigo < anterior.codigo:
                return False
            anterior = actual
    return True


def intercalar_proveedores(nom_a: str, nom_b: str, nom_salida: str) -> bool:
    """
    Intercala (merge) dos archivos de proveedores ordenados por codigo en un solo archivo.
    @param nom_a      (E) Archivo del proveedor A.
    @param nom_b      (E) Archivo del proveedor B.
    @param nom_salida (E) Archivo resultante ordenado (ingreso.dat).
    @return True si el intercalado concluyo sin errores.
    """
    try:
        with open(nom_a, "rb") as fa, open(nom_b, "rb") as fb, open(nom_salida, "wb") as fs:
            buf_a = fa.read(SIZE_ITEM_PROV)
            buf_b = fb.read(SIZE_ITEM_PROV)

            while len(buf_a) == SIZE_ITEM_PROV and len(buf_b) == SIZE_ITEM_PROV:
                a = desempacar_item_proveedor(buf_a)
                b = desempacar_item_proveedor(buf_b)
                if a.codigo <= b.codigo:
                    fs.write(buf_a)
                    buf_a = fa.read(SIZE_ITEM_PROV)
                else:
                    fs.write(buf_b)
                    buf_b = fb.read(SIZE_ITEM_PROV)

            while len(buf_a) == SIZE_ITEM_PROV:
                fs.write(buf_a)
                buf_a = fa.read(SIZE_ITEM_PROV)

            while len(buf_b) == SIZE_ITEM_PROV:
                fs.write(buf_b)
                buf_b = fb.read(SIZE_ITEM_PROV)
        return True
    except OSError:
        return False


def ingresar_mercaderia() -> None:
    """
    Procesa la reposicion de mercaderia: verifica orden, intercala proveedorA.dat y
    proveedorB.dat en ingreso.dat, y actualiza productos.dat por acceso directo.
    """
    encabezado("INGRESO DE MERCADERIA DESDE PROVEEDOR")

    if not existe_archivo(ARCH_PROV_A) or not existe_archivo(ARCH_PROV_B):
        print(f"Error: faltan archivos de proveedor ({ARCH_PROV_A} / {ARCH_PROV_B}).")
        return
    if not esta_ordenado(ARCH_PROV_A):
        print(f"Error: {ARCH_PROV_A} no esta ordenado por codigo.")
        return
    if not esta_ordenado(ARCH_PROV_B):
        print(f"Error: {ARCH_PROV_B} no esta ordenado por codigo.")
        return

    if not intercalar_proveedores(ARCH_PROV_A, ARCH_PROV_B, ARCH_INGRESO):
        print("Error: no se pudo generar el archivo intercalado.")
        return
    print(f"Archivos intercalados correctamente en {ARCH_INGRESO}.\n")

    print(f"{'COD':<7}{'DESCRIPCION':<{LONG_DESC}}{'CANT':>8}   VENCIM.      ACCION")
    print("-" * 82)

    procesados = nuevos = actualizados = omitidos = 0
    with open(ARCH_INGRESO, "rb") as f_ing:
        while True:
            data = f_ing.read(SIZE_ITEM_PROV)
            if len(data) != SIZE_ITEM_PROV:
                break
            item = desempacar_item_proveedor(data)
            if not es_codigo_valido(item.codigo):
                print(
                    f"{item.codigo:<7}{item.descripcion:<{LONG_DESC}}"
                    f"{item.cantidad:>8}   ----------   OMITIDO (codigo fuera de rango)"
                )
                omitidos += 1
                continue

            pos = posicion_de_codigo(item.codigo)
            prod = leer_producto(pos)
            if prod is None:
                print(f"Error al leer la posicion {pos} del catalogo.")
                omitidos += 1
                continue

            if prod.estado == ESTADO_ACTIVO:
                stock_antes = prod.stock
                prod.stock += item.cantidad
                if stock_antes == 0 or comparar_fechas(item.vencimiento, prod.vencimiento) < 0:
                    prod.vencimiento = item.vencimiento
                if not escribir_producto(pos, prod):
                    print(f"Error al actualizar el producto {item.codigo}.")
                    omitidos += 1
                    continue
                print(
                    f"{item.codigo:<7}{item.descripcion:<{LONG_DESC}}"
                    f"{item.cantidad:>8}   {formatear_fecha(item.vencimiento)}   ACTUALIZADO"
                )
                actualizados += 1
            else:
                nuevo = Producto(
                    codigo=item.codigo,
                    descripcion=item.descripcion,
                    precio=0.0,
                    stock=item.cantidad,
                    stock_minimo=5,
                    vencimiento=item.vencimiento,
                    estado=ESTADO_ACTIVO,
                )
                if not escribir_producto(pos, nuevo):
                    print(f"Error al registrar el nuevo producto {item.codigo}.")
                    omitidos += 1
                    continue
                print(
                    f"{item.codigo:<7}{item.descripcion:<{LONG_DESC}}"
                    f"{item.cantidad:>8}   {formatear_fecha(item.vencimiento)}   NUEVO (asignar precio)"
                )
                nuevos += 1
            procesados += 1

    print("-" * 82)
    print("Resumen del ingreso de mercaderia:")
    print(f"  Items procesados : {procesados}")
    print(f"  Productos nuevos : {nuevos}")
    print(f"  Actualizados     : {actualizados}")
    print(f"  Omitidos         : {omitidos}")
    if nuevos > 0:
        print("\nAVISO: los productos nuevos tienen precio S/ 0.00.")
        print("       Use Catalogo > Modificar producto para asignarles precio.")


def copiar_archivo(origen: str, destino: str) -> bool:
    """
    Copia un archivo binario a otro leyendo y escribiendo en bloques de TAM_BLOQUE bytes.
    @param origen  (E) Ruta del archivo fuente.
    @param destino (E) Ruta del archivo destino.
    @return True si la copia fue exitosa, False en caso de error.
    """
    try:
        with open(origen, "rb") as fi, open(destino, "wb") as fo:
            while True:
                bloque = fi.read(TAM_BLOQUE)
                if not bloque:
                    break
                fo.write(bloque)
        return True
    except OSError:
        return False


def respaldar_productos() -> None:
    """Crea una copia de seguridad de productos.dat en productos.bak."""
    encabezado("RESPALDAR ARCHIVO DE PRODUCTOS")
    if not existe_archivo(ARCH_PRODUCTOS):
        print(f"Error: no existe {ARCH_PRODUCTOS}.")
        return
    if copiar_archivo(ARCH_PRODUCTOS, ARCH_RESPALDO):
        print(f"Respaldo generado correctamente en {ARCH_RESPALDO}.")
    else:
        print("Error: no se pudo crear el respaldo.")


def restaurar_productos() -> None:
    """Restaura productos.dat desde productos.bak previa confirmacion del usuario."""
    encabezado("RESTAURAR ARCHIVO DE PRODUCTOS")
    if not existe_archivo(ARCH_RESPALDO):
        print(f"Error: no existe {ARCH_RESPALDO}.")
        return
    print(f"ADVERTENCIA: se sobrescribira {ARCH_PRODUCTOS} con el contenido del respaldo.")
    print("Los cambios realizados despues del ultimo respaldo se perderan.")
    if not leer_confirmacion("Confirma la restauracion? (S/N): "):
        print("Operacion cancelada.")
        return
    if copiar_archivo(ARCH_RESPALDO, ARCH_PRODUCTOS):
        print(f"Catalogo restaurado desde {ARCH_RESPALDO}.")
    else:
        print("Error: no se pudo restaurar el archivo.")


def menu_respaldo() -> None:
    """Submenu de respaldo y restauracion del archivo de productos."""
    while True:
        limpiar_pantalla()
        encabezado("MENU RESPALDO")
        print(f"1. Respaldar productos (generar {ARCH_RESPALDO})")
        print(f"2. Restaurar productos desde {ARCH_RESPALDO}")
        print("0. Volver")
        opcion = leer_entero_rango("Seleccione una opcion: ", 0, 2)
        if opcion == 0:
            break
        elif opcion == 1:
            respaldar_productos()
        elif opcion == 2:
            restaurar_productos()
        pausar()


# ============================================================================
#  PROGRAMA PRINCIPAL
# ============================================================================
def main() -> None:
    """Punto de entrada principal del sistema de punto de venta e inventario."""
    crear_archivos_si_no_existen()

    while True:
        limpiar_pantalla()
        encabezado("PUNTO DE VENTA E INVENTARIO - BODEGA")
        print("1. CATALOGO")
        print("2. VENTAS")
        print("3. ALERTAS")
        print("4. REPORTES")
        print("5. REPOSICION")
        print("6. RESPALDO")
        print("0. Salir")
        opcion = leer_entero_rango("Seleccione una opcion: ", 0, 6)

        if opcion == 1:
            menu_catalogo()
        elif opcion == 2:
            menu_ventas()
        elif opcion == 3:
            menu_alertas()
        elif opcion == 4:
            menu_reportes()
        elif opcion == 5:
            ingresar_mercaderia()
            pausar()
        elif opcion == 6:
            menu_respaldo()
        elif opcion == 0:
            print("Saliendo del sistema...")
            break


if __name__ == "__main__":
    main()
