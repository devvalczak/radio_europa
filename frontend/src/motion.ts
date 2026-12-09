import type { Transition } from "framer-motion";
import { useSyncExternalStore } from "react";

// How tiles move, per theme personality (`motion` in public/themes/*.json -> <html data-motion>).
// Each value is tuned to the theme's own character; reduced motion is handled by <MotionConfig reducedMotion="user">.
const stepped = (t: number) => Math.round(t * 5) / 5;
const PRESETS: Record<string, Transition> = {
  spring: { type: "spring", stiffness: 420, damping: 36, mass: 0.9 },
  smooth: { type: "tween", duration: 0.28, ease: [0.4, 0, 0.2, 1] },
  snappy: { type: "tween", duration: 0.16, ease: [0.2, 0, 0, 1] },
  overshoot: { type: "tween", duration: 0.24, ease: [0.34, 1.45, 0.64, 1] },
  stepped: { type: "tween", duration: 0.15, ease: stepped },
  minimal: { type: "tween", duration: 0.12, ease: "easeOut" },
};

const read = () => document.documentElement.dataset.motion ?? "spring";
const subscribe = (cb: () => void) => {
  const mo = new MutationObserver(cb);
  mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-motion"] });
  return () => mo.disconnect();
};

export const motionTransition = (name: string): Transition => PRESETS[name] ?? PRESETS.spring;

/** Transition of the active theme; re-renders when the theme changes. */
export function useMotion(): Transition {
  return motionTransition(useSyncExternalStore(subscribe, read, () => "spring"));
}
