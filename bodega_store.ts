import fs from 'fs';
import path from 'path';

export const MAX_PRODUCTOS = 1000;
export const CODIGO_BASE = 1000;
export const CODIGO_MAX = 1999;
export const MAX_ITEMS = 20;
export const TASA_IGV = 0.18;
export const DIAS_ALERTA = 30;
export const LONG_DESC = 40;
export const TAM_BLOQUE = 512;

export const ESTADO_LIBRE = 0;
export const ESTADO_ACTIVO = 1;
export const ESTADO_BAJA = 2;

export const SIZE_PRODUCTO = 76;
export const SIZE_ITEM_VENTA = 64;
export const SIZE_BOLETA = 20 + MAX_ITEMS * SIZE_ITEM_VENTA + 24; // 1324 bytes
export const SIZE_ITEM_PROV = 60;

export const ARCH_PRODUCTOS = 'productos.dat';
export const ARCH_VENTAS = 'ventas.dat';
export const ARCH_PROV_A = 'proveedorA.dat';
export const ARCH_PROV_B = 'proveedorB.dat';
export const ARCH_INGRESO = 'ingreso.dat';
export const ARCH_RESPALDO = 'productos.bak';

export interface FechaRec {
  dia: number;
  mes: number;
  anio: number;
}

export interface ProductoRec {
  codigo: number;
  descripcion: string;
  precio: number;
  stock: number;
  stockMinimo: number;
  vencimiento: FechaRec;
  estado: number;
}

export interface ItemVentaRec {
  codProducto: number;
  descripcion: string;
  cantidad: number;
  precioUnit: number;
  subtotal: number;
}

export interface BoletaRec {
  numero: number;
  fecha: FechaRec;
  numItems: number;
  items: ItemVentaRec[];
  subtotal: number;
  igv: number;
  total: number;
}

export interface ItemProveedorRec {
  codigo: number;
  descripcion: string;
  cantidad: number;
  vencimiento: FechaRec;
}

const DATA_DIR = process.env.BODEGA_DATA_DIR
  ? path.resolve(process.env.BODEGA_DATA_DIR)
  : path.resolve(process.cwd(), 'datos_bodega');

function filePath(name: string): string {
  return path.join(DATA_DIR, name);
}

export function redondear(valor: number): number {
  return Math.floor(valor * 100 + 0.5 + 1e-9) / 100;
}

export function esBisiesto(anio: number): boolean {
  return (anio % 4 === 0 && anio % 100 !== 0) || anio % 400 === 0;
}

export function esFechaValida(f: FechaRec): boolean {
  const diasMes = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
  if (!Number.isInteger(f.anio) || f.anio < 2000 || f.anio > 2100) return false;
  if (!Number.isInteger(f.mes) || f.mes < 1 || f.mes > 12) return false;
  let tope = diasMes[f.mes - 1];
  if (f.mes === 2 && esBisiesto(f.anio)) tope = 29;
  return Number.isInteger(f.dia) && f.dia >= 1 && f.dia <= tope;
}

export function obtenerFechaHoy(): FechaRec {
  const now = new Date();
  return {
    dia: now.getDate(),
    mes: now.getMonth() + 1,
    anio: now.getFullYear(),
  };
}

export function diasAcumulados(f: FechaRec): number {
  const acum = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334];
  let total = 0;
  for (let a = 2000; a < f.anio; a++) {
    total += esBisiesto(a) ? 366 : 365;
  }
  total += acum[f.mes - 1] + f.dia;
  if (f.mes > 2 && esBisiesto(f.anio)) total += 1;
  return total;
}

export function compararFechas(a: FechaRec, b: FechaRec): number {
  if (a.anio !== b.anio) return a.anio < b.anio ? -1 : 1;
  if (a.mes !== b.mes) return a.mes < b.mes ? -1 : 1;
  if (a.dia !== b.dia) return a.dia < b.dia ? -1 : 1;
  return 0;
}

export function fechasIguales(a: FechaRec, b: FechaRec): boolean {
  return compararFechas(a, b) === 0;
}

export function formatearFecha(f: FechaRec): string {
  return `${String(f.dia).padStart(2, '0')}/${String(f.mes).padStart(2, '0')}/${String(f.anio).padStart(4, '0')}`;
}

export function estadoVencimiento(venc: FechaRec, hoy: FechaRec): -1 | 0 | 1 {
  const dias = diasAcumulados(venc) - diasAcumulados(hoy);
  if (dias < 0) return -1;
  if (dias <= DIAS_ALERTA) return 1;
  return 0;
}

