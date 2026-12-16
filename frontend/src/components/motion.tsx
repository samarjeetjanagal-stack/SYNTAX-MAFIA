import { useEffect, useRef, useState, type ReactNode } from "react";
import { animate, motion, useInView, useReducedMotion, useScroll, useSpring } from "framer-motion";

/** Page enter/exit: content rises out of depth with a slight 3D tilt. */
export function PageTransition({ children }: { children: ReactNode }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 18, rotateX: 6, filter: "blur(4px)" }}
      animate={{ opacity: 1, y: 0, rotateX: 0, filter: "blur(0px)" }}
      exit={{ opacity: 0, y: -10, filter: "blur(3px)" }}
      transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
      style={{ transformPerspective: 1200, transformOrigin: "50% 0%" }}
    >
      {children}
    </motion.div>
  );
}

/** Number that counts up from 0 when it scrolls into view; keeps decimals and suffixes ("82.4", "12/16", "95%"). */
export function CountUp({ value }: { value: ReactNode }) {
  const ref = useRef<HTMLSpanElement>(null);
  const inView = useInView(ref, { once: true });
  const reduce = useReducedMotion();
  const text = typeof value === "number" ? String(value) : typeof value === "string" ? value : null;
  const m = text ? /^(-?\d+(?:\.\d+)?)(.*)$/.exec(text) : null;
  const [shown, setShown] = useState(m ? (reduce ? text! : "0" + m[2]) : null);
  useEffect(() => {
    if (!m || !inView) return;
    if (reduce) return setShown(text);
    const target = parseFloat(m[1]);
    const decimals = (m[1].split(".")[1] || "").length;
    const ctl = animate(0, target, {
      duration: 1.1,
      ease: [0.16, 1, 0.3, 1],
      onUpdate: (v) => setShown(v.toFixed(decimals) + m[2]),
    });
    return () => ctl.stop();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text, inView, reduce]);
  if (!m) return <>{value}</>;
  return <span ref={ref}>{shown}</span>;
}

/** Fades and lifts its children in when scrolled into view. */
export function Reveal({ children, delay = 0, className = "" }: { children: ReactNode; delay?: number; className?: string }) {
  return (
    <motion.div
      className={className}
      initial={{ opacity: 0, y: 16 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: "-40px" }}
      transition={{ duration: 0.5, delay, ease: [0.22, 1, 0.36, 1] }}
    >
      {children}
    </motion.div>
  );
}

/** Thin lime bar at the top of the window showing scroll progress. */
export function ScrollProgress() {
  const { scrollYProgress } = useScroll();
  const scaleX = useSpring(scrollYProgress, { stiffness: 140, damping: 24, mass: 0.3 });
  return <motion.div className="fixed inset-x-0 top-0 z-50 h-[2px] origin-left bg-lime shadow-[0_0_12px_rgba(198,242,78,0.7)]" style={{ scaleX }} aria-hidden />;
}

/** Slow drifting light orbs and a moving scan line behind the whole app. */
export function AmbientBackground() {
  return (
    <div className="pointer-events-none fixed inset-0 -z-10 overflow-hidden" aria-hidden>
      <div className="orb orb-a" />
      <div className="orb orb-b" />
      <div className="orb orb-c" />
      <div className="scanline" />
    </div>
  );
}
