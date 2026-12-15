# Despliegue en GitHub Pages (gratis)

Resultado: la web en `https://TU-USUARIO.github.io/atlas-noticias/`, accesible desde cualquier sitio y actualizada sola cada ~30 min.
Con tu usuario sería `https://adriisempere.github.io/atlas-noticias/`.

Coste: **0 €**. Los repositorios públicos tienen minutos de Actions ilimitados y GitHub Pages es gratuito.
Cada ejecución dura 1–3 minutos.

## Requisitos

- Cuenta de GitHub.
- `git` instalado y, opcionalmente, la CLI `gh` (`gh auth login`). Todo se puede hacer también desde la web.
- El repositorio **debe ser público** (en cuentas gratuitas, Pages con repositorios privados no está disponible). No contiene secretos.

## 1. Crear el repositorio y subir el código

Descomprime el ZIP, entra en la carpeta y:

```bash
cd atlas-noticias
git init -b main
git add -A
git commit -m "Atlas: primera versión"
```

**Con `gh`** (una línea):

```bash
gh repo create atlas-noticias --public --source . --remote origin --push
```

**Sin `gh`**: crea un repositorio público vacío llamado `atlas-noticias` en <https://github.com/new> (sin README ni .gitignore) y:

```bash
git remote add origin git@github.com:TU-USUARIO/atlas-noticias.git     # o la URL https
git push -u origin main
```

> El nombre `atlas-noticias` es solo una sugerencia; si usas otro, la URL final cambia. Si lo cambias, edita también la URL del `user_agent` en `config/settings.toml`.

## 2. Activar GitHub Pages con «GitHub Actions» como origen

Es imprescindible hacerlo **una vez**, o el despliegue fallará con «Pages not enabled».

- Web: repositorio → **Settings** → **Pages** → *Build and deployment* → **Source: GitHub Actions**.
- O con `gh`:

```bash
gh api -X POST repos/TU-USUARIO/atlas-noticias/pages -f build_type=workflow
```

## 3. Lanzar la primera actualización

El push del paso 1 ya habrá lanzado el flujo, pero como Pages aún no estaba activado puede haber fallado. Lánzalo de nuevo:

```bash
gh workflow run update-and-deploy.yml
gh run watch                      # espera a que termine (1–3 min)
```

o desde la web: pestaña **Actions** → *Actualizar noticias y desplegar* → **Run workflow**.

Al terminar, abre la URL que aparece en el trabajo *deploy*, o con `gh browse` / `https://TU-USUARIO.github.io/atlas-noticias/`.

## 4. Revisar qué medios fallan (importante)

Las URL de los feeds RSS no se pudieron comprobar en vivo al escribirlas. Es normal que algunos medios fallen la primera vez.

1. En la web, abre **Fuentes**: están primero los que fallan (`Sin datos`, `Sin elementos`), con el error y la URL.
2. En GitHub, la ejecución tiene un **resumen** (pestaña *Summary* del run) con la misma tabla.
3. Para cada medio roto, busca en su web el enlace RSS actual (suele estar en el pie de página, o prueba `/feed`, `/rss`, `/rss.xml`) y corrígelo en `config/sources.toml`:

   ```toml
   bbc_mundo = { name = "BBC Mundo", ..., feeds = ["https://URL-NUEVA"] }     # solo cambias la URL dentro de feeds; la línea sigue siendo una sola
   ```

4. Valida y publica:

   ```bash
   python scripts/fetch_news.py --check-config
   git commit -am "Corrijo feeds" && git push      # el push despliega de nuevo
   ```

Mientras tanto no se pierde cobertura: un medio sin feed usa su última copia buena y, si no existe, una búsqueda de Google News por dominio (se muestra como «vía Google News»).

## 5. Qué hace sola la automatización

| Cuándo | Qué |
|---|---|
| Dos veces por hora (minutos 11 y 41, hora UTC) | Descarga, procesa y despliega |
| Cada `git push` a `main` | Lo mismo (para ver cambios de código o configuración) |
| Si no se consigue ninguna noticia | La ejecución falla y **no despliega**: la web conserva la última versión buena |
| Cada ejecución programada | Reactiva el propio flujo, para que GitHub no lo desactive a los 60 días sin actividad |

GitHub puede retrasar unos minutos las ejecuciones programadas en horas de mucha carga; es normal.

## Problemas frecuentes

