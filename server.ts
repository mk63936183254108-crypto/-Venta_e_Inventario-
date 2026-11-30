import express from 'express';
import path from 'path';
import {
  ARCH_INGRESO,
  ARCH_PRODUCTOS,
  ARCH_PROV_A,
  ARCH_PROV_B,
  ARCH_RESPALDO,
  ARCH_VENTAS,
  CODIGO_BASE,
  CODIGO_MAX,
  DIAS_ALERTA,
  ESTADO_ACTIVO,
  ESTADO_BAJA,
  FechaRec,
  ItemVentaRec,
  LONG_DESC,
  MAX_ITEMS,
  MAX_PRODUCTOS,
  ProductoRec,
  TAM_BLOQUE,
  TASA_IGV,
  boletaADto,
  busquedaBinariaRec,
  cargarIndice,
  compararFechas,
  copiarArchivoPorBloques,
  crearArchivosSiNoExisten,
  esCodigoValido,
  esFechaValida,
  escribirProducto,
  estaOrdenadoProveedor,
  estadoVencimiento,
  existeArchivo,
  exportarCierreArchivo,
  fechasIguales,
  formatearFecha,
  guardarBoleta,
  intercalarProveedores,
  leerBoletaPorNumero,
  leerListaProveedor,
  leerProducto,
  leerTodasBoletas,
  leerTodosProductosActivos,
  obtenerFechaHoy,
  ordenarIndice,
  posicionDeCodigo,
  productoADto,
  redondear,
  siguienteNumeroBoleta,
  tamanoArchivo,
} from './bodega_store.ts';

function parseFecha(raw: unknown): FechaRec {
  if (raw && typeof raw === 'object') {
    const obj = raw as Record<string, unknown>;
    return {
      dia: Number(obj.dia),
      mes: Number(obj.mes),
      anio: Number(obj.anio),
    };
  }
  if (typeof raw === 'string') {
    const parts = raw.replace(/[/-]/g, ' ').trim().split(/\s+/);
    if (parts.length === 3) {
      return { dia: Number(parts[0]), mes: Number(parts[1]), anio: Number(parts[2]) };
    }
  }
  throw new Error('Formato de fecha inválido.');
}

function parseEnteroStrict(val: unknown): number | null {
  if (typeof val === 'number') {
    return Number.isInteger(val) ? val : null;
  }
  if (typeof val === 'string') {
    const t = val.trim();
    if (!/^-?\d+$/.test(t)) return null;
    const n = Number(t);
    return Number.isSafeInteger(n) ? n : null;
  }
  return null;
}

