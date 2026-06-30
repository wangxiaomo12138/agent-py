// 表格取数模板（仅当前页）。由 page-scrape-builder 生成后按页面修改 SELECTORS。
// 在页面上下文中执行，最后一行 return 的结果会作为工具返回值。

const SELECTORS = {
  table: ".el-table", // 表格容器
  headerCell: ".el-table__header th .cell, thead th",
  bodyRow: ".el-table__body tbody tr",
  bodyCell: "td .cell, td",
};

function text(el) {
  return (el?.textContent || "").replace(/\s+/g, " ").trim();
}

const tableRoot = document.querySelector(SELECTORS.table);
if (!tableRoot) {
  return { error: "Table not found", selector: SELECTORS.table, url: location.href };
}

const headers = [...tableRoot.querySelectorAll(SELECTORS.headerCell)].map((cell, index) => {
  const label = text(cell);
  return label || `col_${index + 1}`;
});

const rows = [...tableRoot.querySelectorAll(SELECTORS.bodyRow)]
  .filter((tr) => tr.querySelectorAll("td").length > 0)
  .map((tr) => {
    const cells = [...tr.querySelectorAll(SELECTORS.bodyCell)].map((cell) => text(cell));
    const row = {};
    headers.forEach((header, index) => {
      row[header] = cells[index] ?? null;
    });
    return row;
  });

return {
  page: location.href,
  title: document.title,
  headers,
  count: rows.length,
  rows,
};
