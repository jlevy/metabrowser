const assert=require('node:assert/strict');
const patches=[
 ['const LINES_PER_BLOCK = 128;','const LINES_PER_BLOCK = 128;\nglobalThis.__binaryExecutedModuleUrl = () => import.meta.url;\nconst appendPhases = globalThis.__binaryAppendPhases;'],
 ['  const blocksHtml = (bytes) => {','  const blocksHtml = (bytes) => {\n    const phase = appendPhases.begin("blocksHtml", {bytes:bytes.length,loaded_bytes:state.bytesLoaded,loaded_chunks:loaded.length,chars_per_line:metrics.charsPerLine,line_height_px:metrics.lineHeightPx,accent:accentEnabled});'],
 ['    return blocks.join("");','    const html = blocks.join("");\n    appendPhases.end(phase,"complete",{lines:run.lines.length,blocks:blocks.length,html_characters:html.length});\n    return html;'],
 ['    content.innerHTML = loaded.map(blocksHtml).join("");','    const phase = appendPhases.begin("renderAllLoaded", {loaded_bytes:state.bytesLoaded,loaded_chunks:loaded.length});\n    content.innerHTML = loaded.map(blocksHtml).join("");\n    appendPhases.end(phase,"complete");'],
 ['      content.insertAdjacentHTML("beforeend", blocksHtml(bytes));','      const html = blocksHtml(bytes);\n      const phase = appendPhases.begin("insertAdjacentHTML",{bytes:bytes.length,loaded_bytes:state.bytesLoaded,loaded_chunks:loaded.length,html_characters:html.length});\n      content.insertAdjacentHTML("beforeend", html);\n      appendPhases.end(phase,"complete");'],
 ['  const rebreak = () => {','  const rebreak = () => {\n    const phase = appendPhases.begin("rebreak",{loaded_bytes:state.bytesLoaded,loaded_chunks:loaded.length,chars_per_line:metrics.charsPerLine,line_height_px:metrics.lineHeightPx});'],
 ['    if (!content || loaded.length === 0) {\n      return;','    if (!content || loaded.length === 0) {\n      appendPhases.end(phase,"no_loaded_content");\n      return;'],
 ['      nextMetrics.lineHeightPx === metrics.lineHeightPx\n    ) {\n      return;','      nextMetrics.lineHeightPx === metrics.lineHeightPx\n    ) {\n      appendPhases.end(phase,"geometry_unchanged",{chars_per_line:nextMetrics.charsPerLine,line_height_px:nextMetrics.lineHeightPx});\n      return;'],
 ['    renderAllLoaded();\n    syncControls();\n  };','    renderAllLoaded();\n    syncControls();\n    appendPhases.end(phase,"rebuilt",{chars_per_line:metrics.charsPerLine,line_height_px:metrics.lineHeightPx});\n  };'],
 ['      const width = entries[0]?.contentRect?.width ?? 0;','      const width = entries[0]?.contentRect?.width ?? 0;\n      appendPhases.point("resize.callback",{width,last_width:lastWidth,disposed,loaded_bytes:state.bytesLoaded,loaded_chunks:loaded.length});'],
 ['      if (disposed || !width || Math.abs(width - lastWidth) < 1) {\n        return;','      if (disposed || !width || Math.abs(width - lastWidth) < 1) {\n        appendPhases.point("resize.ignored",{disposed,width,last_width:lastWidth});\n        return;'],
 ['      resizeTimer = setTimeout(() => {\n        resizeTimer = null;','      appendPhases.point("resize.scheduled",{width,loaded_bytes:state.bytesLoaded});\n      resizeTimer = setTimeout(() => {\n        resizeTimer = null;\n        appendPhases.point("resize.timer",{disposed,loaded_bytes:state.bytesLoaded});'],
 ['    resizeObserver.observe(container);','    resizeObserver.observe(container);\n    appendPhases.point("resize.armed",{loaded_bytes:state.bytesLoaded,loaded_chunks:loaded.length});'],
 ['      applyChunk(/** @type {Record<string, unknown>} */ (data), repaint);','      const phase = appendPhases.begin("applyChunk",{offset,limit,repaint,path:ctx.path||"",loaded_before:state.bytesLoaded,next_offset:Number(data.next_offset)||0});\n      applyChunk(/** @type {Record<string, unknown>} */ (data), repaint);\n      appendPhases.end(phase,"complete",{loaded_bytes:state.bytesLoaded,loaded_chunks:loaded.length,accent:accentEnabled});']
];
function change(source,from,to){assert.equal(source.split(from).length,2,'phase overlay anchor: '+from);return source.replace(from,()=>to);}
exports.binaryOverlay=source=>patches.reduce((s,[a,b])=>change(s,a,b),source);
exports.restoreBytes=source=>patches.toReversed().reduce((s,[a,b])=>change(s,b,a),source);
exports.patches=patches;
