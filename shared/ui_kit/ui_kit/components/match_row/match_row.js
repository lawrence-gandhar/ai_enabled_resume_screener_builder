// Keeps opened rows open when HTMX refreshes the results.
(() => {
  let open = [];
  document.addEventListener("htmx:beforeSwap", () => {
    open = [...document.querySelectorAll("details.ui-match[open], details.ui-match__cv[open]")].map((el) => el.id);
  });
  // afterSettle comes after the closed rows are drawn, which loses the scroll position.
  document.addEventListener("htmx:afterSwap", () => open.forEach((id) => {
    const el = document.getElementById(id);
    if (el) el.open = true;
  }));
})();
