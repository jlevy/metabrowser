// A zero-height inline box sits on the alphabetic baseline of the actual text run.
// Put it beside a text node, inside any label span, so a flex container cannot turn
// the probe into a separate flex item. Remove it before measuring the next run.
export function textBaseline(element) {
  const text = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
  for (let run = text.nextNode(); run; run = text.nextNode()) {
    if (run.textContent.trim() && !run.parentElement.closest("svg, [aria-hidden='true']")) {
      const marker = document.createElement("span");
      marker.style.cssText =
        "display:inline-block;width:0;height:0;padding:0;margin:0;border:0;vertical-align:baseline";
      run.parentNode.insertBefore(marker, run);
      const baseline = marker.getBoundingClientRect().top;
      marker.remove();
      return baseline;
    }
  }
  throw new Error(`No text baseline in ${element.className}`);
}
