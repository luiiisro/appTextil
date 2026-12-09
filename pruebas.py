"""Pruebas reproducibles. Las bases creadas por las pruebas son temporales."""
import concurrent.futures, tempfile, unittest, uuid
from contextlib import closing
from pathlib import Path
import motor
from iniciar import report
class Inventario(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/'prueba.sqlite';motor.setup(self.path)
        motor.bootstrap(self.path,'jefe','pruebas-demo',True)
        for u,r in [('ana','Operación'),('luis','Administración')]:
            self.op('usuario',usuario=u,rol=r,clave='pruebas-demo')
    def op(self,accion,actor='jefe',**data):
        return motor.operate(self.path,actor,accion,data,str(uuid.uuid4()))
    def rows(self,sql,*args):
        with closing(motor.connect(self.path)) as db:return [tuple(r) for r in db.execute(sql,args)]
    def line(self,n=12):
        self.op('linea',pedido='P1',linea='P1-M',sku='CHE-M-AZ',cantidad=n)
    def reserve(self,n=12):
        self.line(n);self.op('reservar',linea='P1-M',bulto='B-DEMO',cantidad=n,reserva='R1')
    def test_recepcion_unica(self):
        self.op('recepcion',actor='ana',folio='E1',bulto='B1',lote='L1',fecha='2026-12-06',posicion='P2-A06-B01-P01',detalle='CHE-M-AZ=5',soporte='Nota 1')
        with self.assertRaises(ValueError):self.op('aceptar',actor='ana',folio='E1')
        k=str(uuid.uuid4());args=(self.path,'luis','aceptar',{'folio':'E1'},k)
        self.assertEqual(motor.operate(*args),motor.operate(*args))
        self.assertEqual(self.rows("SELECT qty FROM item WHERE bag='B1'"),[(5,)])
        self.assertEqual(self.rows('SELECT count(*) FROM audit WHERE token=?',k),[(1,)])
    def test_reservas_concurrentes(self):
        self.line(25);self.op('linea',pedido='P2',linea='P2-M',sku='CHE-M-AZ',cantidad=25)
        def reserve(l):
            try:self.op('reservar',linea=l,bulto='B-DEMO',cantidad=25,reserva=l);return True
            except ValueError:return False
        with concurrent.futures.ThreadPoolExecutor(2) as ex:ok=list(ex.map(reserve,['P1-M','P2-M']))
        self.assertEqual(sum(ok),1);self.assertEqual(self.rows('SELECT SUM(qty) FROM allocation'),[(25,)])
    def test_custodia_y_despacho_parcial(self):
        self.reserve();self.op('extraer',actor='ana',reserva='R1',bulto_preparado='BP')
        self.assertIn('retenido',self.op('verificar',actor='luis',bulto='B-DEMO',detalle='CHE-M-AZ=17\nCHE-L-AZ=21'))
        self.op('verificar',actor='luis',bulto='B-DEMO',detalle='CHE-M-AZ=18\nCHE-L-AZ=20')
        self.op('liberar',bulto='B-DEMO',posicion='P2-A06-B01-P01',motivo='Verificación correcta')
        self.op('enviar',reserva='R1',guia='G1',custodio='Taller')
        self.assertEqual(self.rows("SELECT pos FROM bag WHERE id='BP'"),[('PERSONALIZACION',)])
        self.assertEqual(self.rows("SELECT SUM(qty) FROM item"),[(50,)])
        with self.assertRaises(ValueError):self.op('regresar',reserva='R1',guia='G2')
        self.op('regresar',reserva='R1',guia='G1')
        self.op('despachar',reserva='R1',cantidad=8,soporte='Salida S1');self.op('cancelar',reserva='R1',motivo='Cancelación documentada')
        self.assertEqual(self.rows('SELECT sent,cancelled FROM line'),[(8,4)])
        self.assertEqual(self.rows("SELECT SUM(qty) FROM item"),[(42,)])
        self.op('devolucion',linea='P1-M',cantidad=2,bulto='BD',lote='LOTE-DEMO',soporte='Devolución')
        self.assertEqual(self.rows("SELECT state FROM bag WHERE id='BD'"),[('En revisión',)])
    def test_conteo_ajuste(self):
        self.op('abrir_conteo',conteo='C1',bulto='B-DEMO',sku='CHE-M-AZ',contador='ana')
        self.op('contar',actor='ana',conteo='C1',cantidad=29)
        with self.assertRaises(ValueError):self.op('recontar',actor='ana',conteo='C1',cantidad=29)
        self.op('recontar',actor='luis',conteo='C1',cantidad=29)
        with self.assertRaises(ValueError):self.op('ajustar',actor='ana',conteo='C1',motivo='Diferencia')
        self.op('ajustar',conteo='C1',motivo='Diferencia confirmada, origen no determinado')
        self.assertEqual(self.rows('SELECT baseline,physical,check_qty,state FROM countjob'),[(30,29,29,'Ajustado')])
        self.assertEqual(self.rows("SELECT qty FROM item WHERE sku='CHE-M-AZ'"),[(29,)])
    def test_corte_vencido(self):
        self.op('abrir_conteo',conteo='C1',bulto='B-DEMO',sku='CHE-M-AZ',contador='ana')
        self.op('traslado',bulto='B-DEMO',posicion='P2-A06-B01-P02')
        self.assertIn('vencido',self.op('contar',actor='ana',conteo='C1',cantidad=30))
    def test_division_y_capacidad(self):
        self.op('posicion',posicion='A1',capacidad=1);self.op('traslado',bulto='B-DEMO',posicion='A1')
        d=dict(bulto='B-DEMO',derivado='H1',segundo='H2',detalle='CHE-M-AZ=10')
        with self.assertRaises(ValueError):self.op('dividir',**d)
        self.assertEqual(self.rows('SELECT id,state FROM bag'),[('B-DEMO','Disponible')])
        self.op('traslado',bulto='B-DEMO',posicion='P2-A06-B01-P02');self.op('dividir',**d)
        self.assertEqual(self.rows('SELECT sku,SUM(qty) FROM item GROUP BY sku ORDER BY sku'),[('CHE-L-AZ',20),('CHE-M-AZ',30)])
    def test_reporte_y_respaldo(self):
        with closing(motor.connect(self.path)) as db:
            for r in motor.REPORTS:self.assertTrue(report(db,r,'Jefatura')['columns'])
            with self.assertRaises(ValueError):report(db,'Historial','Operación')
            copy=self.path.with_name('copia.sqlite')
            with closing(motor.connect(copy)) as out:db.backup(out)
        with closing(motor.connect(copy)) as db:
            self.assertEqual(db.execute('SELECT SUM(qty) FROM item').fetchone()[0],50)
if __name__=='__main__':unittest.main(verbosity=2)
