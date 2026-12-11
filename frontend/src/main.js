import { CdxInfoChip, CdxTable } from '@wikimedia/codex';
import { createApp, h, onMounted, onUpdated, ref } from 'vue';
import urMessages from './codex-ur.json';
import { sortRows } from './table-data.js';

const cellElements = new Set(['a', 'bdi', 'small', 'span', 'strong']);

function cellContent(node) {
  if (node.nodeType === Node.TEXT_NODE) return node.textContent;
  if (node.nodeType !== Node.ELEMENT_NODE) return '';
  if (!cellElements.has(node.localName)) return node.textContent;
  if (node.dataset.codexChip === 'success') {
    return h(CdxInfoChip, { status: 'success' }, { default: () => node.textContent.trim() });
  }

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

function mountTable(table) {
  const region = table.parentElement;
  const columns = Array.from(table.tHead.rows[0].cells, (cell, index) => ({
    id: String(index),
    label: cell.textContent.trim(),
    allowSort: cell.hasAttribute('data-sort-number'),
  }));
  const rows = Array.from(table.tBodies[0].rows, (tr) =>
    Object.fromEntries(Array.from(tr.cells, (cell, index) => [
      String(index),
      {
        element: cell,
        anchor: index === 0 ? tr.id : '',
        value: cell.dataset.value ? Number(cell.dataset.value) : null,
      },
    ])),
  );
  const slots = Object.fromEntries(columns.map(({ id }) => [
    `item-${id}`,
    ({ item }) => {
      const contents = Array.from(item.element.childNodes, cellContent);
      return item.anchor ? h('span', { id: item.anchor }, contents) : contents;
    },
  ]));

  const mount = document.createElement('div');
  region.append(mount);
  const sort = ref({});
  const isUrdu = document.documentElement.lang === 'ur';
  const app = createApp({
    setup() {
      function labelTableControls() {
        // Codex 2.6 also puts sort state on buttons, where aria-selected is invalid.
        for (const button of mount.querySelectorAll('.cdx-table__table__sort-button')) {
          button.removeAttribute('aria-selected');
        }
        for (const select of mount.querySelectorAll('[role="combobox"]')) {
          select.setAttribute('aria-label', isUrdu
            ? urMessages['cdx-table-pager-items-per-page-default']
            : 'Results per page');
        }
      }
      onMounted(labelTableControls);
      onUpdated(labelTableControls);
      return () => h(CdxTable, {
        caption: region.getAttribute('aria-label'),
        hideCaption: true,
        columns,
        data: sortRows(rows, sort.value),
        paginate: table.hasAttribute('data-paginate') && rows.length > 50,
        paginationSizeDefault: 50,
        paginationSizeOptions: [20, 50, 100].map((value) => ({ value, label: String(value) })),
        sort: sort.value,
        'onUpdate:sort': (value) => { sort.value = value; },
      }, slots);
    },
  });
  if (isUrdu) {
    app.provide('CdxI18nFunction', (key, ...args) =>
      urMessages[key]?.replace(/\$(\d+)/g, (_, position) => args[Number(position) - 1]),
    );
  }
  app.mount(mount);

  if (mount.querySelector('table')) {
    const anchor = document.getElementById(location.hash.slice(1));
    const anchorId = anchor && table.contains(anchor) ? anchor.id : null;
    table.remove();
    if (anchorId) document.getElementById(anchorId)?.scrollIntoView();
  }
}

for (const table of document.querySelectorAll('[data-codex-table]')) mountTable(table);
