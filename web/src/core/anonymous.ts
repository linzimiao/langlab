export function anonymousId(): string {
  const key = "langlab.anonymous_id";
  try {
    const existing = window.localStorage.getItem(key);
    if (existing && /^[0-9a-f-]{36}$/i.test(existing)) return existing;
    const generated = crypto.randomUUID();
    window.localStorage.setItem(key, generated);
    return generated;
  } catch {
    return crypto.randomUUID();
  }
}