async function startServer() {
  crearArchivosSiNoExisten();

  const app = express();
  app.use(express.json());

  app.get('/api/health', (_req, res) => {
    res.json({ ok: true });
  });

  app.get('/api/estado', (_req, res) => {
    crearArchivosSiNoExisten();
    const hoy = obtenerFechaHoy();
    const activos = leerTodosProductosActivos();
    let alertasStock = 0;
    let alertasVencimiento = 0;
    for (const p of activos) {
      if (p.stock < p.stockMinimo) alertasStock++;
      if (estadoVencimiento(p.vencimiento, hoy) !== 0) alertasVencimiento++;
    }

    const boletas = leerTodasBoletas();
    let boletasHoy = 0;
    let totalHoy = 0;
    for (const b of boletas) {
      if (fechasIguales(b.fecha, hoy)) {
        boletasHoy++;
        totalHoy = redondear(totalHoy + b.total);
      }
    }

    res.json({
      fechaHoy: formatearFecha(hoy),
      productosActivos: activos.length,
      alertasStock,
      alertasVencimiento,
      boletasHoy,
      totalHoy,
      existeRespaldo: existeArchivo(ARCH_RESPALDO),
    });
  });

  app.get('/api/productos/estado-codigo', (req, res) => {
    crearArchivosSiNoExisten();
    const cod = parseEnteroStrict(req.query.codigo);
    if (cod === null || !esCodigoValido(cod)) {
      res.status(400).json({ error: `Código fuera de rango (${CODIGO_BASE}-${CODIGO_MAX}).` });
      return;
    }
    const prod = leerProducto(posicionDeCodigo(cod));
    if (!prod) {
      res.status(500).json({ error: 'No se pudo leer productos.dat.' });
      return;
    }
    res.json({
      codigo: cod,
      estado: prod.estado,
      descripcion: prod.estado !== 0 ? prod.descripcion : '',
    });
  });

  app.get('/api/productos', (req, res) => {
    crearArchivosSiNoExisten();
    const hoy = obtenerFechaHoy();

    const qCod = typeof req.query.codigo === 'string' ? req.query.codigo.trim() : '';
    if (qCod) {
      const cod = parseEnteroStrict(qCod);
      if (cod === null || !esCodigoValido(cod)) {
        res.status(400).json({ error: `Código inválido (${CODIGO_BASE}-${CODIGO_MAX}).` });
        return;
      }
      const prod = leerProducto(posicionDeCodigo(cod));
      if (prod && prod.estado === ESTADO_ACTIVO) {
        res.json({ productos: [productoADto(prod, hoy)], metodo: 'acceso_directo' });
      } else {
        res.json({ productos: [], metodo: 'acceso_directo' });
      }
      return;
    }

    const qDesc = typeof req.query.descripcionExacta === 'string' ? req.query.descripcionExacta.trim() : '';
    if (qDesc) {
      const clave = qDesc.toUpperCase();
      const indice = cargarIndice();
      ordenarIndice(indice);
      const pos = busquedaBinariaRec(indice, 0, indice.length - 1, clave);
      if (pos !== -1) {
        const prod = leerProducto(pos);
        if (prod && prod.estado === ESTADO_ACTIVO) {
          res.json({ productos: [productoADto(prod, hoy)], metodo: 'busqueda_binaria' });
          return;
        }
      }
      res.json({ productos: [], metodo: 'busqueda_binaria' });
      return;
    }

    const activos = leerTodosProductosActivos().map((p) => productoADto(p, hoy));
    res.json({ productos: activos, metodo: 'catalogo_completo' });
  });

  app.post('/api/productos', (req, res) => {
    crearArchivosSiNoExisten();
    const hoy = obtenerFechaHoy();
    const body = req.body ?? {};

    const cod = parseEnteroStrict(body.codigo);
    if (cod === null || !esCodigoValido(cod)) {
      res.status(400).json({ error: `El código debe estar entre ${CODIGO_BASE} y ${CODIGO_MAX}.` });
      return;
    }

    const pos = posicionDeCodigo(cod);
    const actual = leerProducto(pos);
    if (!actual) {
      res.status(500).json({ error: 'No se pudo acceder a productos.dat.' });
      return;
    }
    if (actual.estado === ESTADO_ACTIVO) {
      res.status(409).json({ error: `Ya existe un producto activo con el código ${cod}.` });
      return;
    }
    if (actual.estado === ESTADO_BAJA && !body.reutilizarBaja) {
      res.status(409).json({
        error: `El código ${cod} pertenecía a un producto dado de baja (${actual.descripcion}). Confirme su reutilización.`,
        requiereConfirmacionBaja: true,
        descripcionAnterior: actual.descripcion,
      });
      return;
    }

    const desc = String(body.descripcion ?? '').trim().toUpperCase();
    if (!desc) {
      res.status(400).json({ error: 'La descripción no puede estar vacía.' });
      return;
    }
    if (desc.length >= LONG_DESC) {
      res.status(400).json({ error: `La descripción admite máximo ${LONG_DESC - 1} caracteres.` });
      return;
    }

    const precio = redondear(Number(body.precio));
    const stock = parseEnteroStrict(body.stock);
    const stockMinimo = parseEnteroStrict(body.stockMinimo);
    let venc: FechaRec;
    try {
      venc = parseFecha(body.vencimiento);
    } catch {
      res.status(400).json({ error: 'Fecha de vencimiento inválida.' });
      return;
    }

    if (!Number.isFinite(precio) || precio <= 0 || precio > 1000000) {
      res.status(400).json({ error: 'El precio debe ser mayor que 0 y menor o igual a 1 000 000.' });
      return;
    }
    if (stock === null || stock < 0 || stock > 100000 || stockMinimo === null || stockMinimo < 0 || stockMinimo > 100000) {
      res.status(400).json({ error: 'Stock y stock mínimo deben ser enteros entre 0 y 100 000.' });
      return;
    }
    if (!esFechaValida(venc)) {
      res.status(400).json({ error: 'Fecha de vencimiento inexistente (año 2000–2100).' });
      return;
    }

    const nuevo: ProductoRec = {
      codigo: cod,
      descripcion: desc,
      precio,
      stock,
      stockMinimo,
      vencimiento: venc,
      estado: ESTADO_ACTIVO,
    };

    if (!escribirProducto(pos, nuevo)) {
      res.status(500).json({ error: 'No se pudo guardar en productos.dat.' });
      return;
    }

    res.status(201).json({ producto: productoADto(nuevo, hoy) });
  });

  app.put('/api/productos/:codigo', (req, res) => {
    crearArchivosSiNoExisten();
    const hoy = obtenerFechaHoy();
    const cod = parseEnteroStrict(req.params.codigo);
    if (cod === null || !esCodigoValido(cod)) {
      res.status(400).json({ error: 'Código inválido.' });
      return;
    }

    const pos = posicionDeCodigo(cod);
    const prod = leerProducto(pos);
    if (!prod || prod.estado !== ESTADO_ACTIVO) {
      res.status(404).json({ error: `No existe un producto activo con el código ${cod}.` });
      return;
    }

    const body = req.body ?? {};
    const desc = String(body.descripcion ?? prod.descripcion).trim().toUpperCase();
    if (!desc || desc.length >= LONG_DESC) {
      res.status(400).json({ error: `Descripción inválida (1–${LONG_DESC - 1} caracteres).` });
      return;
    }

    const precio = body.precio !== undefined ? redondear(Number(body.precio)) : prod.precio;
    const stock = body.stock !== undefined ? parseEnteroStrict(body.stock) : prod.stock;
    const stockMinimo = body.stockMinimo !== undefined ? parseEnteroStrict(body.stockMinimo) : prod.stockMinimo;
    let venc = prod.vencimiento;
    if (body.vencimiento !== undefined) {
      try {
        venc = parseFecha(body.vencimiento);
      } catch {
        res.status(400).json({ error: 'Fecha de vencimiento inválida.' });
        return;
      }
    }

    if (!Number.isFinite(precio) || precio <= 0 || precio > 1000000) {
      res.status(400).json({ error: 'El precio debe ser mayor que 0.' });
      return;
    }
    if (stock === null || stock < 0 || stock > 100000 || stockMinimo === null || stockMinimo < 0 || stockMinimo > 100000) {
      res.status(400).json({ error: 'Stock y stock mínimo deben estar entre 0 y 100 000.' });
      return;
    }
    if (!esFechaValida(venc)) {
      res.status(400).json({ error: 'Fecha de vencimiento inexistente (año 2000–2100).' });
      return;
    }

    prod.descripcion = desc;
    prod.precio = precio;
    prod.stock = stock;
    prod.stockMinimo = stockMinimo;
    prod.vencimiento = venc;

    if (!escribirProducto(pos, prod)) {
      res.status(500).json({ error: 'No se pudo actualizar el producto.' });
      return;
    }

    res.json({ producto: productoADto(prod, hoy) });
  });

  app.delete('/api/productos/:codigo', (req, res) => {
    crearArchivosSiNoExisten();
    const cod = parseEnteroStrict(req.params.codigo);
    if (cod === null || !esCodigoValido(cod)) {
      res.status(400).json({ error: 'Código inválido.' });
      return;
    }

    const pos = posicionDeCodigo(cod);
    const prod = leerProducto(pos);
    if (!prod || prod.estado !== ESTADO_ACTIVO) {
      res.status(404).json({ error: `No existe un producto activo con el código ${cod}.` });
      return;
    }

    prod.estado = ESTADO_BAJA;
    if (!escribirProducto(pos, prod)) {
      res.status(500).json({ error: 'No se pudo realizar la baja lógica.' });
      return;
    }
    res.json({ ok: true });
  });

  app.post('/api/productos/demo', (_req, res) => {
    crearArchivosSiNoExisten();
    const hoy = obtenerFechaHoy();
    const addDays = (days: number): FechaRec => {
      const d = new Date(hoy.anio, hoy.mes - 1, hoy.dia);
      d.setDate(d.getDate() + days);
      return { dia: d.getDate(), mes: d.getMonth() + 1, anio: d.getFullYear() };
    };

    const demoItems: ProductoRec[] = [
      { codigo: 1001, descripcion: 'ARROZ EXTRA 1 KG', precio: 4.5, stock: 25, stockMinimo: 8, vencimiento: addDays(240), estado: ESTADO_ACTIVO },
      { codigo: 1002, descripcion: 'ACEITE VEGETAL 1 L', precio: 9.8, stock: 18, stockMinimo: 6, vencimiento: addDays(300), estado: ESTADO_ACTIVO },
      { codigo: 1003, descripcion: 'LECHE EVAPORADA 400 G', precio: 4.2, stock: 4, stockMinimo: 10, vencimiento: addDays(18), estado: ESTADO_ACTIVO },
      { codigo: 1004, descripcion: 'AZUCAR RUBIA 1 KG', precio: 3.9, stock: 30, stockMinimo: 10, vencimiento: addDays(365), estado: ESTADO_ACTIVO },
      { codigo: 1005, descripcion: 'FIDEOS TALLARIN 500 G', precio: 2.8, stock: 3, stockMinimo: 8, vencimiento: addDays(180), estado: ESTADO_ACTIVO },
      { codigo: 1006, descripcion: 'ATUN EN TROZOS 170 G', precio: 5.6, stock: 14, stockMinimo: 5, vencimiento: addDays(22), estado: ESTADO_ACTIVO },
      { codigo: 1007, descripcion: 'CAFE INSTANTANEO 200 G', precio: 16.5, stock: 9, stockMinimo: 4, vencimiento: addDays(400), estado: ESTADO_ACTIVO },
      { codigo: 1008, descripcion: 'GASEOSA COLA 1.5 L', precio: 6.2, stock: 0, stockMinimo: 6, vencimiento: addDays(150), estado: ESTADO_ACTIVO },
    ];

    let agregados = 0;
    for (const item of demoItems) {
      const pos = posicionDeCodigo(item.codigo);
      const actual = leerProducto(pos);
      if (!actual || actual.estado !== ESTADO_ACTIVO) {
        escribirProducto(pos, item);
        agregados++;
      }
    }
    res.json({ ok: true, agregados });
  });

  app.post('/api/productos/importar', (req, res) => {
    crearArchivosSiNoExisten();
    const list = req.body?.productos;
    if (!Array.isArray(list)) {
      res.status(400).json({ error: 'El respaldo JSON no contiene un arreglo de productos válido.' });
      return;
    }

    // Limpiar activos previos
    const actuales = leerTodosProductosActivos();
    for (const p of actuales) {
      escribirProducto(posicionDeCodigo(p.codigo), { ...p, estado: ESTADO_BAJA });
    }

    let importados = 0;
    for (const raw of list) {
      const cod = parseEnteroStrict(raw?.codigo);
      if (cod === null || !esCodigoValido(cod)) continue;
      const desc = String(raw?.descripcion ?? '').trim().toUpperCase().slice(0, LONG_DESC - 1);
      if (!desc) continue;
      const precio = redondear(Math.max(0, Number(raw?.precio) || 0));
      const stock = Math.max(0, parseEnteroStrict(raw?.stock) ?? 0);
      const stockMinimo = Math.max(0, parseEnteroStrict(raw?.stockMinimo) ?? 5);
      let venc: FechaRec;
      try {
        venc = parseFecha(raw?.vencimiento);
        if (!esFechaValida(venc)) venc = { dia: 31, mes: 12, anio: 2027 };
      } catch {
        venc = { dia: 31, mes: 12, anio: 2027 };
      }
      escribirProducto(posicionDeCodigo(cod), {
        codigo: cod,
        descripcion: desc,
        precio,
        stock,
        stockMinimo,
        vencimiento: venc,
        estado: ESTADO_ACTIVO,
      });
      importados++;
    }
    res.json({ ok: true, importados });
  });

  app.post('/api/productos/vaciar', (_req, res) => {
    crearArchivosSiNoExisten();
    const actuales = leerTodosProductosActivos();
    for (const p of actuales) {
      escribirProducto(posicionDeCodigo(p.codigo), { ...p, estado: ESTADO_BAJA });
    }
    res.json({ ok: true, eliminados: actuales.length });
  });

  app.post('/api/ventas', (req, res) => {
    crearArchivosSiNoExisten();
    const hoy = obtenerFechaHoy();
    const rawItems = req.body?.items;

    if (!Array.isArray(rawItems) || rawItems.length === 0) {
      res.status(400).json({ error: 'El carrito de compras está vacío.' });
      return;
    }
    if (rawItems.length > MAX_ITEMS) {
      res.status(400).json({ error: `La boleta admite máximo ${MAX_ITEMS} ítems distintos.` });
      return;
    }

    const carrito: ItemVentaRec[] = [];
    for (const raw of rawItems) {
      const cod = parseEnteroStrict(raw?.codigo);
      const cant = parseEnteroStrict(raw?.cantidad);
      if (cod === null || !esCodigoValido(cod)) {
        res.status(400).json({ error: 'Código de producto inválido en el carrito.' });
        return;
      }
      if (cant === null || cant <= 0) {
        res.status(400).json({ error: 'La cantidad de cada ítem debe ser mayor que 0.' });
        return;
      }

      const prod = leerProducto(posicionDeCodigo(cod));
      if (!prod || prod.estado !== ESTADO_ACTIVO) {
        res.status(404).json({ error: `No existe producto activo con el código ${cod}.` });
        return;
      }
      if (prod.precio <= 0) {
        res.status(400).json({ error: `El producto ${prod.descripcion} tiene precio S/ 0.00. Actualícelo en Catálogo.` });
        return;
      }
      if (estadoVencimiento(prod.vencimiento, hoy) < 0) {
        res.status(400).json({ error: `El producto ${prod.descripcion} está vencido (${formatearFecha(prod.vencimiento)}) y no puede venderse.` });
        return;
      }

      const existente = carrito.find((it) => it.codProducto === cod);
      const acum = (existente?.cantidad ?? 0) + cant;
      if (acum > prod.stock) {
        res.status(400).json({ error: `Stock insuficiente para ${prod.descripcion}. Disponible: ${prod.stock}.` });
        return;
      }

      if (existente) {
        existente.cantidad += cant;
        existente.subtotal = redondear(existente.cantidad * existente.precioUnit);
      } else {
        carrito.push({
          codProducto: cod,
          descripcion: prod.descripcion,
          cantidad: cant,
          precioUnit: prod.precio,
          subtotal: redondear(cant * prod.precio),
        });
      }
    }

    if (carrito.length > MAX_ITEMS) {
      res.status(400).json({ error: `La boleta admite máximo ${MAX_ITEMS} ítems distintos.` });
      return;
    }

    let subtotal = 0;
    for (const it of carrito) {
      subtotal = redondear(subtotal + it.subtotal);
    }
    const igv = redondear(subtotal * TASA_IGV);
    const total = redondear(subtotal + igv);

    // Descuento atómico con rollback
    const descontados: ItemVentaRec[] = [];
    const rollback = () => {
      for (const d of descontados) {
        const p = leerProducto(posicionDeCodigo(d.codProducto));
        if (p && p.estado === ESTADO_ACTIVO) {
          p.stock += d.cantidad;
          escribirProducto(posicionDeCodigo(d.codProducto), p);
        }
      }
    };

    for (const it of carrito) {
      const pos = posicionDeCodigo(it.codProducto);
      const p = leerProducto(pos);
      if (!p || p.estado !== ESTADO_ACTIVO || p.stock < it.cantidad) {
        rollback();
        res.status(409).json({ error: 'Stock insuficiente al confirmar. Operación revertida.' });
        return;
      }
      p.stock -= it.cantidad;
      if (!escribirProducto(pos, p)) {
        rollback();
        res.status(500).json({ error: 'Error al actualizar stock. Operación revertida.' });
        return;
      }
      descontados.push(it);
    }

    const boleta = {
      numero: siguienteNumeroBoleta(),
      fecha: hoy,
      numItems: carrito.length,
      items: carrito,
      subtotal,
      igv,
      total,
    };

    if (!guardarBoleta(boleta)) {
      rollback();
      res.status(500).json({ error: 'Error al guardar la boleta en ventas.dat. El stock fue restaurado.' });
      return;
    }

    const alertasStockBajo = [];
    for (const it of carrito) {
      const pAct = leerProducto(posicionDeCodigo(it.codProducto));
      if (pAct && pAct.estado === ESTADO_ACTIVO && pAct.stock < pAct.stockMinimo) {
        alertasStockBajo.push(productoADto(pAct, hoy));
      }
    }

    res.status(201).json({ boleta: boletaADto(boleta), alertasStockBajo });
  });

  app.get('/api/ventas/hoy', (_req, res) => {
    crearArchivosSiNoExisten();
    const hoy = obtenerFechaHoy();
    const todas = leerTodasBoletas();
    const boletasHoy = [];
    const vendidos = new Array<number>(MAX_PRODUCTOS).fill(0);
    let totalVendido = 0;

    for (const bol of todas) {
      if (fechasIguales(bol.fecha, hoy)) {
        boletasHoy.push(boletaADto(bol));
        totalVendido = redondear(totalVendido + bol.total);
        for (const it of bol.items) {
          const idx = posicionDeCodigo(it.codProducto);
          if (idx >= 0 && idx < MAX_PRODUCTOS) {
            vendidos[idx] += it.cantidad;
          }
        }
      }
    }

    let posMax = 0;
    let cantMax = 0;
    for (let i = 0; i < MAX_PRODUCTOS; i++) {
      if (vendidos[i] > cantMax) {
        cantMax = vendidos[i];
        posMax = i;
      }
    }

    let descMax = 'SIN VENTAS';
    if (cantMax > 0) {
      const pMax = leerProducto(posMax);
      if (pMax) descMax = pMax.descripcion;
    }

    res.json({
      fecha: formatearFecha(hoy),
      boletas: boletasHoy.reverse(),
      numBoletas: boletasHoy.length,
      totalVendido,
      productoMasVendido: {
        descripcion: descMax,
        cantidad: cantMax,
      },
    });
  });

  app.get('/api/ventas/:numero', (req, res) => {
    crearArchivosSiNoExisten();
    const num = parseEnteroStrict(req.params.numero);
    if (num === null || num < 1) {
      res.status(404).json({ error: 'Boleta no encontrada.' });
      return;
    }
    const bol = leerBoletaPorNumero(num);
    if (!bol) {
      res.status(404).json({ error: `La boleta #${num} no existe.` });
      return;
    }
    res.json({ boleta: boletaADto(bol) });
  });

  app.get('/api/alertas', (_req, res) => {
    crearArchivosSiNoExisten();
    const hoy = obtenerFechaHoy();
    const activos = leerTodosProductosActivos();
    const stockBajo = [];
    const vencimientos = [];

    for (const p of activos) {
      const dto = productoADto(p, hoy);
      if (p.stock < p.stockMinimo) stockBajo.push(dto);
      if (dto.estadoVencimiento !== 0) vencimientos.push(dto);
    }

    res.json({ stockBajo, vencimientos, diasAlerta: DIAS_ALERTA });
  });

  app.post('/api/reportes/cierre', (_req, res) => {
    crearArchivosSiNoExisten();
    const hoy = obtenerFechaHoy();
    const todas = leerTodasBoletas();
    const vendidos = new Array<number>(MAX_PRODUCTOS).fill(0);
    let totalVendido = 0;
    let numBoletas = 0;

    for (const bol of todas) {
      if (fechasIguales(bol.fecha, hoy)) {
        totalVendido = redondear(totalVendido + bol.total);
        numBoletas++;
        for (const it of bol.items) {
          const idx = posicionDeCodigo(it.codProducto);
          if (idx >= 0 && idx < MAX_PRODUCTOS) {
            vendidos[idx] += it.cantidad;
          }
        }
      }
    }

    let posMax = 0;
    let cantMax = 0;
    for (let i = 0; i < MAX_PRODUCTOS; i++) {
      if (vendidos[i] > cantMax) {
        cantMax = vendidos[i];
        posMax = i;
      }
    }

    let descMax = 'SIN VENTAS';
    if (cantMax > 0) {
      const pMax = leerProducto(posMax);
      if (pMax) descMax = pMax.descripcion;
    }

    const { archivo, contenido } = exportarCierreArchivo(hoy, totalVendido, numBoletas, descMax, cantMax);
    res.json({
      archivo,
      contenido,
      totalVendido,
      numBoletas,
      productoMasVendido: { descripcion: descMax, cantidad: cantMax },
    });
  });

  app.get('/api/reposicion/proveedores', (_req, res) => {
    crearArchivosSiNoExisten();
    res.json({
      proveedorA: {
        archivo: ARCH_PROV_A,
        ordenado: estaOrdenadoProveedor(ARCH_PROV_A),
        items: leerListaProveedor(ARCH_PROV_A).map((it) => ({
          ...it,
          vencimiento: formatearFecha(it.vencimiento),
        })),
      },
      proveedorB: {
        archivo: ARCH_PROV_B,
        ordenado: estaOrdenadoProveedor(ARCH_PROV_B),
        items: leerListaProveedor(ARCH_PROV_B).map((it) => ({
          ...it,
          vencimiento: formatearFecha(it.vencimiento),
        })),
      },
      ingreso: leerListaProveedor(ARCH_INGRESO).map((it) => ({
        ...it,
        vencimiento: formatearFecha(it.vencimiento),
      })),
    });
  });

  app.post('/api/reposicion/ingresar', (_req, res) => {
    crearArchivosSiNoExisten();
    if (!existeArchivo(ARCH_PROV_A) || !existeArchivo(ARCH_PROV_B)) {
      res.status(400).json({ error: 'Faltan archivos de proveedor.' });
      return;
    }
    if (!estaOrdenadoProveedor(ARCH_PROV_A)) {
      res.status(400).json({ error: `${ARCH_PROV_A} no está ordenado por código.` });
      return;
    }
    if (!estaOrdenadoProveedor(ARCH_PROV_B)) {
      res.status(400).json({ error: `${ARCH_PROV_B} no está ordenado por código.` });
      return;
    }
    if (!intercalarProveedores(ARCH_PROV_A, ARCH_PROV_B, ARCH_INGRESO)) {
      res.status(500).json({ error: 'No se pudo intercalar los archivos de proveedores.' });
      return;
    }

    const itemsIngreso = leerListaProveedor(ARCH_INGRESO);
    const resultados = [];
    let nuevos = 0;
    let actualizados = 0;
    let omitidos = 0;

    for (const item of itemsIngreso) {
      if (!esCodigoValido(item.codigo)) {
        omitidos++;
        resultados.push({
          codigo: item.codigo,
          descripcion: item.descripcion,
          cantidad: item.cantidad,
          vencimiento: formatearFecha(item.vencimiento),
          accion: 'OMITIDO',
        });
        continue;
      }

      const pos = posicionDeCodigo(item.codigo);
      const prod = leerProducto(pos);
      if (!prod) {
        omitidos++;
        continue;
      }

      if (prod.estado === ESTADO_ACTIVO) {
        const stockAntes = prod.stock;
        prod.stock += item.cantidad;
        if (stockAntes === 0 || compararFechas(item.vencimiento, prod.vencimiento) < 0) {
          prod.vencimiento = item.vencimiento;
        }
        escribirProducto(pos, prod);
        actualizados++;
        resultados.push({
          codigo: item.codigo,
          descripcion: item.descripcion,
          cantidad: item.cantidad,
          vencimiento: formatearFecha(item.vencimiento),
          accion: 'ACTUALIZADO',
        });
      } else {
        escribirProducto(pos, {
          codigo: item.codigo,
          descripcion: item.descripcion,
          precio: 0.0,
          stock: item.cantidad,
          stockMinimo: 5,
          vencimiento: item.vencimiento,
          estado: ESTADO_ACTIVO,
        });
        nuevos++;
        resultados.push({
          codigo: item.codigo,
          descripcion: item.descripcion,
          cantidad: item.cantidad,
          vencimiento: formatearFecha(item.vencimiento),
          accion: 'NUEVO (asignar precio)',
        });
      }
    }

    res.json({
      resultados,
      resumen: {
        procesados: nuevos + actualizados,
        nuevos,
        actualizados,
        omitidos,
      },
    });
  });

  app.get('/api/respaldo', (_req, res) => {
    crearArchivosSiNoExisten();
    res.json({
      archivoProductos: ARCH_PRODUCTOS,
      tamanoProductos: tamanoArchivo(ARCH_PRODUCTOS),
      archivoRespaldo: ARCH_RESPALDO,
      existeRespaldo: existeArchivo(ARCH_RESPALDO),
      tamanoRespaldo: tamanoArchivo(ARCH_RESPALDO),
      tamanoBloque: TAM_BLOQUE,
    });
  });

  app.post('/api/respaldo/crear', (_req, res) => {
    crearArchivosSiNoExisten();
    if (!copiarArchivoPorBloques(ARCH_PRODUCTOS, ARCH_RESPALDO)) {
      res.status(500).json({ error: 'No se pudo crear el archivo de respaldo.' });
      return;
    }
    res.json({ ok: true, archivo: ARCH_RESPALDO });
  });

  app.post('/api/respaldo/restaurar', (_req, res) => {
    crearArchivosSiNoExisten();
    if (!existeArchivo(ARCH_RESPALDO)) {
      res.status(404).json({ error: `No existe ${ARCH_RESPALDO}.` });
      return;
    }
    if (!copiarArchivoPorBloques(ARCH_RESPALDO, ARCH_PRODUCTOS)) {
      res.status(500).json({ error: 'No se pudo restaurar el catálogo.' });
      return;
    }
    res.json({ ok: true });
  });

  if (process.env.NODE_ENV !== 'production') {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distPath = path.resolve(process.cwd(), 'dist');
    app.use(express.static(distPath));
    app.get('*', (_req, res) => {
      res.sendFile(path.join(distPath, 'index.html'));
    });
  }

  const PORT = Number(process.env.PORT) || 3000;
  app.listen(PORT, '0.0.0.0', () => {
    console.log(`Server running on http://0.0.0.0:${PORT}`);
  });
}

startServer();
