// One headless Chrome with one page at a fixed window, for a take or for the stage: the
// repository's own DevTools session (tests/dom/chrome-session.mjs) with the window, scale,
// and theme a demo fixes, and with every protocol call bounded.
import fs from "node:fs";
import path from "node:path";
import { launchChrome } from "../../../../tests/dom/chrome-session.mjs";

export const CHROME_BIN =
  process.env.CHROME_BIN || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";

// The bound on one protocol call. Chrome's own answer to a screenshot of a 2x window took
// up to 0.4 s here; a call with no answer in this long is a hang, as the brief's probe saw
// from a screenshot under paused virtual time, and must fail the run, not hold it.
export const SEND_BOUND_MS = 15000;

// Flags for repeatable pixels and for timers that keep running in a page no window
// shows: cli-animate's render flags (fdu packages/cli-animate/src/render.ts).
const CAPTURE_ARGS = [
  "--force-color-profile=srgb",
  "--font-render-hinting=none",
  "--disable-background-networking",
  "--disable-component-update",
  "--disable-background-timer-throttling",
  "--disable-renderer-backgrounding",
  "--hide-scrollbars",
];

/**
 * @typedef {{width: number, height: number, scale: number, theme: "light" | "dark"}} DemoWindow
 * @typedef {{
 *   send: (method: string, params?: Record<string, unknown>, boundMs?: number) => Promise<any>,
 *   on: (method: string, listener: (params: any) => void) => void,
 *   evaluate: (expression: string, boundMs?: number) => Promise<any>,
 *   close: () => Promise<void>,
 *   version: string,
 *   window: DemoWindow,
 * }} Browser
 */

/**
 * @param {{profiles: string, window: DemoWindow, args?: string[], emulateScale?: boolean}} options
 *   `profiles` is a directory the caller owns; this start makes a profile of its own under
 *   it and `close` removes that profile. `emulateScale` leaves Chrome's own device scale
 *   at 1 and only emulates the window's, which is what the stepping camera needs.
 * @returns {Promise<Browser>}
 */
export async function openBrowser({ profiles, window, args = [], emulateScale = false }) {
  fs.mkdirSync(profiles, { recursive: true });
  const session = await launchChrome(CHROME_BIN, {
    profiles: path.resolve(profiles),
    width: window.width,
    height: window.height,
    // The session's own flags set device scale 1; a later copy of a flag wins. The scale
    // has to be Chrome's own for the screencast: with scale 2 only emulated (the override
    // below), screenshots were 2400x1640 and screencast frames 1200x820. Under paused
    // virtual time it has to be emulated instead: with Chrome's own scale at 2, animation
    // frames stopped and the second screenshot never came back.
    args: [
      ...(emulateScale ? [] : [`--force-device-scale-factor=${window.scale}`]),
      ...CAPTURE_ARGS,
      ...args,
    ],
  });
  /**
   * @param {string} method @param {Record<string, unknown>} [params]
   * @param {number} [boundMs]
   */
  const send = (method, params = {}, boundMs = SEND_BOUND_MS) => {
    /** @type {NodeJS.Timeout | undefined} */
    let bound;
    const late = new Promise((_resolve, reject) => {
      bound = setTimeout(
        () => reject(new Error(`${method}: no answer from Chrome in ${boundMs} ms`)),
        boundMs,
      );
    });
    return Promise.race([session.send(method, params), late]).finally(() => clearTimeout(bound));
  };
  /** @param {string} expression @param {number} [boundMs] */
  const evaluate = async (expression, boundMs = SEND_BOUND_MS) => {
    const result = await send(
      "Runtime.evaluate",
      { expression, awaitPromise: true, returnByValue: true },
      boundMs,
    );
    if (result.exceptionDetails) {
      const details = result.exceptionDetails;
      throw new Error(
        `page threw: ${details.exception?.description ?? details.text ?? JSON.stringify(details)}`.slice(
          0,
          800,
        ),
      );
    }
    return result.result.value;
  };
  let closed = false;
  const close = async () => {
    if (!closed) {
      closed = true;
      await session.close();
    }
  };
  try {
    // A headless window's size includes its hidden toolbar: asked for 1200x820, the page
    // was 1200x733. The override makes the page itself the size asked for.
    await send("Emulation.setDeviceMetricsOverride", {
      width: window.width,
      height: window.height,
      deviceScaleFactor: window.scale,
      mobile: false,
    });
    await send("Emulation.setEmulatedMedia", {
      features: [{ name: "prefers-color-scheme", value: window.theme }],
    });
    await send("Page.enable");
    const { product } = await send("Browser.getVersion");
    return { send, on: session.on, evaluate, close, version: product, window };
  } catch (error) {
    await close();
    throw error;
  }
}
