// Tabs: one panel shows at a time. The chosen tab is remembered for this page, so a part of the page that is
// replaced while it is open (a progress refresh) comes back on the same tab. Arrow keys move between tabs.
(() => {
  const key = (tabs) => `tabs:${location.pathname}:${tabs.dataset.tabs}`;
  const show = (tabs, index) => {
    tabs.querySelectorAll('[role="tab"]').forEach((tab, i) => {
      const on = i === index;
      tab.classList.toggle("ui-tabs__tab--active", on);
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
      const panel = document.getElementById(tab.getAttribute("aria-controls"));
      if (panel) panel.hidden = !on;
    });
  };
  const restore = () => document.querySelectorAll(".ui-tabs").forEach((tabs) => {
    const saved = Number(sessionStorage.getItem(key(tabs)));
    if (saved > 0 && saved < tabs.querySelectorAll('[role="tab"]').length) show(tabs, saved);
  });
  const choose = (tab) => {
    const tabs = tab.closest(".ui-tabs");
    const index = [...tabs.querySelectorAll('[role="tab"]')].indexOf(tab);
    show(tabs, index);
    sessionStorage.setItem(key(tabs), String(index));
    tab.focus();
  };
  document.addEventListener("click", (event) => {
    const tab = event.target.closest?.('.ui-tabs [role="tab"]');
    if (tab) choose(tab);
  });
  document.addEventListener("keydown", (event) => {
    const tab = event.target.closest?.('.ui-tabs [role="tab"]');
    if (!tab || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const all = [...tab.closest(".ui-tabs").querySelectorAll('[role="tab"]')];
    const at = all.indexOf(tab);
    const next = {ArrowLeft: at - 1, ArrowRight: at + 1, Home: 0, End: all.length - 1}[event.key];
    event.preventDefault();
    choose(all[(next + all.length) % all.length]);
  });
  document.addEventListener("DOMContentLoaded", restore);
  document.addEventListener("htmx:afterSettle", restore);
})();
