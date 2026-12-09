# Almacén Textil

Aplicación de inventario de producto terminado con interfaz en español para teléfono y computadora. El equipo que ejecuta Python guarda los movimientos y soportes en SQLite. Los dispositivos que abren su dirección consultan el mismo inventario.

## Abrir en un solo equipo

Instale Python 3.8 o posterior. Descargue el código desde **Code → Download ZIP**, extraiga la carpeta y ejecute `python iniciar.py` en ella (en macOS y Linux, use `python3`). En Windows también puede abrir Abrir_en_Windows.bat. El navegador mostrará el formulario de la primera cuenta.

En Windows de 64 bits, el ejecutable **AlmacenTextil_mejorado.exe** del paquete de entrega incluye Python. Guarda el inventario en `%LOCALAPPDATA%/AlmacenTextil/datos` y admite `ALMACEN_DATOS` para elegir otra carpeta. Cierre la versión anterior antes de abrir la nueva. Para usar el ejecutable en red, siga las instrucciones siguientes y sustituya `python iniciar.py` por `.\AlmacenTextil_mejorado.exe` en cada comando.

## Usar el teléfono en la misma red

1. Conecte el teléfono y el equipo servidor a la misma red privada. En Windows, ejecute `ipconfig` y busque la dirección IPv4 del adaptador conectado.
2. Abra PowerShell en la carpeta extraída. Si el inventario es nuevo, ejecute `python iniciar.py --crear-jefatura` y elija usuario y contraseña. Si ya tiene una cuenta en ese inventario, utilícela.
3. Sustituya la IP de ejemplo por la del equipo y ejecute estas líneas en la misma ventana.

~~~powershell
$env:ALMACEN_URL = "http://192.168.1.20:8000"
$env:PORT = "8000"
python iniciar.py --sin-navegador
~~~

4. Abra esa dirección exacta en Safari o Chrome desde el teléfono. Mantenga encendido el servidor. Si el sitio no carga, compruebe que la red permita comunicación entre dispositivos y que el puerto 8000 sea accesible en la red privada. Use HTTP solo en una red de prueba de confianza.
5. Inicie sesión. Las tablas anchas se pueden deslizar horizontalmente. Use Catálogos para asignar una cuenta a cada operario.

## Servidor independiente de la computadora personal

En un servidor con Python, monte una carpeta persistente y configure ALMACEN_DATOS con su ruta absoluta. Configure ALMACEN_URL con el origen HTTPS que utilizarán los teléfonos y PORT con el puerto interno. Ejecute una vez `python3 iniciar.py --crear-jefatura` con esa carpeta y luego `python3 iniciar.py --sin-navegador`. Coloque un proxy HTTPS delante del proceso que conserve la cabecera Host y restrinja el puerto interno al proxy. Mantenga una instancia del servicio y configure su reinicio automático en el alojamiento. El repositorio de GitHub distribuye los archivos. El enlace de acceso operativo corresponde al servidor.

La base de datos se llama almacen.sqlite3. Para continuar con un inventario anterior, descargue su respaldo desde la cuenta de jefatura y colóquelo con ese nombre en una carpeta de datos nueva antes del primer arranque. Conserve los respaldos y documentos operativos fuera del repositorio.

## Recepciones y consultas

Desde Consultas → Recepciones, el autor puede corregir un folio pendiente o devuelto. Administración o Jefatura puede validar el folio de otra persona o solicitar una corrección con un motivo. Cada paso queda en el historial y las unidades ingresan al inventario al validarse el folio.

La búsqueda ignora mayúsculas y acentos. El CSV incluye el conjunto completo de coincidencias. Durante el conteo ciego y el recuento, la aplicación oculta las cifras del SKU y bulto afectados en Existencias, la exportación y el rótulo. El historial oculta la primera observación hasta terminar el recuento o vencer el corte.

## Verificación

Ejecute `python pruebas.py`. Para la prueba entre dispositivos, registre un movimiento ficticio desde el teléfono y consulte el historial desde otra sesión. La guía de los procesos se encuentra en Guia_de_uso.html.
