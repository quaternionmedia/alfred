import m from 'mithril'
import { Edl } from './Video'
import { timecode } from './lanes/arith'

/** The playhead, to the hundredth of a second. */
export function Timecode() {
  return {
    view: () => m('p.timecode', {}, timecode(Edl.time, 0.01)),
  }
}
