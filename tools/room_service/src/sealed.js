// Sealed calls, for a game that cannot use HTTPS: Windows XP's secure
// connections are too old for Cloudflare. Such a game sends its calls over plain
// HTTP and encrypts them to this service's public key, which it has from its
// rendezvous.json. Only the game that made a call can read the answer, and
// nobody on the way can change either of them.
//
// call:   the game's public key for this call (32 bytes), nonce (12), the
//         encrypted JSON fields
// answer: nonce (12), the encrypted {"status": ..., "body": ...}
//
// X25519 gives the shared secret, HMAC-SHA256 the two keys, and
// ChaCha20-Poly1305 encrypts. The path is checked with the contents, so that a
// call cannot be sent to another path. A call that is sent again by somebody
// else does nothing that the first one did not, and its answer is of no use to
// them. Hence the random nonces: such answers share a key.

import {
	createCipheriv, createDecipheriv, createHmac, createPrivateKey, createPublicKey, diffieHellman,
	generateKeyPairSync, randomBytes,
} from "node:crypto";

export const SEALED_TYPE = "application/x-openxcom-sealed";

const CIPHER = "chacha20-poly1305";
const KEY = 32, NONCE = 12, TAG = 16;
const SPKI = Buffer.from("302a300506032b656e032100", "hex"); // what comes before the 32 bytes of a public key

const rawPublic = (key) => createPublicKey(key).export({ type: "spki", format: "der" }).subarray(-KEY);

export const newPrivateKey = () =>
	generateKeyPairSync("x25519").privateKey.export({ type: "pkcs8", format: "der" }).toString("base64");

export class Seal {
	constructor(privateKey) {
		this.key = createPrivateKey({ key: Buffer.from(privateKey, "base64"), type: "pkcs8", format: "der" });
		this.publicKey = rawPublic(this.key);
	}

	// Returns the call's contents and what seals its answer, or null when the
	// call was not made for this key and path.
	open(path, raw) {
		if (raw.length < KEY + NONCE + TAG) return null;
		const aad = Buffer.from(path);
		try {
			const caller = createPublicKey({ key: Buffer.concat([SPKI, raw.subarray(0, KEY)]), type: "spki", format: "der" });
			const shared = diffieHellman({ privateKey: this.key, publicKey: caller });
			const keyFor = (use) =>
				createHmac("sha256", shared).update(`OpenXcom sealed ${use}\n`).update(raw.subarray(0, KEY)).update(this.publicKey).digest();
			const decipher = createDecipheriv(CIPHER, keyFor("call"), raw.subarray(KEY, KEY + NONCE), { authTagLength: TAG });
			decipher.setAAD(aad);
			decipher.setAuthTag(raw.subarray(raw.length - TAG));
			const content = Buffer.concat([decipher.update(raw.subarray(KEY + NONCE, raw.length - TAG)), decipher.final()]);
			const seal = (text) => {
				const nonce = randomBytes(NONCE);
				const cipher = createCipheriv(CIPHER, keyFor("answer"), nonce, { authTagLength: TAG });
				cipher.setAAD(aad);
				return Buffer.concat([nonce, cipher.update(Buffer.from(text)), cipher.final(), cipher.getAuthTag()]);
			};
			return { content, seal };
		} catch {
			return null;
		}
	}
}
