// Bridge stores every module field as { value, type, isArray }.
export const isPlainObject = v => v !== null && typeof v === 'object' && !Array.isArray(v);

export const isWrapper = v => isPlainObject(v)
  && Object.keys(v).length === 3 && 'value' in v && 'type' in v && 'isArray' in v;

export const typeOf = w => w.type + (w.isArray ? '[]' : '');

export const parseType = t => (t.endsWith('[]') ? { type: t.slice(0, -2), isArray: true } : { type: t, isArray: false });

// A field's usual type depends on whether it holds a {{reference}} or a literal (sheet: DERIVED vs NUMBER).
export const kindOf = v => (typeof v === 'string' && v.includes('{{') ? 'ref' : 'lit');
