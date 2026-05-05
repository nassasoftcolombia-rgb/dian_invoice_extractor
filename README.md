# dian_invoice_extractor

Automatizacion en Python para Windows que revisa un correo de facturas de compra, descarga adjuntos `.rar` y `.zip`, extrae XML/PDF, lee el XML DIAN/UBL, guarda salidas locales y evita duplicados usando principalmente el CUFE.

## Que hace el proyecto

- Lee un buzon IMAP dedicado a recibir facturas electronicas.
- Descarga todos los adjuntos `.rar` y `.zip` encontrados en correos recientes.
- Extrae XML y PDF desde cada archivo comprimido. Para `.rar` usa `rarfile` con fallback a `7-Zip` o `UnRAR`; para `.zip` usa `zipfile` de Python.
- Parsea el XML DIAN/UBL y extrae datos del emisor, adquiriente, impuestos, subtotal, total, moneda y CUFE.
- Extrae tambien `TaxLevelCode` como responsabilidad fiscal y separa nombres/apellidos del emisor cuando identifica personas naturales con CC/CE/Pasaporte.
- Guarda un TXT por factura, actualiza un CSV consolidado y registra todo en SQLite.
- Nunca duplica una factura en `C:\FacturasDIAN\salida`.

La deduplicacion se hace en este orden:

1. `CUFE`
2. `hash_xml`
3. `llave_alternativa = nit_emisor + numero_factura_completo + fecha_emision + total`

`message_id` controla correos, no facturas.  
`sha256` controla adjuntos, no facturas.

## Responsabilidad fiscal y personas naturales

El XML DIAN suele traer la responsabilidad fiscal en `TaxLevelCode`.

Ejemplos reales:

- `R-99-PN`
- `O-13;O-23`
- `O-47`

El proyecto guarda ese valor crudo en:

- `responsabilidad_fiscal_emisor`
- `responsabilidad_fiscal_adquiriente`

Y cuando el codigo permite inferirlo con claridad, tambien llena:

- `regimen_fiscal_emisor`
- `regimen_fiscal_adquiriente`

Por ahora la inferencia automatica marca:

- `O-47` -> `SIMPLE`

Para evitar suposiciones erradas, otros codigos se guardan tal cual sin forzar `ordinario`.

Si el tipo de identificacion del emisor corresponde a persona natural, por ejemplo `CC`, el sistema ademas separa:

- `nombre1`
- `nombre2`
- `apellido1`
- `apellido2`

Ejemplo:

```text
HECTOR FABIO MARIN AREHORTUA
```

se guarda como:

```text
nombre1=HECTOR
nombre2=FABIO
apellido1=MARIN
apellido2=AREHORTUA
```

## Estructura

```text
dian_invoice_extractor/
  README.md
  requirements.txt
  .env.example
  .gitignore
  AGENTS.md
  src/
  data/
  tests/
```

La carpeta `data/` del repositorio solo sirve como referencia local. La operacion real usa `C:\FacturasDIAN\...` segun el `.env`.

## Requisitos para Windows

- Windows 10 u 11
- Python 3.11 o superior
- Acceso IMAP al correo donde llegan las facturas
- Recomendado: `7-Zip` instalado para soporte robusto de archivos RAR

## Instalacion de Python

