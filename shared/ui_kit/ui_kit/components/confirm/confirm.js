// Asks before a form that carries data-confirm is sent. One listener for every page: the Content
// Security Policy does not allow inline handlers, so forms name their question and nothing more.
document.addEventListener("submit", (event) => {
  const form = event.target.closest?.("form[data-confirm]");
  if (form && !window.confirm(form.dataset.confirm)) event.preventDefault();
});
