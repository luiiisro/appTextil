'use strict';

const sections = {
    'Recepción y almacén': {
        recepcion: ['Registrar recepción', 'folio bulto posicion lote fecha detalle soporte archivo', 'Registra el ingreso para que otra persona compruebe el soporte y las unidades.'],
        corregir_recepcion: ['Corregir recepción', 'folio bulto posicion lote fecha detalle soporte archivo', 'Corrige una recepción de tu cuenta y envíala nuevamente a validación.'],
        aceptar: ['Validar recepción', 'folio', 'Comprueba el detalle y el soporte. Al validar, las prendas ingresan en existencias.'],
        rechazar_recepcion: ['Solicitar corrección', 'folio motivo', 'Devuelve la recepción a la persona que la registró e indica qué debe corregir.'],
        traslado: ['Trasladar bulto', 'bulto posicion', 'Selecciona la ubicación física de destino.'],
        verificar: ['Verificar remanente', 'bulto detalle', 'Una segunda persona registra las unidades por SKU, incluidas las referencias que quedaron en cero.'],
        liberar: ['Liberar a existencias', 'bulto posicion motivo', 'Selecciona la ubicación donde quedará el bulto disponible.'],
        dividir: ['Dividir bulto', 'bulto derivado segundo detalle', 'Registra las unidades del primer bulto. El segundo recibe el resto y ambos quedan pendientes de verificación.'],
        salida: ['Registrar salida sin venta', 'bulto sku cantidad motivo soporte', 'Documenta la salida de prendas disponibles, por ejemplo, para muestras o descartes.'],
    },
    'Pedidos': {
        linea: ['Abrir línea de pedido', 'pedido linea sku cantidad', 'Usa el mismo pedido y un código de línea distinto por SKU.'],
        reservar: ['Reservar unidades', 'linea bulto cantidad reserva', 'Selecciona un bulto compatible. La lista ordena los bultos por fecha de ingreso.'],
        extraer: ['Preparar reserva', 'reserva bulto_preparado', 'Traslada la reserva a un nuevo bulto de preparación. El remanente queda pendiente de verificación.'],
        enviar: ['Enviar a personalización', 'reserva guia custodio', 'Registra la guía y el responsable que recibe las prendas.'],
        regresar: ['Registrar regreso', 'reserva guia', 'Confirma el regreso de toda la reserva con la guía registrada.'],
        despachar: ['Confirmar despacho', 'reserva cantidad soporte', 'Indica cuántas unidades se entregaron. Puedes confirmar un despacho parcial.'],
        cancelar: ['Cancelar pendiente de reserva', 'reserva motivo', 'Cancela el remanente completo de la reserva. Las prendas preparadas pasan a revisión.'],
        devolucion: ['Recibir devolución', 'linea cantidad bulto lote soporte', 'Vincula la devolución a su línea de pedido. El nuevo bulto queda en revisión.'],
    },
    'Conteos': {
        abrir_conteo: ['Abrir corte', 'conteo bulto sku contador', 'Asigna el conteo de un SKU en un bulto. Mantén en pausa los movimientos hasta finalizar.'],
        contar: ['Entregar conteo ciego', 'conteo cantidad', 'Registra las unidades que observaste físicamente. Se admite cero.'],
        recontar: ['Entregar recuento', 'conteo cantidad', 'Una segunda persona registra su observación física. Si los dos conteos difieren, abre otro corte.'],
        ajustar: ['Autorizar ajuste', 'conteo motivo', 'Explica la diferencia confirmada y la decisión sobre el ajuste.'],
    },
    'Catálogos': {
        sku: ['Crear referencia', 'sku descripcion clase', 'Registra un código para cada combinación de talla y color.'],
        posicion: ['Habilitar posición', 'posicion capacidad', 'Indica cuántos bultos caben físicamente en la ubicación.'],
        usuario: ['Crear usuario', 'usuario rol clave', 'Asigna a cada persona su propia cuenta y su rol.'],
    },
};

