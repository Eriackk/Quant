const stage = $("stage"),
  cover = $("wave"),
  pen = cover.getContext("2d"),
  reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
let progress = 0,
  pending = null,
  muted = false;
const sounds = [
  "data:audio/mpeg;base64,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",
  "data:audio/mpeg;base64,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",
  "data:audio/mpeg;base64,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",
  "data:audio/mpeg;base64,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",
  "data:audio/mpeg;base64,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",
  "data:audio/mpeg;base64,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"
].map((src) => new Audio(src));
let buttonContext;
function enableButtonGain() {
  if (!window.AudioContext) return;
  if (!buttonContext) {
    buttonContext = new AudioContext();
    const gain = buttonContext.createGain();
    gain.gain.value = 2;
    gain.connect(buttonContext.destination);
    for (const sound of sounds)
      buttonContext.createMediaElementSource(sound).connect(gain);
  }
  if (buttonContext.state === "suspended") buttonContext.resume();
}
addEventListener("pointerdown", enableButtonGain, { passive: true });
addEventListener("keydown", enableButtonGain);
function play(index) {
  if (muted) return;
  if (navigator.userActivation?.hasBeenActive) enableButtonGain();
  const a = sounds[index];
  a.volume = 0.6;
  a.currentTime = 0;
  a.play().catch(() => {});
}
document.addEventListener("pointerover", (e) => {
  if (e.target.closest(".levels")) return;
  const target = e.target.closest("button,tbody tr");
  if (target && !target.contains(e.relatedTarget))
    play(1 + Math.floor(Math.random() * 5));
});
document.addEventListener("click", (e) => {
  if (
    !e.target.closest("[data-side],[data-ref]") &&
    e.target.closest("button,tbody tr,select")
  )
    play(0);
});
$("sound").onclick = () => {
  muted = !muted;
  $("sound").textContent = muted ? "×" : "ıⅠıⅡı";
  $("sound").title = muted ? "开启声音" : "静音";
  $("sound").setAttribute("aria-label", $("sound").title);
  if (muted) sounds.forEach((a) => a.pause());
};
function go(n) {
  window.scrollTo({
    top: innerHeight * n,
    behavior: reduce ? "instant" : "smooth",
  });
}
function enter() {
  pending = null;
  go(1);
}
function listView() {
  $("back").click();
  enter();
}
function first() {
  if (!contracts?.length) calendar();
  if(!contracts?.length){enter();return;}
  pending = () => {
    openChart(0);
    if(!current.series&&!current.future)switchMode("v");
  };
  go(1);
  layout();
}
$("days").addEventListener("click", () => {
  if (!$("detail").hidden) $("back").click();
});
const clamp = (x) => Math.min(1, Math.max(0, x));
let visualY = scrollY,
  targetY = scrollY,
  lastTime = 0,
  frame = 0,
  previousRaw = -1;
function layout(force = false) {
  const raw = clamp(visualY / innerHeight),
    t = raw * raw * (3 - 2 * raw),
    small = innerWidth <= 800;
  if (prepared) expandDesk(clamp(visualY / innerHeight - 1), force);
  if (!force && raw === previousRaw && !pending) return;
  previousRaw = raw;
  progress = t;
  const x = 55 - (small ? 5 : 24) * t,
    y = 51 - 30 * t;
  stage.style.setProperty("--x", x + "%");
  stage.style.setProperty("--y", y + "%");
  stage.classList.toggle("compact", small && t > 0.5);
  const lift = Math.min(innerHeight * 0.255, innerWidth * 0.135 + 65);
  stage.style.setProperty("--lift", -lift * (1 - t) + "px");
  const bg = Math.round(215 - 194 * t),
    fg = t > 0.48 ? "#eee" : "#282828";
  document.body.style.background = "rgb(" + [bg, bg, bg] + ")";
  document.body.style.color = fg;
  stage.style.setProperty("--fg", fg);
  stage.style.setProperty("--bg", t > 0.48 ? "#151515" : "#ddd");
  for (const el of stage.querySelectorAll(".fade,.focus")) {
    const focus = el.classList.contains("focus"),
      a = focus ? clamp((t - 0.51) * 2.1) : clamp(1 - t * 2.2);
    el.style.opacity = a;
    el.style.visibility = a ? "visible" : "hidden";
    el.style.transform = "translateY(" + (1 - a) * (focus ? 35 : -28) + "px)";
  }
  if (t > 0.998 && pending) {
    const fn = pending;
    pending = null;
    fn();
  }
  if (!$("detail").hidden && t > 0.5) draw();
}

