// The stage's code: lay the stage out, load a take's stage data, and draw the state at a
// time. stage.html says what the page is for.
//
// The seek contract is cli-animate's (fdu packages/cli-animate/stage/stage.html at commit
// 9d6dba3c): `window.stage = { size, duration, eventTimes, seek(t) }`, with `stageReady`
// or `stageError` set when loading ends. `seek` resolves once the picture for `t` is
// decoded and laid out, so a screenshot taken after it is that picture and nothing depends
// on how fast this machine draws. `describe` is an addition: what the last seek drew, as
// the page measures it, for the checks that ask where the cursor and the caption are.
import { eventTimes, marginOf, stageSize, stateAt } from "./core/overlays.mjs";

const query = new URLSearchParams(location.search);
const capture = query.get("mode") === "capture";
const fps = Number(query.get("fps") ?? 60);
// A still: the window alone, with no overlay, on a transparent background.
const still = query.get("still") === "1";
/** @param {string} id */
const element = (id) => /** @type {HTMLElement} */ (document.getElementById(id));

// Where each cursor's hot spot is inside its drawing, in CSS pixels at the drawn size:
// the arrow's tip, the hand's fingertip, and the middle of the I-beam.
const HOT_SPOTS = { arrow: [1.4, 1.3], hand: [11.1, 1.3], text: [7, 13] };

try {
  /** @type {import("../core/overlays.mjs").StageData} */
  const data = await (await fetch("take/stage.json")).json();
  const { width, height } = data.window;
  const { top, side, bottom } = marginOf(data, { still });
  const size = stageSize(data, { still });
  document.documentElement.classList.toggle("still", still);
  // No text overlays: the window alone, edge to edge (stage.html, `html.bare`).
  document.documentElement.classList.toggle("bare", !still && data.overlays === false);
  // The window's title bar, when the frame is drawn, sits above the content.
  const inset = data.windowFrame?.top ?? 0;

  const stage = element("stage");
  const frame = element("window");
  const content = element("content");
  const titleBar = /** @type {HTMLImageElement} */ (element("title-bar"));
  const zoom = element("zoom");
  const footage = /** @type {HTMLImageElement} */ (element("footage"));
  const ripples = element("ripples");
  const cursor = element("cursor");
  const badges = element("badges");
  const caption = element("caption");
  const chapter = element("chapter");
  const title = element("title");
  /** @param {HTMLElement} target @param {Record<string, number>} box */
  const place = (target, box) => {
    for (const [side, value] of Object.entries(box)) {
      target.style.setProperty(side, `${value}px`);
    }
  };
  place(stage, size);
  place(frame, { left: side, top, width, height: height + inset });
  place(content, { top: inset, width, height });
  place(titleBar, { width, height: inset });
  frame.classList.toggle("framed", data.windowFrame !== undefined);
  place(footage, { width, height });
  place(chapter, { left: side + 4, height: top });
  place(title, { right: side + 4, height: top });
  place(badges, { left: side + 4, bottom: 0, height: bottom });
  // The caption has the band's middle; the badges keep its left end.
  place(caption, { left: side + 180, right: side + 180, bottom: 0, height: bottom });
  title.textContent = data.title;
  for (const [kind, [x, y]] of Object.entries(HOT_SPOTS)) {
    const drawing = /** @type {SVGElement} */ (cursor.querySelector(`[data-kind="${kind}"]`));
    drawing.style.left = `${-x}px`;
    drawing.style.top = `${-y}px`;
  }

  let shownFrame = -2;
  let shownBar = -2;
  /**
   * Draw one state. Everything but the footage is set at once; a new captured frame is
   * awaited until it is decoded.
   * @param {import("../core/overlays.mjs").StageState} state
   */
  async function draw(state) {
    if (state.frame !== shownFrame) {
      shownFrame = state.frame;
      if (state.frame < 0) {
        footage.removeAttribute("src");
      } else {
        footage.src = `take/${data.frames[state.frame].file}`;
        await footage.decode();
      }
    }
    if (state.titleBar !== shownBar && data.windowFrame !== undefined) {
      shownBar = state.titleBar;
      titleBar.src = `take/${data.windowFrame.bars[Math.max(state.titleBar, 0)].file}`;
      await titleBar.decode();
    }
    zoom.style.transform = `translate(${state.zoom.x}px, ${state.zoom.y}px) scale(${state.zoom.scale})`;
    cursor.style.display = state.cursor === null ? "none" : "block";
    if (state.cursor !== null) {
      cursor.style.transform = `translate(${state.cursor.x}px, ${state.cursor.y}px)`;
      for (const drawing of cursor.querySelectorAll("svg")) {
        drawing.style.display = drawing.dataset.kind === state.cursor.kind ? "block" : "none";
      }
    }
    ripples.replaceChildren(
      ...state.ripples.map((ripple) => {
        const ring = document.createElement("div");
        ring.className = "ripple";
        place(ring, {
          left: ripple.x - ripple.radius,
          top: ripple.y - ripple.radius,
          width: ripple.radius * 2,
          height: ripple.radius * 2,
        });
        ring.style.opacity = String(ripple.opacity);
        return ring;
      }),
    );
    badges.replaceChildren(
      ...state.badges.map((badge) => {
        const key = document.createElement("div");
        key.className = "badge";
        key.textContent = badge.label;
        key.style.opacity = String(badge.opacity);
        return key;
      }),
    );
    caption.textContent = state.caption?.text ?? "";
    caption.style.opacity = String(state.caption?.opacity ?? 0);
    chapter.textContent = state.chapter;
  }

  const nextFrame = () => new Promise((resolve) => requestAnimationFrame(resolve));
  /** @param {number} t */
  const seek = async (t) => {
    await draw(stateAt(data, Math.min(Math.max(t, 0), data.duration)));
    // One frame for style and layout, and one more for the compositor, as cli-animate waits.
    await nextFrame();
    await nextFrame();
  };

  /** @param {Element | null} target a box in the page, as the stage's own coordinates */
  const box = (target) => {
    if (target === null) {
      return null;
    }
    const rect = target.getBoundingClientRect();
    return { x: rect.left, y: rect.top, w: rect.width, h: rect.height };
  };
  const describe = () => {
    const tip = cursor.style.display === "none" ? null : box(element("tip"));
    const words = document.createRange();
    words.selectNodeContents(caption);
    return {
      // The content's box: the window CSS pixels the cursor and targets are measured in.
      window: box(content),
      tip: tip === null ? null : { x: tip.x, y: tip.y },
      // The caption's words, not the band they are centered in.
      caption: caption.textContent === "" ? null : box(words),
      badges: [...badges.children].map(box),
    };
  };

  window.stage = {
    size,
    duration: data.duration,
    eventTimes: eventTimes(data, fps),
    seek,
    describe,
  };
  if (!capture) {
    // Play: the same composite in real time, over and over, for a look before a render.
    const started = performance.now();
    const play = async () => {
      await draw(stateAt(data, ((performance.now() - started) / 1000) % (data.duration + 1)));
      requestAnimationFrame(play);
    };
    requestAnimationFrame(play);
  }
  window.stageReady = true;
} catch (error) {
  window.stageError = String(/** @type {Error} */ (error)?.message ?? error);
  document.body.textContent = window.stageError;
}
