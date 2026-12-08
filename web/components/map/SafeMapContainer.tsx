"use client";
/**
 * SafeMapContainer.tsx - react-leaflet's <MapContainer>, made safe for pages that Next.js hides and shows again.
 *
 * Why: next.config.ts turns on cacheComponents, so when you leave a page Next.js keeps it in memory, hidden
 * (React <Activity>), to make "Back" instant. Hiding runs the page's clean-up code, and react-leaflet's clean-up
 * deletes the Leaflet map. When the page is shown again, the map's layers (tiles, markers) try to draw into
 * that deleted map and the page crashes: "Cannot read properties of undefined (reading 'appendChild')".
 *
 * The fix: the map only exists while the page is really shown. When the page is hidden we drop it
 * (shown = false), and when it is shown again we build a brand-new map. Use it exactly like <MapContainer>.
 */
import { useEffect, useState, type ComponentProps } from "react";
import { MapContainer } from "react-leaflet";

export function SafeMapContainer(props: ComponentProps<typeof MapContainer>) {
  const [shown, setShown] = useState(false);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the map must only exist while the page is shown
    setShown(true);
    return () => setShown(false); // the page was left (or hidden): drop the map, a new one is made on return
  }, []);

  return shown ? <MapContainer {...props} /> : null;
}
