// Sign-in through the single sign-on: OpenID Connect authorization code with PKCE. The browser
// never sees a password; it holds short-lived tokens for this tab only.

export type SignInConfig = { issuer: string; clientId: string };
type Endpoints = { authorization_endpoint: string; token_endpoint: string; end_session_endpoint?: string };
type Tokens = { access: string; refresh?: string; id?: string; expires: number };

const TOKENS = "factory.session";
const PENDING = "factory.signin";
const callback = () => `${location.origin}/auth/callback`;

const base64url = (bytes: Uint8Array) => btoa(String.fromCharCode(...bytes)).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const random = () => base64url(crypto.getRandomValues(new Uint8Array(32)));

const K = new Uint32Array(64);
{
  // First 32 bits of the fractional parts of the cube roots of the first 64 primes.
  let n = 0;
  for (let c = 2; n < 64; c++) {
    let prime = true;
    for (let d = 2; d * d <= c; d++) if (c % d === 0) prime = false;
    if (prime) K[n++] = (Math.cbrt(c) % 1) * 2 ** 32;
  }
}

// SubtleCrypto only exists on HTTPS and localhost, and PKCE needs a SHA-256 wherever this runs.
export function sha256(input: Uint8Array): Uint8Array {
  const h = new Uint32Array([0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19]);
  const padded = new Uint8Array((((input.length + 8) >> 6) + 1) << 6);
  padded.set(input);
  padded[input.length] = 0x80;
  const view = new DataView(padded.buffer);
  view.setUint32(padded.length - 8, Math.floor(input.length / 2 ** 29));
  view.setUint32(padded.length - 4, input.length << 3);
  const w = new Uint32Array(64);
  const rotr = (x: number, n: number) => (x >>> n) | (x << (32 - n));
  for (let offset = 0; offset < padded.length; offset += 64) {
    for (let i = 0; i < 16; i++) w[i] = view.getUint32(offset + i * 4);
    for (let i = 16; i < 64; i++) {
      const s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >>> 3);
      const s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >>> 10);
      w[i] = w[i - 16] + s0 + w[i - 7] + s1;
    }
    let [a, b, c, d, e, f, g, hh] = h;
    for (let i = 0; i < 64; i++) {
      const t1 = (hh + (rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i]) | 0;
      const t2 = ((rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) | 0;
      [hh, g, f, e, d, c, b, a] = [g, f, e, (d + t1) | 0, c, b, a, (t1 + t2) | 0];
    }
    [a, b, c, d, e, f, g, hh].forEach((value, i) => (h[i] += value));
  }
  const out = new Uint8Array(32);
  h.forEach((value, i) => new DataView(out.buffer).setUint32(i * 4, value));
  return out;
}

export function createSession(loadConfig: () => Promise<SignInConfig>) {
  let discovered: Promise<SignInConfig & Endpoints> | null = null;
  let completing: Promise<void> | null = null;
  let refreshing: Promise<string | null> | null = null;

  const endpoints = () =>
    (discovered ??= (async () => {
      const config = await loadConfig();
      const response = await fetch(`${config.issuer}/.well-known/openid-configuration`);
      if (!response.ok) throw new Error("The single sign-on is not answering.");
      return { ...config, ...((await response.json()) as Endpoints) };
    })().catch((error) => {
      discovered = null;
      throw error;
    }));

  const read = (): Tokens | null => JSON.parse(sessionStorage.getItem(TOKENS) ?? "null");
  const clear = () => sessionStorage.removeItem(TOKENS);

  const grant = async (form: Record<string, string>) => {
    const { token_endpoint, clientId } = await endpoints();
    const response = await fetch(token_endpoint, { method: "POST", body: new URLSearchParams({ client_id: clientId, ...form }) });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(body.error_description ?? body.error ?? "Sign-in was refused.");
    const tokens: Tokens = { access: body.access_token, refresh: body.refresh_token, id: body.id_token, expires: Date.now() + body.expires_in * 1000 };
    sessionStorage.setItem(TOKENS, JSON.stringify(tokens));
    return tokens.access;
  };

  return {
    signedIn: () => read() !== null,
    clear,

    /** Sends the browser to the single sign-on. */
    begin: async () => {
      const { authorization_endpoint, clientId } = await endpoints();
      const pending = { state: random(), verifier: random() };
      sessionStorage.setItem(PENDING, JSON.stringify(pending));
      const query = new URLSearchParams({
        response_type: "code",
        client_id: clientId,
        redirect_uri: callback(),
        scope: "openid",
        state: pending.state,
        code_challenge: base64url(sha256(new TextEncoder().encode(pending.verifier))),
        code_challenge_method: "S256",
      });
      location.assign(`${authorization_endpoint}?${query}`);
    },

    /** Finishes a sign-in when the single sign-on has just sent the browser back. */
    complete: () =>
      (completing ??= (async () => {
        if (location.pathname !== "/auth/callback") return;
        const answer = new URLSearchParams(location.search);
        const pending = JSON.parse(sessionStorage.getItem(PENDING) ?? "null") as { state: string; verifier: string } | null;
        sessionStorage.removeItem(PENDING);
        history.replaceState(null, "", "/");
        if (answer.get("error")) throw new Error(answer.get("error_description") ?? answer.get("error")!);
        const code = answer.get("code");
        if (!code || !pending || answer.get("state") !== pending.state) throw new Error("This sign-in did not start in this tab. Try again.");
        await grant({ grant_type: "authorization_code", code, redirect_uri: callback(), code_verifier: pending.verifier });
      })()),

    /** The token to call the API with, renewed when it is about to expire. */
    token: async (): Promise<string | null> => {
      const tokens = read();
      if (!tokens) return null;
      if (tokens.expires - Date.now() > 30_000) return tokens.access;
      if (!tokens.refresh) return clear(), null;
      return (refreshing ??= grant({ grant_type: "refresh_token", refresh_token: tokens.refresh })
        .catch(() => (clear(), null))
        .finally(() => (refreshing = null)));
    },

    /** Signs out here and at the single sign-on, which ends the session for every tool. */
    end: async () => {
      const id = read()?.id;
      clear();
      const { end_session_endpoint, clientId } = await endpoints();
      if (!end_session_endpoint) return location.assign("/");
      const query = new URLSearchParams({ client_id: clientId, post_logout_redirect_uri: `${location.origin}/`, ...(id ? { id_token_hint: id } : {}) });
      location.assign(`${end_session_endpoint}?${query}`);
    },
  };
}