const labels = {
    usuario: 'Nombre de usuario', rol: 'Rol', clave: 'Contraseña inicial', sku: 'SKU',
    descripcion: 'Descripción de producto, talla y color', clase: 'Clase ABC', posicion: 'Posición de almacén',
    capacidad: 'Capacidad en bultos', folio: 'Folio de recepción', bulto: 'Código de bulto', lote: 'Lote',
    fecha: 'Fecha de ingreso', soporte: 'Referencia del documento', archivo: 'Soporte PDF (hasta 2 MB)',
    pedido: 'Código de pedido', linea: 'Código de línea', cantidad: 'Unidades', reserva: 'Código de reserva',
    bulto_preparado: 'Nuevo código de bulto', motivo: 'Motivo', derivado: 'Código del primer bulto',
    segundo: 'Código del segundo bulto', guia: 'Número de guía', custodio: 'Responsable y destino',
    conteo: 'Código de corte', contador: 'Usuario que contará',
};

const viewNames = ['Existencias', 'Recepciones', 'Pedidos', 'Reservas y guías', 'Conteos',
    'Programa de conteos', 'Referencias', 'Posiciones', 'Resultados de conteo', 'Historial'];
const receiptActions = ['corregir_recepcion', 'aceptar', 'rechazar_recepcion'];
const managerActions = new Set(['usuario', 'posicion', 'ajustar', 'liberar', 'salida']);
const reviewActions = new Set(['aceptar', 'rechazar_recepcion', 'sku']);
const statusColors = {
    'Disponible': 'positive', 'Aceptada': 'positive', 'Ajustado': 'positive', 'Coincide': 'positive',
    'Verificado': 'positive', 'Pendiente': 'pending', 'Pendiente de verificar': 'pending',
    'En revisión': 'pending', 'Recontar': 'pending', 'Rechazada': 'negative',
    'Corte vencido': 'negative', 'Repetir corte': 'negative',
};
const pageSize = 25;
const numberFormat = new Intl.NumberFormat('es');
const hasOwn = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
const $ = selector => document.querySelector(selector);
let session = null;
let needsSetup = false;
let section = 'Consultas';
let view = 'Existencias';
let screenVersion = 0;
let fieldNumber = 0;

function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    return node;
}

function message(text, type = 'success') {
    const box = $('#msg');
    box.className = 'notice ' + type;
    box.textContent = text;
    box.hidden = !text;
}

function button(text, action, className = '') {
    const node = element('button', text, className);
    node.type = 'button';
    node.addEventListener('click', async () => {
        try {
            await action();
        } catch (error) {
            message(error.message, 'error');
        }
    });
    return node;
}

function link(text, href, className = 'button secondary') {
    const node = element('a', text, className);
    node.href = href;
    return node;
}

function label(text, control) {
    const node = element('label');
    const caption = element('span', text);
    caption.id = 'field-label-' + (++fieldNumber);
    control.setAttribute('aria-labelledby', caption.id);
    node.append(caption, control);
    return node;
}

function selector(entries, emptyLabel) {
    const node = element('select');
    if (emptyLabel) {
        const placeholder = new Option(emptyLabel, '', true, true);
        placeholder.disabled = true;
        node.append(placeholder);
    }
    for (const [value, description] of entries) {
        node.append(new Option(description ? value + ' · ' + description : value, value));
    }
    return node;
}

async function api(url, body) {
    const settings = {cache: 'no-store'};
    if (body !== undefined) {
        settings.method = 'POST';
        settings.headers = {'Content-Type': 'application/json'};
        settings.body = JSON.stringify(body);
    }
    let response;
    try {
        response = await fetch(url, settings);
    } catch {
        throw Error('No se pudo conectar al almacén. Verifica que el servidor esté abierto e inténtalo otra vez.');
    }
    if (response.status === 401 && session) {
        session = null;
        screenVersion += 1;
        renderIdentity();
        $('#login').elements.usuario.focus();
    }
    const data = await response.json();
    if (!response.ok) throw Error(data.error || 'La operación no se completó.');
    return data;
}

function allowed(action) {
    const [, role] = session;
    if (managerActions.has(action)) return role === 'Jefatura';
    if (reviewActions.has(action)) return role !== 'Operación';
    return true;
}

