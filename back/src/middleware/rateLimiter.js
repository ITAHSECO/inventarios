const rateLimit = require('express-rate-limit');
const config = require('../config');

// Decodifica el payload de un JWT (Supabase) sin verificar firma.
// Solo se usa para obtener el identificador de usuario como clave
// del rate limit (no es una autenticación).
function userFromToken(req) {
  const auth = req.headers.authorization || '';
  if (!auth.startsWith('Bearer ')) return null;
  try {
    let b64 = auth.slice(7).split('.')[1] || '';
    b64 = b64.replace(/-/g, '+').replace(/_/g, '/');
    while (b64.length % 4) b64 += '=';
    const payload = JSON.parse(Buffer.from(b64, 'base64').toString('utf8'));
    return payload.sub || payload.user_id || payload.id || null;
  } catch {
    return null;
  }
}

// Clave por USUARIO cuando hay JWT; si no, por IP.
//
// Motivo: en Render todas las peticiones pasan por un proxy y, si Express
// no tiene `trust proxy`, req.ip es la IP del proxy (la misma para todos),
// con lo que TODA la app compartía un único cupo de 100/15min y aparecía
// "Demasiadas solicitudes" de forma colectiva. Además, en red móvil varios
// usuarios pueden compartir la misma IP (NAT de operador). Clavear por
// usuario evita ambos problemas.
function globalKeyGenerator(req) {
  const uid = userFromToken(req);
  if (uid) return `user:${uid}`;
  return `ip:${req.ip}`;
}

const globalLimiter = rateLimit({
  windowMs: config.rateLimit.windowMs,
  max: config.rateLimit.maxRequests,
  keyGenerator: globalKeyGenerator,
  message: {
    success: false,
    error: { message: 'Demasiadas solicitudes, intente de nuevo mas tarde' },
  },
  standardHeaders: true,
  legacyHeaders: false,
  validate: false,
});

// El límite de login se mantiene por IP: protege contra fuerza bruta.
const authLimiter = rateLimit({
  windowMs: config.rateLimit.windowMs,
  max: config.rateLimit.authMax,
  keyGenerator: (req) => `ip:${req.ip}`,
  message: {
    success: false,
    error: { message: 'Demasiados intentos de autenticacion, intente de nuevo mas tarde' },
  },
  standardHeaders: true,
  legacyHeaders: false,
  validate: false,
});

module.exports = { globalLimiter, authLimiter };
