// SPDX-License-Identifier: AGPL-3.0-or-later
// 암호가 걸린 xlsx 읽기·쓰기 (MS-OFFCRYPTO). 읽기: Agile·Standard, 쓰기: Agile(AES-256, SHA-512, 10만 회)
import * as XLSX from 'xlsx/xlsx.mjs';
import { sha512, sha384, sha256 } from '@noble/hashes/sha2.js';
import { sha1 } from '@noble/hashes/legacy.js';
import { hmac } from '@noble/hashes/hmac.js';
import { randomBytes } from '@noble/hashes/utils.js';
import { cbc, ecb } from '@noble/ciphers/aes.js';

const { CFB } = XLSX, SPIN = 100000, SEG = 4096, HASH = { SHA512: sha512, SHA384: sha384, SHA256: sha256, SHA1: sha1 };
export class NeedPassword extends Error { constructor(wrong) { super(wrong ? '암호가 맞지 않습니다.' : '암호가 걸린 파일입니다.'); this.needPassword = true; this.wrong = wrong; } }
const cat = (...a) => { const o = new Uint8Array(a.reduce((n, x) => n + x.length, 0)); let i = 0; for (const x of a) { o.set(x, i); i += x.length; } return o; };
const u32 = n => new Uint8Array(new Uint32Array([n]).buffer), utf16 = s => { const o = new Uint8Array(s.length * 2); for (let i = 0; i < s.length; i++) { const c = s.charCodeAt(i); o[i * 2] = c & 255; o[i * 2 + 1] = c >> 8; } return o; };
const b64 = u => { let s = ''; for (const x of u) s += String.fromCharCode(x); return btoa(s); }, unb64 = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
const size = (u, n, fillWith = 0x36) => { if (u.length >= n) return u.slice(0, n); const o = new Uint8Array(n).fill(fillWith); o.set(u); return o; };
const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
const pad16 = u => u.length % 16 ? cat(u, new Uint8Array(16 - u.length % 16)) : u;
const enc = (k, iv, d) => cbc(k, iv, { disablePadding: true }).encrypt(pad16(d)), dec = (k, iv, d) => cbc(k, iv, { disablePadding: true }).decrypt(d);

/** 암호를 여러 번 해시한다. 오래 걸리므로 중간중간 화면에 차례를 넘긴다 */
async function spin(H, salt, password, n) {
  let h = H(cat(salt, utf16(password.normalize('NFC')))); const buf = new Uint8Array(4 + h.length), view = new DataView(buf.buffer);
  for (let i = 0; i < n; i++) { view.setUint32(0, i, true); buf.set(h, 4); h = H(buf); if (i % 20000 === 19999) await new Promise(r => setTimeout(r)); }
  return h;
}
const BLOCK = { input: [0xfe, 0xa7, 0xd2, 0x76, 0x3b, 0x4b, 0x9e, 0x79], value: [0xd7, 0xaa, 0x0f, 0x6d, 0x30, 0x61, 0x34, 0x4e], key: [0x14, 0x6e, 0x0b, 0xe7, 0xab, 0xac, 0xd0, 0xd6], hkey: [0x5f, 0xb2, 0xad, 0x01, 0x0c, 0xb9, 0xe1, 0xf6], hval: [0xa0, 0x67, 0x7f, 0x02, 0xb2, 0x2c, 0x84, 0x33] };
const stream = (cfb, n) => { const e = CFB.find(cfb, '/' + n) || CFB.find(cfb, n); return e && new Uint8Array(e.content); };