function renderIdentity() {
    const auth = $('#auth');
    const identity = $('#identity');
    const form = $('#login');
    auth.hidden = !!session;
    $('#work').hidden = !session;
    identity.replaceChildren();
    if (session) {
        const account = element('div', undefined, 'account');
        account.append(element('strong', session[0]), element('span', session[1]));
        identity.append(account, button('Salir', async () => {
            await api('/salir', {});
            section = 'Consultas';
            view = 'Existencias';
            message('');
            await init();
            form.elements.usuario.focus();
        }, 'secondary'));
        return;
    }
    $('#authTitle').textContent = needsSetup ? 'Prepara tu almacén' : 'Acceso al almacén';
    $('#intro').textContent = needsSetup
        ? 'Crea la cuenta de jefatura. Después podrás registrar las cuentas del equipo.'
        : 'Entra con tu cuenta para consultar el inventario y registrar movimientos.';
    $('#demoLabel').hidden = !needsSetup;
    $('#loginBtn').textContent = needsSetup ? 'Crear cuenta de jefatura' : 'Entrar';
    form.elements.clave.minLength = needsSetup ? 8 : 1;
    form.elements.clave.autocomplete = needsSetup ? 'new-password' : 'current-password';
}

async function init() {
    const data = await api('/estado');
    needsSetup = data.inicio;
    session = data.sesion;
    renderIdentity();
    if (session) await draw();
}

$('#login').addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const submit = $('#loginBtn');
    const data = {usuario: form.elements.usuario.value, clave: form.elements.clave.value};
    submit.disabled = true;
    try {
        if (needsSetup) {
            await api('/cuenta', {...data, demo: form.elements.demo.checked});
            needsSetup = false;
            renderIdentity();
        }
        await api('/entrar', data);
        form.elements.clave.value = '';
        message('');
        await init();
    } catch (error) {
        message(error.message, 'error');
    } finally {
        submit.disabled = false;
    }
});

function screenHeading(title) {
    const heading = element('h1', title);
    heading.id = 'screenTitle';
    heading.tabIndex = -1;
    $('#screen').replaceChildren(heading);
    return heading;
}

async function navigate(next, intent) {
    section = next;
    message('');
    const drawing = draw(intent);
    $('#screenTitle')?.focus();
    await drawing;
}

async function draw(intent) {
    const version = ++screenVersion;
    const nav = $('#tabs');
    nav.replaceChildren();
    const tabs = ['Consultas', ...Object.keys(sections).filter(name => Object.keys(sections[name]).some(allowed))];
    for (const name of tabs) {
        const tab = button(name, () => navigate(name));
        if (name === section) tab.setAttribute('aria-current', 'page');
        nav.append(tab);
    }
    try {
        if (section === 'Consultas') await renderConsultations(version);
        else await renderOperations(version, intent);
    } catch (error) {
        if (version === screenVersion) message(error.message, 'error');
    }
}

function normalize(text) {
    return String(text).toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}

function jsonDetail(value) {
    return Object.entries(typeof value === 'string' ? JSON.parse(value) : value)
        .map(([sku, quantity]) => sku + ' × ' + numberFormat.format(quantity))
        .join(' · ');
}

function cellValue(name, value) {
    if (value === null) return '—';
    if (name === 'Detalle') return jsonDetail(value);
    if (typeof value === 'number') return numberFormat.format(value);
    if (name === 'Fecha_UTC') {
        const date = new Date(value);
        if (!Number.isNaN(date.valueOf())) return date.toLocaleString('es', {dateStyle: 'short', timeStyle: 'short'});
    }
    return value;
}

function makeRowActions(tableView, record) {
    const actions = [];
    if (tableView === 'Existencias') {
        const print = link('Rótulo', '/rotulo?bulto=' + encodeURIComponent(record.Bulto), 'text-link');
        print.target = '_blank';
        print.rel = 'noopener';
        print.setAttribute('aria-label', 'Abrir rótulo de ' + record.Bulto);
        actions.push(print);
    }
    if (tableView === 'Recepciones') {
        if (record.PDF === 'Sí') actions.push(link('PDF', '/soporte?folio=' + encodeURIComponent(record.Folio), 'text-link'));
        const intent = {folio: record.Folio};
        if (record['Registró'] === session[0] && ['Pendiente', 'Rechazada'].includes(record.Estado)) {
            actions.push(button('Corregir', () => navigate('Recepción y almacén', {...intent, action: 'corregir_recepcion'}), 'text-link'));
        }
        if (record['Registró'] !== session[0] && record.Estado === 'Pendiente' && allowed('aceptar')) {
            actions.push(button('Revisar', () => navigate('Recepción y almacén', {...intent, action: 'aceptar'}), 'text-link'));
        }
    }
    return actions;
}

