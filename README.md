# Proyecto cámaras y gatos

Prototipo local para cámaras Yoosee: video, controles PTZ, fotos para dataset, detección de gatos y comparación de identidad experimental.

**Empieza leyendo [CONTEXTO_PARA_LA_AI.txt](CONTEXTO_PARA_LA_AI.txt)**: contiene el estado real, arquitectura, problemas, protocolo y pasos para continuar en Windows.

La versión actual se probó en macOS y depende de Apple Vision. **Todavía requiere adaptación a Windows**, detallada en el TXT. El modelo de identidad entrenado es privado y se transfiere por separado o se genera con los recortes locales. Las fotos, claves, IP real y galería privada se comparten por separado.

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

## Actualización de identidad

Se entrenó un clasificador para Phoebe, Kobe y María elsa con 113 recortes. La detección mantiene el mismo código; los nombres los calcula `cat_identity.py`. Consulta la actualización al inicio del TXT.

Instala las dependencias y ejecuta `python work/train_cat_identity.py --root "RUTA/Proyecto camaras"` con tus fotos privadas. Esto genera `work/cat_identity.pth`. Reinicia la app después de entrenar. El checkpoint no se publica. Sus scores son estimaciones sin calibrar; puede rechazar una imagen como «no reconocido».

En Mac, el entorno auxiliar de `work/.venv-cats` también necesita `torch torchvision`. El clasificador es portable; el detector Apple y el lanzador todavía requieren adaptación a Windows. Las capturas nuevas se guardan en `Proyecto camaras/fotos originales`.

## Capturas pendientes de clasificar

El botón **Tomar foto** guarda todas las imágenes en `Proyecto camaras/fotos no verificadas`. Después mueve la foto completa a la categoría correspondiente de `fotos originales` y guarda cada recorte en el gato correspondiente de `fotos editadas`. Si aparecen varios gatos, el original va a `varios` y cada recorte al gato que corresponda. Las fotos pendientes no se utilizan para entrenar. Después de añadir recortes clasificados, vuelve a entrenar y reinicia la app. Este flujo reemplaza los botones de captura por gato.

## Captura automática

La app inicia la captura automática al abrirse. Analiza un cuadro cada 5 segundos en un proceso separado y guarda la imagen completa sin anotaciones en `Proyecto camaras/capturas automáticas` cuando aparece un gato. El intervalo mínimo entre fotos es de 10 segundos. Compara recortes de 32×32 píxeles centrados por luminosidad y su posición con la última captura guardada. El umbral inicial de diferencia es 0.08 y el desplazamiento mínimo es 0.08 del cuadro. Estos valores son heurísticos y pueden requerir ajuste con escenas nuevas.

Un gato adicional necesita dos observaciones consecutivas. Tras 30 segundos de observaciones de patio vacío se inicia una visita nueva. Las desconexiones reinician la comprobación de presencia conservando la referencia de la última captura. El botón de pausa detiene el guardado automático. El Mac necesita mantener la app abierta, conexión con la cámara y estar despierto. El detector puede producir falsas detecciones, por lo que las fotos se revisan y clasifican manualmente. Las capturas automáticas quedan pendientes de revisión para el entrenamiento.

`check_auto_capture.py` verifica fotos completas, espera mínima, repetidos, movimiento del fondo, cambio de postura, segundo gato, visitas, reconexión, pausa y reintento tras error de disco. El contador muestra fotos guardadas durante la ejecución actual.