let settleTimer;
let holdingPage = false;
function settleNearPage(position) {
  clearTimeout(settleTimer);
  const edge = Math.round(position / innerHeight) * innerHeight;
  if (holdingPage || Math.abs(edge - position) < 1) return;
  settleTimer = setTimeout(() => {
    if (scrollY === position && !holdingPage)
      window.scrollTo({ top: edge, behavior: reduce ? "instant" : "smooth" });
  }, 160);
}
addEventListener("wheel", () => settleNearPage(scrollY), { passive: true });
addEventListener("pointerdown", () => {
  holdingPage = true;
  clearTimeout(settleTimer);
});
function releasePage() {
  holdingPage = false;
  settleNearPage(scrollY);
}
addEventListener("pointerup", releasePage);
addEventListener("pointercancel", releasePage);
function renderScroll(now) {
  frame = 0;
  const dt = lastTime ? Math.min(48, now - lastTime) : 16;
  lastTime = now;
  visualY += (targetY - visualY) * (reduce ? 1 : 1 - Math.exp(-dt / 55));
  if (Math.abs(targetY - visualY) < 0.5) visualY = targetY;
  layout();
  if (visualY !== targetY) frame = requestAnimationFrame(renderScroll);
  else lastTime = 0;
}
addEventListener(
  "scroll",
  () => {
    const next = scrollY;
    settleNearPage(next);
    // Discard the previous direction's latency immediately on reversal.
    if (
      (next - targetY) * (targetY - visualY) < 0 &&
      (next - visualY) * (targetY - visualY) > 0
    )
      visualY = next;
    targetY = next;
    if (!frame) frame = requestAnimationFrame(renderScroll);
  },
  { passive: true },
);
addEventListener("resize", () => {
  visualY = targetY = scrollY;
  layout(true);
});
layout();
if (!reduce && scrollY === 0) {
  stage.classList.add("opening");
  setTimeout(() => stage.classList.remove("opening"), 1350);
  addEventListener("scroll", () => stage.classList.remove("opening"), {once:true});
}
function wave(time) {
  if (progress < 0.46) {
    const w = cover.clientWidth,
      h = cover.clientHeight;
    if (cover.width !== w * 2 || cover.height !== h * 2) {
      cover.width = w * 2;
      cover.height = h * 2;
      pen.setTransform(2, 0, 0, 2, 0, 0);
    }
    pen.fillStyle = "#080d16";
    pen.fillRect(0, 0, w, h);
    const grad = pen.createLinearGradient(0, h, w, 0);
    for (const [i, v] of [
      "#203167",
      "#719fe9",
      "#ebf7ff",
      "#5294ed",
      "#e0b492",
    ].entries())
      grad.addColorStop(i / 4, v);
    pen.strokeStyle = grad;
    pen.lineWidth = 0.85;
    for (let j = 0; j < 98; j++) {
      const r = j / 97;
      pen.beginPath();
      for (let i = 0; i <= 170; i++) {
        const x = i / 170,
          a = 6 * x + 2 * r + time * 0.00045,
          y =
            0.63 +
            0.21 * Math.sin(a) +
            0.13 * Math.sin(9 * x - 3 * r + time * 0.0002) +
            0.44 * (r - 0.5) -
            0.21 * x;
        pen.lineTo(x * w, h * y);
      }
      pen.stroke();
    }
  }
  if (!reduce) requestAnimationFrame(wave);
}
wave(0);

function setupPointer() {
  const enabled = matchMedia(
    "(hover:hover) and (pointer:fine) and (prefers-reduced-motion:no-preference)",
  );
  if (!enabled.matches) return;
  const pointer = document.createElement("div");
  pointer.id = "pointer";
  pointer.hidden = true;
  pointer.setAttribute("aria-hidden", "true");
  document.body.append(pointer);
  function hide() {
    pointer.hidden = true;
    document.body.classList.remove("tracking");
    pointer.className = "";
  }
  function move(e) {
    if (
      !enabled.matches ||
      e.pointerType === "touch" ||
      e.target.closest("#plot,select,#desk,dialog")
    )
      return hide();
    pointer.hidden = false;
    document.body.classList.add("tracking");
    pointer.style.transform =
      "translate3d(" + e.clientX + "px," + e.clientY + "px,0)";
    const book = !!e.target.closest("#books,#ladderSettings");
    pointer.classList.toggle("book-dot",book);
    pointer.classList.toggle("hot", !book && !!e.target.closest("button,tbody tr"));
  }
  document.addEventListener("pointermove", move);
  document.addEventListener("pointerover", move);
  document.addEventListener("pointerdown", () => pointer.classList.add("down"));
  document.addEventListener("pointerup", () =>
    pointer.classList.remove("down"),
  );
  document.documentElement.addEventListener("pointerleave", hide);
  window.addEventListener("blur", hide);
  enabled.addEventListener("change", hide);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Tab") hide();
  });
  function decorate() {
    for (const btn of document.querySelectorAll(
      ".actions button,#filters button,#chart button,#now",
    )) {
      if (btn.dataset.label) continue;
      const title = btn.textContent.trim();
      btn.dataset.label = title;
      btn.setAttribute("aria-label", title);
      const text = document.createElement("span");
      text.textContent = title;
      btn.replaceChildren(text);
      btn.classList.add("roll");
    }
  }
  decorate();
  new MutationObserver(decorate).observe($("filters"), { childList: true });
  for (const btn of document.querySelectorAll(
    ".top nav button,.stats button,.headline button",
  )) {
    const label = btn.textContent.trim();
    btn.classList.add("lettered");
    btn.setAttribute("aria-label", label);
    const letters = Array.from(label, (c) => {
      const span = document.createElement("span");
      span.textContent = c;
      return span;
    });
    btn.replaceChildren(...letters);
    function ripple(e) {
      if (!enabled.matches) return;
      letters.forEach((letter, i) => {
        letter.getAnimations().forEach((a) => a.cancel());
        letter.animate(
          [{ opacity: 1 }, { opacity: 0.06, offset: 0.32 }, { opacity: 1 }],
          {
            duration: 325,
            delay: (e.type === "pointerenter" ? i : letters.length - i) * 34,
            easing: "ease-out",
          },
        );
      });
    }
    btn.addEventListener("pointerenter", ripple);
    btn.addEventListener("pointerleave", ripple);
  }
}
setupPointer();



