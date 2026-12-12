import { writeFile } from 'node:fs/promises';
import { spawn } from 'node:child_process';
import CDP from 'chrome-remote-interface';
const CDP_PORT = 9200 + Math.floor(Math.random() * 200);
const chrome = spawn('google-chrome', ['--headless=new', '--disable-gpu', '--no-first-run',
  `--remote-debugging-port=${CDP_PORT}`, '--user-data-dir=/tmp/prod-profile', '--window-size=1440,900', 'about:blank'], { stdio: 'ignore' });
process.on('exit', () => { try { chrome.kill('SIGKILL'); } catch {} });
let client;
for (let i = 0; i < 50; i++) {
  try { client = await CDP({ port: CDP_PORT }); break; }
  catch { await new Promise((r) => setTimeout(r, 200)); }
}
const { Page } = client;
await Page.enable();
await Page.navigate({ url: 'https://reposhard.vercel.app/' });
await new Promise((r) => setTimeout(r, 3500));
const shot = await Page.captureScreenshot({ format: 'png' });
await writeFile('/tmp/prod-hero.png', Buffer.from(shot.data, 'base64'));
console.log('done');
chrome.kill('SIGKILL'); process.exit(0);
