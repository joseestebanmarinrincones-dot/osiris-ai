# Osiris

<p align="center">
  <img src="assets/icon.png" width="128" alt="Osiris">
</p>

<p align="center">
  <b>Asistente de voz con interfaz estilo JARVIS, telemetría del PC y la voz de Kasane Teto.</b><br>
  Windows 10/11 · segundo plano · actualizaciones automáticas · Gemini u OpenCode
</p>

<p align="center">
  <a href="https://github.com/joseestebanmarinrincones-dot/osiris-ai/releases/latest"><b>⬇ Descargar Osiris.exe</b></a>
  ·
  <a href="https://github.com/joseestebanmarinrincones-dot/osiris-ai/releases">Releases</a>
</p>

![Interfaz de Osiris](assets/screenshot.png)

Osiris vive en la bandeja del sistema y escucha únicamente una palabra de
activación. Cuando dices **«Osiris»**, aparece la interfaz, se enciende el
reactor, se activan los sensores y puedes hacerle una pregunta hablando o
escribiendo. Responde con voz de Kasane Teto (real o aproximada) y muestra la
respuesta en pantalla.

> Es un proyecto fan, sin relación con Marvel, Iron Man, TWIN DRILL ni los
> creadores de Kasane Teto. «JARVIS» es una marca de sus respectivos dueños.

---

## Qué hace

- **Palabra de activación configurable** (`osiris` por defecto), reconocimiento
  local con Vosk, captura de la pregunta y espera de 2,6 s de silencio
  (ajustable) para no cortar frases. Acepta preguntas de hasta 20 segundos.
- **Interfaz HUD animada** con reactor, anillos, ondas de voz, registro de
  misión y bandeja del sistema.
- **Telemetría en vivo** que se ilumina al activarse:
  - uso de CPU y frecuencia,
  - uso de RAM,
  - uso, temperatura, ventilador, potencia y VRAM de la GPU,
  - temperatura de CPU y ventiladores adicionales si hay un monitor de hardware.
- **Voz de Teto**:
  - **Teto real** con el modelo comunitario de Kasane Teto (español) de Fish
    Audio, si añades una API key.
  - **Teto aproximada** gratis con Microsoft Edge TTS (tono y velocidad
    ajustados).
  - **Voces de Windows (SAPI)**, incluidas las predeterminadas del sistema
    (Sabina, Helena, Zira…), sin internet.
  - Cualquier otra voz de Edge, o tu propia voz de Fish.
- **Micrófono y salida de audio seleccionables**, incluido el predeterminado de
  Windows y todas las APIs de audio.
- **Cerebro elegible**: Google Gemini (entiende el audio de la pregunta) u
  OpenCode CLI (puede controlar el equipo, buscar y usar herramientas).
- **Control del equipo con OpenCode**: abre y cierra programas, descarga
  archivos, busca en la web, lee/escribe archivos y abre ventanas del navegador.
- **Imágenes propias**: genera ilustraciones con Pollinations, las guarda en
  `Pictures\Osiris` y las abre en el visor.
- **Segundo plano**: se oculta en la bandeja, arranca con Windows y permanece
  oculto hasta que lo llames por su nombre.
- **Actualizaciones automáticas** desde GitHub Releases para todos tus amigos.
- **Sin claves en el repositorio**: cada persona usa las suyas.

---

## Para tus amigos: instalar

