import CDP from 'chrome-remote-interface';
const client = await CDP({ port: 9377 });
const { Page, Runtime } = client;
await Promise.all([Page.enable(), Runtime.enable()]);
await Page.navigate({ url: 'http://127.0.0.1:8199/index.html' });
await new Promise(r => setTimeout(r, 2000));
for (const mod of ['./viewer.js', './relate.js', './envelope.js']) {
  const reply = await Runtime.evaluate({
    expression: `import(${JSON.stringify(mod)}).then(() => 'ok').catch(e => 'ERR: ' + e.message)`,
    returnByValue: true, awaitPromise: true,
  });
  console.log(mod, '->', reply.result.value);
}
client.close();
process.exit(0);
