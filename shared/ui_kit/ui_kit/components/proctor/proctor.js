// Proctoring for a timed test: the whole screen and the camera must be shared, and the test is
// submitted the moment the person leaves it (tab or window change, leaving full screen, or either
// share stopping). The form carries the reason so the server can record it. This runs in the
// browser, so it deters and records; the server still decides what is in time.
(() => {
  const root = document.querySelector(".ui-proctor");
  if (!root) return;
  const form = document.getElementById(root.dataset.form);
  const gate = root.querySelector(".ui-proctor__gate");
  const share = root.querySelector("[data-proctor-share]");
  const begin = root.querySelector("[data-proctor-begin]");
  const error = root.querySelector(".ui-proctor__error");
  const cam = root.querySelector(".ui-proctor__cam");
  let streams = [], armed = false, over = false;

  const fail = (text) => { error.textContent = text; error.hidden = false; };
  const stop = () => streams.forEach((s) => s.getTracks().forEach((t) => t.stop()));

  const leave = (reason) => {
    if (over) return;
    over = true;
    streams.forEach((s) => s.getTracks().forEach((t) => { t.onended = null; }));
    stop();
    if (document.fullscreenElement) document.exitFullscreen().catch(() => {});
    const field = Object.assign(document.createElement("input"), {type: "hidden", name: "violation", value: reason});
    form.append(field);
    form.submit();  // without asking: the answers go with it
  };

  if (!window.isSecureContext || !navigator.mediaDevices?.getDisplayMedia) {
    share.hidden = true;
    fail("This page must be opened over https:// to use the camera and screen share. Ask the person who invited you for the secure link.");
    return;
  }

  share.addEventListener("click", async () => {
    error.hidden = true;
    stop();
    streams = [];
    try {
      const camera = await navigator.mediaDevices.getUserMedia({video: true, audio: false});
      streams.push(camera);
      const screen = await navigator.mediaDevices.getDisplayMedia({video: {displaySurface: "monitor"}, audio: false});
      streams.push(screen);
      if (screen.getVideoTracks()[0].getSettings().displaySurface !== "monitor") {
        stop();
        streams = [];
        return fail("Share your entire screen, not a window or a tab. Try again and choose \"Entire screen\".");
      }
      cam.srcObject = camera;
      share.hidden = true;
      begin.hidden = false;
    } catch (problem) {
      stop();
      streams = [];
      fail(problem.name === "NotFoundError" ? "No camera was found." : "Allow the camera and share your entire screen to take this test.");
    }
  });

  begin.addEventListener("click", async () => {
    try {
      await document.documentElement.requestFullscreen();
    } catch {
      return fail("Full screen was refused. Click Begin test again.");
    }
    gate.hidden = true;
    cam.hidden = false;
    streams[0].getVideoTracks()[0].onended = () => armed && leave("camera_stopped");
    streams[1].getVideoTracks()[0].onended = () => armed && leave("screen_share_stopped");
    // Armed a moment later: the browser's own prompts must not count as leaving.
    setTimeout(() => { armed = true; }, 800);
  });

  document.addEventListener("visibilitychange", () => armed && document.hidden && leave("tab_hidden"));
  window.addEventListener("blur", () => armed && leave("window_blur"));
  document.addEventListener("fullscreenchange", () => armed && !document.fullscreenElement && leave("fullscreen_exit"));
})();
