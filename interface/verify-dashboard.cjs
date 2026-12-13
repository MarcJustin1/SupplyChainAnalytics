// Runtime smoke checks without a browser. Does not verify layout or accessibility.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const path = require('node:path');
const root = path.join(__dirname, 'supply-chain-dashboard/dist');
const dataCode = fs.readFileSync(path.join(root, 'data.js'), 'utf8');
const appCode = fs.readFileSync(path.join(root, 'app.js'), 'utf8');
let checks = 0;
for (const width of [1100, 640, 240]) {
  const nodes = new Map();
  class Element {
    constructor(id) { this.id = id; this.clientWidth = width; this.events = {}; this.dataset = {}; this.classList = {toggle(){}}; }
    set innerHTML(value) { this.html = value; for (const [,id] of value.matchAll(/\bid="([^"]+)"/g)) nodes.set(id, new Element(id)); }
    get innerHTML() { return this.html || ''; }
    set textContent(value) { this.text = value; }
    addEventListener(type, callback) { this.events[type] = callback; }
    setAttribute() {}
    removeAttribute() {}
    insertAdjacentHTML(position, html) { this.html = (this.html || '') + html; }
    click() { this.events.click?.(); }
  }
  for (const [,id] of fs.readFileSync(path.join(root, 'index.html'), 'utf8').matchAll(/\bid="([^"]+)"/g)) nodes.set(id, new Element(id));
  const links = ['overview','delivery','risk','planning'].map(p=>{const e=new Element(p);e.dataset.page=p;return e;});
  const windowEvents = {};
  let exported;
  const context = {Intl, Date, Number, String, Math, Object, Array, Set, setTimeout, clearTimeout, Blob,
    URL:{createObjectURL(blob){exported=blob;return 'blob:test';},revokeObjectURL(){}},
    location:{hash:''}, window:{addEventListener:(type,cb)=>windowEvents[type]=cb},
    document:{getElementById:id=>{assert(nodes.has(id),`Missing DOM element ${id}`);return nodes.get(id);},
      querySelectorAll:s=>s==='nav a'?links:[], createElement:()=>new Element('download')}};
  vm.createContext(context);
  vm.runInContext(dataCode, context);
  vm.runInContext(appCode, context);
  const html = () => nodes.get('page-content').innerHTML;
  assert(html().includes('65,752'));
  nodes.get('year').events.change({target:{value:'2018'}});
  assert(nodes.get('monthly-chart').innerHTML.includes('2018-01'));
  assert(!nodes.get('monthly-chart').innerHTML.includes('2017-'));
  context.location.hash='#delivery'; windowEvents.hashchange();
  assert(html().includes('36,048'));
  assert(html().includes('54.8%'));
  context.location.hash='#risk'; windowEvents.hashchange();
  assert(html().includes('10,609'));
  assert(html().includes('6,120'));
  for (const market of Object.keys(context.window.DASHBOARD_DATA.risk)) {
    nodes.get('market').events.change({target:{value:market}});
    assert(html().includes(new Intl.NumberFormat('en').format(context.window.DASHBOARD_DATA.risk[market].orders)));
  }
  nodes.get('forecast-metric').events.change({target:{value:'Eligible orders'}});
  assert(nodes.get('forecast-chart').innerHTML.includes('Eligible orders'));
  context.location.hash='#planning'; windowEvents.hashchange();
  assert(html().includes('1,634'));
  assert(html().includes('+723'));
  nodes.get('capacity').events.change({target:{value:'100'}});
  assert(html().includes('10,609'));
  assert(html().includes('+0'));
  nodes.get('export').click();
  assert(exported instanceof Blob);
  for (const e of nodes.values()) assert(!/(?:NaN|undefined|Infinity)/.test(e.innerHTML),`Invalid rendered value in ${e.id}`);
  context.location.hash='#missing';windowEvents.hashchange();assert(nodes.get('page-title').text.includes('at a glance'));
  checks++;
}
console.log(`PASS: all four views, period/market/forecast/capacity controls, export and route fallback at ${checks} simulated container widths. Browser layout remains unverified.`);
