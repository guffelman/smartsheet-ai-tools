export function createNoopNotifier() {
  return {
    name: 'noop',
    async send(message) {
      console.log(`[notify:noop] would send "${message.subject}" to ${message.to.join(', ') || '(no recipients)'}`);
      return { delivered: false, reason: 'noop notifier' };
    }
  };
}
