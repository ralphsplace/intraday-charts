/* Fills between two lines (moving average cloud, channels, profit pockets): one drawing per chart, holding every
   study's clouds. A study can return several, e.g. one per pocket. */
import { ChartPrimitives as PR } from "../primitives.js";

export default {
  key: "clouds",
  attach(panel) { panel.out.clouds = new PR.Cloud(); panel.candles.attachPrimitive(panel.out.clouds); },
  gather: (cs) => cs,
  flush(panel, items) { panel.out.clouds.set(items); },
};
