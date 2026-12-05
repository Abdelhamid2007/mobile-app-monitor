// Passkeys (WebAuthn) in the browser: the server sends JSON with base64url fields, the browser API wants bytes.
const toBytes = (s: string) => {
  const b = atob(s.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(s.length / 4) * 4, "="));
  return Uint8Array.from(b, (c) => c.charCodeAt(0));
};
const toB64url = (buf: ArrayBuffer | null) => {
  if (!buf) return "";
  let s = ""; new Uint8Array(buf).forEach((b) => { s += String.fromCharCode(b); });
  return btoa(s).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
};

export const passkeysSupported = () => typeof window !== "undefined" && !!window.PublicKeyCredential && !!navigator.credentials;

interface Descriptor { type: "public-key"; id: string; transports?: AuthenticatorTransport[] }
export interface CreateOptions {
  challenge: string; rp: { id: string; name: string }; user: { id: string; name: string; displayName: string };
  pubKeyCredParams: { type: "public-key"; alg: number }[]; excludeCredentials: Descriptor[];
  authenticatorSelection: AuthenticatorSelectionCriteria; attestation: AttestationConveyancePreference; timeout: number;
}
export interface GetOptions { challenge: string; rpId: string; allowCredentials: Descriptor[]; userVerification: UserVerificationRequirement; timeout: number }

const descriptors = (list: Descriptor[]) => list.map((d) => ({ ...d, id: toBytes(d.id) }));

// What the person sees when they close the system dialog or the device has nothing for this site.
function explain(e: unknown): never {
  const name = e instanceof DOMException ? e.name : "";
  if (name === "NotAllowedError") throw new Error("Opération annulée ou délai dépassé.");
  if (name === "InvalidStateError") throw new Error("Cet appareil a déjà une clé d'accès pour ce compte.");
  if (name === "SecurityError") throw new Error("Les clés d'accès demandent une adresse en HTTPS (ou localhost).");
  throw e instanceof Error ? e : new Error(String(e));
}

export async function createPasskey(o: CreateOptions) {
  let cred: PublicKeyCredential;
  try {
    cred = (await navigator.credentials.create({ publicKey: {
      challenge: toBytes(o.challenge), rp: o.rp, user: { ...o.user, id: toBytes(o.user.id) },
      pubKeyCredParams: o.pubKeyCredParams, excludeCredentials: descriptors(o.excludeCredentials),
      authenticatorSelection: o.authenticatorSelection, attestation: o.attestation, timeout: o.timeout,
    } })) as PublicKeyCredential;
  } catch (e) { explain(e); }
  const r = cred.response as AuthenticatorAttestationResponse;
  return { id: cred.id, rawId: toB64url(cred.rawId), type: cred.type, response: {
    clientDataJSON: toB64url(r.clientDataJSON), attestationObject: toB64url(r.attestationObject),
    transports: typeof r.getTransports === "function" ? r.getTransports() : [] } };
}

export async function getPasskey(o: GetOptions) {
  let cred: PublicKeyCredential;
  try {
    cred = (await navigator.credentials.get({ publicKey: {
      challenge: toBytes(o.challenge), rpId: o.rpId, allowCredentials: descriptors(o.allowCredentials),
      userVerification: o.userVerification, timeout: o.timeout,
    } })) as PublicKeyCredential;
  } catch (e) { explain(e); }
  const r = cred.response as AuthenticatorAssertionResponse;
  return { id: cred.id, rawId: toB64url(cred.rawId), type: cred.type, response: {
    clientDataJSON: toB64url(r.clientDataJSON), authenticatorData: toB64url(r.authenticatorData),
    signature: toB64url(r.signature), userHandle: toB64url(r.userHandle) } };
}
