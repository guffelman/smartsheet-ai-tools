globalThis.fetch = async () => new Response(JSON.stringify({ data: [], info: { total: 0 } }));