export function esCodigoValido(cod: number): boolean {
  return Number.isInteger(cod) && cod >= CODIGO_BASE && cod <= CODIGO_MAX;
}

export function posicionDeCodigo(cod: number): number {
  return cod - CODIGO_BASE;
}

function writeFixedString(buf: Buffer, offset: number, text: string, len = LONG_DESC): void {
  buf.fill(0, offset, offset + len);
  const raw = Buffer.from(text, 'latin1');
  const copyLen = Math.min(raw.length, len - 1);
  raw.copy(buf, offset, 0, copyLen);
}

function readFixedString(buf: Buffer, offset: number, len = LONG_DESC): string {
  const slice = buf.subarray(offset, offset + len);
  const zeroIdx = slice.indexOf(0);
  const clean = zeroIdx === -1 ? slice : slice.subarray(0, zeroIdx);
  return clean.toString('latin1');
}

function packProducto(p: ProductoRec): Buffer {
  const buf = Buffer.alloc(SIZE_PRODUCTO);
  buf.writeInt32LE(p.codigo, 0);
  writeFixedString(buf, 4, p.descripcion, LONG_DESC);
  buf.writeDoubleLE(p.precio, 44);
  buf.writeInt32LE(p.stock, 52);
  buf.writeInt32LE(p.stockMinimo, 56);
  buf.writeInt32LE(p.vencimiento.dia, 60);
  buf.writeInt32LE(p.vencimiento.mes, 64);
  buf.writeInt32LE(p.vencimiento.anio, 68);
  buf.writeInt32LE(p.estado, 72);
  return buf;
}

function unpackProducto(buf: Buffer): ProductoRec {
  return {
    codigo: buf.readInt32LE(0),
    descripcion: readFixedString(buf, 4, LONG_DESC),
    precio: buf.readDoubleLE(44),
    stock: buf.readInt32LE(52),
    stockMinimo: buf.readInt32LE(56),
    vencimiento: {
      dia: buf.readInt32LE(60),
      mes: buf.readInt32LE(64),
      anio: buf.readInt32LE(68),
    },
    estado: buf.readInt32LE(72),
  };
}

function packItemVenta(it: ItemVentaRec): Buffer {
  const buf = Buffer.alloc(SIZE_ITEM_VENTA);
  buf.writeInt32LE(it.codProducto, 0);
  writeFixedString(buf, 4, it.descripcion, LONG_DESC);
  buf.writeInt32LE(it.cantidad, 44);
  buf.writeDoubleLE(it.precioUnit, 48);
  buf.writeDoubleLE(it.subtotal, 56);
  return buf;
}

function unpackItemVenta(buf: Buffer, offset = 0): ItemVentaRec {
  return {
    codProducto: buf.readInt32LE(offset),
    descripcion: readFixedString(buf, offset + 4, LONG_DESC),
    cantidad: buf.readInt32LE(offset + 44),
    precioUnit: buf.readDoubleLE(offset + 48),
    subtotal: buf.readDoubleLE(offset + 56),
  };
}

function packBoleta(bol: BoletaRec): Buffer {
  const buf = Buffer.alloc(SIZE_BOLETA);
  buf.writeInt32LE(bol.numero, 0);
  buf.writeInt32LE(bol.fecha.dia, 4);
  buf.writeInt32LE(bol.fecha.mes, 8);
  buf.writeInt32LE(bol.fecha.anio, 12);
  buf.writeInt32LE(bol.numItems, 16);
  for (let i = 0; i < MAX_ITEMS; i++) {
    if (i < bol.items.length) {
      packItemVenta(bol.items[i]).copy(buf, 20 + i * SIZE_ITEM_VENTA);
    }
  }
  const pieOffset = 20 + MAX_ITEMS * SIZE_ITEM_VENTA;
  buf.writeDoubleLE(bol.subtotal, pieOffset);
  buf.writeDoubleLE(bol.igv, pieOffset + 8);
  buf.writeDoubleLE(bol.total, pieOffset + 16);
  return buf;
}

