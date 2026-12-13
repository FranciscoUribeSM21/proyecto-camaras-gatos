# Proyecto cámaras y gatos

Aplicación local para una cámara Yoosee. Muestra video RTSP, mueve la cámara por ONVIF, captura fotos y detecta gatos. Con una galería de fotos privadas, también intenta identificar a Phoebe, Kobe y María elsa.

## Instalar y abrir

Usa Python 3.12 de 64 bits. También se ha comprobado Python 3.14 en Windows. En macOS, usa Python nativo para tu procesador (Apple Silicon o Intel). Ejecuta los comandos desde la raíz del repositorio.

### Windows (PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe work/download_models.py
.\.venv\Scripts\python.exe work/yoosee_player.py
```

### macOS (Terminal)

```sh
python3.12 -m venv .venv
./.venv/bin/python -m pip install -r requirements.txt
./.venv/bin/python work/download_models.py
./.venv/bin/python work/yoosee_player.py
```

En macOS también puedes abrir `work/open_cats.command` después de instalar.

Conecta el equipo a la misma red que la cámara e introduce la IP, el usuario y la clave de Conexión NVR en la ventana. Las capturas se guardan en `Proyecto camaras` dentro del Escritorio del sistema. Los pesos de YOLO26n y ResNet-18 se descargan una vez y, después, el análisis se ejecuta de forma local.

Si ya habías instalado el proyecto, vuelve a ejecutar `work/download_models.py` con el Python de `.venv` y reabre la aplicación para usar YOLO26n. La app puede seguir usando el archivo anterior de YOLOv5s si todavía falta el nuevo modelo.

## Preparar la galería de nombres

Desde el entorno anterior, ejecuta `work/cat_identity.py` con la ruta de tu carpeta de fotos recortadas. Incluye al menos dos fotos distintas por gato en las subcarpetas `Phoebe` (o `Pheobe`), `Kobe` y `María elsa`. Usa JPG, PNG o WebP, con un solo gato por foto. Convierte las fotos HEIC a JPEG si las necesitas.

Para recortar las capturas de la app, puedes ejecutar primero `work/preparar_fotos.py` con el Python de `.venv`. El script lee las carpetas de capturas dentro de `Proyecto camaras` en el Escritorio y genera `fotos editadas`. Revisa el resumen y conserva en la galería solo los recortes correctos de cada gato. Si las capturas están en otra carpeta, indica su ruta con `--raiz`.

Windows

```powershell
.\.venv\Scripts\python.exe work/cat_identity.py "C:\ruta\a\fotos editadas"
```

macOS

```sh
./.venv/bin/python work/cat_identity.py "/ruta/a/fotos editadas"
```

Reabre la aplicación después de generar `work/cat_gallery_portable.json`. El mismo archivo funciona en ambos sistemas. Sin galería, los gatos detectados se muestran como «no reconocido». Con galería, la app asigna el nombre cuando la similitud y la diferencia respecto de los otros gatos superan los umbrales. La comparación es experimental. Evalúala con imágenes de otra sesión antes de confiar en los nombres.

La galería de Apple Vision sigue disponible en macOS cuando están presentes `work/cat_detector` y `work/cat_gallery.json` y falta la galería portable. Para reconstruir el auxiliar en macOS con las herramientas de desarrollo de Apple instaladas, ejecuta `xcrun swiftc -O work/cat_detector.swift -o work/cat_detector`. Para portarla a Windows necesitas volver a generar la galería desde las fotos recortadas.

Mantén las fotos, las galerías y los datos de las cámaras fuera de Git. [Contexto histórico y detalles técnicos](CONTEXTO_PARA_LA_AI.txt).