| Síntoma | Causa y arreglo |
|---|---|
| `Pages not enabled` / `Get Pages site failed` | Falta el paso 2 (Source: *GitHub Actions*). Actívalo y relanza. |
| La web carga pero dice «Todavía no hay datos» | Aún no ha terminado el primer despliegue; mira la pestaña **Actions**. |
| Error 404 en la URL | Pages tarda 1–2 minutos tras el primer despliegue; comprueba que la URL incluye `/atlas-noticias/`. |
| «Los datos tienen N horas» en un aviso | El flujo programado no se está ejecutando: Actions → comprueba que el flujo no está desactivado (botón *Enable workflow*). |
| Muchos medios «Sin datos» | Revisa el resumen del run: si casi todos fallan por red, es un fallo puntual; si son pocos, URL cambiadas (paso 4). |
| Fallos con `HTTP 403` o `429` en medios concretos | El medio bloquea servidores de GitHub. Se cubre con Google News automáticamente; si persiste, déjalo así o quítalo. |
| No ves cambios tras publicar | Recarga forzada (`Ctrl+Shift+R`). La app guarda la interfaz en caché y se renueva en la siguiente visita. |

## Traducción y orientación (opcional)

**Orientación izquierda ↔ derecha.** No necesita nada: viene de `config/leans.toml`. Revisa las etiquetas marcadas como estimación y corrige las que no compartas; tras cambiarlas, `git push` y se publican en la siguiente ejecución.

**Traducción en el navegador.** No necesita nada. Se usa para lo que el servidor aún no ha traducido: en Chrome/Edge de escritorio traduce en el propio equipo; en el resto, la persona puede activar en *Ajustes* la traducción en línea (MyMemory) o abrir la noticia traducida con Google.

**Traducción hecha en el servidor** (activa por defecto; así los titulares y resúmenes llegan traducidos a cualquier dispositivo, sin cuentas ni claves):

- Se hace en cada ejecución de Actions con el modelo abierto **M2M100 418M** (licencia MIT) a través de CTranslate2, en la CPU del ejecutor. **La primera ejecución tras publicar el cambio es más lenta** (unos 10–20 minutos): descarga el modelo (~2 GB), lo convierte a formato ligero (~0,5 GB) y lo guarda en la caché de Actions con la clave `m2m100-418m-int8-v1`. Las siguientes lo restauran en segundos.
- Cada ejecución traduce, en orden de relevancia, todo lo que pueda en `time_budget_seconds` (420 s por defecto) y guarda lo hecho en `.cache/translations.json`. Lo que quede pendiente se hace en la siguiente actualización, así que **tarda uno o dos días en estar casi todo traducido**; después solo hay que traducir lo nuevo.
- Mira el resultado en la pestaña **Actions** → la ejecución → *Summary* → «Traducción de titulares y resúmenes»: motor usado, nuevas, en caché, rechazadas, pendientes y titulares/resúmenes por idioma.
- **Nunca bloquea la publicación**: los pasos de traducción tienen `continue-on-error`, un tiempo máximo propio y, si la conversión del modelo falla, no se reintenta más de una vez al día. Si no hay modelo, se publica lo que ya estuviera traducido.
- Para ajustar la velocidad o la calidad: `beam_size` (1 = más rápido, 4 = algo mejor) y `time_budget_seconds` en `[translate]`. Para apagarla: `provider = ""`. Para empezar de cero, borra las cachés desde Actions → *Caches*.
- **Si cambias de modelo**, cambia también la clave `m2m100-418m-int8-v1` en el workflow (y `name` en `scripts/atlas/translate.py`), o seguirá restaurándose el modelo viejo.
- Licencia: se eligió M2M100 (MIT) y no NLLB-200 porque este último tiene licencia CC-BY-NC (no comercial).

## Dominio propio (opcional)

- **Gratis, sin comprar nada**: la URL `*.github.io` ya funciona desde cualquier sitio.
- **Subdominio personalizado**: Settings → Pages → *Custom domain*, y un registro `CNAME` en tu proveedor de DNS apuntando a `TU-USUARIO.github.io`. Pages emite el certificado HTTPS automáticamente.
  Si usas un dominio propio, la app sigue funcionando porque todas sus rutas son relativas.

## Alternativa: Cloudflare Pages

También es gratuito (`*.pages.dev`), pero la generación de datos debe seguir ocurriendo en GitHub Actions: habría que sustituir el paso `deploy-pages` por un despliegue con `wrangler pages deploy site` usando un token de API de Cloudflare como *secret*. Para este proyecto GitHub Pages es más simple y es la opción recomendada.

## Seguridad y privacidad

- No hay servidor propio, base de datos, cuentas ni cookies. Guardados, leídas y ajustes viven solo en el navegador de cada persona.
- La web aplica una política de seguridad de contenido estricta (solo scripts y estilos propios; imágenes solo por HTTPS) y todos los enlaces externos se abren con `noopener noreferrer`.
- Lo único que la web puede enviar a un tercero es un titular, y **solo** si la persona activa «traducción en línea» en Ajustes (destino permitido por la política: `api.mymemory.translated.net`). Por defecto no se envía nada.
- La clave de traducción (si la usas) vive solo como *secret* de Actions: no aparece en el código, en los datos publicados ni en la web (hay un test que lo comprueba).
