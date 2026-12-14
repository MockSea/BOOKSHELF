// Runs the script of a rendered page without a browser, and prints every piece
// of HTML it writes. test_escaping.py reads the page in on stdin and checks
// what comes out.
//
// The stand-in DOM has only what the page uses. Elements are sealed and the
// script runs in strict mode, so a new way of writing HTML (outerHTML, say)
// stops the run instead of going unseen.
'use strict';
const vm = require('vm');

const html = [];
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
  setAttribute() {}
  addEventListener() {}
  showModal() {}
  close() {}
}

const byId = {};
const document = {
  getElementById: id => byId[id] || (byId[id] = new El()),
  createElement: () => new El(),
  addEventListener() {},
};

const page = require('fs').readFileSync(0, 'utf8');
const script = /<script>([\s\S]*)<\/script>/.exec(page)[1];
// draw() has already run by the end of the script; then open every record.
vm.runInNewContext('"use strict";' + script + '\nBOOKS.forEach(b => open(b));',
                   { document, HTMLImageElement: class {} });
process.stdout.write(JSON.stringify(html));
