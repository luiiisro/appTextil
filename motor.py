"""Inventario local de producto terminado. Solo se utiliza la biblioteca estándar."""
from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
import base64, hashlib, hmac, json, secrets, sqlite3, uuid

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY, role TEXT NOT NULL, salt TEXT, digest TEXT);
CREATE TABLE IF NOT EXISTS sku(id TEXT PRIMARY KEY, descr TEXT, class TEXT);
CREATE TABLE IF NOT EXISTS pos(id TEXT PRIMARY KEY, cap INTEGER CHECK(cap>0));
CREATE TABLE IF NOT EXISTS bag(id TEXT PRIMARY KEY, pos TEXT REFERENCES pos(id), lot TEXT, entered TEXT, state TEXT, opened_by TEXT);
CREATE TABLE IF NOT EXISTS item(bag TEXT REFERENCES bag(id), sku TEXT REFERENCES sku(id), qty INTEGER CHECK(qty>=0), PRIMARY KEY(bag,sku));
CREATE TABLE IF NOT EXISTS receipt(id TEXT PRIMARY KEY, bag TEXT, pos TEXT, lot TEXT, entered TEXT, lines TEXT, doc TEXT, attachment BLOB, author TEXT, state TEXT);
CREATE TABLE IF NOT EXISTS receipt_feedback(receipt TEXT PRIMARY KEY REFERENCES receipt(id), reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS line(id TEXT PRIMARY KEY, ord TEXT REFERENCES orders(id), sku TEXT REFERENCES sku(id), requested INTEGER, sent INTEGER DEFAULT 0, cancelled INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS allocation(id TEXT PRIMARY KEY, line TEXT REFERENCES line(id), bag TEXT REFERENCES bag(id), qty INTEGER CHECK(qty>=0), stage TEXT, guide TEXT);
CREATE TABLE IF NOT EXISTS countjob(id TEXT PRIMARY KEY, bag TEXT, sku TEXT, baseline INTEGER, stamp INTEGER, counter TEXT, physical INTEGER, checked_by TEXT, check_qty INTEGER, state TEXT);
CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY, time TEXT, actor TEXT, action TEXT, token TEXT UNIQUE, detail TEXT, result TEXT);
"""
SPECIAL_POSITIONS = ('PREPARACION', 'PERSONALIZACION', 'REVISION')
COUNT_MOVEMENTS = ('aceptar', 'traslado', 'extraer', 'enviar', 'regresar', 'despachar',
                   'cancelar', 'liberar', 'ajustar', 'dividir', 'devolucion', 'salida')

def require(test, msg):
    if not test:
        raise ValueError(msg)
def field(data, name):
    val=data.get(name, '')
    require(isinstance(val, str), 'Revise el campo '+name+'.')
    val=val.strip()
    require(val and len(val)<=300, 'Revise el campo '+name+'.')
    return val
def units(data,name='cantidad',zero=False):
    t=str(data.get(name,'')).strip()
    require(t.isdecimal() and len(t)<=9 and (zero or int(t)>0),'Cantidad inválida en '+name+'.')
    return int(t)
def one(db,sql,args=(),msg='No se encontró el registro solicitado.'):
    row=db.execute(sql,args).fetchone()
    require(row is not None,msg)
    return row
def password(pw,salt):
    return hashlib.pbkdf2_hmac('sha256',pw.encode(),bytes.fromhex(salt),240000).hex()
def add_user(db,name,role,pw):
    require(role in ('Jefatura','Operación','Administración'),'Rol inválido.')
    require(8<=len(pw)<=150,'La contraseña debe tener entre 8 y 150 caracteres.')
    salt=secrets.token_hex(16)
    db.execute('INSERT INTO users VALUES(?,?,?,?)',(name,role,salt,password(pw,salt)))
def connect(path):
    db=sqlite3.connect(path,timeout=12)
    db.row_factory=sqlite3.Row
    db.execute('PRAGMA foreign_keys=ON')
    return db
@contextmanager
def write(path):
    with closing(connect(path)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        yield db
def setup(path):
    with closing(connect(path)) as db:
        db.executescript(SCHEMA)
def bootstrap(path,name,pw,demo):
    with write(path) as db:
        require(not db.execute('SELECT 1 FROM users').fetchone(),'Ya existe una cuenta de jefatura.')
        add_user(db,name,'Jefatura',pw)
        for pos in ['PREPARACION','PERSONALIZACION','REVISION']:
            db.execute('INSERT INTO pos VALUES(?,?)',(pos,1000000))
        if demo:
            db.executemany('INSERT INTO pos VALUES(?,?)',[('P2-A06-B01-P01',8),('P2-A06-B01-P02',8)])
            db.executemany('INSERT INTO sku VALUES(?,?,?)',[('CHE-M-AZ','Chemise azul, talla M','A'),('CHE-L-AZ','Chemise azul, talla L','A')])
            db.execute("INSERT INTO bag VALUES('B-DEMO','P2-A06-B01-P01','LOTE-DEMO',?,'Disponible','')",(date.today().isoformat(),))
            db.executemany("INSERT INTO item VALUES('B-DEMO',?,?)",[('CHE-M-AZ',30),('CHE-L-AZ',20)])
            log(db,name,'Apertura ficticia',str(uuid.uuid4()),{'bulto':'B-DEMO','CHE-M-AZ':30,'CHE-L-AZ':20},'Datos de ejemplo')
def login(path,name,pw):
    with closing(connect(path)) as db:
        u=db.execute('SELECT * FROM users WHERE name=?',(name,)).fetchone()
        require(u and hmac.compare_digest(password(pw,u['salt']),u['digest']),'Usuario o contraseña incorrectos.')
        return u['role']
def log(db,user,action,key,data,result):
    db.execute('INSERT INTO audit(time,actor,action,token,detail,result) VALUES(?,?,?,?,?,?)',
        (datetime.now(timezone.utc).isoformat(timespec='seconds'),user,action,key,json.dumps(data,ensure_ascii=False,sort_keys=True),result))
def bundle(data):
    pairs={}
    detail=data.get('detalle', '')
    require(isinstance(detail, str) and 0<len(detail.strip())<=30000,
            'Indique el detalle de prendas (hasta 30.000 caracteres).')
    for row in detail.strip().splitlines():
        code,sep,q=row.rpartition('=')
        require(sep and code.strip() and code.strip() not in pairs,'Utilice una línea por SKU, en formato SKU=cantidad.')
        pairs[code.strip()]=units({'q':q},'q',True)
    return pairs
def stock(db,b,s):
    x=db.execute('SELECT qty FROM item WHERE bag=? AND sku=?',(b,s)).fetchone()
    return x[0] if x else 0
def held(db,b,s):
    return db.execute('SELECT COALESCE(SUM(a.qty),0) FROM allocation a JOIN line l ON l.id=a.line WHERE a.bag=? AND l.sku=?',(b,s)).fetchone()[0]
def change(db,b,s,delta):
    q=stock(db,b,s)+delta
    require(q>=0,'Saldo físico insuficiente.')
    db.execute('INSERT INTO item VALUES(?,?,?) ON CONFLICT(bag,sku) DO UPDATE SET qty=excluded.qty',(b,s,q))
def getbag(db,b):
    return one(db,'SELECT * FROM bag WHERE id=?',(b,))
def space(db,pos):
    cap=one(db,'SELECT cap FROM pos WHERE id=?',(pos,))[0]
    used=db.execute("SELECT COUNT(*) FROM bag WHERE pos=? AND state!='Cerrado'",(pos,)).fetchone()[0]
    require(used<cap,'La posición está llena. Seleccione una alternativa habilitada.')
def newbag(db,b,pos,lot,dt,state='Disponible'):
    space(db,pos)
    db.execute('INSERT INTO bag VALUES(?,?,?,?,?,?)',(b,pos,lot,dt,state,''))
def finishbag(db,b,user,verify=False):
    total=db.execute('SELECT COALESCE(SUM(qty),0) FROM item WHERE bag=?',(b,)).fetchone()[0]
    if not total:
        db.execute("UPDATE bag SET state='Cerrado' WHERE id=?",(b,))
    elif verify:
        db.execute("UPDATE bag SET state='Pendiente de verificar',opened_by=? WHERE id=?",(user,b))
def guard_role(role,*accepted):
    require(role in accepted,'La cuenta no tiene permiso para esta operación.')

def receipt_draft(db, folio, user):
    return one(db, "SELECT * FROM receipt WHERE id=? AND author=? AND state IN ('Pendiente','Rechazada')",
               (folio, user), 'Seleccione una recepción pendiente o rechazada de su cuenta.')

def receipt_review(db, folio, user, role):
    guard_role(role, 'Administración', 'Jefatura')
    receipt=one(db, "SELECT * FROM receipt WHERE id=? AND state='Pendiente'", (folio,))
    require(receipt['author']!=user, 'La recepción debe revisarla otra persona.')
    return receipt

def receipt_revision(db, receipt):
    values=[receipt[k] for k in receipt.keys() if k!='attachment']
    feedback=db.execute('SELECT reason FROM receipt_feedback WHERE receipt=?', (receipt['id'],)).fetchone()
    if feedback:
        values.append(feedback['reason'])
    digest=hashlib.sha256(json.dumps(values,ensure_ascii=False).encode())
    digest.update(receipt['attachment'] or b'')
    return digest.hexdigest()

def check_receipt_revision(db, receipt, data):
    if 'revision' in data:
        require(data['revision']==receipt_revision(db,receipt),
                'La recepción cambió. Vuelva a cargar el folio para revisar su versión actual.')

def receipt_values(db, data, previous=None):
    lines=bundle(data)
    require(all(q>0 for q in lines.values()), 'Una entrada requiere cantidades positivas.')
    for sku in lines:
        one(db, 'SELECT id FROM sku WHERE id=?', (sku,), f'El SKU {sku} no existe en Referencias.')
    folio, bag, position, lot, entered, document = (field(data, name) for name in
        ('folio', 'bulto', 'posicion', 'lote', 'fecha', 'soporte'))
    try:
        require(date.fromisoformat(entered).isoformat()==entered, 'Fecha inválida.')
    except ValueError:
        raise ValueError('Indique una fecha válida en formato AAAA-MM-DD.') from None
    require(position not in SPECIAL_POSITIONS, 'Elija una posición de almacenamiento.')
    space(db, position)
    require(not db.execute('SELECT 1 FROM bag WHERE id=?', (bag,)).fetchone(),
            'El código de bulto ya existe. Use un código nuevo.')
    require(not db.execute("SELECT 1 FROM receipt WHERE bag=? AND id<>? AND state='Pendiente'",
                           (bag, folio)).fetchone(), 'El bulto ya figura en otra recepción pendiente.')
    attached=previous['attachment'] if previous is not None else b''
    if data.get('archivo'):
        attached=base64.b64decode(data['archivo'], validate=True)
        require(len(attached)<=2*1024*1024, 'El soporte supera 2 MB.')
        require(attached.startswith(b'%PDF-'), 'El soporte debe ser PDF.')
    elif data.get('quitar_archivo')=='1':
        attached=b''
    return bag, position, lot, entered, json.dumps(lines), document, attached

def last_count_movement(db):
    marks=','.join('?' for _ in COUNT_MOVEMENTS)
    return db.execute(f'SELECT COALESCE(MAX(seq),0) FROM audit WHERE action IN ({marks})',
                      COUNT_MOVEMENTS).fetchone()[0]

def blind_counts(db):
    return db.execute("SELECT id,bag,sku FROM countjob WHERE stamp>=? AND state IN ('Abierto','Recontar')",
                      (last_count_movement(db),)).fetchall()

def operate(path,user,action,data,key):
    require(isinstance(key,str) and 8<=len(key)<=120,'Folio técnico inválido.')
    require(isinstance(action,str) and isinstance(data,dict),'Indique una operación válida.')
    with write(path) as db:
        role=one(db,'SELECT role FROM users WHERE name=?',(user,))[0]
        safe={k:v for k,v in data.items() if k not in ('clave','archivo')}
        if data.get('archivo'):
            require(isinstance(data['archivo'],str),'El soporte debe ser PDF.')
            safe['huella_soporte']=hashlib.sha256(data['archivo'].encode()).hexdigest()
        old=db.execute('SELECT * FROM audit WHERE token=?',(key,)).fetchone()
        if old:
            require(old['actor']==user and old['action']==action and json.loads(old['detail'])==safe,'El folio ya pertenece a otra operación.')
            return old['result']
        result=apply(db,user,role,action,data)
        log(db,user,action,key,safe,result)
        return result
def apply(db,user,role,a,d):
    f=lambda k:field(d,k)
    if a=='usuario':
        guard_role(role,'Jefatura');add_user(db,f('usuario'),f('rol'),f('clave'))
    elif a=='sku':
        guard_role(role,'Jefatura','Administración');cl=f('clase');require(cl in 'ABC' and len(cl)==1,'Clase inválida.')
        db.execute('INSERT INTO sku VALUES(?,?,?)',(f('sku'),f('descripcion'),cl))
    elif a=='posicion':
        guard_role(role,'Jefatura');db.execute('INSERT INTO pos VALUES(?,?)',(f('posicion'),units(d,'capacidad')))
    elif a=='recepcion':
        db.execute("INSERT INTO receipt VALUES(?,?,?,?,?,?,?,?,?, 'Pendiente')",
                   (f('folio'), *receipt_values(db, d), user))
        return 'Recepción registrada. Quedó pendiente de validación.'
    elif a=='corregir_recepcion':
        folio=f('folio');previous=receipt_draft(db, folio, user)
        check_receipt_revision(db, previous, d)
        db.execute("UPDATE receipt SET bag=?,pos=?,lot=?,entered=?,lines=?,doc=?,attachment=?,state='Pendiente' WHERE id=?",
                   (*receipt_values(db, d, previous), folio))
        db.execute('DELETE FROM receipt_feedback WHERE receipt=?', (folio,))
        return 'Recepción corregida y enviada de nuevo a validación.'
    elif a=='rechazar_recepcion':
        folio=f('folio');reason=f('motivo')
        receipt=receipt_review(db, folio, user, role)
        check_receipt_revision(db, receipt, d)
        db.execute("UPDATE receipt SET state='Rechazada' WHERE id=?", (folio,))
        db.execute('INSERT INTO receipt_feedback VALUES(?,?) ON CONFLICT(receipt) DO UPDATE SET reason=excluded.reason',
                   (folio, reason))
        return 'Recepción devuelta al autor para corregir. No se incorporaron unidades.'
    elif a=='aceptar':
        r=receipt_review(db, f('folio'), user, role)
        check_receipt_revision(db, r, d)
        newbag(db,r['bag'],r['pos'],r['lot'],r['entered'])
        for s,q in json.loads(r['lines']).items():change(db,r['bag'],s,q)
        db.execute("UPDATE receipt SET state='Aceptada' WHERE id=?",(r['id'],))
        return 'Recepción validada. Las unidades ya figuran en existencias.'
    elif a=='traslado':
        b=getbag(db,f('bulto'));p=f('posicion')
        require(b['state']=='Disponible' and b['pos']!=p,'Se requiere un bulto disponible y un destino distinto.')
        require(p not in ('PREPARACION','PERSONALIZACION','REVISION'),'El destino debe ser una posición de almacenamiento.')
        space(db,p);db.execute('UPDATE bag SET pos=? WHERE id=?',(p,b['id']))
    elif a=='linea':
        oid=f('pedido');db.execute('INSERT OR IGNORE INTO orders VALUES(?)',(oid,))
        db.execute('INSERT INTO line(id,ord,sku,requested) VALUES(?,?,?,?)',(f('linea'),oid,f('sku'),units(d)))
    elif a=='reservar':
        l=one(db,'SELECT * FROM line WHERE id=?',(f('linea'),));b=getbag(db,f('bulto'));q=units(d)
        busy=db.execute('SELECT COALESCE(SUM(qty),0) FROM allocation WHERE line=?',(l['id'],)).fetchone()[0]
        require(q<=l['requested']-l['sent']-l['cancelled']-busy,'La cantidad excede el pendiente sin reserva de la línea.')
        require(b['state']=='Disponible' and q<=stock(db,b['id'],l['sku'])-held(db,b['id'],l['sku']),'No hay unidades disponibles suficientes en el bulto.')
        db.execute("INSERT INTO allocation VALUES(?,?,?,?,'Reservada','')",(f('reserva'),l['id'],b['id'],q))
    elif a=='extraer':
        x=one(db,"SELECT a.*,l.sku FROM allocation a JOIN line l ON a.line=l.id WHERE a.id=? AND a.stage='Reservada' AND a.qty>0",(f('reserva'),));b=getbag(db,x['bag'])
        require(b['state']=='Disponible','El bulto requiere verificación antes de otra extracción.')
        target=f('bulto_preparado');newbag(db,target,'PREPARACION',b['lot'],b['entered'],'Comprometido')
        change(db,b['id'],x['sku'],-x['qty']);change(db,target,x['sku'],x['qty'])
        db.execute("UPDATE allocation SET bag=?,stage='Preparada' WHERE id=?",(target,x['id']));finishbag(db,b['id'],user,True)
    elif a=='verificar':
        b=getbag(db,f('bulto'));require(b['state']=='Pendiente de verificar' and b['opened_by']!=user,'El remanente debe estar pendiente y verificarlo otra persona.')
        pairs=bundle(d);expected=dict(db.execute('SELECT sku,qty FROM item WHERE bag=?',(b['id'],)).fetchall())
        if pairs!=expected:return 'Diferencia registrada. El bulto continúa retenido. Revise todas las tallas y realice un recuento.'
        db.execute("UPDATE bag SET state='Verificado',opened_by='' WHERE id=?",(b['id'],))
    elif a in ('enviar','regresar','despachar','cancelar'):
        x=one(db,'SELECT a.*,l.sku FROM allocation a JOIN line l ON l.id=a.line WHERE a.id=? AND a.qty>0',(f('reserva'),));b=getbag(db,x['bag']);q=x['qty']
        if a=='enviar':
            require(x['stage']=='Preparada','La asignación debe estar preparada.');f('custodio')
            db.execute("UPDATE allocation SET stage='En personalización',guide=? WHERE id=?",(f('guia'),x['id']))
            db.execute("UPDATE bag SET pos='PERSONALIZACION' WHERE id=?",(b['id'],))
        elif a=='regresar':
            require(x['stage']=='En personalización' and x['guide']==f('guia'),'Guía o estado incorrecto.')
            db.execute("UPDATE allocation SET stage='Preparada' WHERE id=?",(x['id'],));db.execute("UPDATE bag SET pos='PREPARACION' WHERE id=?",(b['id'],))
        elif a=='despachar':
            n=units(d);require(x['stage']=='Preparada' and n<=q,'Solo se despachan unidades preparadas.');f('soporte')
            change(db,b['id'],x['sku'],-n);db.execute('UPDATE allocation SET qty=qty-? WHERE id=?',(n,x['id']));db.execute('UPDATE line SET sent=sent+? WHERE id=?',(n,x['line']));finishbag(db,b['id'],user)
        else:
            require(x['stage'] in ('Reservada','Preparada'),'Se debe cerrar la guía antes de cancelar.');f('motivo')
            db.execute('UPDATE allocation SET qty=0 WHERE id=?',(x['id'],));db.execute('UPDATE line SET cancelled=cancelled+? WHERE id=?',(q,x['line']))
            if x['stage']=='Preparada':db.execute("UPDATE bag SET state='En revisión',pos='REVISION' WHERE id=?",(b['id'],))
    elif a=='liberar':
        guard_role(role,'Jefatura');b=getbag(db,f('bulto'));require(b['state'] in ('En revisión','Verificado'),'Se requiere un bulto verificado o en revisión.');f('motivo')
        pos=f('posicion');require(pos not in ('PREPARACION','PERSONALIZACION','REVISION'),'Elija una posición de almacén.');
        if pos!=b['pos']:space(db,pos)
        db.execute("UPDATE bag SET state='Disponible',pos=? WHERE id=?",(pos,b['id']))
    elif a=='abrir_conteo':
        b=getbag(db,f('bulto'));s=f('sku');one(db,'SELECT id FROM sku WHERE id=?',(s,));one(db,'SELECT name FROM users WHERE name=?',(f('contador'),))
        require(b['state']!='Cerrado','El bulto está cerrado.')
        require(b['pos'] not in ('PREPARACION','PERSONALIZACION'),
                'Seleccione un bulto en almacén o revisión. Concilie las unidades comprometidas desde Pedidos.')
        require(not db.execute("SELECT 1 FROM countjob WHERE bag=? AND sku=? AND state IN ('Abierto','Recontar','Revisar')",(b['id'],s)).fetchone(),'Ya hay un conteo abierto para este bulto y SKU.')
        seq=db.execute('SELECT COALESCE(MAX(seq),0)+1 FROM audit').fetchone()[0]
        db.execute("INSERT INTO countjob VALUES(?,?,?,?,?,?,NULL,NULL,NULL,'Abierto')",(f('conteo'),b['id'],s,stock(db,b['id'],s),seq,f('contador')))
    elif a in ('contar','recontar','ajustar'):
        j=one(db,'SELECT * FROM countjob WHERE id=?',(f('conteo'),))
        require(j['state'] in ('Abierto','Recontar','Revisar'),'El conteo está cerrado.')
        if a=='contar':
            require(user==j['counter'] and j['state']=='Abierto','Se requiere el contador asignado y un conteo abierto.')
        elif a=='recontar':
            require(user!=j['counter'] and j['state']=='Recontar','Se requiere una segunda persona y una diferencia pendiente.')
        else:
            guard_role(role,'Jefatura');require(j['state']=='Revisar','Primero deben coincidir dos conteos independientes.')
        if last_count_movement(db)>j['stamp']:
            db.execute("UPDATE countjob SET state='Corte vencido' WHERE id=?",(j['id'],));return 'Corte vencido por movimientos posteriores. Abra un nuevo conteo durante una pausa operativa.'
        if a=='contar':
            n=units(d,zero=True);state='Coincide' if n==j['baseline'] else 'Recontar'
            db.execute('UPDATE countjob SET physical=?,state=? WHERE id=?',(n,state,j['id']))
        elif a=='recontar':
            n=units(d,zero=True);state='Revisar' if n==j['physical'] else 'Repetir corte'
            db.execute('UPDATE countjob SET checked_by=?,check_qty=?,state=? WHERE id=?',(user,n,state,j['id']))
        else:
            f('motivo')
            require(getbag(db,j['bag'])['pos'] not in ('PREPARACION','PERSONALIZACION'),
                    'Concilie las unidades de bultos comprometidos desde Pedidos.')
            require(j['physical']>=held(db,j['bag'],j['sku']),'Hay compromisos superiores al conteo. Concilie las reservas.')
            change(db,j['bag'],j['sku'],j['physical']-j['baseline']);finishbag(db,j['bag'],user)
            db.execute("UPDATE countjob SET state='Ajustado' WHERE id=?",(j['id'],))
    elif a=='dividir':
        b=getbag(db,f('bulto'));parts=bundle(d);target=f('derivado');other=f('segundo')
        require(b['state']=='Disponible' and not db.execute('SELECT 1 FROM allocation WHERE bag=? AND qty>0',(b['id'],)).fetchone(),'Se requiere un bulto disponible sin reservas.')
        source=dict(db.execute('SELECT sku,qty FROM item WHERE bag=? AND qty>0',(b['id'],)).fetchall())
        require(set(parts)<=set(source) and all(q<=source[s] for s,q in parts.items()) and 0<sum(parts.values())<sum(source.values()),'Las dos partes deben contener prendas y conservar el total por SKU.')
        db.execute("UPDATE bag SET state='Cerrado' WHERE id=?",(b['id'],))
        for dest in (target,other):
            newbag(db,dest,b['pos'],b['lot'],b['entered'],'Pendiente de verificar')
            db.execute('UPDATE bag SET opened_by=? WHERE id=?',(user,dest))
        for s,q in source.items():
            change(db,b['id'],s,-q)
            for dest,n in [(target,parts.get(s,0)),(other,q-parts.get(s,0))]:
                if n:change(db,dest,s,n)
    elif a=='salida':
        guard_role(role,'Jefatura');b=getbag(db,f('bulto'));s=f('sku');q=units(d);f('motivo');f('soporte')
        require(b['state']=='Disponible' and q<=stock(db,b['id'],s)-held(db,b['id'],s),'La salida excede el saldo libre.')
        change(db,b['id'],s,-q);finishbag(db,b['id'],user)
    elif a=='devolucion':
        l=one(db,'SELECT * FROM line WHERE id=?',(f('linea'),));q=units(d);f('soporte')
        returns=sum(int(x['cantidad']) for x in (json.loads(row[0]) for row in db.execute("SELECT detail FROM audit WHERE action='devolucion'")) if x['linea']==l['id'])
        require(q<=l['sent']-returns,'La devolución excede el despacho pendiente de devolución.')
        newbag(db,f('bulto'),'REVISION',f('lote'),date.today().isoformat(),'En revisión');change(db,f('bulto'),l['sku'],q)
    else:raise ValueError('Operación desconocida.')
    return 'Operación confirmada.'

REPORTS = {
    'Existencias': """SELECT i.sku AS SKU,s.descr AS Prenda,b.id AS Bulto,b.pos AS Posición,b.lot AS Lote,b.entered AS Ingreso,b.state AS Estado,
        i.qty AS Físico, COALESCE(r.res,0) AS Comprometido,
        CASE WHEN b.state='Disponible' THEN i.qty-COALESCE(r.res,0) ELSE 0 END AS Disponible
        FROM item i JOIN bag b ON b.id=i.bag JOIN sku s ON s.id=i.sku LEFT JOIN
        (SELECT a.bag,l.sku,SUM(a.qty) AS res FROM allocation a JOIN line l ON l.id=a.line GROUP BY a.bag,l.sku) r ON r.bag=i.bag AND r.sku=i.sku
        WHERE b.state!='Cerrado' ORDER BY i.sku,b.entered,b.id""",
    'Recepciones': """SELECT r.id AS Folio,r.bag AS Bulto,r.pos AS Posición,r.lot AS Lote,r.entered AS Fecha,
        r.lines AS Detalle,r.doc AS Soporte,CASE WHEN length(r.attachment)>0 THEN 'Sí' ELSE 'No' END AS PDF,
        r.author AS Registró,r.state AS Estado,f.reason AS Observación
        FROM receipt r LEFT JOIN receipt_feedback f ON f.receipt=r.id ORDER BY r.rowid DESC""",
    'Pedidos': """SELECT l.ord AS Pedido,l.id AS Línea,l.sku AS SKU,l.requested AS Solicitado,
        COALESCE((SELECT SUM(a.qty) FROM allocation a WHERE a.line=l.id),0) AS Comprometido,sent AS Despachado,cancelled AS Cancelado FROM line l ORDER BY l.rowid DESC""",
    'Reservas y guías': """SELECT a.id AS Reserva,l.ord AS Pedido,a.line AS Línea,l.sku AS SKU,a.bag AS Bulto,a.qty AS Pendiente,a.stage AS Etapa,a.guide AS Guía
        FROM allocation a JOIN line l ON l.id=a.line WHERE a.qty>0 ORDER BY a.rowid DESC""",
    'Conteos': "SELECT id AS Corte,bag AS Bulto,sku AS SKU,counter AS Contador,state AS Estado FROM countjob ORDER BY rowid DESC",
    'Resultados de conteo': "SELECT id AS Corte,bag AS Bulto,sku AS SKU,baseline AS Registro,physical AS Conteo,physical-baseline AS Diferencia,check_qty AS Recuento,state AS Estado FROM countjob WHERE state NOT IN ('Abierto','Recontar') ORDER BY rowid DESC",
    'Referencias': "SELECT id AS SKU,descr AS Descripción,class AS Clase FROM sku ORDER BY id",
    'Posiciones': "SELECT p.id AS Posición,p.cap AS Capacidad,COUNT(b.id) AS Bultos FROM pos p LEFT JOIN bag b ON b.pos=p.id AND b.state!='Cerrado' GROUP BY p.id ORDER BY p.id",
    'Historial': "SELECT seq AS Nro,time AS Fecha_UTC,actor AS Responsable,action AS Operación,detail AS Datos,result AS Resultado FROM audit ORDER BY seq DESC"
}

# El calendario parte del último corte terminado para cada combinación de bulto y SKU.
REPORTS['Programa de conteos'] = """
WITH lastcut AS (
 SELECT j.bag,j.sku,MAX(j.stamp) AS stamp FROM countjob j
 WHERE j.state IN ('Coincide','Ajustado') GROUP BY j.bag,j.sku
)
SELECT i.sku AS SKU,b.id AS Bulto,b.pos AS Posición,s.class AS Clase,
 CASE s.class WHEN 'A' THEN 3 WHEN 'B' THEN 6 ELSE 12 END AS Intervalo_meses,
 COALESCE(substr(a.time,1,10),'Sin conteo') AS Último_corte,
 COALESCE(date(a.time,CASE s.class WHEN 'A' THEN '+3 months' WHEN 'B' THEN '+6 months' ELSE '+12 months' END),date('now')) AS Próximo_control,
 CASE WHEN EXISTS(SELECT 1 FROM countjob j WHERE j.bag=b.id AND j.sku=i.sku AND j.state IN ('Recontar','Revisar','Repetir corte'))
 THEN 'Investigar diferencia' WHEN a.time IS NULL THEN 'Programar apertura' ELSE 'Según calendario' END AS Seguimiento
FROM item i JOIN sku s ON s.id=i.sku JOIN bag b ON b.id=i.bag LEFT JOIN lastcut c ON c.bag=b.id AND c.sku=i.sku
LEFT JOIN audit a ON a.seq=c.stamp WHERE b.state!='Cerrado' ORDER BY Próximo_control,s.class,i.sku,b.id
"""
