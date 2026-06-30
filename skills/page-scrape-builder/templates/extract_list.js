// 列表取数模板（仅当前页）。由 page-scrape-builder 生成后按页面修改 SELECTORS。

const SELECTORS = {
  item: ".list-item, ul li, .ant-list-item",
  title: ".title, h3, h4, a",
  link: "a[href]",
  meta: ".time, .date, .desc, .subtitle",
};

function pickText(el, selector) {
  if (!el) return null;
  const node = selector ? el.querySelector(selector) : el;
  return node?.textContent?.trim() || null;
}

function pickHref(el, selector) {
  const node = el?.querySelector(selector);
  return node?.getAttribute("href") || null;
}

const items = [...document.querySelectorAll(SELECTORS.item)].map((row, index) => ({
  index,
  title: pickText(row, SELECTORS.title),
  href: pickHref(row, SELECTORS.link),
  meta: pickText(row, SELECTORS.meta),
}));

return {
  page: location.href,
  title: document.title,
  count: items.length,
  items,
};