/** 암호화된 파일이면 풀어서 돌려주고, 아니면 null */
export async function decrypt(u8, password) {
  let cfb; try { cfb = CFB.read(u8, { type: 'array' }); } catch { return null; }
  const info = stream(cfb, 'EncryptionInfo'), pack = stream(cfb, 'EncryptedPackage'); if (!info || !pack) return null;
  if (password == null) throw new NeedPassword(false);
  const v = new DataView(info.buffer, info.byteOffset, info.byteLength), major = v.getUint16(0, true), minor = v.getUint16(2, true), total = Number(new DataView(pack.buffer, pack.byteOffset, 8).getBigUint64(0, true)), body = pack.subarray(8);
  if (major === 4 && minor === 4) return agile(new TextDecoder().decode(info.subarray(8)), body, total, password);
  if (minor === 2 && major >= 2 && major <= 4) return standard(info, v, body, total, password);
  throw new Error('지원하지 않는 암호 방식입니다. 엑셀에서 암호를 해제한 뒤 다시 열어 주세요.');
}
async function agile(xml, body, total, password) {
  const tag = re => { const m = re.exec(xml); if (!m) throw new Error('암호 정보가 손상된 파일입니다.'); return Object.fromEntries([...m[0].matchAll(/([\w:]+)\s*=\s*"([^"]*)"/g)].map(x => [x[1], x[2]])); };
  const kd = tag(/<(?:\w+:)?keyData\b[^>]*>/), ek = tag(/<(?:\w+:)?encryptedKey\b[^>]*>/);
  if (kd.cipherAlgorithm !== 'AES' || ek.cipherAlgorithm !== 'AES' || !/CBC/.test(kd.cipherChaining) || !HASH[kd.hashAlgorithm] || !HASH[ek.hashAlgorithm] || +ek.spinCount > 1e7) throw new Error('지원하지 않는 암호 방식입니다. 엑셀에서 암호를 해제한 뒤 다시 열어 주세요.');
  const H = HASH[ek.hashAlgorithm], salt = unb64(ek.saltValue), h = await spin(H, salt, password, +ek.spinCount), n = +ek.keyBits / 8, iv = size(salt, 16);
  const open = (b, d) => dec(size(H(cat(h, new Uint8Array(b))), n), iv, unb64(d));
  const input = open(BLOCK.input, ek.encryptedVerifierHashInput).slice(0, +ek.saltSize), check = open(BLOCK.value, ek.encryptedVerifierHashValue).slice(0, +ek.hashSize);
  if (!same(H(input), check)) throw new NeedPassword(true);
  const key = open(BLOCK.key, ek.encryptedKeyValue).slice(0, +kd.keyBits / 8), K = HASH[kd.hashAlgorithm], ks = unb64(kd.saltValue), out = new Uint8Array(body.length);
  for (let i = 0, p = 0; p < body.length; i++, p += SEG) { const part = body.subarray(p, p + SEG), whole = part.subarray(0, part.length - part.length % 16); out.set(dec(key, size(K(cat(ks, u32(i))), 16), whole), p); }
  return out.slice(0, total);
}
async function standard(info, v, body, total, password) {
  const hs = v.getUint32(8, true), bits = v.getUint32(12 + 16, true), at = 12 + hs, alg = v.getUint32(12 + 8, true); if (![0x660e, 0x660f, 0x6610].includes(alg)) throw new Error('지원하지 않는 암호 방식입니다. 엑셀에서 암호를 해제한 뒤 다시 열어 주세요.');
  const ss = v.getUint32(at, true), salt = info.slice(at + 4, at + 4 + ss), ev = info.slice(at + 4 + ss, at + 4 + ss + 16), eh = info.slice(at + 4 + ss + 20, at + 4 + ss + 52);
  const h = sha1(cat(await spin(sha1, salt, password, 50000), u32(0))), x = f => sha1(size(h, 64, 0).map((b, i) => (i < 20 ? h[i] : 0) ^ f)), key = cat(x(0x36), x(0x5c)).slice(0, bits / 8), open = d => ecb(key, { disablePadding: true }).decrypt(d);
  if (!same(sha1(open(ev)), open(eh).slice(0, 20))) throw new NeedPassword(true);
  return open(body.slice(0, body.length - body.length % 16)).slice(0, total);
}

/** 암호를 걸 때 쓸 열쇠. 저장할 때마다 다시 계산하지 않도록 문서에 보관한다 */
export async function makeLock(password) { const salt = randomBytes(16); return { password, salt, h: await spin(sha512, salt, password, SPIN) }; }
export function encrypt(u8, lock) {
  const { salt, h } = lock, key = randomBytes(32), ks = randomBytes(16), input = randomBytes(16), hk = randomBytes(64), seal = (b, d) => b64(enc(size(sha512(cat(h, new Uint8Array(b))), 32), salt, d)), kiv = b => size(sha512(cat(ks, new Uint8Array(b))), 16);
  const n = Math.ceil(u8.length / SEG), body = new Uint8Array(8 + (u8.length - u8.length % 16) + (u8.length % 16 ? 16 : 0)); new DataView(body.buffer).setBigUint64(0, BigInt(u8.length), true);
  for (let i = 0; i < n; i++) body.set(enc(key, size(sha512(cat(ks, u32(i))), 16), u8.subarray(i * SEG, (i + 1) * SEG)), 8 + i * SEG);
  const attrs = 'saltSize="16" blockSize="16" keyBits="256" hashSize="64" cipherAlgorithm="AES" cipherChaining="ChainingModeCBC" hashAlgorithm="SHA512"';
  const xml = `<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\r\n<encryption xmlns="http://schemas.microsoft.com/office/2006/encryption" xmlns:p="http://schemas.microsoft.com/office/2006/keyEncryptor/password" xmlns:c="http://schemas.microsoft.com/office/2006/keyEncryptor/certificate"><keyData ${attrs} saltValue="${b64(ks)}"/><dataIntegrity encryptedHmacKey="${b64(enc(key, kiv(BLOCK.hkey), hk))}" encryptedHmacValue="${b64(enc(key, kiv(BLOCK.hval), hmac(sha512, hk, body)))}"/><keyEncryptors><keyEncryptor uri="http://schemas.microsoft.com/office/2006/keyEncryptor/password"><p:encryptedKey spinCount="${SPIN}" ${attrs} saltValue="${b64(salt)}" encryptedVerifierHashInput="${seal(BLOCK.input, input)}" encryptedVerifierHashValue="${seal(BLOCK.value, sha512(input))}" encryptedKeyValue="${seal(BLOCK.key, key)}"/></keyEncryptor></keyEncryptors></encryption>`;
  const cfb = CFB.utils.cfb_new(); CFB.utils.cfb_del(cfb, '\u0001Sh33tJ5');
  CFB.utils.cfb_add(cfb, 'EncryptionInfo', cat(new Uint8Array([4, 0, 4, 0, 0x40, 0, 0, 0]), new TextEncoder().encode(xml))); CFB.utils.cfb_add(cfb, 'EncryptedPackage', body);
  return new Uint8Array(CFB.write(cfb, { type: 'array' }));
}
