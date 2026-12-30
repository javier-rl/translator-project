# La licencia de los modelos

Los modelos de este espejo **no** son código de este repo: son los modelos de
[Argos Translate](https://github.com/argosopentech/argos-translate), cada uno con su
propia licencia. Este fichero dice cuál es la de cada uno.

Si vas a redistribuir los modelos, tienes que cumplir lo que corresponda:

- **CC0 / MIT**: consulta las condiciones de la licencia elegida y conserva las atribuciones y avisos correspondientes.
- **CC-BY 4.0**: hay que **dar crédito**. Nombra al autor, el título, la fuente y la licencia,
  y dice qué has cambiado. Sirve una línea en el README o en la NOTICE del programa.

Los modelos de tokenización que van dentro de cada modelo son de
[Stanza](https://github.com/stanfordnlp/stanza), con licencia Apache 2.0.

## Los que están en el espejo

### en → es (versión 1.0)

- **Licencia**: CC0-1.0 / MIT
- **Título**: Modelo de traducción de Argos Translate (entrenado por Argos Open Tech)
- **Autor**: Argos Open Technologies, LLC
- **Fuente**: https://github.com/argosopentech/argos-translate
- **Fichero**: `translate-en_es-1_0.argosmodel`
- **sha256**: `d698d0ef87ad70d5d184b7fa6965905bf4368f09a2bb9ffb165a79bac96af0c4`
- CC0 (dominio público) o MIT, a elegir. Uso comercial permitido.

### en → fr (versión 1.9)

- **Licencia**: CC-BY-4.0
- **Título**: Modelo de traducción de Opus-MT (adaptado para Argos Translate)
- **Autor**: Helsinki-NLP (Opus-MT) y Argos Open Technologies, LLC
- **Fuente**: https://github.com/Helsinki-NLP/Opus-MT
- **Fichero**: `translate-en_fr-1_9.argosmodel`
- **sha256**: `3a65ed83364f4e7b06e30f9dd823db1934899ed3ce839e63f46dc7b09dc797b4`
- CC-BY 4.0: hay que dar crédito. Uso comercial permitido.

### en → it (versión 1.0)

- **Licencia**: CC0-1.0 / MIT
- **Título**: Modelo de traducción de Argos Translate (entrenado por Argos Open Tech)
- **Autor**: Argos Open Technologies, LLC
- **Fuente**: https://github.com/argosopentech/argos-translate
- **Fichero**: `translate-en_it-1_0.argosmodel`
- **sha256**: `dde2180001a47904ecbbd688a41e35db8a040e4fd5b52e4f29b4bb499516ab32`
- CC0 (dominio público) o MIT, a elegir. Uso comercial permitido.

### en → pt (versión 1.9)

- **Licencia**: CC-BY-4.0
- **Título**: Modelo de traducción de Opus-MT (adaptado para Argos Translate)
- **Autor**: Helsinki-NLP (Opus-MT) y Argos Open Technologies, LLC
- **Fuente**: https://github.com/Helsinki-NLP/Opus-MT
- **Fichero**: `translate-en_pt-1_9.argosmodel`
- **sha256**: `0c5350a2fa5b923de1346edc0d42e08e38bab2e33cede3a0b9a48eb4281ad8a9`
- CC-BY 4.0: hay que dar crédito. Uso comercial permitido.

### es → en (versión 1.9)

**Disponible a elección del usuario, con advertencia.** Existen reportes públicos de resultados defectuosos para esta versión. Argos admite tokenizadores BPE además de SentencePiece; el motor admite ambos sin cambiar el artefacto. El asistente lo incluye como uno de los pares base y advierte del riesgo; el usuario decide si lo intenta instalar. El instalador aún verifica la estructura descargada y reporta un error si no puede cargar el paquete.

- **Licencia**: CC-BY-4.0
- **Título**: Modelo de traducción de Opus-MT (adaptado para Argos Translate)
- **Autor**: Helsinki-NLP (Opus-MT) y Argos Open Technologies, LLC
- **Fuente**: https://github.com/Helsinki-NLP/Opus-MT
- **Fichero**: `translate-es_en-1_9.argosmodel`
- **sha256**: `c54df2b62fceaf54a3ce5d97db6bf56efd7940063329f6778f4212d2acb370d4`
- CC-BY 4.0: hay que dar crédito. Uso comercial permitido.

### fr → en (versión 1.9)

- **Licencia**: CC-BY-4.0
- **Título**: Modelo de traducción de Opus-MT (adaptado para Argos Translate)
- **Autor**: Helsinki-NLP (Opus-MT) y Argos Open Technologies, LLC
- **Fuente**: https://github.com/Helsinki-NLP/Opus-MT
- **Fichero**: `translate-fr_en-1_9.argosmodel`
- **sha256**: `3b3052fee6bb1e8e8e632a26a723eb2a2c7710dfe73ba61ffd9b83e85d4f14c1`
- CC-BY 4.0: hay que dar crédito. Uso comercial permitido.

### it → en (versión 1.0)

- **Licencia**: CC0-1.0 / MIT
- **Título**: Modelo de traducción de Argos Translate (entrenado por Argos Open Tech)
- **Autor**: Argos Open Technologies, LLC
- **Fuente**: https://github.com/argosopentech/argos-translate
- **Fichero**: `translate-it_en-1_0.argosmodel`
- **sha256**: `d2dd23b8b702f612b8127f07c7a0391f5f2a8b93344e6ddc9dd93c81824e85cb`
- CC0 (dominio público) o MIT, a elegir. Uso comercial permitido.

### pt → en (versión 1.9)

- **Licencia**: CC-BY-4.0
- **Título**: Modelo de traducción de Opus-MT (adaptado para Argos Translate)
- **Autor**: Helsinki-NLP (Opus-MT) y Argos Open Technologies, LLC
- **Fuente**: https://github.com/Helsinki-NLP/Opus-MT
- **Fichero**: `translate-pt_en-1_9.argosmodel`
- **sha256**: `ae76df6f650895c16f2b582065014fab496755ca846ecb19fae81d51f332a38e`
- CC-BY 4.0: hay que dar crédito. Uso comercial permitido.

## Los que NO están en el espejo

Los pares siguientes los ofrece Argos pero **no tienen licencia declarada** (los aportó la
comunidad), así que no se copian ni se redistribuyen desde aquí. Si los necesitas, bájalos
directamente del servidor de Argos.

| Par | Versión |
|---|---|
| de → en | 1.3 |
| en → de | 1.3 |
| en → et | 1.9 |
| en → ky | 1.4 |
| en → ru | 1.9 |
| es → pt | 1.0 |
| et → en | 1.9 |
| ky → en | 1.4 |
| pt → es | 1.0 |
| ru → en | 1.9 |
