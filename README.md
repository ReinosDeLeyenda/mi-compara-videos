# 🎬 Comparador Visual y Técnico de Vídeos (`mi-compara-videos`)

Herramienta de escritorio multiplataforma (Windows, macOS y Linux) diseñada para comparar la calidad técnica y visual de archivos de vídeo a través de múltiples directorios simultáneamente.

## ✨ Características Principales

* **Columnas Dinámicas:** Compara 2 o más directorios en paralelo (`➕ Añadir Directorio` / `➖ Quitar`), recordando automáticamente las últimas rutas usadas en `config.conf`.
* **Emparejamiento Inteligente Multi-Modo:**
  * **Visual (Contenido):** Empareja episodios automáticamente analizando huellas visuales internas, ideal para series con distinto orden de emisión o nombres completamente diferentes.
  * **Lista Web (URLs):** Permite introducir enlaces de Wikipedia, Wikis o guías de episodios (en inglés, castellano, latino o tablas bilingües/trilingües) para vincular traducciones libres.
  * **Título (Difuso):** Limpia etiquetas técnicas, detecta el nombre de la serie y traduce automáticamente los títulos para emparejar variantes.
  * **Nombre (`S01E01` / `1x01` / `T01E01`):** Agrupación rápida por código de temporada y capítulo, además de botones manuales (`⬆️` / `⬇️`) para reordenar cualquier fila.
* **Detección de Créditos y Compensación PAL/NTSC:** Detecta automáticamente si un ripeo incluye créditos finales o tiene distinta velocidad de fotogramas (23.98 fps vs 25 fps) para alinear los puntos de muestreo y la reproducción.
* **Análisis de Calidad Visual Sin Referencia:** Mide nitidez real (Varianza del Laplaciano normalizada tras recortar bandas negras), nivel de grano/ruido y artefactos de compresión (`macroblocking` 8x8), coronando al mejor ripeo por episodio y mostrando un **Resumen Global de Victorias**.
* **Reproductor Sincronizado y Vista Ampliada:**
  * Haz clic en cualquier miniatura para abrir la comparación a pantalla completa lado a lado.
  * Usa **`🔍 Escanear cerca`** (`±5s` a `±90s`) para localizar el fotograma exacto si un ripeo tiene cortes o anuncios.
  * Reproduce todos los vídeos a la vez de forma sincronizada con avance fotograma a fotograma (`-1f` / `+1f`) y aceleración por hardware.

---

## ⚡ Rendimiento: Antes vs. Ahora (GPU OpenCL + Multihilo)

La aplicación combina decodificación por hardware (`D3D11VA` / `VAAPI` / `VideoToolbox`), procesamiento de filtros en GPU mediante **OpenCL (`cv2.UMat`) sin necesidad de CUDA**, procesamiento paralelo con `ThreadPoolExecutor` (hasta 8 hilos simultáneos) y caché en memoria.

| Escenario de Prueba (24 episodios 1080p vs 360p) | Versión Inicial (1 hilo / CPU) | Versión Actual (GPU OpenCL + Multihilo) | Mejora de Velocidad |
| :--- | :---: | :---: | :---: |
| **Escaneo estándar (4 puntos/vídeo)** | ~28.5 s | **~4.2 s** | **~6.8x más rápido** |
| **Análisis profundo (100 puntos/vídeo)** | ~4 min 10 s | **~24.0 s** | **~10.4x más rápido** |
| **Emparejamiento Visual (48 archivos)** | ~36.0 s | **~5.1 s** | **~7.0x más rápido** |
| **Cambio entre modos de emparejamiento** | Reescaneo completo (~28 s) | **< 0.1 s (Caché en RAM)** | **Instantáneo** |

*(Tiempos medidos en un equipo de 8 núcleos con almacenamiento SSD NVMe; los tiempos pueden variar según la velocidad del disco o red).*

---

## 🚀 Instalación y Uso

### 1. Descarga directa (Sin instalar Python)
Ve a la sección **[Releases](../../releases)** de este repositorio y descarga el ejecutable correspondiente a tu sistema:
* **Windows:** `mi-compara-videos-windows.exe`
* **Linux:** `mi-compara-videos-linux`
* **macOS:** `mi-compara-videos-macos.zip`

*(Nota: Asegúrate de tener **`ffmpeg` / `ffprobe`** instalado en el sistema para leer los códecs y pistas de audio: `winget install Gyan.FFmpeg` en Windows, `sudo apt install ffmpeg` en Linux o `brew install ffmpeg` en macOS).*

### 2. Ejecución desde código fuente
```bash
pip install -r requirements.txt
python mi-compara-videos.py
```