1. Entra en **[Releases](https://github.com/joseestebanmarinrincones-dot/osiris-ai/releases/latest)**
   y descarga `Osiris.exe`.
2. Ejecútalo. Como el ejecutable no está firmado, Windows SmartScreen puede
   avisar: pulsa **Más información → Ejecutar de todas formas**.
3. En el primer arranque se abre **Ajustes → Cerebro**. Elige una opción:
   - **Gemini (recomendado):** consigue una clave gratuita en
     [Google AI Studio](https://aistudio.google.com/app/apikey) y pégala.
   - **OpenCode:** instala [OpenCode](https://opencode.ai), ejecuta
     `opencode auth login` una vez y selecciona OpenCode en Ajustes.
4. Revisa **Ajustes → Audio** y elige tu micrófono y tu salida. Puedes dejar
   «Predeterminado de Windows».
5. En **Ajustes → Voz** elige la voz. La aproximación de Teto funciona sin
   claves. Para la Teto real, pega una API key de
   [Fish Audio](https://fish.audio/account/api-keys).
6. Guarda y di **«Osiris»**. La primera vez se descarga el modelo de voz local
   (unos 40 MB; el modelo «preciso» pesa 1,4 GB).

### Arranque con Windows y HUD solo al despertar

Por defecto, al arrancar por primera vez Osiris **se registra en el inicio de
Windows** (`HKCU\Software\Microsoft\Windows\CurrentVersion\Run`) y **arranca
oculto en la bandeja**. La ventana HUD no aparece al iniciar sesión: se muestra
cuando dices **«Osiris»** al micrófono. También puedes abrirla con el icono de
la bandeja o con **Mostrar a Osiris**.

En el primer arranque se abre solo el panel de **Ajustes** para que configures
las claves y la voz; el HUD permanece oculto hasta que lo llames. Después de
responder, el HUD sigue visible hasta que lo ocultes con `Esc` o con la X; la
app continúa escuchando en la bandeja.

Puedes desactivar el inicio automático en **Ajustes → General**, desmarcando
**Iniciar con Windows**, y elegir si quieres ver el HUD al abrir el programa
desmarcando **Iniciar oculto en la bandeja**. Guarda `Osiris.exe` en una carpeta
fija: el inicio automático apunta a esa ruta. Si mueves el ejecutable, ábrelo
una vez desde la nueva ubicación para que se actualice el registro.

La app se queda en la bandeja. Si cierras la ventana, sigue escuchando. Para
salir de verdad: clic derecho en el icono → **Salir de Osiris**.

### ¿Se actualiza solo?

Sí. Cada vez que se publica una release nueva, los Osiris de tus amigos la
descargan en segundo plano al arrancar y les ofrecen reiniciar para instalarla.
Eso funciona con el `.exe` descargado de Releases.

Si alguien ejecuta el código fuente, la actualización automática se desactiva:
tendrá que hacer `git pull` o descargar la release.

---

## La voz de Kasane Teto

Kasane Teto no tiene un TTS oficial en español. Osiris ofrece tres caminos:

1. **Modelo comunitario de Fish Audio** — el ajuste por defecto apunta al modelo
   público [Kasane Teto (español)](https://fish.audio/m/0118a35dcb604837abe7961a43e13ba8/).
   Es la opción más parecida a Teto hablando español. Necesita API key y
   créditos de Fish Audio. Es un modelo subido por la comunidad; los derechos de
   la voz son de sus creadores. Si falla, Osiris usa la voz aproximada.
2. **Teto aproximada (Edge)** — Dalia de México con +8 % de velocidad y +18 Hz
   de tono. Es gratis, no requiere clave, pero es una aproximación, no un clon.
3. **Voces de Windows** — las voces SAPI instaladas. No es Teto, pero funciona
   offline y sin cuentas. Puedes instalar más voces desde
   **Configuración → Hora e idioma → Voz** de Windows.

En **Ajustes → Voz** también puedes cargar todo el catálogo de voces de Edge,
cambiar velocidad/tono o escribir el identificador de cualquier voz de Edge.

> No se incluye ningún modelo de voz en el repositorio. Los modelos de Teto son
> de sus autores. Respeta sus licencias y no los uses para suplantar a nadie.

---

## Control del equipo por voz

Con **OpenCode** como cerebro, Osiris puede ejecutar acciones reales en el
equipo, no solo conversar. Ejemplos que puedes decir:

- «Osiris, abre Notepad» / «cierra Notepad».
- «Osiris, abre YouTube en el navegador».
- «Osiris, descarga esta imagen en Descargas» (dándole la URL).
- «Osiris, busca las últimas noticias de tecnología y resúmeme las tres primeras».
- «Osiris, lee el archivo C:\...\notas.txt y hazme un resumen».
- «Osiris, crea una carpeta llamada Proyectos en el Escritorio».
- «Osiris, genera una imagen de un gato astronauta y ábrela».

La búsqueda web usa el proveedor que OpenCode tenga conectado (en esta
instalación se comprobó con **Firecrawl**). Las imágenes usan **Pollinations**
(modelo Flux), son gratuitas y no necesitan clave, pero el servicio limita a una
imagen cada 45 segundos.

### Acceso y seguridad

Osiris ejecuta estas acciones con **tu cuenta de Windows**, sin elevar a
administrador ni saltarse UAC. El prompt del agente le pide no borrar archivos
ni cerrar procesos sin que lo pidas y confirmar lo que hizo, pero **no es una
caja fuerte**: cualquiera que diga «Osiris» cerca del micrófono puede darle
órdenes. Úsalo en un equipo de confianza y revisa lo que hace. Puedes cerrar
Osiris desde la bandeja o quitar el inicio automático en Ajustes.

La configuración de permisos de OpenCode está en
`C:\Users\<usuario>\.config\opencode\opencode.json`. Osiris usa el agente
predeterminado de OpenCode con acceso a shell, archivos, búsqueda y navegador.

---

## Telemetría

Osiris lee sensores reales, sin instalar nada:

| Dato | Fuente |
| --- | --- |
| CPU % y frecuencia | `psutil` |
| RAM usada/total | `psutil` |
| GPU % (AMD) | ADL, API oficial del driver AMD |
| GPU temp/hotspot, ventilador, potencia, VRAM | ADL |
| GPU %/temp/ventilador/VRAM (NVIDIA) | NVML (`nvml.dll`) |
| Fallback de GPU | Registro de Windows |

**Temperatura de CPU:** Windows no expone la temperatura del procesador en la
mayoría de equipos de escritorio. Si ejecutas
[LibreHardwareMonitor](https://github.com/LibreHardwareMonitor/LibreHardwareMonitor)
en segundo plano y activas su servidor web (por defecto
`http://localhost:8085`), Osiris lee `data.json` y muestra temperatura de CPU y
ventiladores adicionales. En versiones antiguas de LibreHardwareMonitor u
OpenHardwareMonitor también se usa su WMI. Si no hay monitor, la tarjeta CPU
muestra `TEMP N/D` y el ventilador de CPU `N/D`; la GPU y sus sensores sí se
muestran.

Los datos se actualizan cada 2 segundos y las tarjetas se encienden cuando
Osiris se activa.

---

## Cerebros

### Google Gemini

- Usa el modelo `gemini-2.5-flash` por defecto (se puede cambiar).
- Cuando hablas, Osiris envía **también el audio** de la pregunta, así que
  Gemini entiende mejor nombres, acentos y frases que el reconocimiento local no
  capta.
- Necesita internet y una API key.

### OpenCode

- Osiris ejecuta `opencode run` en tu carpeta personal (`~`) para que pueda
  abrir, leer y escribir archivos reales. Tiene acceso completo con tu usuario.
- Puede usar `shell` para abrir/cerrar programas y navegar, `read`/`write` para
  archivos, `webfetch`/`websearch` para internet y el helper nativo de imágenes.
- Instala OpenCode y ejecuta `opencode auth login` una vez.
- La búsqueda web requiere un proveedor de OpenCode; en esta instalación se
  usa Firecrawl. Si no tienes ninguno, configura uno en OpenCode o usa Gemini
  para las preguntas que no necesiten buscar.
- Las imágenes no usan `generate_image` de OpenCode: Osiris las genera con
  Pollinations y las abre. Así no dependen del saldo de modelos de imagen de
  OpenCode.
- Puedes indicar un modelo concreto en `provider/modelo`; vacío usa el
  predeterminado de OpenCode.

---

## Atajos y bandeja

- **Clic en el icono de la bandeja**: mostrar/ocultar Osiris.
- **Escuchar ahora**: abre el micrófono sin decir la palabra de activación.
- **Silenciar voz**: sigue mostrando respuestas, pero no habla.
- **Detener**: interrumpe la respuesta actual.
- **Ajustes**: audio, voz, cerebro y general.
- **Buscar actualizaciones**: comprueba GitHub Releases.
- **Salir de Osiris**: cierra el proceso.

Opciones de **Ajustes → General**:

- iniciar oculto en la bandeja (activado por defecto),
- iniciar con Windows (activado por defecto),
- siempre visible,
- silenciar la voz,
- comprobar actualizaciones automáticamente,
- tu nombre y el nombre del asistente,
- borrar la conversación.

---

## Privacidad y claves

- Las claves se guardan en `%APPDATA%\Osiris\settings.json`, en tu equipo.
  No se incluyen en el repositorio ni se envían a GitHub.
- El audio de activación se procesa **localmente** con Vosk.
- La pregunta (texto y, si usas Gemini, audio) se envía al proveedor elegido:
  Google Gemini u OpenCode, junto con un resumen de la telemetría del equipo
  (CPU, GPU, RAM y sensores disponibles) para que pueda responder cosas como
  «¿cómo está mi PC?». La síntesis de voz se envía a Microsoft Edge o Fish Audio
  según la voz elegida. El historial vive en memoria y se borra al cerrar.
- Con OpenCode, las herramientas pueden leer/escribir archivos y ejecutar
  comandos en tu nombre. Las búsquedas web pasan por el proveedor de OpenCode
  (Firecrawl en esta instalación). Las imágenes se envían a Pollinations.
- Si quieres respuestas sin control del equipo, usa Gemini en Ajustes → Cerebro.
- No compartas tu `settings.json` ni tus claves.

---

## Desarrollo

Requisitos: **Windows 10/11**, Python **3.12** (probado con 3.12.10), micrófono.

```powershell
git clone https://github.com/joseestebanmarinrincones-dot/osiris-ai.git
cd osiris-ai
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
python Osiris.pyw          # o: python -m osiris
```

Opciones útiles:

```powershell
python -m osiris --background     # arranca oculto en la bandeja
python -m osiris --debug          # más logs en %APPDATA%\Osiris\logs\osiris.log
python -m osiris --smoke-test     # crea la interfaz y sale (CI)
pytest -q
```

Para probar sin abrir el micrófono, el modo `--smoke-test` no arranca audio.
Los tests usan el backend `offscreen` de Qt.

### Estructura

```text
osiris/
  app.py              arranque, bandeja, instancia única, actualizaciones
  controller.py       máquina de estados del asistente
  audio/
    wake.py           Vosk + captura de pregunta + WAV
    tts.py            Fish, Edge y SAPI
    player.py         reproducción en la salida elegida
    devices.py        micrófonos y salidas
  brain/
    llm.py            Gemini (audio) y OpenCode (texto)
    prompts.py        personalidad y contexto de telemetría
  telemetry.py        CPU, RAM, GPU, ventiladores
  ui/
    hud.py            ventana JARVIS
    widgets.py        reactor, ondas, tarjetas, chat
    settings_dialog.py
  updater.py          releases de GitHub + reemplazo del .exe
  config.py           settings.json
assets/               icono y captura
scripts/              icono, build, release
.github/workflows/    CI y releases
```

### Compilar el .exe

```powershell
pip install -r requirements-dev.txt
pyinstaller Osiris.spec --noconfirm --clean
.\dist\Osiris.exe
```

El ejecutable es *onefile*: la primera apertura tarda unos segundos porque se
descomprime en `%TEMP%`. El modelo de Vosk se descarga aparte en
`%APPDATA%\Osiris\models`.

---

## Publicar una actualización (para el dueño)

1. Asegúrate de que todo está commiteado.
2. Ejecuta:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/release.ps1 -Version 1.1.0
```

El script:

- cambia `VERSION` en `osiris/version.py`,
- crea el commit `Release v1.1.0`,
- crea y publica el tag `v1.1.0`.

GitHub Actions compila, prueba el `.exe`, calcula su SHA-256 y publica la
release con `Osiris.exe`. Los amigos lo recibirán en el siguiente arranque (o al
pulsar **Buscar actualizaciones**).

Si quieres publicar una release sin tocar la versión, puedes lanzar el workflow
**Release Osiris** manualmente con un tag existente.

---

## Limitaciones

- Windows no da temperatura de CPU sin un monitor de hardware; ver arriba.
- La generación de imágenes con Pollinations es gratis pero está limitada a una
  imagen cada 45 segundos; si se alcanza el límite, espera y vuelve a pedirla.
- OpenCode puede hacer cambios reales (abrir/cerrar programas, archivos,
  descargas). No hay una confirmación de voz obligatoria: es acceso completo con
  tu usuario. Revisa el README y usa un equipo de confianza.
- Edge TTS y Fish Audio son servicios de terceros: pueden cambiar, limitar el
  uso o requerir internet/créditos.
- El reconocimiento local pequeño es rápido, pero confunde palabras. Gemini
  compensa esto al escuchar el audio. Para OpenCode puedes elegir el modelo
  «preciso» en Ajustes → Audio (1,4 GB) y hablar más claro.
- El ejecutable no tiene firma de código. SmartScreen puede avisar.
- La actualización automática necesita permisos de escritura en la carpeta del
  `.exe`; si está en `Program Files`, puede requerir permisos de administrador.
- La ventana es un HUD flotante; no ocupa la barra de tareas. Se controla desde
  la bandeja.

---

## Problemas frecuentes

| Síntoma | Solución |
| --- | --- |
| No responde a «Osiris» | Ajustes → Audio: elige el micrófono correcto. Comprueba el nivel en la onda al hablar. Revisa Privacidad del micrófono en Windows. |
| Entiende mal la pregunta | Usa Gemini (escucha el audio) o el modelo «preciso» de Vosk; habla más cerca del micrófono. |
| Corta las frases al hablar | Sube **Ajustes → Audio → Pausa antes de responder** a 3.000–5.000 ms si haces pausas largas. Para mayor precisión local, elige el modelo «preciso». |
| No se oye la respuesta | Ajustes → Audio → salida correcta y **Probar voz**. Revisa que no esté silenciado en la bandeja. |
| La voz de Teto real falla | Revisa la API key y los créditos de Fish Audio; si falla, Osiris usa la aproximada. |
| No encuentra OpenCode | Instala OpenCode, ejecuta `opencode auth login` y comprueba que `opencode --version` funciona en PowerShell. |
| Quiero controlar el equipo | Elige OpenCode como cerebro. Gemini solo conversa y escucha audio; no ejecuta acciones. |
| No genera imágenes | Pollinations limita a 1 imagen cada 45 s. Espera y reintenta; se guardan en `Pictures\Osiris`. |
| La búsqueda falla | Configura un proveedor de búsqueda en OpenCode (Tavily, Exa, Firecrawl…) o usa Gemini para esa pregunta. |
| Temperatura de CPU N/D | Es normal en Windows. Ejecuta LibreHardwareMonitor con el servidor web activo (puerto 8085) para habilitarla. |
| SmartScreen bloquea el `.exe` | Más información → Ejecutar de todas formas. El código es abierto; puedes compilarlo tú mismo. |
| La actualización no se aplica | Instala Osiris en una carpeta con permisos de escritura (Escritorio, Documentos, `%LOCALAPPDATA%`). |

Los logs están en `%APPDATA%\Osiris\logs\osiris.log`.

---

## Licencia y créditos

Código bajo licencia **MIT** (ver [LICENSE](LICENSE)).

- Interfaz, icono y código: proyecto Osiris.
- **Kasane Teto**: personaje de TWIN DRILL; voz de Oyama Nemu. Este proyecto no
  está afiliado ni respaldado por TWIN DRILL. Los modelos de voz de Teto son de
  sus respectivos autores; no se distribuyen aquí.
- **Fish Audio**: plataforma y modelos de voz de la comunidad. Uso sujeto a sus
  términos.
- **Microsoft Edge TTS**: endpoint no oficial usado de forma gratuita; no
  afiliado a Microsoft.
- **Vosk** (Apache 2.0), **Qt/PySide6** (LGPL), **OpenCode**, **Google Gemini**,
  **psutil**, **miniaudio**, **sounddevice**, **numpy**.
- Inspirado estéticamente en los HUD de ciencia ficción; «JARVIS» e «Iron Man»
  son marcas de Marvel/Disney.

Hecho para uso personal y para compartir con amigos. Si algo falla, abre un
issue con el log y los pasos para reproducirlo.
