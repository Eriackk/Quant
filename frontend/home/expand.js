const desk = $("desk");
let loaded = false,
  prepared = false;
function sendPreset() {
  if (loaded && prepared)
    desk.contentWindow.postMessage(
      { products, contract: current?.series?{...current,options:undefined}:current, day, period: +$("period").value * 60 },
      "*",
    );
}
function prepareDesk() {
  prepared = true;
  selectBooks();
  document.body.style.height = "300dvh";
  if (!desk.hasAttribute("src") || desk.src.includes("fixed=1")) desk.src = "desk.html"+(!live?"?practice=1":chartCompanion?"?charts=5354":"");
  sendPreset();
}
function closeDesk() {
  if(current?.series)resetPlan();
  prepared = false;
  document.body.style.height = "";
  expandDesk(0);
  terminal.style.visibility = "hidden";
}
window.addEventListener("message", (e) => {
  if (e.source !== desk.contentWindow) return;
  if (e.data === "ready") {
    loaded = true;
    sendPreset();
  }
  if (e.data === "select") play(0);
  if (e.data === "hover") play(1 + Math.floor(Math.random() * 5));
  if (prepared && Number.isFinite(e.data?.scrollDelta)) {
    clearTimeout(settleTimer);
    window.scrollBy({ top: e.data.scrollDelta, behavior: "instant" });
  }
});
$("period").addEventListener("change", sendPreset);

// Map each pair of cells to the same moving intersection. Neither chart
// changes its backing resolution while the user scrubs the transition.
const cells = [".account", ".menu", ".left", ".right"].map((selector, i) => [
  document.querySelector(selector),
  i === 3 ? desk : terminal.children[i],
]);
const joint = document.querySelector(".cross");
let lastProgress = -1;
function expandDesk(p, force = false) {
  if (current?.series) $("connection").style.display = p > 0 ? "none" : "";
  if (!force && lastProgress === p) return;
  lastProgress = p;
  const f = p * p * (3 - 2 * p);
  const w = stage.clientWidth,
    h = stage.clientHeight;
  const endX = terminal.children[0].offsetWidth,
    endY = terminal.children[0].offsetHeight;
  const narrow = innerWidth <= 800;
  const startX = narrow ? w * 0.5 : w * 0.31,
    startY = h * 0.21;
  const x = startX + (endX - startX) * f,
    y = startY + (endY - startY) * f;
  const reveal = clamp((p - 0.12) / 0.66);
  terminal.style.visibility = reveal ? "visible" : "hidden";
  terminal.querySelector("#strategy").style.opacity = reveal;
  terminal.style.pointerEvents = reveal === 1 ? "auto" : "none";
  stage.classList.toggle("morphing", p > 0);
  for (const [i, [before, after]] of cells.entries()) {
    const right = i % 2,
      bottom = i > 1;
    const origin =
      (right ? "right" : "left") + " " + (bottom ? "bottom" : "top");
    before.style.transformOrigin = after.style.transformOrigin = origin;
    // Keep type and candles proportional as the grid hands off to the desk.
    const depth = reduce ? 0 : 0.055 * Math.sin(Math.PI * p);
    before.style.transform = depth ? "scale(" + (1 - depth) + ")" : "";
    after.style.transform = depth ? "scale(" + (1 - depth / 2) + ")" : "";
    const edge = 100 * (1 - reveal);
    after.style.clipPath = edge ? "inset(" + edge + "% 0 0)" : "";
    after.style.opacity = "";
    before.style.opacity = p ? 1 - reveal : "";
  }
  joint.style.translate =
    p && !narrow ? x - startX + "px " + (y - startY) + "px" : "";
  if (p === 1 && settings.hidden && !terminal.contains(document.activeElement)) {
    document.querySelector("#pointer")?.setAttribute("hidden", "");
    desk.focus({ preventScroll: true });
  }
}
