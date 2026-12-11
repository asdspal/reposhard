/* RepoShard viewer: open a shard bundle in the browser, zero network after load. */
import init, { RelateDb } from './relate.js';
import { mountExplorer } from './explorer.js';

const fileInput = document.getElementById('file');
const openBtn = document.getElementById('open');
const resultArea = document.getElementById('result');
const errorArea = document.getElementById('error');

const QUERIES = [
  ['nodes', 'MATCH (n) RETURN count(n) AS c'],
  ['edges', 'MATCH ()-[r]->() RETURN count(r) AS c'],
  ['sample', 'MATCH (n) RETURN labels(n) AS labels, properties(n) AS properties LIMIT 5'],
];

let ready = false;
init().then(() => { ready = true; });

openBtn.addEventListener('click', async () => {
  const file = fileInput.files && fileInput.files[0];
  if (!file) {
    errorArea.textContent = 'choose a .rl shard file first';
    return;
  }
  openBtn.disabled = true;  // disabled while a read runs
  errorArea.textContent = '';
  resultArea.textContent = '';
  try {
    if (!ready) {
      await init();
      ready = true;
    }
    const bytes = new Uint8Array(await file.arrayBuffer());
    const db = RelateDb.openBundle(bytes);
    window.__relateDb = db;
    window.__openCount = (window.__openCount || 0) + 1;
    const out = [];
    for (const [label, query] of QUERIES) {
      const reply = db.execute(query);
      out.push(`== ${label}: ${query}\n${reply}`);
    }
    resultArea.textContent = out.join('\n\n');
    try {
      window.__explorer = mountExplorer(db);
    } catch (graphExc) {
      errorArea.textContent = 'graph render: ' + String(graphExc && graphExc.message ? graphExc.message : graphExc);
    }
  } catch (exc) {
    errorArea.textContent = String(exc && exc.message ? exc.message : exc);
  } finally {
    openBtn.disabled = false;
  }
});
