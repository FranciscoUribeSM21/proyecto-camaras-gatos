# Proyecto cámaras y gatos

Prototipo local para cámaras Yoosee: video, controles PTZ, fotos para dataset, detección de gatos y comparación de identidad experimental.

**Empieza leyendo [CONTEXTO_PARA_LA_AI.txt](CONTEXTO_PARA_LA_AI.txt)**: contiene el estado real, arquitectura, problemas, protocolo y pasos para continuar en Windows.

La versión actual se probó en macOS y depende de Apple Vision. **Todavía requiere adaptación a Windows**, detallada en el TXT. No se publica un modelo de identidad entrenado. Las fotos, claves, IP real y galería privada se comparten por separado.

Código principal en `work/`. Dependencias iniciales en `requirements.txt`; versiones observadas del entorno auxiliar Mac en `work/requirements-cats-macos.lock.txt`.

## Reproducir en Mac

1. Calibre instalado y herramientas de desarrollo de Apple disponibles.
2. Crear `work/.venv-cats` e instalar `numpy pillow onnxruntime` allí.
3. Descargar el [modelo oficial YOLOv5s v7.0](https://github.com/ultralytics/yolov5/releases/tag/v7.0) a `work/models/yolov5s.onnx`.
4. `mkdir -p work/swift-modules` y `xcrun swiftc -O -module-cache-path "$PWD/work/swift-modules" work/cat_detector.swift -o work/cat_detector`.
5. Recuperar las fotos privadas recortadas y preparar referencias: `work/cat_detector --prepare "$HOME/Desktop/Proyecto camaras/fotos editadas" "$PWD/work/cat_gallery.json"`.
6. `chmod +x work/open_cats.command` y abrirlo. Introducir IP de cámara, usuario y clave NVR en la ventana.

En Windows seguir primero la sección correspondiente del TXT; los comandos anteriores no sustituyen esa adaptación.

Todo el procesamiento actual es local. Django, Alexa, nube y registro histórico son objetivos futuros.
