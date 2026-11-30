import { MotionConfig } from "motion/react"

/** JS animations follow the system's "reduce motion" setting too (CSS ones do in index.css).
 *  Wrapped around each screen tree that animates, so the landing page never loads the library. */
export function ReducedMotion({ children }: { children: React.ReactNode }) {
  return <MotionConfig reducedMotion="user">{children}</MotionConfig>
}
