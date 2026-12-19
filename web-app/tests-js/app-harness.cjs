'use strict';

// Execute the shipped script and its event handlers, with only browser/device
// boundaries faked. These tests do not simulate camera permissions or hardware.
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const vm = require('node:vm');
const { Blob, File } = require('node:buffer');

const appSource = readFileSync(resolve(__dirname, '../camera_web/static/app.js'), 'utf8');
const template = readFileSync(resolve(__dirname, '../camera_web/templates/index.html'), 'utf8');

class EventSurface {
  constructor() { this.listeners = new Map(); }
  addEventListener(name, listener) {
    if (!this.listeners.has(name)) this.listeners.set(name, []);
    this.listeners.get(name).push(listener);
  }
  async fire(name, properties = {}) {
    const event = { target: this, preventDefault() {}, ...properties };
    await Promise.all((this.listeners.get(name) || []).map(listener => listener(event)));
  }
}

class Element extends EventSurface {
  constructor(tagName) {
    super();
    this.tagName = tagName;
    this.className = '';
    this.dataset = {};
    this.attributes = new Map();
    this.children = [];
    this.hidden = false;
    this.disabled = false;
    this.value = '';
    this.files = [];
    this.clickCount = 0;
    this._textContent = '';
    this.htmlWrites = [];
    this.style = {};
    this.srcObject = null;
    this.videoWidth = 1280;
    this.videoHeight = 720;
    this.classList = {
      contains: name => this.className.split(/\s+/).includes(name),
      toggle: (name, enabled) => {
        const names = new Set(this.className.split(/\s+/).filter(Boolean));
        const add = enabled ?? !names.has(name);
        if (add) names.add(name); else names.delete(name);
        this.className = [...names].join(' ');
      },
      add: name => this.classList.toggle(name, true),
      remove: name => this.classList.toggle(name, false)
    };
  }
  get textContent() { return this._textContent + this.children.map(child => child.textContent ?? String(child)).join(''); }
  set textContent(value) { this._textContent = String(value); this.children = []; }
  set innerHTML(markup) { this.htmlWrites.push(String(markup)); }
  set outerHTML(markup) { this.htmlWrites.push(String(markup)); }
  insertAdjacentHTML(_position, markup) { this.htmlWrites.push(String(markup)); }
  setAttribute(name, value) {
    this.attributes.set(name, String(value));
    if (name === 'id') this.id = value;
    if (name === 'class') this.className = value;
    if (name.startsWith('data-')) this.dataset[name.slice(5)] = value;
  }
  getAttribute(name) { return this.attributes.get(name) ?? null; }
  removeAttribute(name) { this.attributes.delete(name); }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this._textContent = ''; this.children = children; }
  scrollIntoView() {}
  focus() {}
  play() { return Promise.resolve(); }
  async click() {
    if (this.disabled) return;
    this.clickCount += 1;
    await this.fire('click');
  }
  getContext() { return { drawImage() {}, fillRect() {} }; }
  toBlob(callback) {
    queueMicrotask(() => callback(new Blob(['captured pixels'], { type: 'image/jpeg' })));
  }
}

function deferred() {
  let resolvePromise;
  const promise = new Promise(resolve => { resolvePromise = resolve; });
  return { promise, resolve: resolvePromise };
}

function cameraStream() {
  const tracks = [0, 1].map(() => ({ stops: 0, stop() { this.stops += 1; } }));
  return { tracks, getTracks: () => tracks };
}

const desktop = {
  userAgent: 'Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 Chrome/130 Safari/537.36',
  platform: 'MacIntel', maxTouchPoints: 0
};

async function createApp({ device = desktop, secure = true, getUserMedia, mediaAvailable = true, width = 1280, scans = [] } = {}) {
  const elements = [];
  const document = new EventSurface();
  document.hidden = false;
  document.createElement = tag => { const node = new Element(tag); elements.push(node); return node; };
  document.createElementNS = (_namespace, tag) => document.createElement(tag);
  document.createTextNode = text => ({ textContent: String(text) });
  // Read real element ids/classes/attributes so renamed camera controls fail tests.
  for (const match of template.matchAll(/<([a-z][\w-]*)\b([^>]*)>/gi)) {
    const node = document.createElement(match[1]);
    for (const attribute of match[2].matchAll(/([\w-]+)(?:="([^"]*)")?/g)) {
      node.setAttribute(attribute[1], attribute[2] || '');
    }
    node.hidden = node.attributes.has('hidden');
    node.disabled = node.attributes.has('disabled');
  }
  const matches = (node, selector) => {
    if (selector.startsWith('#')) return node.id === selector.slice(1);
    if (selector.startsWith('.')) return node.classList.contains(selector.slice(1));
    if (/^\[data-[\w-]+\]$/.test(selector)) return node.attributes.has(selector.slice(1, -1));
    return false;
  };
  document.querySelectorAll = selector => elements.filter(node => selector.split(',').some(part => matches(node, part.trim())));
  document.querySelector = selector => document.querySelectorAll(selector)[0] || null;
  const window = new EventSurface();
  const location = { hash: '#new' };
  Object.assign(window, {
    isSecureContext: secure, innerWidth: width, screen: { width },
    history: { replaceState(_state, _title, hash) { location.hash = hash; } },
    setTimeout() {}, confirm: () => true,
    matchMedia: query => ({ matches: /max-width/.test(query) && width < 768 })
  });
  const stream = cameraStream();
  const mediaCalls = [];
  const navigator = {
    ...device,
    mediaDevices: mediaAvailable ? {
      getUserMedia: options => {
        mediaCalls.push(options);
        return getUserMedia ? getUserMedia(options) : Promise.resolve(stream);
      }
    } : undefined
  };
  const requests = [];
  const fetch = async (url, options = {}) => {
    requests.push({ url, ...options });
    let body = url === '/api/samples' ? { samples: [] } : { scans };
    if (options.method === 'POST') {
      body = { id: 'report-1', filename: 'camera-report.jpg', status: 'queued', source: options.body.get('source'), created_at: '2026-12-16T12:00:00Z', image_url: '/api/scans/report-1/image' };
    }
    return { ok: true, status: options.method === 'POST' ? 202 : 200, json: async () => body };
  };
  let urlNumber = 0;
  class BrowserURL extends URL {
    static createObjectURL() { return `blob:test-${++urlNumber}`; }
    static revokeObjectURL() {}
  }
  class BrowserImage {
    constructor() { this.naturalWidth = 1280; this.naturalHeight = 720; }
    decode() { return Promise.resolve(); }
  }
  vm.runInNewContext(appSource, {
    document, window, navigator, location, fetch, URL: BrowserURL,
    Image: BrowserImage, Blob, File, FormData, console
  }, { filename: 'camera_web/static/app.js' });
  // Let initial sample/history fetches finish; polling timers are intentionally inert.
  await new Promise(resolve => setImmediate(resolve));
  return {
    document, window, stream, mediaCalls, requests,
    node: selector => {
      const node = document.querySelector(selector);
      assert.ok(node, `Expected app element ${selector}`);
      return node;
    },
    posts: () => requests.filter(request => request.method === 'POST')
  };
}

module.exports = { createApp, cameraStream, deferred, desktop };