function unpackBoleta(buf: Buffer): BoletaRec {
  const numItems = buf.readInt32LE(16);
  const items: ItemVentaRec[] = [];
  for (let i = 0; i < MAX_ITEMS && i < numItems; i++) {
    items.push(unpackItemVenta(buf, 20 + i * SIZE_ITEM_VENTA));
  }
  const pieOffset = 20 + MAX_ITEMS * SIZE_ITEM_VENTA;
  return {
    numero: buf.readInt32LE(0),
    fecha: {
      dia: buf.readInt32LE(4),
      mes: buf.readInt32LE(8),
      anio: buf.readInt32LE(12),
    },
    numItems,
    items,
    subtotal: buf.readDoubleLE(pieOffset),
    igv: buf.readDoubleLE(pieOffset + 8),
    total: buf.readDoubleLE(pieOffset + 16),
  };
}

function packItemProveedor(it: ItemProveedorRec): Buffer {
  const buf = Buffer.alloc(SIZE_ITEM_PROV);
  buf.writeInt32LE(it.codigo, 0);
  writeFixedString(buf, 4, it.descripcion, LONG_DESC);
  buf.writeInt32LE(it.cantidad, 44);
  buf.writeInt32LE(it.vencimiento.dia, 48);
  buf.writeInt32LE(it.vencimiento.mes, 52);
  buf.writeInt32LE(it.vencimiento.anio, 56);
  return buf;
}

function unpackItemProveedor(buf: Buffer): ItemProveedorRec {
  return {
    codigo: buf.readInt32LE(0),
    descripcion: readFixedString(buf, 4, LONG_DESC),
    cantidad: buf.readInt32LE(44),
    vencimiento: {
      dia: buf.readInt32LE(48),
      mes: buf.readInt32LE(52),
      anio: buf.readInt32LE(56),
    },
  };
}

export function existeArchivo(nombre: string): boolean {
  return fs.existsSync(filePath(nombre));
}

export function crearArchivosSiNoExisten(): void {
  if (!fs.existsSync(DATA_DIR)) {
    fs.mkdirSync(DATA_DIR, { recursive: true });
  }

  if (!existeArchivo(ARCH_PRODUCTOS)) {
    const emptyRec = Buffer.alloc(SIZE_PRODUCTO);
    const fd = fs.openSync(filePath(ARCH_PRODUCTOS), 'w');
    try {
      for (let i = 0; i < MAX_PRODUCTOS; i++) {
        fs.writeSync(fd, emptyRec);
      }
    } finally {
      fs.closeSync(fd);
    }
  }

  if (!existeArchivo(ARCH_VENTAS)) {
    fs.writeFileSync(filePath(ARCH_VENTAS), Buffer.alloc(0));
  }

  if (!existeArchivo(ARCH_PROV_A)) {
    const fd = fs.openSync(filePath(ARCH_PROV_A), 'w');
    try {
      fs.writeSync(fd, packItemProveedor({ codigo: 1001, descripcion: 'ARROZ 1 KG', cantidad: 10, vencimiento: { dia: 15, mes: 3, anio: 2027 } }));
      fs.writeSync(fd, packItemProveedor({ codigo: 1003, descripcion: 'LECHE 400 G', cantidad: 8, vencimiento: { dia: 12, mes: 12, anio: 2026 } }));
    } finally {
      fs.closeSync(fd);
    }
  }

  if (!existeArchivo(ARCH_PROV_B)) {
    const fd = fs.openSync(filePath(ARCH_PROV_B), 'w');
    try {
      fs.writeSync(fd, packItemProveedor({ codigo: 1002, descripcion: 'ACEITE 1 L', cantidad: 20, vencimiento: { dia: 30, mes: 6, anio: 2027 } }));
      fs.writeSync(fd, packItemProveedor({ codigo: 1003, descripcion: 'LECHE 400 G', cantidad: 4, vencimiento: { dia: 15, mes: 3, anio: 2027 } }));
    } finally {
      fs.closeSync(fd);
    }
  }
}

export function leerProducto(pos: number): ProductoRec | null {
  if (pos < 0 || pos >= MAX_PRODUCTOS || !existeArchivo(ARCH_PRODUCTOS)) return null;
  const fd = fs.openSync(filePath(ARCH_PRODUCTOS), 'r');
  try {
    const buf = Buffer.alloc(SIZE_PRODUCTO);
    const readBytes = fs.readSync(fd, buf, 0, SIZE_PRODUCTO, pos * SIZE_PRODUCTO);
    if (readBytes !== SIZE_PRODUCTO) return null;
    return unpackProducto(buf);
  } finally {
    fs.closeSync(fd);
  }
}

