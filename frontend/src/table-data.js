export function sortRows(rows, sort) {
  const [column, direction] = Object.entries(sort)[0] ?? [];
  if (direction !== 'asc' && direction !== 'desc') return rows;

  const order = direction === 'asc' ? 1 : -1;
  return rows.toSorted((left, right) => {
    const a = left[column].value;
    const b = right[column].value;
    if (a === null) return b === null ? 0 : 1;
    if (b === null) return -1;
    return order * (a - b);
  });
}