function renderTable(container, data, tableView, rows) {
    const table = element('table');
    const header = element('thead');
    const titles = element('tr');
    const hasActions = ['Existencias', 'Recepciones'].includes(tableView);
    const columns = data.columns.filter(column => !(tableView === 'Recepciones' && column === 'PDF'));
    for (const column of [...columns, ...(hasActions ? ['Acciones'] : [])]) {
        const title = element('th', column === 'Fecha_UTC' ? 'Fecha y hora local' : column);
        title.scope = 'col';
        titles.append(title);
    }
    header.append(titles);
    const body = element('tbody');
    for (const row of rows) {
        const record = Object.fromEntries(data.columns.map((column, i) => [column, row[i]]));
        const line = element('tr');
        for (const column of columns) {
            const value = record[column];
            const cell = element('td');
            if (typeof value === 'number') cell.classList.add('numeric');
            if (value !== null && (column === 'Estado' || column === 'Etapa')) {
                cell.append(element('span', value, 'badge ' + (statusColors[value] || '')));
            } else {
                cell.textContent = cellValue(column, value);
            }
            line.append(cell);
        }
        if (hasActions) {
            const cell = element('td');
            const actions = element('div', undefined, 'row-actions');
            actions.append(...makeRowActions(tableView, record));
            cell.append(actions);
            line.append(cell);
        }
        body.append(line);
    }
    table.append(header, body);
    container.replaceChildren(table);
}

async function renderConsultations(version) {
    const heading = screenHeading('Consultas del almacén');
    const area = heading.parentElement;
    const views = session[1] === 'Operación' ? viewNames.slice(0, 8) : viewNames;
    if (!views.includes(view)) view = views[0];
    const activeView = view;
    const selectView = selector(views.map(name => [name]));
    selectView.value = activeView;
    selectView.addEventListener('change', () => {
        view = selectView.value;
        message('');
        draw();
    });
    const search = element('input');
    search.type = 'search';
    search.placeholder = activeView === 'Existencias' ? 'SKU, bulto o posición' : 'Buscar en esta consulta';
    search.maxLength = 150;
    search.disabled = true;
    const exportLink = link('Exportar CSV', '/csv?vista=' + encodeURIComponent(activeView));
    exportLink.hidden = true;
    const toolbar = element('div', undefined, 'toolbar panel');
    toolbar.append(label('Vista', selectView), label('Buscar', search), exportLink);
    if (session[1] === 'Jefatura') toolbar.append(link('Descargar respaldo', '/respaldo'));
    const loading = element('p', 'Cargando consulta…', 'muted');
    loading.setAttribute('role', 'status');
    area.append(toolbar, loading);
    let data;
    try {
        data = await api('/datos?vista=' + encodeURIComponent(activeView));
    } finally {
        loading.remove();
    }
    if (version !== screenVersion) return;
    search.disabled = false;
    exportLink.hidden = false;

    const summaries = element('div', undefined, 'summary');
    const panel = element('div', undefined, 'panel results');
    const tableArea = element('div', undefined, 'table-scroll');
    tableArea.setAttribute('role', 'region');
    tableArea.setAttribute('aria-label', 'Tabla de ' + activeView);
    tableArea.tabIndex = 0;
    const pagination = element('div', undefined, 'pagination');
    const resultCount = element('span', undefined, 'muted');
    resultCount.setAttribute('role', 'status');
    let page = 0;
    const previous = button('Anterior', () => { page -= 1; render(); }, 'secondary');
    const next = button('Siguiente', () => { page += 1; render(); }, 'secondary');
    pagination.append(resultCount, previous, next);
    const scrollGuide = element('p', 'Desliza la tabla para ver más columnas.', 'scroll-guide');
    panel.append(scrollGuide, tableArea, pagination);
    if (data.protegidas) area.append(element('p', 'Algunas cifras están ocultas mientras se realiza el conteo físico.', 'callout'));
    if (activeView === 'Existencias') area.append(summaries);
    area.append(panel);
    const searchableRows = data.rows.map(row => ({row, text: normalize(row.join(' '))}));

    function render() {
        const words = normalize(search.value).trim().split(/\s+/).filter(Boolean);
        const rows = words.length
            ? searchableRows.filter(entry => words.every(word => entry.text.includes(word))).map(entry => entry.row)
            : data.rows;
        const from = page * pageSize;
        const to = Math.min(from + pageSize, rows.length);
        if (activeView === 'Existencias') {
            for (const name of ['Físico', 'Comprometido', 'Disponible']) {
                const column = data.columns.indexOf(name);
                const sum = rows.reduce((total, row) => total + (row[column] ?? 0), 0);
                const card = element('div', undefined, 'summary-card');
                const display = rows.some(row => row[column] === null) ? '—' : numberFormat.format(sum);
                const title = {Físico: 'Unidades físicas', Comprometido: 'Unidades comprometidas', Disponible: 'Unidades disponibles'};
                card.append(element('span', title[name]), element('strong', display));
                if (name === 'Físico') summaries.replaceChildren();
                summaries.append(card);
            }
        }
        const parameters = new URLSearchParams({vista: activeView});
        if (search.value) parameters.set('buscar', search.value);
        exportLink.href = '/csv?' + parameters;
        if (rows.length) {
            renderTable(tableArea, data, activeView, rows.slice(from, to));
            resultCount.textContent = (from + 1) + '–' + to + ' de ' + rows.length + ' registros';
        } else {
            tableArea.replaceChildren(element('p', words.length ? 'No hay coincidencias. Prueba con otra búsqueda.' : 'Todavía no hay registros en esta vista.', 'empty'));
            resultCount.textContent = '0 registros';
        }
        scrollGuide.hidden = !rows.length;
        tableArea.scrollTop = 0;
        previous.disabled = page === 0;
        next.disabled = to === rows.length;
        previous.hidden = next.hidden = rows.length <= pageSize;
    }

    search.addEventListener('input', () => { page = 0; render(); });
    render();
}

