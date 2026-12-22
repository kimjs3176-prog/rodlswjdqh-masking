// SPDX-License-Identifier: AGPL-3.0-or-later
// 옮기기 파일에 암호 걸기·풀기. PC 와 휴대폰 모두 이 화면(브라우저)의 Web Crypto 로 하고, 암호는 어디에도 저장하지 않는다.
// 암호 → PBKDF2(SHA-256, 60만 번) → AES-256-GCM. 파일이 바뀌었거나 암호가 틀리면 풀리지 않는다.
'use strict';

const VAULT = { iter: 600000, min: 8 };
function toBase64(bytes) {
  let s = '';
  for (let i = 0; i < bytes.length; i += 0x6000) s += btoa(String.fromCharCode(...bytes.subarray(i, i + 0x6000)));     // 3의 배수씩 잘라 이어 붙인다
  return s;
}
function fromBase64(text) {
  const s = atob(text), out = new Uint8Array(s.length);
  for (let i = 0; i < s.length; i++) out[i] = s.charCodeAt(i);
  return out;
}
async function vaultKey(password, salt, iter, use) {
  if (!globalThis.crypto?.subtle) throw new Error('이 브라우저에서는 암호를 쓸 수 없습니다.');
  const base = await crypto.subtle.importKey('raw', new TextEncoder().encode(password.normalize('NFC').trim()), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations: iter }, base, { name: 'AES-GCM', length: 256 }, false, [use]);
}
async function sealMove(text, password) {        // 옮기기 자료(글) → 암호가 걸린 파일 내용
  const salt = crypto.getRandomValues(new Uint8Array(16)), iv = crypto.getRandomValues(new Uint8Array(12));
  const key = await vaultKey(password, salt, VAULT.iter, 'encrypt');
  const sealed = await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, new TextEncoder().encode(text));
  return JSON.stringify({ app: 'worknote', v: 2, enc: { alg: 'AES-256-GCM', kdf: 'PBKDF2-SHA256', iter: VAULT.iter, salt: toBase64(salt), iv: toBase64(iv) }, data: toBase64(new Uint8Array(sealed)) });
}
// 받은 파일이 암호가 걸린 옮기기 파일이면 그 내용, 아니면 null (암호 없는 파일이거나 다른 파일: 합치기가 가린다)
function sealedMove(buffer) {
  try {
    const box = JSON.parse(new TextDecoder().decode(buffer).replace(/^\ufeff/, ''));
    return box?.app === 'worknote' && box.enc ? box : null;
  } catch { return null; }
}
async function unsealMove(box, password) {       // → 풀린 자료 (ArrayBuffer)
  const { alg, kdf, iter, salt, iv } = box.enc;
  if (alg !== 'AES-256-GCM' || kdf !== 'PBKDF2-SHA256' || !Number.isInteger(iter) || iter < 100000 || iter > 5000000) throw new Error('더 새 버전에서 만든 파일입니다. 업무수첩을 새 버전으로 바꿔 주세요.');
  let salted, nonce, data;
  try { salted = fromBase64(salt); nonce = fromBase64(iv); data = fromBase64(box.data); } catch { throw new Error('파일이 망가져 읽을 수 없습니다. 다시 받아 주세요.'); }
  const key = await vaultKey(password, salted, iter, 'decrypt');
  try { return await crypto.subtle.decrypt({ name: 'AES-GCM', iv: nonce }, key, data); } catch { throw new Error('암호가 맞지 않습니다. (또는 파일이 망가졌습니다)'); }
}
function makePassword() {                        // 옮겨 적기 쉬운 12자: 헷갈리는 글자(0·o, 1·l·i)는 뺀다
  const set = 'abcdefghjkmnpqrstuvwxyz23456789', out = [];
  while (out.length < 12) for (const b of crypto.getRandomValues(new Uint8Array(24))) if (b < 248 && out.length < 12) out.push(set[b % 31]);
  return out.join('').replace(/(.{4})(?=.)/g, '$1-');
}
