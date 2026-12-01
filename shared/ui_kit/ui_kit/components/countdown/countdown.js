// Counts down the seconds the server gave, by time elapsed rather than the computer's clock, and
// submits the form at zero. The server decides what is in time.
(() => {
  document.querySelectorAll(".ui-countdown").forEach((bar) => {
    const total = Number(bar.dataset.seconds), began = performance.now();
    const shown = bar.querySelector(".ui-countdown__time");
    const two = (number) => String(number).padStart(2, "0");
    let timer = null, done = false;
    const tick = () => {
      const left = Math.max(0, Math.ceil(total - (performance.now() - began) / 1000));
      shown.textContent = `${two(Math.floor(left / 60))}:${two(left % 60)}`;
      bar.classList.toggle("ui-countdown--low", left <= 60);
      if (left > 0 || done) return;
      done = true;
      clearInterval(timer);
      document.getElementById(bar.dataset.form).submit();  // without asking
    };
    timer = setInterval(tick, 250);
    tick();
  });
  document.addEventListener("click", (event) => {
    const button = event.target.closest?.(".ui-countdown [data-confirm]");
    if (button && !window.confirm(button.dataset.confirm)) event.preventDefault();
  });
})();
