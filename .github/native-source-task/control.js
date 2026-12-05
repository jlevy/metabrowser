// A bare same-origin JSON request, optionally followed by one long-line text mount.
(() => {
  const done = (async () => {
    if (document.readyState === "loading") await new Promise(resolve => addEventListener("DOMContentLoaded", resolve, {once:true}));
    const mark = globalThis.__mbTaskMark;
    const before = {visibility: document.visibilityState, viewport:{width:innerWidth,height:innerHeight},device_pixel_ratio:devicePixelRatio};
    const initial = {body_children:document.body.childNodes.length,pre_count:document.querySelectorAll("pre").length};
    mark("file.fetch.start");
    const response = await fetch("/api/file?path=minified-2mib.txt");
    mark("file.headers.resumed");
    if (!response.ok) throw Error(`control file request failed: ${response.status}`);
    mark("file.json.start");
    const payload = await response.json();
    mark("file.json.resumed");
    globalThis.__mbTaskPayload(payload);
    if (typeof payload.content !== "string" || payload.content.length !== 2097152) throw Error("unexpected control payload");
    mark("control.mount.start");
    if (globalThis.__mbTaskConfig.condition === "mount") {
      const pre = document.createElement("pre");
      pre.id = "source";
      pre.style.cssText = "margin:0;white-space:pre;font:13px monospace;line-height:20px;overflow:auto;max-width:100%";
      pre.appendChild(document.createTextNode(payload.content));
      document.body.appendChild(pre);
    }
    mark("control.mount.end");
    mark("control.layout.start");
    const observedPre = document.querySelector("pre");
    const geometry = {root_width:document.documentElement.scrollWidth,root_height:document.documentElement.scrollHeight,
      pre_client_width:observedPre?.clientWidth ?? null,pre_scroll_width:observedPre?.scrollWidth ?? null};
    mark("control.layout.end");
    await new Promise(resolve => requestAnimationFrame(() => {globalThis.__mbTaskRaf("post");resolve();}));
    const diagnostic = await globalThis.__mbTaskFinish();
    // Validate actual DOM after all timed work; a failed append cannot claim a mounted surface.
    const pres = document.querySelectorAll("pre"), pre = pres.length === 1 ? pres[0] : null;
    const text = pre?.textContent ?? "";
    const contentDigest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",new TextEncoder().encode(text))))
      .map(x=>x.toString(16).padStart(2,"0")).join("");
    const dom = {initial,body_children:document.body.childNodes.length,pre_count:pres.length,
      pre_is_only_body_child:pre!==null&&document.body.childNodes.length===1&&document.body.firstChild===pre,
      child_nodes:pre ? Array.from(pre.childNodes).map(node=>({type:node.nodeType,chars:node.textContent?.length ?? 0})) : [],
      text_chars:text.length,text_sha256:contentDigest,text_equals_payload:text===payload.content};
    return {case:"source-task-control",environment:{...before,visibility_at_end:document.visibilityState},
      result:{condition:globalThis.__mbTaskConfig.condition,geometry,dom},
      source_task_diagnostic:diagnostic};
  })();
  done.catch(() => {});
  globalThis.__webkitGate = {done};
})();
