// Says under each question whether the choice was saved. A refusal means the attempt is over, so
// the page is loaded again to show what the server has.
document.addEventListener("htmx:afterRequest", (event) => {
  const question = event.target.closest?.(".ui-quiz");
  if (!question) return;
  const status = question.querySelector(".ui-quiz__status");
  const saved = event.detail.successful === true;
  status.textContent = saved ? "Saved" : "Not saved. Choose it again.";
  status.classList.toggle("ui-quiz__status--failed", !saved);
  if (event.detail.xhr?.status !== 409) return;
  const goOn = question.dispatchEvent(new CustomEvent("quiz:finished", {bubbles: true, cancelable: true}));
  if (goOn) window.location.reload();
});