1. Descarga Python desde [python.org](https://www.python.org/downloads/windows/).
2. Durante la instalacion marca `Add python.exe to PATH`.
3. Verifica en PowerShell:

```powershell
python --version
```

## Instalacion del proyecto

Desde la carpeta del proyecto:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Instalacion de 7-Zip o UnRAR

El modulo `rarfile` normalmente necesita una herramienta externa para extraer `.rar`.

Opciones recomendadas:

1. Instalar [7-Zip](https://www.7-zip.org/) en `C:\Program Files\7-Zip\7z.exe`
2. O instalar `UnRAR` si tu entorno ya lo usa

Si no existe ninguna herramienta compatible, el sistema registrara el error y movera el caso a `errors`, pero no se caera.

## Configuracion del `.env`

1. Copia `.env.example` como `.env`
2. Completa las credenciales del correo y valida las rutas

Ejemplo base:

```env
EMAIL_HOST=imap.gmail.com
EMAIL_PORT=993
EMAIL_USER=tu_correo@gmail.com
EMAIL_PASSWORD=tu_password_o_app_password
EMAIL_FOLDER=INBOX
EMAIL_LOOKBACK_DAYS=7

EMAIL_SAFE_MODE=true
EMAIL_MARK_AS_SEEN=false
EMAIL_MOVE_PROCESSED=false
EMAIL_PROCESSED_FOLDER=Procesadas
EMAIL_ERROR_FOLDER=Errores

BASE_DIR=C:\FacturasDIAN
INPUT_DIR=C:\FacturasDIAN\entrada_manual
DOWNLOAD_DIR=C:\FacturasDIAN\downloads
EXTRACTED_DIR=C:\FacturasDIAN\extracted
PROCESSED_DIR=C:\FacturasDIAN\processed
ERROR_DIR=C:\FacturasDIAN\errors
OUTPUT_DIR=C:\FacturasDIAN\salida
LOG_DIR=C:\FacturasDIAN\logs
DATABASE_PATH=C:\FacturasDIAN\facturas.sqlite

WATCH_INTERVAL_SECONDS=300
```

## Credenciales y seguridad

- No guardes credenciales directamente en el codigo.
- Usa siempre `.env`.
- `.gitignore` ya excluye `.env`, bases SQLite, XML, PDF y RAR.
- No subas facturas reales al repositorio.
- Si expones una contraseña de aplicacion de Gmail o una `service_role key` de Supabase, revocala y genera una nueva.

## Integracion opcional con Supabase

Si quieres guardar tambien cada factura nueva en una tabla remota de Supabase, agrega esto al `.env`:

```env
SUPABASE_ENABLED=true
SUPABASE_URL=https://tu-proyecto.supabase.co
SUPABASE_SERVICE_ROLE_KEY=tu_service_role_key
SUPABASE_TABLE=facturas_dian
```

La sincronizacion a Supabase:

- ocurre solo para facturas nuevas
- respeta la misma deduplicacion local por `CUFE`, `hash_xml` y `llave_alternativa`
- no sube duplicados
- no rompe el proceso local si Supabase falla

## Despliegue en Railway

Para este proyecto, Railway encaja mejor como `Scheduled Job` que corre `--once` cada 5 o 10 minutos.

### Por que esta forma

- Railway soporta `Scheduled jobs` que ejecutan el comando de arranque y terminan. [Docs](https://docs.railway.com/reference/cron-jobs)
- Railway permite desplegar servicios desde GitHub. [Docs](https://docs.railway.com/services)
- Railway ofrece `Volumes` para persistir SQLite, logs y archivos entre ejecuciones. [Docs](https://docs.railway.com/volumes/reference)

### Archivos de despliegue incluidos

- [Dockerfile](</C:/Users/JANDRES/Documents/New project/dian_invoice_extractor/Dockerfile>)
- [start.sh](</C:/Users/JANDRES/Documents/New project/dian_invoice_extractor/start.sh>)

`start.sh` soporta estos modos por variable de entorno:

- `APP_RUN_MODE=once`
- `APP_RUN_MODE=watch`
- `APP_RUN_MODE=local-folder`
- `APP_RUN_MODE=rebuild-db-from-csv`

### Recomendacion para Railway

Usa:

- `APP_RUN_MODE=once`
- `Cron Schedule = */5 * * * *`

o si prefieres cada 10 minutos:

- `Cron Schedule = */10 * * * *`

### Variables recomendadas en Railway

En Railway define estas variables:

```env
APP_RUN_MODE=once

EMAIL_HOST=imap.gmail.com
EMAIL_PORT=993
EMAIL_USER=tu_correo@gmail.com
EMAIL_PASSWORD=tu_password_de_aplicacion
EMAIL_FOLDER=INBOX
EMAIL_FROM_FILTER=
EMAIL_SUBJECT_FILTER=
EMAIL_LOOKBACK_DAYS=7

EMAIL_SAFE_MODE=true
EMAIL_MARK_AS_SEEN=false
EMAIL_MOVE_PROCESSED=false
EMAIL_PROCESSED_FOLDER=Procesadas
EMAIL_ERROR_FOLDER=Errores

BASE_DIR=/data/facturasdian
INPUT_DIR=/data/facturasdian/entrada_manual
DOWNLOAD_DIR=/data/facturasdian/downloads
EXTRACTED_DIR=/data/facturasdian/extracted
PROCESSED_DIR=/data/facturasdian/processed
ERROR_DIR=/data/facturasdian/errors
OUTPUT_DIR=/data/facturasdian/salida
LOG_DIR=/data/facturasdian/logs
DATABASE_PATH=/data/facturasdian/facturas.sqlite

WATCH_INTERVAL_SECONDS=300

SUPABASE_ENABLED=true
SUPABASE_URL=https://tu-proyecto.supabase.co
SUPABASE_SERVICE_ROLE_KEY=tu_service_role_key
SUPABASE_TABLE=facturas_dian
```

### Volume en Railway

Adjunta un `Volume` al servicio y montalo en:

```text
/data
```

Esto es importante porque:

- SQLite necesita persistencia
- los logs deben sobrevivir entre ejecuciones
- la deduplicacion local se apoya en la base y en los archivos de salida

### Paso a paso sugerido

1. Sube este proyecto a GitHub.
2. En Railway crea un proyecto nuevo.
3. Crea un servicio con `Connect Repo`.
4. Selecciona este repositorio.
5. Railway detectara el `Dockerfile`.
6. Agrega todas las variables de entorno.
7. Crea y adjunta un Volume en `/data`.
8. En `Settings` del servicio configura el `Cron Schedule`.
9. Usa `*/5 * * * *` para cada 5 minutos.
10. Despliega.

### Verificacion despues del despliegue

Cuando termine una ejecucion, revisa:

- Logs del servicio en Railway
- tabla `facturas_dian` en Supabase
- si adjuntaste volume, tambien persistiran SQLite y archivos de salida dentro del servicio

## Gmail, Outlook e IMAP

### Gmail

- Activa IMAP en la configuracion de Gmail.
- Si usas verificacion en dos pasos, normalmente necesitaras una `contraseña de aplicación`.
- Si Gmail bloquea el acceso con la contraseña normal, crea una App Password y usala en `EMAIL_PASSWORD`.

### Outlook u otro proveedor

- Activa IMAP desde la configuracion del buzón.
- Ajusta `EMAIL_HOST` y `EMAIL_PORT`.
- Si el proveedor exige contraseña de aplicacion, usa esa credencial en vez de la contraseña principal.

## Carpetas locales que crea el sistema

Al iniciar, el proyecto crea estas rutas si no existen:

- `C:\FacturasDIAN`
- `C:\FacturasDIAN\entrada_manual`
- `C:\FacturasDIAN\downloads`
- `C:\FacturasDIAN\extracted`
- `C:\FacturasDIAN\processed`
- `C:\FacturasDIAN\errors`
- `C:\FacturasDIAN\salida`
- `C:\FacturasDIAN\logs`

## Modos de ejecucion

### Modo local

Procesa archivos `.rar` y `.zip` ya descargados manualmente.

```powershell
python -m src.main --local-folder "C:\FacturasDIAN\entrada_manual"
```

### Lectura de correo una sola vez

```powershell
python -m src.main --once
```

### Monitoreo continuo

```powershell
python -m src.main --watch --interval 300
```

### Reconstruccion de base desde CSV

```powershell
python -m src.main --rebuild-db-from-csv
```

## Flujo de procesamiento

1. Inicializa configuracion y carpetas.
2. Inicializa `facturas.sqlite`.
3. Descarga archivos comprimidos desde IMAP o toma `.rar`/`.zip` de una carpeta local.
4. Extrae XML y PDF.
5. Parsea el XML.
6. Valida duplicados por `CUFE`, luego `hash_xml`, luego `llave_alternativa`.
7. Si la factura es nueva:
   - genera TXT
   - agrega fila al CSV
   - copia XML/PDF a `processed`
   - registra en SQLite
8. Si es duplicada:
   - no escribe TXT
   - no agrega fila al CSV
   - no vuelve a copiar a `processed`
   - registra el evento en `duplicate_events`

## Salidas

### TXT por factura

Se guarda en:

```text
C:\FacturasDIAN\salida\YYYY-MM-DD\NIT_PREFIJO_NUMERO.txt
```

### CSV consolidado

Se guarda en:

```text
C:\FacturasDIAN\salida\facturas_consolidadas.csv
```

### Copia de XML y PDF originales

Se copian a:

```text
C:\FacturasDIAN\processed\YYYY-MM-DD\NIT_PREFIJO_NUMERO\
```

### Casos con error

Se copian a:

```text
C:\FacturasDIAN\errors\YYYY-MM-DD\
```

## Como revisar logs

Archivo principal:

```text
C:\FacturasDIAN\logs\app.log
```

Formato:

```text
fecha_hora | nivel | mensaje
```

Ejemplos:

- Inicio del proceso
- Correos encontrados
- Adjuntos comprimidos descargados
- Facturas nuevas registradas
- Facturas duplicadas omitidas
- Resumen por ciclo

## Control de duplicados por CUFE

La regla principal es que `C:\FacturasDIAN\salida` no debe repetir facturas.

La validacion final siempre ocurre antes de escribir salidas:

1. Si hay `CUFE`, se usa `CUFE`
2. Si no hay `CUFE`, se usa `hash_xml`
3. Si no alcanza, se usa `llave_alternativa`

Si el proveedor reenvia la misma factura en otro correo, cambia `message_id`, pero el `CUFE` sigue siendo el mismo y la factura se omite.

## Como funciona `duplicate_events`

La tabla `duplicate_events` es una auditoria de reenvios o repeticiones.

Registra:

- `cufe`
- `hash_xml`
- `llave_alternativa`
- emisor
- total
- `message_id`
- remitente
- asunto
- nombre de archivo
- motivo del duplicado

Sirve para saber cuando un proveedor o la DIAN reenviaron una factura ya registrada.

## Si un XML no trae CUFE

El sistema hace esto:

1. Usa `hash_xml`
2. Si tampoco alcanza o hay variaciones, usa `llave_alternativa`

## Si un RAR no se puede abrir

- Se registra el error en `app.log`
- El archivo se copia a `C:\FacturasDIAN\errors\YYYY-MM-DD\`
- El proceso continua con el siguiente caso

## Si no se descargan correos

Revisa lo siguiente:

- `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_USER` y `EMAIL_PASSWORD`
- Que IMAP este activo
- Que el buzón correcto sea `EMAIL_FOLDER`
- Que `EMAIL_FROM_FILTER` y `EMAIL_SUBJECT_FILTER` no esten filtrando de mas
- Que el proveedor no este bloqueando el acceso por contraseña normal
- Si hace falta, usa contraseña de aplicacion

## Programador de tareas de Windows

Tienes dos enfoques:

### Opcion 1: una sola ejecucion repetida por el Programador

Programa una tarea que corra cada 5 minutos:

```powershell
python -m src.main --once
```

### Opcion 2: proceso continuo

Inicia el monitor:

```powershell
python -m src.main --watch --interval 300
```

En el Programador de tareas puedes usar:

- Programa/script: ruta a `python.exe`
- Agregar argumentos: `-m src.main --once`
- Iniciar en: carpeta `dian_invoice_extractor`

## Como correr pruebas

```powershell
pytest
```

Las pruebas cubren:

- Parseo XML DIAN/UBL
- Impuestos
- CUFE
- Prefijo y numero
- Faltantes tolerados
- Deduplicacion por `CUFE`, `hash_xml` y `llave_alternativa`
- Registro de `duplicate_events`

## Instalacion, configuracion y ejecucion rapida en Windows

1. Instala Python.
2. Instala `7-Zip`.
3. Crea y activa el entorno virtual.
4. Ejecuta `pip install -r requirements.txt`.
5. Copia `.env.example` a `.env` y completa credenciales.
6. Pon un `.rar` o `.zip` en `C:\FacturasDIAN\entrada_manual`.
7. Ejecuta:

```powershell
python -m src.main --local-folder "C:\FacturasDIAN\entrada_manual"
```

8. Revisa:
   - `C:\FacturasDIAN\salida`
   - `C:\FacturasDIAN\processed`
   - `C:\FacturasDIAN\facturas.sqlite`
   - `C:\FacturasDIAN\logs\app.log`
