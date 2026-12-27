// Shared by the calendar preview and the fixed futures panel.
window.chartLoading = function (canvas, message) {
  if (!canvas) return;
  if (!message) {
    canvas.quantLoader?.remove();
    canvas.classList.remove("quant-pending");
    canvas.removeAttribute("aria-busy");
    return;
  }
  if (!canvas.quantLoader) {
    const box = document.createElement("div");
    box.className = "quant-loader";
    box.setAttribute("role","status");
    const wave = document.createElement("div");
    wave.setAttribute("aria-hidden","true");
    for (let i=0;i<19;i++) {
      const tick=document.createElement("i");
      tick.style.animationDelay=(i*.065-1.5)+"s";
      wave.append(tick);
    }
    box.append(wave,document.createElement("span"));
    canvas.quantLoader=box;
  }
  const box=canvas.quantLoader;
  if (box.lastChild.textContent!==message) box.lastChild.textContent=message;
  if (!box.parentNode) {
    if(getComputedStyle(canvas.parentElement).position==="static")
      canvas.parentElement.style.position="relative";
    canvas.after(box);
    canvas.classList.add("quant-pending");
    canvas.setAttribute("aria-busy","true");
  }
};
