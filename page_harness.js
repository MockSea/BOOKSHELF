// Runs the script of rendered pages without a browser. Reads a JSON list of
// pages on stdin and prints, for each, the list of every piece of HTML its
// script writes. test_escaping.py checks what comes out.
//
// The stand-in DOM has only what the page uses. Elements are sealed and the
// script runs in strict mode, so a new way of writing HTML (outerHTML, say)
// stops the run instead of going unseen.
'use strict';
const vm = require('vm');

let html;
class El {
  constructor() {
    Object.assign(this, {
      textContent: '', className: '', title: '', hidden: false, scrollTop: 0,
      children: [], dataset: {},
    });
    Object.seal(this);
  }
  set innerHTML(s) { html.push(String(s)); }
  appendChild(c) { this.children.push(c); }
  // aria-* can't run anything. Any other name could, so it fails the test.
  setAttribute(name) {
    if (!/^aria-[a-z]+$/.test(name)) throw new Error(`setAttribute(${name})`);
  }
  addEventListener() {}
  showModal() {}
  close() {}
}

function run(page) {
  html = [];
  const byId = {};
  const document = {
    getElementById: id => byId[id] || (byId[id] = new El()),
    createElement: () => new El(),
    addEventListener() {},
  };
  const script = /<script>([\s\S]*)<\/script>/.exec(page)[1];
  // draw() has already run by the end of the script; then open every record.
  vm.runInNewContext('"use strict";' + script + '\nBOOKS.forEach(b => open(b));',
                     { document, HTMLImageElement: class {} });
  return html;
}

const pages = JSON.parse(require('fs').readFileSync(0, 'utf8'));
process.stdout.write(JSON.stringify(pages.map(run)));