function localDate() {
    const now = new Date();
    return [now.getFullYear(), now.getMonth() + 1, now.getDate()]
        .map(part => String(part).padStart(2, '0')).join('-');
}

function addDetailGrid(options, action, changed) {
    const group = element('fieldset', undefined, 'detail-field span-all');
    group.append(element('legend', 'Detalle por SKU'));
    const list = element('datalist');
    list.id = 'detail-skus';
    for (const [value, description] of options) list.append(new Option(description, value));
    const rows = element('div', undefined, 'detail-list');
    const add = button('Añadir SKU', () => addRow('', '', true), 'secondary');
    group.append(list, rows, add);

    function addRow(sku = '', amount = '', focus = false) {
        const row = element('div', undefined, 'detail-row');
        const code = element('input');
        code.setAttribute('list', list.id);
        code.value = sku;
        code.required = true;
        code.maxLength = 300;
        const quantity = element('input');
        quantity.type = 'number';
        quantity.inputMode = 'numeric';
        quantity.min = ['verificar', 'dividir'].includes(action) ? 0 : 1;
        quantity.max = 999999999;
        quantity.step = 1;
        quantity.value = amount;
        quantity.required = true;
        const remove = button('Quitar', () => {
            row.remove();
            if (!rows.children.length) addRow('', '', true);
            changed();
        }, 'secondary');
        remove.setAttribute('aria-label', 'Quitar fila de SKU');
        row.append(label('SKU', code), label('Unidades', quantity), remove);
        rows.append(row);
        if (focus) code.focus();
    }

    addRow();
    return {
        group,
        load(detail) {
            rows.replaceChildren();
            for (const [sku, quantity] of Object.entries(detail)) addRow(sku, quantity);
            if (!rows.children.length) addRow();
        },
        value() {
            return Array.from(rows.children, row => {
                const [sku, count] = row.querySelectorAll('input');
                return sku.value.trim() + '=' + count.value;
            }).join('\n');
        },
    };
}

function controlFor(key, action, options) {
    let control;
    if (hasOwn(options, key)) {
        control = selector(options[key], options[key].length ? 'Selecciona una opción' : 'Sin registros disponibles');
    } else if (key === 'clase') {
        control = selector(['A', 'B', 'C'].map(value => [value]));
    } else if (key === 'rol') {
        control = selector(['Operación', 'Administración', 'Jefatura'].map(value => [value]));
    } else if (key === 'motivo') {
        control = element('textarea');
        control.rows = 3;
        control.maxLength = 300;
    } else {
        control = element('input');
        control.maxLength = 300;
        if (key === 'fecha') {
            control.type = 'date';
            control.value = localDate();
        }
        if (key === 'archivo') {
            control.type = 'file';
            control.accept = '.pdf,application/pdf';
        }
        if (key === 'clave') {
            control.type = 'password';
            control.minLength = 8;
            control.maxLength = 150;
            control.autocomplete = 'new-password';
        }
        if (key === 'usuario') control.maxLength = 60;
        if (key === 'capacidad' || key === 'cantidad') {
            control.type = 'number';
            control.inputMode = 'numeric';
            control.step = 1;
            control.min = ['contar', 'recontar'].includes(action) ? 0 : 1;
            control.max = 999999999;
        }
    }
    control.name = key;
    control.required = key !== 'archivo';
    return control;
}

