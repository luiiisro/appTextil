"""Aplicación local del proyecto de grado. Ejecutar con Python 3.8 o posterior."""
import html, csv, io, json, secrets, sqlite3, sys, time, unicodedata, webbrowser, threading, tempfile
from contextlib import closing
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import os
from getpass import getpass
import motor

ROOT=Path(__file__).resolve().parent
DATA=Path(os.getenv('ALMACEN_DATOS', ROOT/'datos'))
ORIGIN=os.getenv('ALMACEN_URL','').rstrip('/')
SESSIONS={}
LOCK=threading.Lock()
def report(db,name,role):
    motor.require(name in motor.REPORTS,'Consulta desconocida.')
    if name in ('Resultados de conteo','Historial'):
        motor.guard_role(role,'Administración','Jefatura')
    cur=db.execute(motor.REPORTS[name])
    columns=[c[0] for c in cur.description]
    rows=[list(r) for r in cur]
    hidden=0
    if name in ('Existencias','Resultados de conteo','Historial'):
        cuts=motor.blind_counts(db)
        protected={(c['bag'],c['sku']) for c in cuts}
        if name in ('Existencias','Resultados de conteo') and protected:
            bag, sku = (columns.index(k) for k in ('Bulto','SKU'))
            fields=('Físico','Comprometido','Disponible') if name=='Existencias' else ('Registro','Conteo','Diferencia','Recuento')
            indexes=[columns.index(field) for field in fields]
            for row in rows:
                if (row[bag],row[sku]) in protected:
                    for index in indexes:
                        row[index]=None
                    hidden+=1
        if name=='Historial' and cuts:
            ids={c['id'] for c in cuts}
            for row in rows:
                if row[3] in ('contar','recontar') and json.loads(row[4]).get('conteo') in ids:
                    row[4]='Observación protegida durante el conteo.'
                    hidden+=1
    return {'columns':columns,'rows':rows,'protegidas':hidden}

def search_report(rows, query):
    def normalize(value):
        return ''.join(char for char in unicodedata.normalize('NFD', value.lower())
                       if not '\u0300'<=char<='\u036f')
    words=normalize(query).split()
    if not words:
        return rows
    result=[]
    for row in rows:
        content=normalize(' '.join(str(cell) for cell in row if cell is not None))
        if all(word in content for word in words):
            result.append(row)
    return result

def form_options(db, action, user, role):
    options={}

    def choices(field, query, params=()):
        options[field]=[list(row) for row in db.execute(query, params)]

    if action in ('recepcion','corregir_recepcion','traslado','liberar'):
        choices('posicion', """SELECT p.id, printf('%d de %d ocupadas',COUNT(b.id),p.cap) FROM pos p
            LEFT JOIN bag b ON b.pos=p.id AND b.state<>'Cerrado'
            WHERE p.id NOT IN ('PREPARACION','PERSONALIZACION','REVISION') GROUP BY p.id ORDER BY p.id""")
    if action in ('recepcion','corregir_recepcion','verificar','dividir','linea','salida','abrir_conteo'):
        choices('sku','SELECT id,descr FROM sku ORDER BY id')
    if action in ('traslado','reservar','verificar','liberar','dividir','salida','abrir_conteo'):
        states={
            'traslado':('Disponible',), 'reservar':('Disponible',),
            'verificar':('Pendiente de verificar',), 'liberar':('Verificado','En revisión'),
            'dividir':('Disponible',), 'salida':('Disponible',),
            'abrir_conteo':('Disponible','Pendiente de verificar','Verificado','En revisión'),
        }[action]
        marks=','.join('?' for _ in states)
        choices('bulto', f"SELECT id,pos FROM bag WHERE state IN ({marks}) ORDER BY entered,id", states)
    if action in ('aceptar','rechazar_recepcion'):
        motor.guard_role(role,'Administración','Jefatura')
        choices('folio',"SELECT id,bag FROM receipt WHERE state='Pendiente' AND author<>? ORDER BY rowid DESC",(user,))
    if action=='corregir_recepcion':
        choices('folio',"SELECT id,bag || ' · ' || state FROM receipt WHERE state IN ('Pendiente','Rechazada') AND author=? ORDER BY rowid DESC",(user,))
    if action in ('reservar','devolucion'):
        choices('linea','SELECT id,ord || \' · \' || sku FROM line ORDER BY rowid DESC')
    if action in ('extraer','enviar','regresar','despachar','cancelar'):
        stages={
            'extraer':('Reservada',), 'enviar':('Preparada',), 'regresar':('En personalización',),
            'despachar':('Preparada',), 'cancelar':('Reservada','Preparada'),
        }[action]
        marks=','.join('?' for _ in stages)
        choices('reserva',f"SELECT id,bag || ' · ' || stage FROM allocation WHERE qty>0 AND stage IN ({marks}) ORDER BY rowid DESC",stages)
    if action=='abrir_conteo':
        choices('contador','SELECT name,role FROM users ORDER BY name')
    if action in ('contar','recontar','ajustar'):
        condition, params = {
            'contar':("state='Abierto' AND counter=?", (user,)),
            'recontar':("state='Recontar' AND counter<>?", (user,)),
            'ajustar':("state='Revisar'", ()),
        }[action]
        choices('conteo',f"SELECT id,bag || ' · ' || sku FROM countjob WHERE {condition} ORDER BY rowid DESC",params)
    return options
