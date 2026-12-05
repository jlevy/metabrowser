(() => {
  'use strict';
  // The callback is the only permitted target Range geometry read. Keep it behind
  // passive evidence so observing the result cannot cause the claimed reveal.
  globalThis.__readPassivelyRevealedTarget = (state, readRange) => {
    const {scroll_top, initial_scroll_top, armed_at_ms, scroll_events, intersections, line_offset, line_height, cap, viewport} = state;
    const index=intersections.length-1, entry=intersections[index];
    if (!(Number.isFinite(scroll_top) && scroll_top>initial_scroll_top && initial_scroll_top===0 && entry &&
      entry.scroll_top===scroll_top && entry.clock.at_ms>=armed_at_ms && entry.entry_time_ms>=armed_at_ms &&
      entry.is_intersecting && entry.intersection_ratio>0 && entry.target_owned)) return null;
    const eventIndex=scroll_events.findLastIndex(event=>event.is_trusted && event.scroll_top===scroll_top &&
      event.clock.at_ms>=armed_at_ms && event.clock.at_ms<=entry.clock.at_ms);
    if(eventIndex<0) return null;
    const {host, target_block:block, intersection} = entry;
    if(!host || !block || !intersection || host.top<0 || host.left<0 || host.bottom>viewport.height || host.right>viewport.width ||
       intersection.top>=intersection.bottom || intersection.left>=intersection.right ||
       Math.abs(block.bottom-block.top-cap*line_height)>1) return null;
    const lineTop=block.top+line_offset*line_height, lineBottom=lineTop+line_height;
    if(!(lineTop>=host.top && lineBottom<=host.bottom && block.left>=host.left && block.right<=host.right)) return null;
    return {rect:readRange(), scroll_event_index:eventIndex, intersection_index:index,
      expected_line:{top:lineTop,bottom:lineBottom}, scroll_top};
  };
})();