export function escribirProducto(pos: number, prod: ProductoRec): boolean {
  if (pos < 0 || pos >= MAX_PRODUCTOS || !existeArchivo(ARCH_PRODUCTOS)) return false;
  const fd = fs.openSync(filePath(ARCH_PRODUCTOS), 'r+');
  try {
    const buf = packProducto(prod);
    fs.writeSync(fd, buf, 0, SIZE_PRODUCTO, pos * SIZE_PRODUCTO);
    fs.fsyncSync(fd);
    return true;
  } finally {
    fs.closeSync(fd);
  }
}

export function leerTodosProductosActivos(): ProductoRec[] {
  crearArchivosSiNoExisten();
  const data = fs.readFileSync(filePath(ARCH_PRODUCTOS));
  const res: ProductoRec[] = [];
  for (let offset = 0; offset + SIZE_PRODUCTO <= data.length; offset += SIZE_PRODUCTO) {
    const p = unpackProducto(data.subarray(offset, offset + SIZE_PRODUCTO));
    if (p.estado === ESTADO_ACTIVO) res.push(p);
  }
  return res;
}

export interface IndiceDesc {
  descripcion: string;
  pos: number;
}

export function cargarIndice(): IndiceDesc[] {
  crearArchivosSiNoExisten();
  const data = fs.readFileSync(filePath(ARCH_PRODUCTOS));
  const indice: IndiceDesc[] = [];
  let pos = 0;
  for (let offset = 0; offset + SIZE_PRODUCTO <= data.length && pos < MAX_PRODUCTOS; offset += SIZE_PRODUCTO) {
    const p = unpackProducto(data.subarray(offset, offset + SIZE_PRODUCTO));
    if (p.estado === ESTADO_ACTIVO) {
      indice.push({ descripcion: p.descripcion, pos });
    }
    pos++;
  }
  return indice;
}

export function ordenarIndice(indice: IndiceDesc[]): void {
  const n = indice.length;
  for (let i = 0; i < n - 1; i++) {
    for (let j = 0; j < n - 1 - i; j++) {
      if (indice[j].descripcion > indice[j + 1].descripcion) {
        const aux = indice[j];
        indice[j] = indice[j + 1];
        indice[j + 1] = aux;
      }
    }
  }
}

export function busquedaBinariaRec(indice: IndiceDesc[], izq: number, der: number, clave: string): number {
  if (izq > der) return -1;
  const mid = izq + Math.floor((der - izq) / 2);
  if (clave === indice[mid].descripcion) return indice[mid].pos;
  if (clave < indice[mid].descripcion) return busquedaBinariaRec(indice, izq, mid - 1, clave);
  return busquedaBinariaRec(indice, mid + 1, der, clave);
}

export function productoADto(prod: ProductoRec, hoy: FechaRec) {
  const estVenc = estadoVencimiento(prod.vencimiento, hoy);
  const diasParaVencer = diasAcumulados(prod.vencimiento) - diasAcumulados(hoy);
  return {
    codigo: prod.codigo,
    descripcion: prod.descripcion,
    precio: prod.precio,
    stock: prod.stock,
    stockMinimo: prod.stockMinimo,
    vencimiento: {
      dia: prod.vencimiento.dia,
      mes: prod.vencimiento.mes,
      anio: prod.vencimiento.anio,
      texto: formatearFecha(prod.vencimiento),
    },
    estado: prod.estado,
    estadoVencimiento: estVenc,
    diasParaVencer,
    bajoMinimo: prod.stock < prod.stockMinimo,
  };
}

export function boletaADto(bol: BoletaRec) {
  return {
    numero: bol.numero,
    fecha: {
      dia: bol.fecha.dia,
      mes: bol.fecha.mes,
      anio: bol.fecha.anio,
      texto: formatearFecha(bol.fecha),
    },
    numItems: bol.numItems,
    items: bol.items,
    subtotal: bol.subtotal,
    igv: bol.igv,
    total: bol.total,
  };
}

export function leerTodasBoletas(): BoletaRec[] {
  crearArchivosSiNoExisten();
  const data = fs.readFileSync(filePath(ARCH_VENTAS));
  const res: BoletaRec[] = [];
  for (let offset = 0; offset + SIZE_BOLETA <= data.length; offset += SIZE_BOLETA) {
    res.push(unpackBoleta(data.subarray(offset, offset + SIZE_BOLETA)));
  }
  return res;
}

