const DEVICE_SYNC_ID_KEY = "device_sync_id";
const DEVICE_KEY_DB = "electronics-pos-device-keys";
const DEVICE_KEY_STORE = "keys";

export function createDeviceSyncId() {
  if (typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }

  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;

  const value = Array.from(bytes, (byte) =>
    byte.toString(16).padStart(2, "0")
  ).join("");

  return `${value.slice(0, 8)}-${value.slice(8, 12)}-${value.slice(12, 16)}-${value.slice(16, 20)}-${value.slice(20)}`;
}

export function createReceiptReference() {
  return `SALE-${createDeviceSyncId().replace(/-/g, "").toUpperCase()}`;
}

function getDevicePlatform() {
  const userAgent = navigator.userAgent;
  if (/Android/i.test(userAgent)) return "ANDROID";
  if (/Electron/i.test(userAgent)) return "DESKTOP";
  return "WEB";
}

export function getDeviceIdentity() {
  let syncId = localStorage.getItem(DEVICE_SYNC_ID_KEY);
  if (!syncId) {
    syncId = createDeviceSyncId();
    localStorage.setItem(DEVICE_SYNC_ID_KEY, syncId);
  }

  const platform = getDevicePlatform();
  return {
    device_sync_id: syncId,
    device_name: `Electronics POS ${platform.toLowerCase()}`,
    device_platform: platform,
  };
}

function openDeviceKeyStore() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DEVICE_KEY_DB, 1);
    request.onupgradeneeded = () => {
      request.result.createObjectStore(DEVICE_KEY_STORE);
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}

async function getDeviceKeyPair(syncId) {
  const database = await openDeviceKeyStore();
  try {
    const existing = await new Promise((resolve, reject) => {
      const request = database
        .transaction(DEVICE_KEY_STORE, "readonly")
        .objectStore(DEVICE_KEY_STORE)
        .get(syncId);
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    if (existing) return existing;

    const keyPair = await crypto.subtle.generateKey(
      { name: "ECDSA", namedCurve: "P-256" },
      false,
      ["sign", "verify"]
    );
    await new Promise((resolve, reject) => {
      const transaction = database.transaction(DEVICE_KEY_STORE, "readwrite");
      transaction.objectStore(DEVICE_KEY_STORE).put(keyPair, syncId);
      transaction.oncomplete = resolve;
      transaction.onerror = () => reject(transaction.error);
    });
    return keyPair;
  } finally {
    database.close();
  }
}

function toBase64Url(bytes) {
  let binary = "";
  new Uint8Array(bytes).forEach((byte) => {
    binary += String.fromCharCode(byte);
  });
  return window.btoa(binary)
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/g, "");
}

function createNonce() {
  return createDeviceSyncId();
}

async function signMessage(message) {
  const identity = getDeviceIdentity();
  const keyPair = await getDeviceKeyPair(identity.device_sync_id);
  const publicKey = await crypto.subtle.exportKey("spki", keyPair.publicKey);
  const signature = await crypto.subtle.sign(
    { name: "ECDSA", hash: "SHA-256" },
    keyPair.privateKey,
    new TextEncoder().encode(message)
  );
  return {
    device_public_key: toBase64Url(publicKey),
    device_proof: toBase64Url(signature),
  };
}

export async function createLoginDeviceProof(username) {
  const identity = getDeviceIdentity();
  const timestamp = Math.floor(Date.now() / 1000).toString();
  const nonce = createNonce();
  const proof = await signMessage(
    `LOGIN\n${username.trim()}\n${identity.device_sync_id}\n${timestamp}\n${nonce}`
  );
  return {
    ...identity,
    ...proof,
    device_timestamp: timestamp,
    device_nonce: nonce,
  };
}

export async function createRequestDeviceProof(method, pathname) {
  const timestamp = Math.floor(Date.now() / 1000).toString();
  const nonce = createNonce();
  const proof = await signMessage(
    `${method.toUpperCase()}\n${pathname}\n${timestamp}\n${nonce}`
  );
  return {
    timestamp,
    nonce,
    signature: proof.device_proof,
  };
}

export async function createMfaDeviceProof() {
  const proof = await createRequestDeviceProof(
    "POST",
    new URL("/api/auth/mfa/verify/", window.location.origin).pathname
  );
  return {
    device_timestamp: proof.timestamp,
    device_nonce: proof.nonce,
    device_proof: proof.signature,
    headers: {
      "X-Device-Timestamp": proof.timestamp,
      "X-Device-Nonce": proof.nonce,
      "X-Device-Proof": proof.signature,
    },
  };
}
