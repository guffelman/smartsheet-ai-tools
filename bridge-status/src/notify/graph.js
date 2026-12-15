const TOKEN_HOST = 'https://login.microsoftonline.com';
const GRAPH = 'https://graph.microsoft.com/v1.0';

export function createGraphNotifier(cfg) {
  const missing = ['tenantId', 'clientId', 'clientSecret', 'sender'].filter(k => !cfg[k]);
  if (missing.length) throw new Error(`graph notifier missing config: ${missing.join(', ')}`);

  let cached = { token: null, expiresAt: 0 };

  async function token() {
    if (cached.token && Date.now() < cached.expiresAt - 60000) return cached.token;
    const res = await fetch(`${TOKEN_HOST}/${cfg.tenantId}/oauth2/v2.0/token`, {
      method: 'POST',
      headers: { 'content-type': 'application/x-www-form-urlencoded' },
      body: new URLSearchParams({
        client_id: cfg.clientId,
        client_secret: cfg.clientSecret,
        scope: 'https://graph.microsoft.com/.default',
        grant_type: 'client_credentials'
      })
    });
    if (!res.ok) throw new Error(`graph token: HTTP ${res.status}`);
    const json = await res.json();
    cached = { token: json.access_token, expiresAt: Date.now() + json.expires_in * 1000 };
    return cached.token;
  }

  return {
    name: 'graph',
    async send(message) {
      if (!message.to.length) return { delivered: false, reason: 'no recipients configured' };
      const bearer = await token();
      const res = await fetch(`${GRAPH}/users/${encodeURIComponent(cfg.sender)}/sendMail`, {
        method: 'POST',
        headers: { authorization: `Bearer ${bearer}`, 'content-type': 'application/json' },
        body: JSON.stringify({
          message: {
            subject: message.subject,
            body: { contentType: 'HTML', content: message.html },
            toRecipients: message.to.map(address => ({ emailAddress: { address } }))
          },
          saveToSentItems: true
        })
      });
      if (res.status !== 202) {
        const detail = await res.text().catch(() => '');
        throw new Error(`graph sendMail: HTTP ${res.status} ${detail.slice(0, 200)}`);
      }
      return { delivered: true };
    }
  };
}
