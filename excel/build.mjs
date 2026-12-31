// SPDX-License-Identifier: AGPL-3.0-or-later
// 엑셀 메뉴의 화면을 외부 참조가 없는 HTML 한 파일(worknote/web/excel.html)로 묶는다.
import { build } from 'esbuild';
import { createHash } from 'node:crypto';
import { readFile, readdir, writeFile } from 'node:fs/promises';

process.chdir(import.meta.dirname);
const text = async f => (await readFile(f, 'utf8')).replace(/\r\n/g, '\n');
// 화면이 지금 소스로 만든 것인지 tests/test_excel_page.py 가 이 값으로 확인한다
const sources = ['THIRD_PARTY.txt', 'build.mjs', 'package-lock.json', ...(await readdir('src', { recursive: true, withFileTypes: true })).filter(x => x.isFile()).map(x => `${x.parentPath}/${x.name}`.replaceAll('\\', '/'))].sort();
const stamp = createHash('sha256'); for (const f of sources) stamp.update(`${f}\n${await text(f)}\n`);

const r = await build({ entryPoints: ['src/ui/app.js'], bundle: true, minify: true, banner: { js: 'window.native=parent!==window?parent.excelNative:undefined;' }, format: 'iife', platform: 'browser', target: 'es2022', charset: 'utf8', write: false, legalComments: 'none', define: { global: 'globalThis', 'process.env.NODE_ENV': '"production"' }, external: ['fs', 'stream', 'crypto', 'child_process'], logLevel: 'warning' });
const js = r.outputFiles[0].text.replace(/<\/(script)/gi, '<\\/$1').replace(/<!--/g, '<\\!--');
const css = (await build({ entryPoints: ['src/style.css'], minify: true, charset: 'utf8', write: false })).outputFiles[0].text;
const sha = createHash('sha256').update(js).digest('base64');
// connect-src 'none': 어떤 코드도 외부로 데이터를 보낼 수 없다. 스크립트는 해시가 일치하는 이 한 개만 실행된다.
const csp = `default-src 'none'; script-src 'sha256-${sha}'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; form-action 'none'; base-uri 'none'`;
const lic = await text('THIRD_PARTY.txt');
const html = `<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>엑셀</title>
<!--
${lic.replace(/--/g, '- -')}
-->
<style>${css}</style>
</head>
<body><script>${js}</script></body>
</html>
<!-- 서무비서의 excel 폴더에서 만든 파일입니다. 직접 고치지 마세요. 소스 ${stamp.digest('hex')} -->
`;
await writeFile('../worknote/web/excel.html', html);
await writeFile('../licenses/excel-local.txt', lic);
console.log(`excel.html ${(Buffer.byteLength(html) / 1048576).toFixed(2)} MB`);
