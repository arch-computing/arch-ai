#!/usr/bin/env node
/**
 * Zero-dependency JSX precompiler for Arch Agent frontend bundles.
 * Uses the vendored static/vendor/babel.min.js so /dashboard and /demo
 * mount instantaneously (<300ms) instead of transpiling 350+ KB in-browser.
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const babel = require(path.join(ROOT, 'static', 'vendor', 'babel.min.js'));

const TARGETS = [
  {
    src: path.join(ROOT, 'static', 'dashboard', 'App.jsx'),
    out: path.join(ROOT, 'static', 'dashboard', 'App.compiled.js'),
  },
  {
    src: path.join(ROOT, 'static', 'demo', 'StoreApp.jsx'),
    out: path.join(ROOT, 'static', 'demo', 'StoreApp.compiled.js'),
  },
];

let failed = false;
for (const { src, out } of TARGETS) {
  const t0 = Date.now();
  try {
    const source = fs.readFileSync(src, 'utf8');
    const result = babel.transform(source, {
      presets: ['react'],
      filename: path.basename(src),
      compact: false,
      comments: false,
    });
    fs.writeFileSync(out, result.code, 'utf8');
    const ms = Date.now() - t0;
    const kb = (result.code.length / 1024).toFixed(1);
    console.log(`[build_frontend] OK ${path.relative(ROOT, src)} -> ${path.relative(ROOT, out)} (${kb} KB, ${ms} ms)`);
  } catch (err) {
    failed = true;
    console.error(`[build_frontend] FAILED ${path.relative(ROOT, src)}:`, err.message);
  }
}

process.exit(failed ? 1 : 0);
