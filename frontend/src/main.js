import { CdxTable } from '@wikimedia/codex';
import { createApp, h, ref } from 'vue';
import { sortRows } from './table-data.js';

const cellElements = new Set(['a', 'bdi', 'small', 'span', 'strong']);

function cellContent(node) {
  if (node.nodeType === Node.TEXT_NODE) return node.textContent;
  if (!cellElements.has(node.localName)) return node.textContent;

  const attributes = {};
  for (const key of ['lang', 'dir', 'aria-label']) {
    if (node.hasAttribute(key)) attributes[key] = node.getAttribute(key);
  }
  if (node.localName === 'a') {
    const url = new URL(node.href);
    if (url.origin !== location.origin && url.protocol !== 'https:') return node.textContent;
    attributes.href = node.href;
  }
  return h(node.localName, attributes, Array.from(node.childNodes, cellContent));
}

function mountTable(region) {
  const table = region.querySelector('table');
  const columns = Array.from(table.tHead.rows[0].cells, (cell, index) => ({
    id: String(index),
    label: cell.textContent.trim(),
    allowSort: cell.hasAttribute('data-sort-number'),
  }));
  const rows = Array.from(table.tBodies[0].rows, (tr) =>
    Object.fromEntries(Array.from(tr.cells, (cell, index) => [
      String(index),
      { element: cell, value: cell.dataset.value ? Number(cell.dataset.value) : null },
    ])),
  );
  const slots = Object.fromEntries(columns.map(({ id }) => [
    `item-${id}`,
    ({ item }) => Array.from(item.element.childNodes, cellContent),
  ]));

  const mount = document.createElement('div');
  region.append(mount);
  const sort = ref({});
  createApp({
    render: () => h(CdxTable, {
      caption: region.getAttribute('aria-label'),
      hideCaption: true,
      columns,
      data: sortRows(rows, sort.value),
      paginate: region.hasAttribute('data-paginate') && rows.length > 50,
      paginationSizeDefault: 50,
      paginationSizeOptions: [20, 50, 100].map((value) => ({ value, label: String(value) })),
      sort: sort.value,
      'onUpdate:sort': (value) => { sort.value = value; },
    }, slots),
  }).mount(mount);

  if (mount.querySelector('table')) table.hidden = true;
}

for (const region of document.querySelectorAll('[data-codex-table]')) mountTable(region);
