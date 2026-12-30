# Cómo contribuir

Gracias por querer echar una mano. Este proyecto es pequeño a propósito: un solo programa, sin dependencias fuera de
la biblioteca estándar de Python.

## Antes de nada

- **Todo en español.** El código, los comentarios, los mensajes al usuario y la documentación. Si someplace se te
  escapa una frase en inglés, no pasa nada, pero cuanto menos mejor.
- **El paquete tiene que seguir siendo autónomo.** Nada de imports de fuera: lo que hace falta va copiado dentro.
- **Nada de pago.** Ni cuentas, ni tarjetas, ni modelos de pago. Si una función necesita un servicio de pago, es que
  no cabe aquí.

## Ponerlo en marcha

```bash
git clone https://github.com/javier-rl/translator-project.git
cd translator-project
python translate.py --instalar      # abre el asistente en una terminal; con --desde/--idioma instala un par directo
python translate.py --estado        # comprueba que todo está en su sitio
```

## Las pruebas

```bash
python pruebas/probar.py                # todo
python pruebas/probar.py --solo-texto   # solo la limpieza del HTML, sin nada más
```

Las pruebas tienen que pasar antes de abrir un pull request. Las que necesitan el motor local se saltan solas si no
está instalado, así que `--solo-texto` sirve para salir rápido.

## Cómo va el código

`translate.py` es el programa entero, con secciones marcadas. La idea es que se lea de arriba abajo:

| Sección | Qué hay |
|---|---|
| ajustes | constantes y rutas |
| el entorno del motor local | dónde vive el venv y cómo se re-ejecuta el programa dentro |
| el HTML | el extractor y la limpieza |
| los motores | las cuatro implementaciones y el motor local en profundidad |
| la traducción | el paso a paso y lo que pasa cuando algo falla |
| la salida | cómo se reensambla el `.txt` |
| el asistente de instalación | `instalador.py` |
| el main | las órdenes y el recorrido |

`ARQUITECTURA.md` explica el porqué de casi todo lo que hay en el código. Si cambias algo de fondo, actualiza ese
documento en el mismo pull request.

## Qué se acepta de buen agrado

- **Correcciones.** Sobre todo del HTML: cada web tiene sus manías, y el extractor se puede afinar.
- **Motores nuevos.** Si la interfaz es `traduce(texto)` y `traduce_varios(textos)`, cabe.
- **Pares de idiomas.** Si Argos los tiene, `--instalar` ya los baja; si no, se puede añadir el modelo.
- **Pruebas.** Cuantas más, mejor: cada caso raro que se ha arreglado debería tener su prueba.
- **Documentación.** Que se entienda sin haber leído el código.

## Qué no se acepta

- Dependencias que haya que instalar a mano para usar el programa (el motor local es la única excepción, y se
  instala con `--instalar`).
- Cualquier cosa que necesite una cuenta, una tarjeta o una suscripción.
- Funciones que tiren texto: si un párrafo no se puede traducir, se queda en inglés y se avisa.

## Los commits

Mensajes en español, en imperativo y en una línea: «que no se pierda texto cuando el motor falla», no «cambios» ni
«fix». Si el commit arregla un fallo, la línea debería explicar el fallo, no el fichero.

## Pull requests

- Una cosa por pull request.
- Las pruebas en verde.
- Si cambia el comportamiento, el README y el CHANGELOG lo cuentan.