export function leerBoletaPorNumero(numero: number): BoletaRec | null {
  if (numero < 1 || !existeArchivo(ARCH_VENTAS)) return null;
  const stat = fs.statSync(filePath(ARCH_VENTAS));
  const total = Math.floor(stat.size / SIZE_BOLETA);
  if (numero > total) return null;
  const fd = fs.openSync(filePath(ARCH_VENTAS), 'r');
  try {
    const buf = Buffer.alloc(SIZE_BOLETA);
    const readBytes = fs.readSync(fd, buf, 0, SIZE_BOLETA, (numero - 1) * SIZE_BOLETA);
    if (readBytes !== SIZE_BOLETA) return null;
    return unpackBoleta(buf);
  } finally {
    fs.closeSync(fd);
  }
}

export function siguienteNumeroBoleta(): number {
  if (!existeArchivo(ARCH_VENTAS)) return 1;
  const stat = fs.statSync(filePath(ARCH_VENTAS));
  return Math.floor(stat.size / SIZE_BOLETA) + 1;
}

export function guardarBoleta(bol: BoletaRec): boolean {
  try {
    fs.appendFileSync(filePath(ARCH_VENTAS), packBoleta(bol));
    return true;
  } catch {
    return false;
  }
}

export function leerListaProveedor(nombre: string): ItemProveedorRec[] {
  if (!existeArchivo(nombre)) return [];
  const data = fs.readFileSync(filePath(nombre));
  const items: ItemProveedorRec[] = [];
  for (let offset = 0; offset + SIZE_ITEM_PROV <= data.length; offset += SIZE_ITEM_PROV) {
    items.push(unpackItemProveedor(data.subarray(offset, offset + SIZE_ITEM_PROV)));
  }
  return items;
}

export function estaOrdenadoProveedor(nombre: string): boolean {
  if (!existeArchivo(nombre)) return false;
  const items = leerListaProveedor(nombre);
  for (let i = 1; i < items.length; i++) {
    if (items[i].codigo < items[i - 1].codigo) return false;
  }
  return true;
}

export function intercalarProveedores(nomA: string, nomB: string, nomSalida: string): boolean {
  try {
    const listaA = leerListaProveedor(nomA);
    const listaB = leerListaProveedor(nomB);
    const fd = fs.openSync(filePath(nomSalida), 'w');
    try {
      let i = 0;
      let j = 0;
      while (i < listaA.length && j < listaB.length) {
        if (listaA[i].codigo <= listaB[j].codigo) {
          fs.writeSync(fd, packItemProveedor(listaA[i++]));
        } else {
          fs.writeSync(fd, packItemProveedor(listaB[j++]));
        }
      }
      while (i < listaA.length) fs.writeSync(fd, packItemProveedor(listaA[i++]));
      while (j < listaB.length) fs.writeSync(fd, packItemProveedor(listaB[j++]));
    } finally {
      fs.closeSync(fd);
    }
    return true;
  } catch {
    return false;
  }
}

export function copiarArchivoPorBloques(origen: string, destino: string): boolean {
  try {
    const fdIn = fs.openSync(filePath(origen), 'r');
    const fdOut = fs.openSync(filePath(destino), 'w');
    try {
      const buf = Buffer.alloc(TAM_BLOQUE);
      while (true) {
        const leidos = fs.readSync(fdIn, buf, 0, TAM_BLOQUE, null);
        if (leidos <= 0) break;
        fs.writeSync(fdOut, buf, 0, leidos);
      }
      fs.fsyncSync(fdOut);
    } finally {
      fs.closeSync(fdIn);
      fs.closeSync(fdOut);
    }
    return true;
  } catch {
    return false;
  }
}

export function tamanoArchivo(nombre: string): number {
  if (!existeArchivo(nombre)) return 0;
  return fs.statSync(filePath(nombre)).size;
}

export function exportarCierreArchivo(
  hoy: FechaRec,
  total: number,
  numBoletas: number,
  desc: string,
  cant: number
): { archivo: string; contenido: string } {
  const nombre = `cierre_${String(hoy.anio).padStart(4, '0')}${String(hoy.mes).padStart(2, '0')}${String(hoy.dia).padStart(2, '0')}.txt`;
  const contenido = [
    'CIERRE DE CAJA - BODEGA',
    `Fecha: ${formatearFecha(hoy)}`,
    `Total vendido: S/ ${total.toFixed(2)}`,
    `Boletas emitidas: ${numBoletas}`,
    `Producto mas vendido: ${desc} (${cant} unidades)`,
    '',
  ].join('\n');
  fs.writeFileSync(filePath(nombre), contenido, 'utf-8');
  return { archivo: nombre, contenido };
}
