import { writeFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import CDP from 'chrome-remote-interface';

const CDP_PORT = 9400 + Math.floor(Math.random() * 200);
const chrome = spawn('google-chrome', ['--headless=new', '--disable-gpu', '--no-first-run',
  `--remote-debugging-port=${CDP_PORT}`, '--user-data-dir=/tmp/verify-profile', '--window-size=1340,860', 'about:blank'], { stdio: 'ignore' });
process.on('exit', () => { try { chrome.kill('SIGKILL'); } catch {} });
let client;
for (let i = 0; i < 50; i++) {
  try { client = await CDP({ port: CDP_PORT }); break; }
  catch { await new Promise((r) => setTimeout(r, 200)); }
}
const { Page, Runtime } = client;
await Promise.all([Page.enable(), Runtime.enable()]);
const errors = [];
Runtime.exceptionThrown((ev) => errors.push((ev.exceptionDetails.exception?.description || ev.exceptionDetails.text).slice(0, 200)));
const failed = [];
Runtime.consoleAPICalled((ev) => { if (ev.type === 'error') failed.push(JSON.stringify(ev.args).slice(0, 150)); });
await Page.navigate({ url: 'https://reposhard.vercel.app/' });
await new Promise((r) => setTimeout(r, 4000));
async function ev(expr) {
  const reply = await Runtime.evaluate({ expression: expr, returnByValue: true, awaitPromise: true });
  if (reply.exceptionDetails) throw new Error((reply.exceptionDetails.exception?.description || '').slice(0, 300));
  return reply.result.value;
}
console.log('open enabled:', await ev('!document.getElementById("open").disabled'));
await ev(`document.querySelector('[data-sample="skeleton"]').click(); true`);
for (let i = 0; i < 60; i++) {
  if (await ev('!!window.__graphCounts')) break;
  await new Promise((r) => setTimeout(r, 400));
}
console.log('graphCounts:', JSON.stringify(await ev('window.__graphCounts')));
await new Promise((r) => setTimeout(r, 1200));
const shot = await Page.captureScreenshot({ format: 'png' });
await writeFile('/tmp/vercel-live.png', Buffer.from(shot.data, 'base64'));
console.log('exceptions:', errors.length ? errors : 'none');
console.log('console errors:', failed.length ? failed.slice(0,2) : 'none');
chrome.kill('SIGKILL'); process.exit(0);
