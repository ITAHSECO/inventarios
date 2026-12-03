// ------------------------------------------------------------
// PostgREST (Supabase REST) corta CUALQUIER consulta en
// `max-rows` (1000 por defecto): si la query no lleva `.range()`,
// devuelve como máximo 1000 filas y el resto se pierde en
// silencio. Se comprobó en este proyecto:
//   content-range: 0-999/1061   y   ?limit=5000 -> 1000 filas
//
// fetchAll recorre la tabla en lotes para traerlo todo.
// ------------------------------------------------------------

// Lote conservador: por debajo de max-rows (1000), así PostgREST
// nunca recorta un lote y `filas.length < BATCH` significa fin real.
const BATCH = 500;

/**
 * Ejecuta una query en lotes y devuelve todas las filas.
 *
 * @param {(page: {from: number, to: number, count: boolean}) => Promise<{data?: Array, error?: any, count?: number|null}>} run
 *   Debe construir y devolver la query para cada lote, con un
 *   `.order()` ESTABLE (idealmente `id` como desempate): sin un
 *   orden determinista las páginas se solapan y se pierden filas.
 *   `count: true` solo en la primera llamada (trae el total exacto).
 * @returns {Promise<Array>} todas las filas
 */
async function fetchAll(run) {
  const out = [];
  let from = 0;
  let total = null;

  for (;;) {
    const { data, error, count } = await run({
      from,
      to: from + BATCH - 1,
      count: total === null,
    });

    if (error) throw error;
    if (total === null && typeof count === 'number') total = count;

    const rows = Array.isArray(data) ? data : [];
    out.push(...rows);

    if (rows.length === 0) break;
    from += rows.length;
    // Con el total exacto no hace falta seguir cuando ya lo tenemos todo
    if (total !== null && out.length >= total) break;
    // Lote incompleto = fin de la tabla
    if (rows.length < BATCH) break;
  }

  return out;
}

module.exports = fetchAll;
