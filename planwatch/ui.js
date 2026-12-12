'use strict';

const $ = id => document.getElementById(id);
const data = JSON.parse($('payload').textContent);
const root = document.documentElement;
const prefersDark = window.matchMedia('(prefers-color-scheme: dark)');
let english = false;

function el(tag, text, cls = '') {
  const element = document.createElement(tag);
  element.className = cls;
  if (text != null) element.textContent = text;
  return element;
}

function t(zh, en) { return english ? en : zh; }
function count(n) { return n.toLocaleString('en-US'); }

function setTheme(dark) {
  root.dataset.theme = dark ? 'dark' : 'light';
  $('themeIcon').setAttribute('href', dark ? '#sun' : '#moon');
}

function downloadCSV(name, rows) {
  // Only fixed field names, dates and numeric values go into CSV.
  const csv = rows.map(row => row.join(',')).join('\r\n');
  const url = URL.createObjectURL(new Blob([csv], {type:'text/csv;charset=utf-8'}));
  const link = el('a');
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

function initPage(redraw, privatePage) {
  $('privacy').hidden = !privatePage;
  setTheme(prefersDark.matches);
  $('theme').onclick = () => setTheme(root.dataset.theme !== 'dark');
  $('help').onclick = () => $('guide').showModal();
  $('dismiss').onclick = () => $('guide').close();
  $('guide').onclick = event => {
    if (event.target !== $('guide')) return;
    const box = event.target.getBoundingClientRect();
    if (event.clientX < box.left || event.clientX > box.right ||
        event.clientY < box.top || event.clientY > box.bottom) event.target.close();
  };
  function localize() {
    root.lang = english ? 'en' : 'zh-CN';
    $('language').textContent = t('EN', '中');
    $('language').setAttribute('aria-label', t('Switch to English', '切换到中文'));
    for (const e of document.querySelectorAll('[data-zh]')) e.textContent = t(e.dataset.zh, e.dataset.en);
    for (const e of document.querySelectorAll('[data-label-zh]')) {
      e.title = t(e.dataset.labelZh, e.dataset.labelEn);
      e.setAttribute('aria-label', e.title);
    }
    redraw();
  }
  $('language').onclick = () => { english = !english; localize(); };
  localize();
}
