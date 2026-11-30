// Shows toasts added to the page, including those swapped in by HTMX.
(() => {
  const show = (root) => root.querySelectorAll(".ui-toast:not(.show)").forEach((el) => bootstrap.Toast.getOrCreateInstance(el).show());
  document.addEventListener("htmx:afterSettle", () => show(document));
})();
