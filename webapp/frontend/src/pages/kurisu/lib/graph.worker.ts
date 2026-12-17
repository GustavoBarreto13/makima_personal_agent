import { layoutGraph } from './graphLayout'
import type { GraphPayload } from '../types'

self.onmessage = ({ data }: MessageEvent<GraphPayload & { width: number; height: number }>) => {
  self.postMessage(layoutGraph(data.nodes, data.edges, data))
}