async function encodePdf(file) {
    if (file.size > 2097152) throw Error('El soporte PDF supera 2 MB.');
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.addEventListener('load', () => resolve(reader.result.split(',')[1]));
        reader.addEventListener('error', () => reject(Error('No se pudo leer el archivo PDF.')));
        reader.readAsDataURL(file);
    });
}

function makeOperationId() {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');
}

function receiptSummary(receipt, action, operationName) {
    const details = element('dl', undefined, 'receipt-summary');
    const values = {
        'Registró': receipt.autor, 'Bulto': receipt.bulto, 'Posición': receipt.posicion, 'Lote': receipt.lote,
        'Fecha': receipt.fecha, 'Unidades por SKU': jsonDetail(receipt.detalle), 'Documento': receipt.soporte,
    };
    if (action !== 'corregir_recepcion') {
        for (const [name, value] of Object.entries(values)) {
            const pair = element('div');
            pair.append(element('dt', name), element('dd', value));
            details.append(pair);
        }
    }
    const footer = element('div', undefined, 'row-actions');
    if (receipt.archivo) {
        footer.append(link('Descargar soporte PDF', '/soporte?folio=' + encodeURIComponent(receipt.folio)));
    }
    if (action === 'aceptar') {
        footer.append(button('Solicitar corrección', () => navigate(operationName, {
            action: 'rechazar_recepcion', folio: receipt.folio,
        }), 'secondary'));
    }
    const preview = element('div', undefined, 'receipt-preview');
    if (receipt.motivo) preview.append(element('p', 'Observación: ' + receipt.motivo, 'callout'));
    if (details.childElementCount) preview.append(details);
    if (footer.childElementCount) preview.append(footer);
    return preview;
}

