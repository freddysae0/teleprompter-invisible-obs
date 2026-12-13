# Teleprompter invisible para OBS

Un teleprompter para Windows que **tú ves en tu pantalla pero OBS no**. Pones el guion encima de lo que estás grabando, lo lees mientras hablas, y en la grabación no aparece.

![Teleprompter con un guion de ejemplo](docs/screenshot.png)

*La captura está hecha en modo demo. En el modo normal, esta misma captura saldría vacía.*

## Cómo funciona

La ventana usa `SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)`, una función de Windows que deja una ventana fuera de las capturas. La captura de pantalla y la de ventana de OBS, Discord, Zoom, Teams y la herramienta Recortes ven lo que hay detrás. Necesita Windows 10 (versión 2004) o Windows 11. La barra de abajo dice "oculto a OBS ✔" cuando la protección está activa, y avisa en rojo si no lo está.

## Instalación

Solo hace falta Python 3 con Tkinter (viene incluido en el instalador oficial).

```powershell
winget install Python.Python.3.13
git clone https://github.com/freddysae0/teleprompter-invisible-obs.git
```

Para abrirlo, haz doble clic en `Teleprompter.bat` o ejecuta:

```powershell
pyw teleprompter.pyw "ruta\a\mi\guion.md"
```

## Los guiones

Son archivos Markdown con títulos, viñetas, **negritas**, *cursivas*, citas y `código`. Por defecto busca en la carpeta que contiene la del teleprompter:

```
Videos/
├── teleprompter/            ← este repo
├── 01 - Mi primer vídeo/
│   └── guion.md
└── 02 - Otro vídeo/
    └── guion.md
```

Con **L** o con el botón **Guion…** eliges cuál leer. Si editas el archivo mientras está abierto, se recarga solo y no pierdes la posición. Tienes un guion de ejemplo en `ejemplo/`.

Para usar otra carpeta, cierra el teleprompter una vez (así crea `settings.json`) y cambia `scripts_dir`. En `script_name` pones el nombre del archivo de guion si no se llama `guion.md`.

## Controles

| Tecla | Qué hace |
|---|---|
| Espacio | Play / pausa del scroll automático |
| ↑ / ↓ o rueda | Mover el texto arriba / abajo |
| ← / → | Velocidad más lenta / más rápida |
| PgUp / PgDn | Sección anterior / siguiente |
| Inicio | Volver al principio |
| + / − o Ctrl+rueda | Tamaño de letra |
| [ / ] | Más / menos transparente |
| M | Cambiar la altura de la línea de lectura |
| L | Elegir guion |
| R | Recargar |
| H | Ayuda |
| Ctrl+Q | Salir |

**Teclas globales**, que funcionan aunque OBS u otra app esté en primer plano: **Ctrl+Alt+P** para play / pausa, y **Ctrl+Alt** + flechas, PgUp/PgDn o Inicio para lo mismo que arriba.

Los mismos controles están en la barra de botones de abajo. Al cerrar se guardan el tamaño, la posición, la letra, la velocidad y la transparencia.

## Modo demo

Para hacer capturas del propio teleprompter, como la de arriba, arráncalo con la protección desactivada:

```powershell
$env:TELEPROMPTER_VISIBLE='1'; pyw teleprompter.pyw
```
