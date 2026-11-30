const { config } = require('../config/index');
const logger = require('../utils/logger');

class SlackService {
  async enviarNotificacion(texto, bloques = null) {
    const webhookUrl = config.slack.webhookUrl;

    if (!webhookUrl) {
      logger.warn('[SlackService] SLACK_WEBHOOK_URL no configurado, notificación omitida');
      return { skipped: true, reason: 'no webhook configured' };
    }

    try {
      const payload = bloques
        ? { blocks: bloques }
        : { text: texto };

      const response = await fetch(webhookUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      if (!response.ok) {
        const errorText = await response.text();
        logger.error({ status: response.status, body: errorText }, '[SlackService] Error enviando notificación');
        return { error: errorText, status: response.status };
      }

      logger.info('[SlackService] Notificación enviada correctamente');
      return { ok: true };
    } catch (error) {
      logger.error({ error: error.message }, '[SlackService] Excepción enviando notificación');
      return { error: error.message };
    }
  }

  async notificarSolicitudEliminacion(conteo, usuario) {
    const bloques = [
      {
        type: 'header',
        text: {
          type: 'plain_text',
          text: '🗑 Solicitud de eliminación de conteo',
          emoji: true,
        },
      },
      {
        type: 'section',
        fields: [
          { type: 'mrkdwn', text: `*Conteo ID:* ${conteo.id}` },
          { type: 'mrkdwn', text: `*Código:* ${conteo.codigo}` },
          { type: 'mrkdwn', text: `*Barrido:* ${conteo.barrido || '-'}` },
          { type: 'mrkdwn', text: `*Solicitado por:* ${usuario.nombres || ''} ${usuario.apellidos || ''} (${usuario.username || '-'})` },
          { type: 'mrkdwn', text: `*Rol:* ${usuario.rol || '-'}` },
          { type: 'mrkdwn', text: `*Estado:* Pendiente de revisión por admin` },
        ],
      },
      {
        type: 'divider',
      },
      {
        type: 'context',
        elements: [
          {
            type: 'mrkdwn',
            text: `*Acción requerida:* Un administrador debe revisar y aprobar o rechazar esta solicitud en el panel de administración.`,
          },
        ],
      },
    ];

    return this.enviarNotificacion(null, bloques);
  }
}

module.exports = new SlackService();