async function renderOperations(version, intent = {}) {
    const operationName = section;
    const heading = screenHeading(operationName);
    const area = heading.parentElement;
    const entries = sections[operationName];
    const actions = Object.keys(entries).filter(allowed);
    const picker = selector(actions.map(action => [action]));
    for (const option of picker.options) option.textContent = entries[option.value][0];
    if (actions.includes(intent.action)) picker.value = intent.action;
    const tools = element('div', undefined, 'toolbar panel');
    tools.append(label('Operación', picker));
    const panel = element('div', undefined, 'panel operation');
    area.append(tools, panel);

    let formVersion = 0;
    async function show(action, initialFolio) {
        const revision = ++formVersion;
        const [title, fields, description] = entries[action];
        const loading = element('p', 'Cargando opciones…', 'muted');
        loading.setAttribute('role', 'status');
        panel.replaceChildren(element('h2', title), element('p', description, 'muted'), loading);
        let options;
        try {
            options = await api('/opciones?accion=' + encodeURIComponent(action));
        } catch (error) {
            if (version === screenVersion && revision === formVersion) message(error.message, 'error');
            return;
        } finally {
            loading.remove();
        }
        if (version !== screenVersion || revision !== formVersion) return;

        const form = element('form');
        const grid = element('fieldset', undefined, 'form-grid');
        const fieldsets = [grid];
        const formActions = element('div', undefined, 'form-actions');
        const submit = element('button', title);
        formActions.append(submit);
        const isReceipt = receiptActions.includes(action);
        let folioControl;
        let receiptData;
        let detail;
        let operationId = makeOperationId();
        let receiptRequest = 0;
        const changeOperationId = () => { operationId = makeOperationId(); };

        const receiptInfo = element('div');
        if (isReceipt) {
            folioControl = controlFor('folio', action, options);
            form.append(label(labels.folio, folioControl), receiptInfo);
            fieldsets.push(folioControl);
        }
        for (const key of fields.split(' ')) {
            if (key === 'folio' && isReceipt) continue;
            if (key === 'detalle') {
                detail = addDetailGrid(options.sku || [], action, changeOperationId);
                grid.append(detail.group);
            } else {
                grid.append(label(labels[key], controlFor(key, action, options)));
            }
        }
        const removeAttachment = element('input');
        removeAttachment.type = 'checkbox';
        removeAttachment.name = 'quitar_archivo';
        removeAttachment.value = '1';
        if (action === 'corregir_recepcion') {
            const checkbox = label('Quitar el PDF actual', removeAttachment);
            checkbox.className = 'check span-all';
            grid.append(checkbox);
        }
        grid.hidden = isReceipt || !grid.childElementCount;
        formActions.hidden = isReceipt;
        form.append(grid, formActions);
        const missing = Array.from(form.elements).filter(control =>
            control.tagName === 'SELECT' && hasOwn(options, control.name) && !options[control.name].length);
        if (missing.length) {
            submit.disabled = true;
            form.append(element('p', 'No hay registros disponibles para ' +
                missing.map(control => labels[control.name].toLowerCase()).join(', ') + '. Revisa las consultas o los catálogos.', 'callout'));
        }
        form.addEventListener('input', changeOperationId);
        form.addEventListener('change', changeOperationId);
        panel.append(form);

        async function loadReceipt() {
            const request = ++receiptRequest;
            receiptData = null;
            receiptInfo.replaceChildren();
            grid.hidden = formActions.hidden = true;
            if (!folioControl.value) return;
            receiptInfo.append(element('p', 'Cargando recepción…', 'muted'));
            const params = new URLSearchParams({folio: folioControl.value});
            if (action === 'corregir_recepcion') params.set('editar', '1');
            try {
                const receipt = await api('/recepcion?' + params);
                if (request !== receiptRequest || revision !== formVersion || version !== screenVersion) return;
                receiptData = receipt;
                receiptInfo.replaceChildren(receiptSummary(receipt, action, operationName));
                if (action === 'corregir_recepcion') {
                    for (const key of ['bulto', 'posicion', 'lote', 'fecha', 'soporte']) {
                        const control = form.elements[key];
                        control.value = receipt[key];
                    }
                    const upload = form.elements.archivo;
                    upload.value = '';
                    removeAttachment.checked = false;
                    removeAttachment.closest('label').hidden = !receipt.archivo;
                    detail.load(receipt.detalle);
                }
                grid.hidden = !grid.childElementCount;
                formActions.hidden = false;
            } catch (error) {
                if (request === receiptRequest && revision === formVersion && version === screenVersion) {
                    receiptInfo.replaceChildren(element('p', error.message, 'callout'));
                    receiptInfo.append(button('Volver a cargar el folio', loadReceipt, 'secondary'));
                }
            }
        }

        if (folioControl) {
            folioControl.addEventListener('change', loadReceipt);
            if (initialFolio) {
                folioControl.value = initialFolio;
                await loadReceipt();
            }
        }
        form.addEventListener('submit', async event => {
            event.preventDefault();
            if (submit.disabled || (isReceipt && !receiptData)) return;
            const entries = new FormData(form);
            const key = operationId;
            const data = {};
            if (detail) data.detalle = detail.value();
            if (receiptData) data.revision = receiptData.revision;
            submit.disabled = picker.disabled = true;
            for (const fields of fieldsets) fields.disabled = true;
            try {
                for (const [name, value] of entries) {
                    if (name !== 'archivo') data[name] = value;
                    else if (value.name) data[name] = await encodePdf(value);
                }
                const result = await api('/operar', {accion: action, campos: data, id: key});
                if (version !== screenVersion || revision !== formVersion) return;
                const type = /continúa retenido|Corte vencido/.test(result.mensaje) ? 'warning' : 'success';
                message(result.mensaje, type);
                await show(action);
            } catch (error) {
                if (version === screenVersion && revision === formVersion) {
                    message(error.message, 'error');
                    if (isReceipt && error.message.startsWith('La recepción cambió')) {
                        receiptInfo.append(button('Cargar la versión actual', loadReceipt, 'secondary'));
                    }
                }
            } finally {
                submit.disabled = picker.disabled = false;
                for (const fields of fieldsets) fields.disabled = false;
            }
        });
    }

    picker.addEventListener('change', () => {
        message('');
        show(picker.value);
    });
    await show(picker.value, intent.folio);
}

init().catch(error => message(error.message, 'error'));
