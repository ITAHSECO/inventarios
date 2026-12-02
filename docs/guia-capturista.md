# Guía del Capturista de Inventario

Guía práctica para registrar conteos de inventario en campo desde la aplicación.

---

## 1. Objetivo

Registrar, uno por uno, los conteos de los artículos que encuentres durante un **barrido** (recorrido/ruta de inventario), dejando trazabilidad de quién contó, dónde y cuánto.

---

## 2. Acceso

1. Abre la aplicación en el navegador (te la indica tu administrador).
2. Ingresa tu **usuario** y **contraseña**.
3. Presiona **Iniciar sesión**.

> Si no recuerdas tu contraseña o no puedes entrar, contacta al administrador.

---

## 3. Seleccionar el barrido

Al entrar a **Captura de Inventario**:

1. En **"Seleccione barrido"** elige el barrido que te fue asignado.
2. Aparecerá el formulario de captura y la sección **"Mis Conteos Recientes"**.
3. El campo **Código** quedará listo para escribir.

- Solo verás los barridos asignados a ti.
- Si necesitas cambiar de barrido, presiona **"Cambiar"** (se limpiará el formulario).

---

## 4. Registrar un conteo (paso a paso)

### 4.1 Escribir el Código

1. Escribe el **código** del artículo (o su código de fabricante).
2. Espera un momento: la aplicación lo busca solo en la planilla del barrido.

Resultado de la búsqueda:

| Situación | Qué hace la aplicación | Qué haces tú |
|-----------|------------------------|--------------|
| **Encontrado** (coincidencia exacta) | Autollenan **Código**, **Descripción** (bloqueada) y **Presentación** | Confirma y completa el resto |
| **Varias coincidencias** | Muestra una lista de opciones | Elige la opción correcta |
| **No encontrado** | Avisa "Código no encontrado" | Escribe la **Descripción** a mano |

> Si el artículo **maneja Serie/Lote**, aparecerán y serán obligatorios los campos **Lote/Serie** (y **Vencimiento** si está configurado).

### 4.2 Completar los campos

| Campo | ¿Obligatorio? | Observaciones |
|-------|---------------|---------------|
| **Código** | Sí | Se busca automáticamente |
| **Presentación** | Sí* | Ej.: UNIDAD, CAJA, PACK. *Si el admin lo configuró como obligatorio |
| **Unidades por presentación** | Condicional | Solo aparece si la Presentación **no es UNIDAD**. Indica cuántas unidades trae (Ej.: 24) |
| **Descripción** | No* | Se autollena si el código existe; si no, escríbela |
| **Ubicación** | **Sí** | Ej.: `ESTANTE-A1`. Siempre obligatoria |
| **Conteo** | **Sí** | Número **entero mayor o igual a 0**. Siempre obligatorio |
| **Almacén** | No* | Selecciona de la lista |
| **Marca** | No* | Escribe o elige de la lista |
| **Estado** | No* | Selecciona de la lista |
| **Lote/Serie** | Condicional | Obligatorio si el artículo maneja serie/lote |
| **Vencimiento** | Condicional | Fecha; según configuración |
| **Nota** | No* | Cualquier observación adicional |

\* Según la configuración que haya definido el administrador.

### 4.3 Guardar

1. Presiona **Registrar**.
2. Si todo está bien, verás: **"Conteo registrado exitosamente"**.
3. El formulario se limpia y el cursor vuelve a **Código** para el siguiente artículo.

> Si aparece un **mensaje de error en rojo**, corrige lo que indique y vuelve a presionar **Registrar**.

---

## 5. Reglas de validación (lo que siempre se exige)

Sin importar la configuración, **siempre** son obligatorios:

- **Código**
- **Ubicación**
- **Conteo** (entero ≥ 0)

Además, según la configuración del administrador, podrían exigirse: Presentación, Descripción, Almacén, Marca, Estado, Nota, Unidades por presentación o Vencimiento.

---

## 6. ¿Qué es el "Conteo Base"?

El sistema calcula automáticamente el **conteo base**:

- Si la **Presentación es UNIDAD** → `Conteo base = Conteo`.
- Si la Presentación **no es UNIDAD** y capturaste **Unidades por presentación** →
  `Conteo base = Conteo × Unidades por presentación`.

**Ejemplo:** capturas `3` **CAJAS** y cada caja trae `24` unidades → `Conteo base = 3 × 24 = 72` unidades.

> Por eso es importante capturar bien las **Unidades por presentación** cuando el sistema te lo pide.

---

## 7. Mis Conteos Recientes

Debajo del formulario verás tus últimos conteos registrados:

| Columna | Significado |
|---------|-------------|
| Código / Descripción / Ubicación | Datos del artículo |
| Conteo | Cantidad contada |
| Unidad | Presentación |
| Fecha | Día del registro |
| Acciones | Ícono de **papelera** para solicitar eliminación |

Se muestran los más recientes. Si no ves ninguno, aún no has registrado conteos en esta sesión.

---

## 8. Solicitar la eliminación de un conteo

Si registraste un conteo por error:

1. En **Mis Conteos Recientes**, presiona el ícono de **papelera** 🗑 de esa fila.
2. Confirma la solicitud.
3. La fila mostrará el badge **"Pendiente de revisión"**.

> **Importante:** tú **no borras** el conteo directamente. Tu solicitud pasa a revisión de un administrador, quien puede **eliminarlo**, **desactivarlo** o **rechazarla**. Mientras esté pendiente, no podrás eliminarlo otra vez.

---

## 9. Consejos

- **Captura un artículo a la vez** y verifica el código antes de continuar.
- Si el código **no existe** en la planilla, escribe bien la **descripción** para que quede registro.
- Revisa el **conteo** antes de guardar: no admite decimales.
- Antes de terminar el turno, revisa **Mis Conteos Recientes** por si necesitas solicitar correcciones.
- No compartas tu usuario: cada conteo queda registrado a tu nombre.

---

## 10. Errores comunes

| Mensaje | Causa | Solución |
|---------|-------|----------|
| "Debe seleccionar un barrido" | No elegiste barrido | Selecciona el barrido arriba |
| "El código es requerido" | Código vacío | Escribe el código |
| "La ubicación es requerida" | Ubicación vacía | Escribe la ubicación (Ej.: `ESTANTE-A1`) |
| "El conteo debe ser un número mayor o igual a 0" | Conteo vacío, negativo o con decimales | Escribe un número entero ≥ 0 |
| "Este artículo requiere un número de Serie/Lote válido" | Artículo con serie/lote sin capturar | Escribe el número de serie o lote |
| "Debe confirmar cuántas unidades tiene esta presentación" | Presentación ≠ UNIDAD sin factor | Indica las unidades por presentación |
| "Error al buscar. Escriba la descripción manualmente" | Falla de conexión al buscar | Escribe la descripción a mano |

---

## 11. ¿Necesitas ayuda?

Contacta al **administrador** del sistema si:

- No ves tu barrido asignado.
- Un artículo aparece con datos incorrectos.
- Tienes problemas para iniciar sesión.
- Necesitas que revisen una solicitud de eliminación.