class App(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def output(self,blob,ctype='application/json; charset=utf-8',status=200,headers=()):
        if ctype.startswith('application/json'):blob=json.dumps(blob,ensure_ascii=False).encode()
        self.send_response(status)
        for k,v in [('Content-Type',ctype),('Content-Length',str(len(blob))),('Cache-Control','no-store'),('X-Content-Type-Options','nosniff'),('Referrer-Policy','no-referrer'),('X-Frame-Options','DENY'),*headers]:self.send_header(k,v)
        self.end_headers();self.wfile.write(blob)
    def session(self):
        c=SimpleCookie();c.load(self.headers.get('Cookie',''))
        key=c['sid'].value if 'sid' in c else ''
        with LOCK:
            entry=SESSIONS.get(key)
            if entry and entry[2]>time.time():return entry[:2]
        return None
    def route(self):
        addr=self.server.server_address
        host=f'{addr[0]}:{addr[1]}'
        origin = ORIGIN or 'http://' + host
        motor.require(self.headers.get('Host') == urlsplit(origin).netloc, 'Servidor desconocido.')
        u=urlsplit(self.path);path=u.path;sid=self.session()
        if self.command=='GET':
            if path in ('/','/ui.js','/style.css'):
                name,typ={'/':('index.html','text/html'),'/ui.js':('ui.js','text/javascript'),'/style.css':('style.css','text/css')}[path]
                return self.output((ROOT/name).read_bytes(),typ+'; charset=utf-8')
            with closing(motor.connect(self.server.database)) as db:
                if path=='/estado':return self.output({'inicio':not db.execute('SELECT 1 FROM users').fetchone(),'sesion':sid})
                if not sid:return self.output({'error':'La sesión terminó. Vuelva a entrar.'}, status=401)
                user,role=sid;args=parse_qs(u.query)
                if path=='/opciones':
                    return self.output(form_options(db,args.get('accion',[''])[0],user,role))
                if path=='/recepcion':
                    folio=args.get('folio',[''])[0]
                    db.execute('BEGIN')
                    receipt=(motor.receipt_draft(db,folio,user) if args.get('editar')==['1']
                             else motor.receipt_review(db,folio,user,role))
                    note=db.execute('SELECT reason FROM receipt_feedback WHERE receipt=?',(folio,)).fetchone()
                    return self.output(dict(folio=folio,bulto=receipt['bag'],posicion=receipt['pos'],lote=receipt['lot'],
                        fecha=receipt['entered'],detalle=json.loads(receipt['lines']),soporte=receipt['doc'],
                        archivo=bool(receipt['attachment']),autor=receipt['author'],motivo=note['reason'] if note else '',
                        revision=motor.receipt_revision(db,receipt)))
                if path=='/datos':
                    db.execute('BEGIN')
                    name=args.get('vista',['Existencias'])[0];return self.output(report(db,name,role))
                if path=='/csv':
                    db.execute('BEGIN')
                    name=args.get('vista',['Existencias'])[0];r=report(db,name,role);buf=io.StringIO()
                    w=csv.writer(buf,delimiter=';')
                    for row in [r['columns'],*search_report(r['rows'],args.get('buscar',[''])[0])]:
                        w.writerow(["'"+v if isinstance(v,str) and v[:1] in ('=','+','-','@','\t','\r') else v for v in row])
                    return self.output(buf.getvalue().encode('utf-8-sig'),'text/csv; charset=utf-8',headers=[('Content-Disposition','attachment; filename="consulta.csv"')])
                if path=='/rotulo':
                    db.execute('BEGIN')
                    bid=args.get('bulto',[''])[0];b=motor.getbag(db,bid)
                    rows=db.execute('SELECT i.sku,s.descr,i.qty FROM item i JOIN sku s ON s.id=i.sku WHERE i.bag=? ORDER BY i.sku',(bid,))
                    blind={c['sku'] for c in motor.blind_counts(db) if c['bag']==bid}
                    esc=lambda v:html.escape(str(v))
                    table=''.join('<tr><td>'+esc(r[0])+'</td><td>'+esc(r[1])+'</td><td>'+esc('En conteo' if r[0] in blind else r[2])+'</td></tr>' for r in rows)
                    doc=('<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Rótulo '+esc(bid)+'</title>'
                         '<style>body{font:16px Arial;max-width:580px;margin:24px}td,th{border:1px solid #777;padding:8px;text-align:left}table{border-collapse:collapse}@media print{button{display:none}}</style>'
                         '<h1>Bulto '+esc(bid)+'</h1><p>Lote '+esc(b['lot'])+' · Ingreso '+esc(b['entered'])+'</p><p>Estado: '+esc(b['state'])+'</p>'
                         '<table><tr><th>SKU</th><th>Prenda</th><th>Unidades</th></tr>'+table+'</table><p>Emisión local: '+esc(time.strftime('%Y-%m-%d %H:%M'))+'</p><button onclick="window.print()">Imprimir rótulo</button></html>')
                    return self.output(doc.encode(),'text/html; charset=utf-8')
                if path=='/soporte':
                    row=motor.one(db,'SELECT attachment FROM receipt WHERE id=?',(args.get('folio',[''])[0],));motor.require(row[0],'La recepción solo tiene referencia documental.')
                    return self.output(row[0],'application/pdf',headers=[('Content-Disposition','attachment; filename="soporte.pdf"')])
                if path=='/respaldo':
                    motor.guard_role(role,'Jefatura')
                    with tempfile.TemporaryDirectory() as tmp:
                        p=Path(tmp)/'almacen.sqlite3'
                        with closing(sqlite3.connect(p)) as dest:db.backup(dest)
                        return self.output(p.read_bytes(),'application/octet-stream',headers=[('Content-Disposition','attachment; filename="almacen_respaldo.sqlite3"')])
        elif self.command=='POST':
            motor.require(self.headers.get('Origin')==origin,'Origen de operación inválido.')
            n=int(self.headers.get('Content-Length','0'));motor.require(0<n<=3100000,'Petición vacía o demasiado grande.')
            data=json.loads(self.rfile.read(n));motor.require(isinstance(data,dict),'Solicitud inválida.')
            if path=='/cuenta':
                motor.require(not ORIGIN, 'Cree la cuenta inicial desde la consola del servidor.')
                motor.bootstrap(self.server.database,motor.field(data,'usuario'),motor.field(data,'clave'),data.get('demo') is True)
                return self.output({'mensaje':'Cuenta creada. Inicie sesión.'})
            if path=='/entrar':
                name=motor.field(data,'usuario');role=motor.login(self.server.database,name,motor.field(data,'clave'))
                token=secrets.token_urlsafe(32)
                with LOCK:SESSIONS[token]=(name,role,time.time()+8*3600)
                return self.output({'mensaje':'Sesión iniciada.'},headers=[('Set-Cookie','sid='+token+'; HttpOnly; SameSite=Strict; Path=/'+('; Secure' if origin.startswith('https://') else ''))])
            if not sid:return self.output({'error':'La sesión terminó. Vuelva a entrar.'}, status=401)
            if path=='/salir':
                c=SimpleCookie();c.load(self.headers.get('Cookie',''))
                with LOCK:SESSIONS.pop(c['sid'].value,None)
                return self.output({'mensaje':'Sesión cerrada.'},headers=[('Set-Cookie','sid=; Max-Age=0; Path=/; SameSite=Strict')])
            if path=='/operar':
                res=motor.operate(self.server.database,sid[0],data['accion'],data['campos'],data['id'])
                return self.output({'mensaje':res})
        self.output({'error':'Ruta desconocida.'},status=404)
    def dispatch(self):
        try:self.route()
        except sqlite3.IntegrityError:self.output({'error':'El código ya existe o falta crear la referencia indicada. La operación se revirtió.'},status=400)
        except (ValueError,KeyError,TypeError) as e:self.output({'error':str(e)},status=400)
        except sqlite3.OperationalError:self.output({'error':'No se pudo completar la operación en la base local. Compruebe que la carpeta sea escribible y vuelva a intentar.'},status=503)
    do_GET=dispatch
    do_POST=dispatch

def main():
    DATA.mkdir(parents=True,exist_ok=True)
    db=DATA/'almacen.sqlite3';motor.setup(db)
    if '--crear-jefatura' in sys.argv:
        motor.bootstrap(db, input('Usuario de jefatura: ').strip(), getpass('Contraseña: '), False)
        print('Cuenta creada.')
        return
    if ORIGIN:
        parts = urlsplit(ORIGIN)
        if parts.scheme not in ('http','https') or not parts.hostname or parts.path or parts.query or parts.fragment or parts.username:
            raise SystemExit('ALMACEN_URL debe ser el origen completo, sin ruta.')
        with closing(motor.connect(db)) as conn:
            if not conn.execute('SELECT 1 FROM users').fetchone():
                raise SystemExit('Primero ejecute iniciar.py --crear-jefatura con el mismo ALMACEN_DATOS.')
    address = ('0.0.0.0', int(os.getenv('PORT','8000'))) if ORIGIN else ('127.0.0.1',0)
    http=ThreadingHTTPServer(address,App);http.database=db
    url=ORIGIN or 'http://127.0.0.1:'+str(http.server_address[1])
    print('Almacén de producto terminado\nAbra '+url+' en su navegador.\nMantenga esta ventana abierta. Ctrl+C para salir.',flush=True)
    if not ORIGIN and '--sin-navegador' not in sys.argv:threading.Timer(.5,lambda:webbrowser.open(url)).start()
    try:http.serve_forever()
    except KeyboardInterrupt:pass
    finally:http.server_close()
if __name__=='__main__':main()
